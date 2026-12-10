"""Diagnostics support (Settings > Devices > sonnenBatterie > Download diagnostics)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from .const import CONF_TOKEN
from .coordinator import SonnenConfigEntry

TO_REDACT = {CONF_TOKEN, "Auth-Token", "serial", "serial_number", "mac_address"}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: SonnenConfigEntry
) -> dict[str, Any]:
    """Return raw API data, so new firmware fields can be added easily."""
    coordinator = entry.runtime_data
    return {
        "entry": async_redact_data(dict(entry.data), TO_REDACT),
        "options": dict(entry.options),
        "unsupported_endpoints": sorted(coordinator.unsupported),
        "operating_mode": coordinator.operating_mode,
        "data": async_redact_data(coordinator.data or {}, TO_REDACT),
    }
