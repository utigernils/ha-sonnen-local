"""Services (actions) of the sonnenBatterie integration."""

from __future__ import annotations

import json
import re
from typing import Any

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
import voluptuous as vol

from .api import SonnenError
from .const import (
    ATTR_CONFIG_ENTRY_ID,
    ATTR_KEY,
    ATTR_MODE,
    ATTR_POWER,
    ATTR_RESERVE,
    ATTR_SCHEDULE,
    ATTR_SWITCH_TO_MANUAL,
    ATTR_SWITCH_TO_TOU,
    ATTR_VALUE,
    CFG_TOU_SCHEDULE,
    DOMAIN,
    MODE_TIME_OF_USE,
    OPERATING_MODE_VALUES,
    SELECTABLE_OPERATING_MODES,
    SERVICE_CHARGE,
    SERVICE_CLEAR_TOU_SCHEDULE,
    SERVICE_DISCHARGE,
    SERVICE_GET_CONFIGURATIONS,
    SERVICE_GET_TOU_SCHEDULE,
    SERVICE_SET_BACKUP_RESERVE,
    SERVICE_SET_CONFIGURATION,
    SERVICE_SET_OPERATING_MODE,
    SERVICE_SET_TOU_SCHEDULE,
    SERVICE_STOP,
)
from .coordinator import SonnenCoordinator, parse_tou_schedule

TIME_RE = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")

ENTRY_SCHEMA = vol.Schema({vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string})


def _time(value: Any) -> str:
    """Accept "6:00", "06:00" or "06:00:00" and return "HH:MM"."""
    text = str(value).strip()
    if len(text) == 8 and text.count(":") == 2:
        text = text[:5]
    match = TIME_RE.match(text)
    if not match:
        raise vol.Invalid(f"invalid time '{value}', expected HH:MM")
    return f"{int(match.group(1)):02d}:{match.group(2)}"


TOU_WINDOW = vol.Schema(
    {
        vol.Required("start"): _time,
        vol.Required("stop"): _time,
        vol.Required("threshold_p_max"): vol.All(vol.Coerce(int), vol.Range(min=0, max=1_000_000)),
    },
    extra=vol.ALLOW_EXTRA,
)


def _schedule(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError as err:
            raise vol.Invalid("schedule is not valid JSON") from err
    if isinstance(value, dict):
        value = [value]
    if not isinstance(value, list):
        raise vol.Invalid("schedule must be a list of time windows")
    return [TOU_WINDOW(v) for v in value]


SCHEMAS: dict[str, vol.Schema] = {
    SERVICE_SET_OPERATING_MODE: ENTRY_SCHEMA.extend(
        {vol.Required(ATTR_MODE): vol.In(SELECTABLE_OPERATING_MODES)}
    ),
    SERVICE_CHARGE: ENTRY_SCHEMA.extend(
        {
            vol.Required(ATTR_POWER): vol.All(vol.Coerce(int), vol.Range(min=0, max=1_000_000)),
            vol.Optional(ATTR_SWITCH_TO_MANUAL): cv.boolean,
        }
    ),
    SERVICE_DISCHARGE: ENTRY_SCHEMA.extend(
        {
            vol.Required(ATTR_POWER): vol.All(vol.Coerce(int), vol.Range(min=0, max=1_000_000)),
            vol.Optional(ATTR_SWITCH_TO_MANUAL): cv.boolean,
        }
    ),
    SERVICE_STOP: ENTRY_SCHEMA,
    SERVICE_SET_BACKUP_RESERVE: ENTRY_SCHEMA.extend(
        {vol.Required(ATTR_RESERVE): vol.All(vol.Coerce(int), vol.Range(min=0, max=100))}
    ),
    SERVICE_SET_TOU_SCHEDULE: ENTRY_SCHEMA.extend(
        {
            vol.Required(ATTR_SCHEDULE): _schedule,
            vol.Optional(ATTR_SWITCH_TO_TOU, default=False): cv.boolean,
        }
    ),
    SERVICE_CLEAR_TOU_SCHEDULE: ENTRY_SCHEMA,
    SERVICE_GET_TOU_SCHEDULE: ENTRY_SCHEMA,
    SERVICE_GET_CONFIGURATIONS: ENTRY_SCHEMA,
    SERVICE_SET_CONFIGURATION: ENTRY_SCHEMA.extend(
        {
            vol.Required(ATTR_KEY): vol.All(cv.string, vol.Match(r"^[A-Za-z0-9_]+$")),
            vol.Required(ATTR_VALUE): vol.Any(cv.string, vol.Coerce(int), vol.Coerce(float), list, dict),
        }
    ),
}


def _get_coordinator(hass: HomeAssistant, call: ServiceCall) -> SonnenCoordinator:
    entry_id = call.data.get(ATTR_CONFIG_ENTRY_ID)
    entries = [
        e
        for e in hass.config_entries.async_entries(DOMAIN)
        if e.state is ConfigEntryState.LOADED
    ]
    if entry_id:
        entries = [e for e in entries if e.entry_id == entry_id]
        if not entries:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="entry_not_found",
                translation_placeholders={"entry_id": entry_id},
            )
    elif len(entries) != 1:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="entry_required"
        )
    return entries[0].runtime_data


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register all services."""

    async def set_operating_mode(call: ServiceCall) -> None:
        coordinator = _get_coordinator(hass, call)
        await coordinator.async_set_operating_mode(OPERATING_MODE_VALUES[call.data[ATTR_MODE]])

    async def charge(call: ServiceCall) -> None:
        coordinator = _get_coordinator(hass, call)
        await coordinator.async_setpoint(
            "charge", call.data[ATTR_POWER], call.data.get(ATTR_SWITCH_TO_MANUAL)
        )

    async def discharge(call: ServiceCall) -> None:
        coordinator = _get_coordinator(hass, call)
        await coordinator.async_setpoint(
            "discharge", call.data[ATTR_POWER], call.data.get(ATTR_SWITCH_TO_MANUAL)
        )

    async def stop(call: ServiceCall) -> None:
        await _get_coordinator(hass, call).async_stop()

    async def set_backup_reserve(call: ServiceCall) -> None:
        await _get_coordinator(hass, call).async_set_backup_reserve(call.data[ATTR_RESERVE])

    async def set_tou_schedule(call: ServiceCall) -> ServiceResponse:
        coordinator = _get_coordinator(hass, call)
        await coordinator.async_set_tou_schedule(call.data[ATTR_SCHEDULE])
        if call.data[ATTR_SWITCH_TO_TOU]:
            await coordinator.async_set_operating_mode(MODE_TIME_OF_USE)
        return {"schedule": coordinator.tou_schedule}

    async def clear_tou_schedule(call: ServiceCall) -> None:
        await _get_coordinator(hass, call).async_set_tou_schedule([])

    async def get_tou_schedule(call: ServiceCall) -> ServiceResponse:
        coordinator = _get_coordinator(hass, call)
        try:
            raw = await coordinator.api.get_configuration(CFG_TOU_SCHEDULE)
        except SonnenError:
            raw = coordinator.configurations.get(CFG_TOU_SCHEDULE)
        return {"schedule": parse_tou_schedule(raw)}

    async def get_configurations(call: ServiceCall) -> ServiceResponse:
        coordinator = _get_coordinator(hass, call)
        coordinator.force_slow_refresh()
        await coordinator.async_refresh()
        return {"configurations": dict(coordinator.configurations)}

    async def set_configuration(call: ServiceCall) -> ServiceResponse:
        coordinator = _get_coordinator(hass, call)
        result = await coordinator.async_set_configurations(
            {call.data[ATTR_KEY]: call.data[ATTR_VALUE]}
        )
        return {"result": result}

    handlers = {
        SERVICE_SET_OPERATING_MODE: (set_operating_mode, SupportsResponse.NONE),
        SERVICE_CHARGE: (charge, SupportsResponse.NONE),
        SERVICE_DISCHARGE: (discharge, SupportsResponse.NONE),
        SERVICE_STOP: (stop, SupportsResponse.NONE),
        SERVICE_SET_BACKUP_RESERVE: (set_backup_reserve, SupportsResponse.NONE),
        SERVICE_SET_TOU_SCHEDULE: (set_tou_schedule, SupportsResponse.OPTIONAL),
        SERVICE_CLEAR_TOU_SCHEDULE: (clear_tou_schedule, SupportsResponse.NONE),
        SERVICE_GET_TOU_SCHEDULE: (get_tou_schedule, SupportsResponse.ONLY),
        SERVICE_GET_CONFIGURATIONS: (get_configurations, SupportsResponse.ONLY),
        SERVICE_SET_CONFIGURATION: (set_configuration, SupportsResponse.OPTIONAL),
    }
    for name, (handler, supports_response) in handlers.items():
        hass.services.async_register(
            DOMAIN, name, handler, schema=SCHEMAS[name], supports_response=supports_response
        )
