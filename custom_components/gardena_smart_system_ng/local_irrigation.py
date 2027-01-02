"""Gateway-only irrigation using the identities from a paired garden."""

from __future__ import annotations

from typing import Any

from aiogardenasmart.const import ValveActivity

from aiogardenasmart import CommonService, Device, SensorService, ValveService, ValveSetService

from .local_translate import index_local_devices_by_serial, sorted_valve_service_ids


def inventory(devices: dict[str, Device]) -> list[dict[str, Any]]:
    """Keep entity identities and labels only. Never persist a measurement."""
    rows = []
    serials: set[str] = set()
    for device in devices.values():
        if device.mower or device.power_socket:
            raise ValueError("Mixed installations require hybrid mode")
        if not (device.sensor or device.valves):
            continue
        if not device.serial or device.serial in serials:
            raise ValueError("Ambiguous serial")
        serials.add(device.serial)
        valves = sorted_valve_service_ids(device)
        if valves:
            suffixes = [key.removeprefix(device.device_id + ":") for key in valves]
            if not any(suffixes == [str(i + base) for i in range(len(valves))] for base in (0, 1)):
                raise ValueError("Non-contiguous valve IDs")
        rows.append(
            {
                "id": device.device_id,
                "serial": device.serial,
                "name": device.name,
                "model": device.model,
                "valves": {key: device.valves[key].name for key in valves},
                "set": device.valve_set.service_id if device.valve_set else None,
                "sensor": device.sensor.service_id if device.sensor else None,
            }
        )
    if not rows:
        raise ValueError("No paired irrigation devices")
    return rows


def snapshot(location: str, rows: list[dict[str, Any]], devices: Any) -> dict[str, Device]:
    """Build fresh states from the LAN only, leaving missing devices unavailable."""
    by_serial = index_local_devices_by_serial(devices)
    result = {}
    for row in rows:
        key = row["id"]
        local = by_serial.get(row["serial"])
        online = getattr(local, "is_online", None) is True
        valve_ids = getattr(local, "valve_ids", [])
        if row["valves"] and list(valve_ids or []) != list(range(len(row["valves"]))):
            online = False
        device = Device(key, location)
        if row["set"]:
            device.valve_set = ValveSetService(row["set"], key, None, None)
        if row["sensor"]:
            device.sensor = SensorService(
                row["sensor"],
                key,
                getattr(local, "soil_moisture", None) if online else None,
                getattr(local, "temperature", None) if online else None,
                None,
                None,
            )
        for pos, sid in enumerate(sorted(row["valves"], key=lambda s: int(s.split(":")[-1]))):
            opened = local.is_valve_open(pos) if online and local is not None else None
            if not isinstance(opened, bool):
                online = False
            activity = ValveActivity.MANUAL_WATERING if opened else ValveActivity.CLOSED
            device.valves[sid] = ValveService(
                sid, key, row["valves"][sid], activity if online else None, None, None, None, None
            )
        device.common = CommonService(
            key,
            row["name"],
            row["serial"],
            row["model"],
            None,
            None,
            None,
            "ONLINE" if online else "OFFLINE",
        )
        result[key] = device
    return result
