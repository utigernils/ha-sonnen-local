"""Config flow for the sonnenBatterie integration."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_HOST, CONF_NAME, CONF_PORT
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
import voluptuous as vol

from .api import (
    SonnenApi,
    SonnenAuthError,
    SonnenConnectionError,
    SonnenError,
    normalize_host,
)
from .const import (
    CFG_SOFTWARE,
    CONF_AUTO_MANUAL,
    CONF_SCAN_INTERVAL,
    CONF_SLOW_SCAN_INTERVAL,
    CONF_TOKEN,
    DEFAULT_AUTO_MANUAL,
    DEFAULT_NAME,
    DEFAULT_PORT,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_SLOW_SCAN_INTERVAL,
    DOMAIN,
    EP_CONFIGURATIONS,
    EP_LATESTDATA,
    EP_STATUS,
    LOGGER,
    MIN_SCAN_INTERVAL,
)

TOKEN_SELECTOR = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))
PORT_SELECTOR = NumberSelector(
    NumberSelectorConfig(min=1, max=65535, mode=NumberSelectorMode.BOX)
)


async def validate_input(hass: HomeAssistant, data: Mapping[str, Any]) -> dict[str, Any]:
    """Check that the battery is reachable and the token works.

    Raises SonnenConnectionError / SonnenAuthError / SonnenError.
    """
    api = SonnenApi(
        async_get_clientsession(hass),
        data[CONF_HOST],
        data[CONF_TOKEN],
        int(data.get(CONF_PORT, DEFAULT_PORT)),
    )
    status = await api.get(EP_STATUS)  # no token needed -> tests reachability
    latest = await api.get(EP_LATESTDATA)  # token needed -> tests the token
    if not isinstance(status, dict) or not isinstance(latest, dict):
        raise SonnenError("Unexpected answer, is this a sonnenBatterie?")
    info: dict[str, Any] = {"status": status, "latest": latest}
    try:
        configs = await api.get(EP_CONFIGURATIONS)
        if isinstance(configs, dict):
            info["software"] = configs.get(CFG_SOFTWARE)
    except SonnenError:
        pass
    return info


def _errors_for(err: Exception) -> str:
    if isinstance(err, SonnenAuthError):
        return "invalid_auth"
    if isinstance(err, SonnenConnectionError):
        return "cannot_connect"
    if isinstance(err, SonnenError):
        return "invalid_response"
    LOGGER.exception("Unexpected error during setup")
    return "unknown"


class SonnenConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Set up via the UI."""
        errors: dict[str, str] = {}
        if user_input is not None:
            user_input[CONF_HOST] = normalize_host(user_input[CONF_HOST])
            user_input[CONF_PORT] = int(user_input.get(CONF_PORT, DEFAULT_PORT))
            await self.async_set_unique_id(f"{user_input[CONF_HOST]}:{user_input[CONF_PORT]}")
            self._abort_if_unique_id_configured()
            try:
                await validate_input(self.hass, user_input)
            except Exception as err:  # noqa: BLE001
                errors["base"] = _errors_for(err)
            else:
                name = user_input.pop(CONF_NAME, None) or DEFAULT_NAME
                return self.async_create_entry(title=name, data=user_input)

        schema = vol.Schema(
            {
                vol.Required(CONF_HOST): str,
                vol.Required(CONF_TOKEN): TOKEN_SELECTOR,
                vol.Optional(CONF_PORT, default=DEFAULT_PORT): PORT_SELECTOR,
                vol.Optional(CONF_NAME, default=DEFAULT_NAME): str,
            }
        )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(schema, user_input or {}),
            errors=errors,
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Token was rejected."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for a new token."""
        errors: dict[str, str] = {}
        entry = self._get_reauth_entry()
        if user_input is not None:
            data = {**entry.data, CONF_TOKEN: user_input[CONF_TOKEN]}
            try:
                await validate_input(self.hass, data)
            except Exception as err:  # noqa: BLE001
                errors["base"] = _errors_for(err)
            else:
                return self.async_update_reload_and_abort(entry, data=data)
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_TOKEN): TOKEN_SELECTOR}),
            description_placeholders={"host": entry.data[CONF_HOST]},
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change host, port or token."""
        errors: dict[str, str] = {}
        entry = self._get_reconfigure_entry()
        if user_input is not None:
            user_input[CONF_HOST] = normalize_host(user_input[CONF_HOST])
            user_input[CONF_PORT] = int(user_input.get(CONF_PORT, DEFAULT_PORT))
            new_id = f"{user_input[CONF_HOST]}:{user_input[CONF_PORT]}"
            for other in self._async_current_entries(include_ignore=False):
                if other.entry_id != entry.entry_id and other.unique_id == new_id:
                    return self.async_abort(reason="already_configured")
            try:
                await validate_input(self.hass, user_input)
            except Exception as err:  # noqa: BLE001
                errors["base"] = _errors_for(err)
            else:
                return self.async_update_reload_and_abort(
                    entry, unique_id=new_id, data_updates=user_input
                )
        schema = vol.Schema(
            {
                vol.Required(CONF_HOST): str,
                vol.Required(CONF_TOKEN): TOKEN_SELECTOR,
                vol.Optional(CONF_PORT, default=DEFAULT_PORT): PORT_SELECTOR,
            }
        )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                schema, user_input or dict(entry.data)
            ),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry) -> SonnenOptionsFlow:
        """Options."""
        return SonnenOptionsFlow()


class SonnenOptionsFlow(OptionsFlow):
    """Polling intervals and behaviour."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(
                data={
                    CONF_SCAN_INTERVAL: int(user_input[CONF_SCAN_INTERVAL]),
                    CONF_SLOW_SCAN_INTERVAL: int(user_input[CONF_SLOW_SCAN_INTERVAL]),
                    CONF_AUTO_MANUAL: user_input[CONF_AUTO_MANUAL],
                }
            )
        options = self.config_entry.options
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_SCAN_INTERVAL,
                    default=options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=MIN_SCAN_INTERVAL, max=3600, step=1,
                        unit_of_measurement="s", mode=NumberSelectorMode.BOX,
                    )
                ),
                vol.Required(
                    CONF_SLOW_SCAN_INTERVAL,
                    default=options.get(CONF_SLOW_SCAN_INTERVAL, DEFAULT_SLOW_SCAN_INTERVAL),
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=30, max=86400, step=1,
                        unit_of_measurement="s", mode=NumberSelectorMode.BOX,
                    )
                ),
                vol.Required(
                    CONF_AUTO_MANUAL,
                    default=options.get(CONF_AUTO_MANUAL, DEFAULT_AUTO_MANUAL),
                ): bool,
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
