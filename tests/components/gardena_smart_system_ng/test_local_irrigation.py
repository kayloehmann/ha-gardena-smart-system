"""Offline restarts and local command boundaries."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from custom_components.gardena_smart_system_ng.const import (
    DOMAIN,
    OPT_LOCAL_ENABLE,
    OPT_LOCAL_HOST,
    OPT_LOCAL_INVENTORY,
    OPT_LOCAL_ONLY,
    OPT_LOCAL_PASSWORD,
)
from custom_components.gardena_smart_system_ng.coordinator import GardenaCoordinator
from custom_components.gardena_smart_system_ng.local_irrigation import inventory, snapshot

from .conftest import ENTRY_DATA, MockConfigEntry, make_mock_device

LOCAL_ID = "3034F8EE901EE94000001294"
SERIAL = "00004756"
DEVICE = "dev"
CHANNEL = "custom_components.gardena_smart_system_ng.coordinator.GardenaLocalChannel"


def paired():
    dev = make_mock_device(device_id=DEVICE, serial=SERIAL, valve_count=2, has_sensor=False)
    dev.valve_set = SimpleNamespace(service_id=DEVICE)
    return json.loads(json.dumps(inventory({DEVICE: dev})))


def gateway():
    return SimpleNamespace(
        id=LOCAL_ID,
        is_online=True,
        valve_ids=[0, 1],
        is_valve_open=lambda pos: pos == 0,
        build_open_valve_obj=lambda pos, seconds: (pos, seconds),
    )


def test_inventory_rejects_unsafe_maps():
    for d in [
        make_mock_device(has_mower=True),
        make_mock_device(has_power_socket=True),
        make_mock_device(serial=""),
        make_mock_device(single_valve=True),
    ]:
        with pytest.raises(ValueError):
            inventory({"dev": d})
    with pytest.raises(ValueError):
        inventory({})
    with pytest.raises(ValueError):
        inventory({"a": make_mock_device(), "b": make_mock_device()})


def test_readings_never_survive_lost_sensor():
    dev = make_mock_device(device_id=DEVICE, serial=SERIAL)
    dev.sensor.service_id = DEVICE
    rows = inventory({DEVICE: dev})
    local = SimpleNamespace(id=LOCAL_ID, is_online=True, soil_moisture=64, temperature=10)
    assert snapshot("loc", rows, {"s": local})[DEVICE].sensor.soil_humidity == 64
    local.is_online = False
    for devices in [{"s": local}, {}]:
        d = snapshot("loc", rows, devices)[DEVICE]
        assert not d.is_online and d.sensor.soil_humidity is None


def test_valves_require_complete_mapping_and_readings():
    local = gateway()
    local.valve_ids = [1, 0]
    assert not snapshot("loc", paired(), {"v": local})[DEVICE].is_online
    local.valve_ids = [0, 1]
    local.is_valve_open = lambda pos: None
    assert not snapshot("loc", paired(), {"v": local})[DEVICE].is_online


async def test_offline_start_reconnect_and_no_cloud_retry(hass):
    entry = MockConfigEntry(
        domain=DOMAIN,
        data=ENTRY_DATA,
        options={
            OPT_LOCAL_ENABLE: True,
            OPT_LOCAL_HOST: "local.invalid",
            OPT_LOCAL_PASSWORD: "abcdefgh",
            OPT_LOCAL_ONLY: True,
            OPT_LOCAL_INVENTORY: paired(),
        },
    )
    entry.add_to_hass(hass)
    coord = GardenaCoordinator(hass, entry, async_get_clientsession(hass))
    coord._client = AsyncMock()
    with patch(CHANNEL) as factory:
        channel = factory.return_value
        channel.async_start = AsyncMock()
        channel.async_stop = AsyncMock()
        channel.connected = False
        channel.devices = {LOCAL_ID: gateway()}
        channel.async_send_command = AsyncMock(return_value=True)
        await coord.async_refresh()
        assert not coord.data[DEVICE].is_online
        assert coord.update_interval is None
        command = ("dev:2", "VALVE_CONTROL", "START_SECONDS_TO_OVERRIDE")
        with pytest.raises(HomeAssistantError):
            await coord.async_send_command(*command, seconds=300)
        channel.async_send_command.assert_not_called()
        channel.connected = True
        coord._set_local_connected(True)
        assert coord.data[DEVICE].valves["dev:1"].activity == "MANUAL_WATERING"
        assert coord.data[DEVICE].valves["dev:2"].activity == "CLOSED"
        assert coord.irrigation_inventory() == paired()
        await coord.async_send_command(*command, seconds=300)
        channel.async_send_command.assert_awaited_once_with((1, 300))
        assert coord.last_command_source(DEVICE) == "local"
        channel.async_send_command.return_value = False
        with pytest.raises(HomeAssistantError):
            await coord.async_send_command(*command, seconds=300)
        await coord._async_handle_mqtt_command(DEVICE, {"action": "start_watering"})
        channel.devices = {}
        coord._on_local_devices_updated({})
        assert not coord.data[DEVICE].is_online
        channel.connected = False
        coord._set_local_connected(False)
        coord._on_local_devices_updated({LOCAL_ID: gateway()})
        assert not coord.data[DEVICE].is_online
        assert not coord._client.mock_calls
        await coord.async_shutdown()


async def test_options_require_connection_and_save_identities(hass, mock_config_entry):
    entry = mock_config_entry
    entry.add_to_hass(hass)
    entry.runtime_data = SimpleNamespace(
        data={"dev": True}, local_connected=False, irrigation_inventory=paired
    )
    options = {
        OPT_LOCAL_ENABLE: True,
        OPT_LOCAL_HOST: "local.invalid",
        OPT_LOCAL_PASSWORD: "abcdefgh",
        OPT_LOCAL_ONLY: True,
    }
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    options = {
        **{
            str(k): k.description["suggested_value"]
            for k in flow["data_schema"].schema
            if k.description and "suggested_value" in k.description
        },
        **options,
    }
    result = await hass.config_entries.options.async_configure(flow["flow_id"], dict(options))
    assert result["errors"] == {"base": "local_inventory"}
    entry.runtime_data.local_connected = True
    result = await hass.config_entries.options.async_configure(flow["flow_id"], dict(options))
    assert result["data"][OPT_LOCAL_INVENTORY] == paired()
