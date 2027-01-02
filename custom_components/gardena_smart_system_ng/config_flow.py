"""Config flow for the Gardena Smart System integration."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any, cast

import aiohttp
import voluptuous as vol
from aiogardenasmart.exceptions import (
    GardenaAuthenticationError,
    GardenaConnectionError,
    GardenaException,
    GardenaForbiddenError,
    GardenaRateLimitError,
)
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.importlib import async_import_module
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from aiogardenasmart import GardenaAuth, GardenaClient

if TYPE_CHECKING:
    from aiohusqvarna import AutomowerClient

from .base_coordinator import async_reset_api_budget_store, async_reset_rate_limit_state_store
from .const import (
    API_TYPE_AUTOMOWER,
    API_TYPE_GARDENA,
    CONF_API_TYPE,
    CONF_CLIENT_ID,
    CONF_CLIENT_SECRET,
    CONF_LOCATION_ID,
    DEFAULT_LOCAL_PORT,
    DEFAULT_MQTT_TOPIC_PREFIX,
    DEFAULT_POLL_INTERVAL_AUTOMOWER,
    DEFAULT_POLL_INTERVAL_GARDENA,
    DEFAULT_SOCKET_MINUTES,
    DEFAULT_START_MOWING_DURATION_MINUTES,
    DEFAULT_WATERING_MINUTES,
    DOMAIN,
    MAX_POLL_INTERVAL,
    MIN_POLL_INTERVAL,
    OPT_DEFAULT_SOCKET_MINUTES,
    OPT_DEFAULT_WATERING_MINUTES,
    OPT_LOCAL_ENABLE,
    OPT_LOCAL_HOST,
    OPT_LOCAL_INVENTORY,
    OPT_LOCAL_ONLY,
    OPT_LOCAL_PASSWORD,
    OPT_LOCAL_PORT,
    OPT_MQTT_ENABLE,
    OPT_MQTT_PUBLISH_STATES,
    OPT_MQTT_SUBSCRIBE_COMMANDS,
    OPT_MQTT_TOPIC_PREFIX,
    OPT_POLL_INTERVAL_MINUTES,
    OPT_START_MOWING_DURATION_MINUTES,
)

_LOGGER = logging.getLogger(__name__)

# Library exception → error-key mapping for the credential-test helpers.
# Shared by every config flow step that needs to render a translated error.
_GARDENA_ERROR_MAP: dict[type[Exception], str] = {
    GardenaAuthenticationError: "invalid_auth",
    GardenaForbiddenError: "forbidden",
    GardenaRateLimitError: "rate_limited",
    GardenaConnectionError: "cannot_connect",
}
# Precomputed tuple for ``except`` — avoids rebuilding on every call.
_GARDENA_ERROR_TYPES: tuple[type[Exception], ...] = tuple(_GARDENA_ERROR_MAP)


class GardenaSmartSystemConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the Gardena Smart System config flow.

    Step 1 — credentials: enter client_id + client_secret, validate.
    Step 2 — api_type: choose Gardena Smart System or Automower Connect.
    Step 3a — location: pick one of the user's gardens (Gardena only).
    Step 3b — (Automower) auto-creates entry with all discovered mowers.
    """

    VERSION = 2

    @staticmethod
    def async_get_options_flow(
        config_entry: ConfigEntry,
    ) -> GardenaOptionsFlowHandler:
        """Return the options flow handler."""
        return GardenaOptionsFlowHandler()

    def __init__(self) -> None:
        """Initialize flow state."""
        self._client_id: str = ""
        self._client_secret: str = ""
        self._locations: list[dict[str, str]] = []

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Handle the credentials step."""
        errors: dict[str, str] = {}

        if user_input is not None:
            client_id = user_input[CONF_CLIENT_ID].strip()
            client_secret = user_input[CONF_CLIENT_SECRET].strip()

            session = async_get_clientsession(self.hass)
            auth = GardenaAuth(client_id, client_secret, session)
            try:
                await auth.async_ensure_valid_token()
            except _GARDENA_ERROR_TYPES as err:
                errors["base"] = _GARDENA_ERROR_MAP.get(type(err), "unknown")
            except Exception:
                _LOGGER.exception("Unexpected error during credential test")
                errors["base"] = "unknown"
            else:
                self._client_id = client_id
                self._client_secret = client_secret
                return await self.async_step_api_type()
            finally:
                try:
                    await auth.async_revoke_token()
                except (GardenaException, aiohttp.ClientError, TimeoutError, OSError):
                    _LOGGER.debug("Token revocation failed during config flow cleanup")

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_CLIENT_ID): TextSelector(
                        TextSelectorConfig(type=TextSelectorType.TEXT)
                    ),
                    vol.Required(CONF_CLIENT_SECRET): TextSelector(
                        TextSelectorConfig(type=TextSelectorType.PASSWORD)
                    ),
                }
            ),
            errors=errors,
        )

    async def async_step_api_type(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Let the user choose which API to connect."""
        errors: dict[str, str] = {}

        if user_input is not None:
            api_type = user_input[CONF_API_TYPE]

            if api_type == API_TYPE_GARDENA:
                # Validate Gardena API access and get locations
                session = async_get_clientsession(self.hass)
                locations, error = await self._async_test_gardena(
                    session, self._client_id, self._client_secret
                )
                if error:
                    errors["base"] = error
                else:
                    self._locations = locations
                    if len(locations) == 1:
                        return await self._async_create_gardena_entry(locations[0]["id"])
                    return await self.async_step_location()

            elif api_type == API_TYPE_AUTOMOWER:
                # Validate Automower API access
                session = async_get_clientsession(self.hass)
                error = await self._async_test_automower(
                    self.hass, session, self._client_id, self._client_secret
                )
                if error:
                    errors["base"] = error
                else:
                    return await self._async_create_automower_entry()

        options = [
            SelectOptionDict(value=API_TYPE_GARDENA, label="Gardena Smart System"),
            SelectOptionDict(value=API_TYPE_AUTOMOWER, label="Automower Connect"),
        ]
        return self.async_show_form(
            step_id="api_type",
            data_schema=vol.Schema(
                {vol.Required(CONF_API_TYPE): SelectSelector(SelectSelectorConfig(options=options))}
            ),
            errors=errors,
        )

    async def async_step_location(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle location selection when the account has multiple gardens."""
        if user_input is not None:
            return await self._async_create_gardena_entry(user_input[CONF_LOCATION_ID])

        options = [SelectOptionDict(value=loc["id"], label=loc["name"]) for loc in self._locations]
        return self.async_show_form(
            step_id="location",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_LOCATION_ID): SelectSelector(
                        SelectSelectorConfig(options=options)
                    )
                }
            ),
        )

    async def async_step_reauth(self, entry_data: dict[str, Any]) -> ConfigFlowResult:
        """Handle re-authentication when the token is no longer valid."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm re-authentication with new credentials."""
        errors: dict[str, str] = {}

        if user_input is not None:
            client_id = user_input[CONF_CLIENT_ID].strip()
            client_secret = user_input[CONF_CLIENT_SECRET].strip()
            session = async_get_clientsession(self.hass)

            entry = self._get_reauth_entry()
            api_type = entry.data.get(CONF_API_TYPE, API_TYPE_GARDENA)

            if api_type == API_TYPE_AUTOMOWER:
                error = await self._async_test_automower(
                    self.hass, session, client_id, client_secret
                )
            else:
                _, error = await self._async_test_gardena(session, client_id, client_secret)

            if not error:
                if client_id != entry.data.get(CONF_CLIENT_ID):
                    await async_reset_api_budget_store(self.hass, entry.entry_id)
                    await async_reset_rate_limit_state_store(self.hass, entry.entry_id)
                return self.async_update_reload_and_abort(
                    entry,
                    data={
                        **entry.data,
                        CONF_CLIENT_ID: client_id,
                        CONF_CLIENT_SECRET: client_secret,
                    },
                )
            errors["base"] = error

        entry = self._get_reauth_entry()
        suggested_client_id = entry.data.get(CONF_CLIENT_ID, "")

        schema = self.add_suggested_values_to_schema(
            vol.Schema(
                {
                    vol.Required(CONF_CLIENT_ID): TextSelector(
                        TextSelectorConfig(type=TextSelectorType.TEXT)
                    ),
                    vol.Required(CONF_CLIENT_SECRET): TextSelector(
                        TextSelectorConfig(type=TextSelectorType.PASSWORD)
                    ),
                }
            ),
            {CONF_CLIENT_ID: suggested_client_id},
        )

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=schema,
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Allow changing credentials (and location for Gardena) for an existing entry."""
        errors: dict[str, str] = {}

        if user_input is not None:
            client_id = user_input[CONF_CLIENT_ID].strip()
            client_secret = user_input[CONF_CLIENT_SECRET].strip()
            session = async_get_clientsession(self.hass)

            entry = self._get_reconfigure_entry()
            api_type = entry.data.get(CONF_API_TYPE, API_TYPE_GARDENA)

            if api_type == API_TYPE_AUTOMOWER:
                error = await self._async_test_automower(
                    self.hass, session, client_id, client_secret
                )
                if not error:
                    if client_id != entry.data.get(CONF_CLIENT_ID):
                        await async_reset_api_budget_store(self.hass, entry.entry_id)
                        await async_reset_rate_limit_state_store(self.hass, entry.entry_id)
                    return self.async_update_reload_and_abort(
                        entry,
                        data={
                            **entry.data,
                            CONF_CLIENT_ID: client_id,
                            CONF_CLIENT_SECRET: client_secret,
                        },
                    )
            else:
                locations, error = await self._async_test_gardena(session, client_id, client_secret)
                if not error:
                    self._client_id = client_id
                    self._client_secret = client_secret
                    self._locations = locations
                    if len(locations) > 1:
                        return await self.async_step_reconfigure_location()
                    # Single location — update with that location
                    location_id = (
                        locations[0]["id"] if locations else entry.data.get(CONF_LOCATION_ID, "")
                    )
                    if client_id != entry.data.get(CONF_CLIENT_ID):
                        await async_reset_api_budget_store(self.hass, entry.entry_id)
                        await async_reset_rate_limit_state_store(self.hass, entry.entry_id)
                    return self.async_update_reload_and_abort(
                        entry,
                        data={
                            **entry.data,
                            CONF_CLIENT_ID: client_id,
                            CONF_CLIENT_SECRET: client_secret,
                            CONF_LOCATION_ID: location_id,
                        },
                    )

            errors["base"] = error

        entry = self._get_reconfigure_entry()
        suggested_client_id = entry.data.get(CONF_CLIENT_ID, "")

        schema = self.add_suggested_values_to_schema(
            vol.Schema(
                {
                    vol.Required(CONF_CLIENT_ID): TextSelector(
                        TextSelectorConfig(type=TextSelectorType.TEXT)
                    ),
                    vol.Required(CONF_CLIENT_SECRET): TextSelector(
                        TextSelectorConfig(type=TextSelectorType.PASSWORD)
                    ),
                }
            ),
            {CONF_CLIENT_ID: suggested_client_id},
        )

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=schema,
            errors=errors,
        )

    async def async_step_reconfigure_location(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Allow picking a different location during reconfiguration."""
        if user_input is not None:
            entry = self._get_reconfigure_entry()
            if self._client_id != entry.data.get(CONF_CLIENT_ID):
                await async_reset_api_budget_store(self.hass, entry.entry_id)
                await async_reset_rate_limit_state_store(self.hass, entry.entry_id)
            return self.async_update_reload_and_abort(
                entry,
                data={
                    **entry.data,
                    CONF_CLIENT_ID: self._client_id,
                    CONF_CLIENT_SECRET: self._client_secret,
                    CONF_LOCATION_ID: user_input[CONF_LOCATION_ID],
                },
            )

        entry = self._get_reconfigure_entry()
        current_location = entry.data.get(CONF_LOCATION_ID, "")

        options = [SelectOptionDict(value=loc["id"], label=loc["name"]) for loc in self._locations]
        schema = self.add_suggested_values_to_schema(
            vol.Schema(
                {
                    vol.Required(CONF_LOCATION_ID): SelectSelector(
                        SelectSelectorConfig(options=options)
                    )
                }
            ),
            {CONF_LOCATION_ID: current_location},
        )
        return self.async_show_form(
            step_id="reconfigure_location",
            data_schema=schema,
        )

    # ── Entry creation helpers ─────────────────────────────────────

    async def _async_create_gardena_entry(self, location_id: str) -> ConfigFlowResult:
        """Create a Gardena config entry."""
        self._async_abort_entries_match(
            {
                CONF_CLIENT_ID: self._client_id,
                CONF_API_TYPE: API_TYPE_GARDENA,
                CONF_LOCATION_ID: location_id,
            }
        )
        await self.async_set_unique_id(f"{self._client_id}_{location_id}")
        self._abort_if_unique_id_configured()
        location_name = next(
            (loc["name"] for loc in self._locations if loc["id"] == location_id),
            location_id,
        )
        return self.async_create_entry(
            title=location_name,
            data={
                CONF_CLIENT_ID: self._client_id,
                CONF_CLIENT_SECRET: self._client_secret,
                CONF_LOCATION_ID: location_id,
                CONF_API_TYPE: API_TYPE_GARDENA,
            },
        )

    async def _async_create_automower_entry(self) -> ConfigFlowResult:
        """Create an Automower config entry."""
        self._async_abort_entries_match(
            {
                CONF_CLIENT_ID: self._client_id,
                CONF_API_TYPE: API_TYPE_AUTOMOWER,
            }
        )
        await self.async_set_unique_id(f"{self._client_id}_automower")
        self._abort_if_unique_id_configured()
        return self.async_create_entry(
            title="Automower Connect",
            data={
                CONF_CLIENT_ID: self._client_id,
                CONF_CLIENT_SECRET: self._client_secret,
                CONF_API_TYPE: API_TYPE_AUTOMOWER,
            },
        )

    # ── Credential testing ─────────────────────────────────────────

    @staticmethod
    async def _async_test_gardena(
        session: aiohttp.ClientSession,
        client_id: str,
        client_secret: str,
    ) -> tuple[list[dict[str, str]], str]:
        """Test Gardena API access and return (locations, error_key).

        Always revokes the access token before returning so that repeated
        reauth/reconfigure attempts do not leave dangling tokens on the
        Husqvarna auth server.
        """
        auth = GardenaAuth(client_id, client_secret, session)
        client = GardenaClient(auth, session)
        try:
            try:
                locations = await client.async_get_locations()
                return (
                    [{"id": loc.location_id, "name": loc.name} for loc in locations],
                    "",
                )
            except _GARDENA_ERROR_TYPES as err:
                return [], _GARDENA_ERROR_MAP.get(type(err), "unknown")
            except Exception:
                _LOGGER.exception("Unexpected error during Gardena credential test")
                return [], "unknown"
        finally:
            try:
                await auth.async_revoke_token()
            except (GardenaException, aiohttp.ClientError, TimeoutError, OSError):
                _LOGGER.debug("Token revocation failed during Gardena credential test")

    @staticmethod
    async def _async_test_automower(
        hass: HomeAssistant,
        session: aiohttp.ClientSession,
        client_id: str,
        client_secret: str,
    ) -> str:
        """Test Automower API access. Returns error key or empty string.

        Always revokes the access token before returning so that repeated
        reauth/reconfigure attempts do not leave dangling tokens on the
        Husqvarna auth server.

        `aiohusqvarna` may be imported for the first time in this process
        right here (only users who pick the Automower branch ever trigger
        it), so — like the deferred coordinator imports in ``__init__.py``
        (see #47) — it's routed through HA's import executor instead of a
        plain module-level/in-line import that would run on the event loop.
        """
        husqvarna_exceptions = await async_import_module(hass, "aiohusqvarna.exceptions")
        husqvarna_module = await async_import_module(hass, "aiohusqvarna")
        automower_client_cls = cast("type[AutomowerClient]", husqvarna_module.AutomowerClient)

        automower_error_map: dict[type[Exception], str] = {
            husqvarna_exceptions.AutomowerAuthenticationError: "invalid_auth",
            husqvarna_exceptions.AutomowerForbiddenError: "automower_not_connected",
            husqvarna_exceptions.AutomowerRateLimitError: "rate_limited",
            husqvarna_exceptions.AutomowerConnectionError: "cannot_connect",
        }

        auth = GardenaAuth(client_id, client_secret, session)
        client = automower_client_cls(auth, session)
        try:
            try:
                await client.async_get_mowers()
                return ""
            except tuple(automower_error_map) as err:
                return automower_error_map.get(type(err), "unknown")
            except Exception:
                _LOGGER.exception("Unexpected error during Automower credential test")
                return "unknown"
        finally:
            try:
                await auth.async_revoke_token()
            except (GardenaException, aiohttp.ClientError, TimeoutError, OSError):
                _LOGGER.debug("Token revocation failed during Automower credential test")


class GardenaOptionsFlowHandler(OptionsFlow):
    """Handle Gardena Smart System options."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Manage the options for the Gardena integration."""
        errors = {}
        if user_input is not None:
            if user_input.get(OPT_LOCAL_ONLY):
                runtime = getattr(self.config_entry, "runtime_data", None)
                try:
                    if (
                        not user_input.get(OPT_LOCAL_ENABLE)
                        or not user_input.get(OPT_LOCAL_HOST)
                        or not user_input.get(OPT_LOCAL_PASSWORD)
                        or user_input.get(OPT_MQTT_ENABLE)
                    ):
                        raise ValueError
                    paired = self.config_entry.options.get(OPT_LOCAL_INVENTORY)
                    if not paired:
                        if not runtime or not runtime.data or not runtime.local_connected:
                            raise ValueError
                        paired = runtime.irrigation_inventory()
                    user_input[OPT_LOCAL_INVENTORY] = paired
                except ValueError:
                    errors["base"] = "local_inventory"
            if not errors:
                return self.async_create_entry(title="", data=user_input)

        api_type = self.config_entry.data.get(CONF_API_TYPE, API_TYPE_GARDENA)
        is_automower = api_type == API_TYPE_AUTOMOWER

        default_poll = (
            DEFAULT_POLL_INTERVAL_AUTOMOWER if is_automower else DEFAULT_POLL_INTERVAL_GARDENA
        )
        current_poll = self.config_entry.options.get(OPT_POLL_INTERVAL_MINUTES, default_poll)

        if is_automower:
            schema_dict: dict[vol.Marker, Any] = {}
        else:
            current_watering = self.config_entry.options.get(
                OPT_DEFAULT_WATERING_MINUTES, DEFAULT_WATERING_MINUTES
            )
            current_socket = self.config_entry.options.get(
                OPT_DEFAULT_SOCKET_MINUTES, DEFAULT_SOCKET_MINUTES
            )
            current_start_mowing = self.config_entry.options.get(
                OPT_START_MOWING_DURATION_MINUTES, DEFAULT_START_MOWING_DURATION_MINUTES
            )
            schema_dict = {
                vol.Required(OPT_DEFAULT_WATERING_MINUTES): NumberSelector(
                    NumberSelectorConfig(
                        min=1,
                        max=1440,
                        step=1,
                        unit_of_measurement="min",
                        mode=NumberSelectorMode.BOX,
                    )
                ),
                vol.Required(OPT_DEFAULT_SOCKET_MINUTES): NumberSelector(
                    NumberSelectorConfig(
                        min=1,
                        max=1440,
                        step=1,
                        unit_of_measurement="min",
                        mode=NumberSelectorMode.BOX,
                    )
                ),
                vol.Required(OPT_START_MOWING_DURATION_MINUTES): NumberSelector(
                    NumberSelectorConfig(
                        min=1,
                        max=480,
                        step=1,
                        unit_of_measurement="min",
                        mode=NumberSelectorMode.BOX,
                    )
                ),
            }

        schema_dict[vol.Required(OPT_POLL_INTERVAL_MINUTES)] = NumberSelector(
            NumberSelectorConfig(
                min=MIN_POLL_INTERVAL,
                max=MAX_POLL_INTERVAL,
                step=1,
                unit_of_measurement="min",
                mode=NumberSelectorMode.BOX,
            )
        )

        # MQTT bridge options
        current_mqtt = self.config_entry.options.get(OPT_MQTT_ENABLE, False)
        current_mqtt_prefix = self.config_entry.options.get(
            OPT_MQTT_TOPIC_PREFIX, DEFAULT_MQTT_TOPIC_PREFIX
        )
        current_mqtt_publish = self.config_entry.options.get(OPT_MQTT_PUBLISH_STATES, True)
        current_mqtt_commands = self.config_entry.options.get(OPT_MQTT_SUBSCRIBE_COMMANDS, True)

        schema_dict[vol.Required(OPT_MQTT_ENABLE)] = BooleanSelector()
        schema_dict[vol.Required(OPT_MQTT_TOPIC_PREFIX)] = TextSelector(
            TextSelectorConfig(type=TextSelectorType.TEXT)
        )
        schema_dict[vol.Required(OPT_MQTT_PUBLISH_STATES)] = BooleanSelector()
        schema_dict[vol.Required(OPT_MQTT_SUBSCRIBE_COMMANDS)] = BooleanSelector()

        # Local gateway options (Gardena only). The websocketd service must be
        # enabled once on the gateway via shell; here we only collect host +
        # password. An empty host (or the toggle off) keeps the channel disabled.
        if not is_automower:
            current_local_enable = self.config_entry.options.get(OPT_LOCAL_ENABLE, False)
            current_local_host = self.config_entry.options.get(OPT_LOCAL_HOST, "")
            current_local_password = self.config_entry.options.get(OPT_LOCAL_PASSWORD, "")
            current_local_port = self.config_entry.options.get(OPT_LOCAL_PORT, DEFAULT_LOCAL_PORT)
            schema_dict[vol.Optional(OPT_LOCAL_ENABLE, default=False)] = BooleanSelector()
            schema_dict[vol.Optional(OPT_LOCAL_ONLY, default=False)] = BooleanSelector()
            schema_dict[vol.Optional(OPT_LOCAL_HOST)] = TextSelector(
                TextSelectorConfig(type=TextSelectorType.TEXT)
            )
            schema_dict[vol.Optional(OPT_LOCAL_PASSWORD)] = TextSelector(
                TextSelectorConfig(type=TextSelectorType.PASSWORD)
            )
            schema_dict[vol.Optional(OPT_LOCAL_PORT, default=DEFAULT_LOCAL_PORT)] = NumberSelector(
                NumberSelectorConfig(min=1, max=65535, step=1, mode=NumberSelectorMode.BOX)
            )

        suggested_values: dict[str, Any] = {
            OPT_POLL_INTERVAL_MINUTES: current_poll,
            OPT_MQTT_ENABLE: current_mqtt,
            OPT_MQTT_TOPIC_PREFIX: current_mqtt_prefix,
            OPT_MQTT_PUBLISH_STATES: current_mqtt_publish,
            OPT_MQTT_SUBSCRIBE_COMMANDS: current_mqtt_commands,
        }
        if not is_automower:
            suggested_values[OPT_DEFAULT_WATERING_MINUTES] = current_watering
            suggested_values[OPT_DEFAULT_SOCKET_MINUTES] = current_socket
            suggested_values[OPT_START_MOWING_DURATION_MINUTES] = current_start_mowing
            suggested_values[OPT_LOCAL_ENABLE] = current_local_enable
            suggested_values[OPT_LOCAL_ONLY] = self.config_entry.options.get(OPT_LOCAL_ONLY, False)
            suggested_values[OPT_LOCAL_HOST] = current_local_host
            suggested_values[OPT_LOCAL_PASSWORD] = current_local_password
            suggested_values[OPT_LOCAL_PORT] = current_local_port

        schema = self.add_suggested_values_to_schema(
            vol.Schema(schema_dict),
            suggested_values,
        )

        return self.async_show_form(step_id="init", data_schema=schema, errors=errors)
