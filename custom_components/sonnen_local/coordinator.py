"""Data update coordinator for the sonnenBatterie integration."""

from __future__ import annotations

from datetime import timedelta
import json
import time
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import (
    SonnenApi,
    SonnenAuthError,
    SonnenConnectionError,
    SonnenError,
    SonnenNotSupportedError,
)
from .const import (
    CFG_BACKUP_RESERVE,
    CFG_INVERTER_MAX_POWER,
    CFG_OPERATING_MODE,
    CFG_TOU_SCHEDULE,
    CONF_AUTO_MANUAL,
    CONF_SCAN_INTERVAL,
    CONF_SLOW_SCAN_INTERVAL,
    DEFAULT_AUTO_MANUAL,
    DEFAULT_MAX_POWER,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_SLOW_SCAN_INTERVAL,
    DOMAIN,
    EP_CONFIGURATIONS,
    EP_LATESTDATA,
    EP_POWERMETER,
    EP_STATUS,
    FAST_OPTIONAL_ENDPOINTS,
    LOGGER,
    MODE_MANUAL,
    SLOW_OPTIONAL_ENDPOINTS,
)

type SonnenConfigEntry = ConfigEntry[SonnenCoordinator]


def normalize_powermeter(raw: Any) -> list[dict[str, Any]]:
    """Return the power meters as a list.

    Depending on firmware /powermeter is a list or a dict keyed like "4_1".
    """
    if isinstance(raw, list):
        return [m for m in raw if isinstance(m, dict)]
    if isinstance(raw, dict):
        return [m for m in raw.values() if isinstance(m, dict)]
    return []


def parse_tou_schedule(raw: Any) -> list[dict[str, Any]]:
    """Parse EM_ToU_Schedule (a JSON string inside the JSON) into a list."""
    if raw in (None, "", "[]"):
        return []
    if isinstance(raw, list):
        return raw
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        return []
    return value if isinstance(value, list) else []


class SonnenCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Polls the battery.

    Fast cycle: status, latestdata, powermeter, inverter.
    Slow cycle: configurations, battery, io (they change rarely).
    Optional endpoints that answer 404 are not polled again until reload.
    """

    config_entry: SonnenConfigEntry

    def __init__(self, hass: HomeAssistant, entry: SonnenConfigEntry, api: SonnenApi) -> None:
        options = entry.options
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {api.host}",
            update_interval=timedelta(
                seconds=options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
            ),
        )
        self.api = api
        self.slow_interval = options.get(CONF_SLOW_SCAN_INTERVAL, DEFAULT_SLOW_SCAN_INTERVAL)
        self.auto_manual = options.get(CONF_AUTO_MANUAL, DEFAULT_AUTO_MANUAL)
        self.unsupported: set[str] = set()
        self._last_slow = 0.0
        self._force_slow = True
        # Last commanded manual setpoints (the API offers no way to read them back)
        self.charge_setpoint: int = 0
        self.discharge_setpoint: int = 0
        self.data = {}

    # ----------------------------------------------------------------- polling
    async def _fetch_optional(self, endpoint: str, data: dict[str, Any]) -> None:
        if endpoint in self.unsupported:
            return
        try:
            result = await self.api.get(endpoint)
        except SonnenNotSupportedError:
            LOGGER.debug("Endpoint %s not supported, disabling it", endpoint)
            self.unsupported.add(endpoint)
            data.pop(endpoint, None)
            return
        except SonnenAuthError:
            raise
        except SonnenError as err:
            # keep the previous value, optional data must not break the update
            LOGGER.debug("Could not read %s: %s", endpoint, err)
            return
        if endpoint == EP_POWERMETER:
            result = normalize_powermeter(result)
        if result is None:
            return
        data[endpoint] = result

    async def _async_update_data(self) -> dict[str, Any]:
        data: dict[str, Any] = dict(self.data or {})
        try:
            data[EP_STATUS] = await self.api.get(EP_STATUS)
            data[EP_LATESTDATA] = await self.api.get(EP_LATESTDATA)
            for endpoint in FAST_OPTIONAL_ENDPOINTS:
                await self._fetch_optional(endpoint, data)

            now = time.monotonic()
            if self._force_slow or now - self._last_slow >= self.slow_interval:
                for endpoint in SLOW_OPTIONAL_ENDPOINTS:
                    await self._fetch_optional(endpoint, data)
                self._last_slow = now
                self._force_slow = False
        except SonnenAuthError as err:
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN, translation_key="invalid_auth"
            ) from err
        except SonnenConnectionError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="cannot_connect",
                translation_placeholders={"error": str(err)},
            ) from err
        except SonnenError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="api_error",
                translation_placeholders={"error": str(err)},
            ) from err

        if not isinstance(data.get(EP_STATUS), dict) or not isinstance(
            data.get(EP_LATESTDATA), dict
        ):
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="api_error",
                translation_placeholders={"error": "unexpected response"},
            )

        # Leaving manual mode resets the manual setpoints
        if self.operating_mode not in (None, MODE_MANUAL):
            self.charge_setpoint = 0
            self.discharge_setpoint = 0
        return data

    # ----------------------------------------------------------------- helpers
    @property
    def status(self) -> dict[str, Any]:
        return (self.data or {}).get(EP_STATUS) or {}

    @property
    def latest(self) -> dict[str, Any]:
        return (self.data or {}).get(EP_LATESTDATA) or {}

    @property
    def configurations(self) -> dict[str, Any]:
        return (self.data or {}).get(EP_CONFIGURATIONS) or {}

    @property
    def ic_status(self) -> dict[str, Any]:
        value = self.latest.get("ic_status")
        return value if isinstance(value, dict) else {}

    @property
    def operating_mode(self) -> str | None:
        """Current EM_OperatingMode as string ("1", "2", "10", ...)."""
        mode = self.configurations.get(CFG_OPERATING_MODE)
        if mode is None:
            mode = self.status.get("OperatingMode")
        return None if mode is None else str(mode)

    @property
    def max_power(self) -> int:
        """Inverter max power in W (for limits of number entities)."""
        try:
            value = int(float(self.configurations.get(CFG_INVERTER_MAX_POWER)))
        except (TypeError, ValueError):
            return DEFAULT_MAX_POWER
        return value if value > 0 else DEFAULT_MAX_POWER

    @property
    def tou_schedule(self) -> list[dict[str, Any]]:
        return parse_tou_schedule(self.configurations.get(CFG_TOU_SCHEDULE))

    # ------------------------------------------------------------------ writes
    def _merge_configurations(self, values: dict[str, Any]) -> None:
        data = dict(self.data or {})
        configs = dict(data.get(EP_CONFIGURATIONS) or {})
        configs.update({k: v for k, v in values.items() if isinstance(k, str)})
        data[EP_CONFIGURATIONS] = configs
        self.async_set_updated_data(data)

    async def _write(self, coro_factory, what: str) -> Any:
        try:
            return await coro_factory()
        except SonnenAuthError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="write_unauthorized",
                translation_placeholders={"what": what},
            ) from err
        except SonnenError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="write_failed",
                translation_placeholders={"what": what, "error": str(err)},
            ) from err

    async def async_set_configurations(self, values: dict[str, Any]) -> dict[str, Any]:
        """Write configuration values and update local state right away."""
        what = ", ".join(values)
        result = await self._write(lambda: self.api.set_configurations(values), what)
        self._merge_configurations(result)
        return result

    async def async_set_operating_mode(self, mode_value: str) -> None:
        await self.async_set_configurations({CFG_OPERATING_MODE: mode_value})
        if mode_value != MODE_MANUAL:
            self.charge_setpoint = 0
            self.discharge_setpoint = 0
        await self.async_request_refresh()

    async def async_set_backup_reserve(self, percent: int) -> None:
        await self.async_set_configurations({CFG_BACKUP_RESERVE: str(int(percent))})

    async def async_set_tou_schedule(self, schedule: list[dict[str, Any]]) -> None:
        await self.async_set_configurations(
            {CFG_TOU_SCHEDULE: json.dumps(schedule, separators=(",", ":"))}
        )

    async def async_ensure_manual(self, switch: bool | None = None) -> None:
        """Make sure the battery is in manual mode before sending setpoints."""
        if self.operating_mode == MODE_MANUAL:
            return
        if switch is None:
            switch = self.auto_manual
        if not switch:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="not_manual_mode"
            )
        await self.async_set_configurations({CFG_OPERATING_MODE: MODE_MANUAL})

    async def async_setpoint(
        self, direction: str, watts: int, switch_to_manual: bool | None = None
    ) -> None:
        """Send a manual charge/discharge setpoint."""
        watts = max(0, min(int(watts), self.max_power))
        if watts > 0:
            await self.async_ensure_manual(switch_to_manual)
        await self._write(
            lambda: self.api.set_setpoint(direction, watts), f"{direction} setpoint"
        )
        if direction == "charge":
            self.charge_setpoint = watts
            self.discharge_setpoint = 0
        else:
            self.discharge_setpoint = watts
            self.charge_setpoint = 0
        self.async_update_listeners()
        await self.async_request_refresh()

    async def async_stop(self) -> None:
        """Stop manual charging/discharging (setpoint 0).

        Outside manual mode there is no manual setpoint to stop, and some
        firmware rejects setpoints there, so nothing is sent.
        """
        if self.operating_mode not in (None, MODE_MANUAL):
            self.charge_setpoint = 0
            self.discharge_setpoint = 0
            self.async_update_listeners()
            return
        await self.async_setpoint("discharge", 0)

    def force_slow_refresh(self) -> None:
        """Poll the slow endpoints on the next update."""
        self._force_slow = True
