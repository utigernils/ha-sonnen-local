"""Constants for the sonnenBatterie (local API v2) integration."""

from __future__ import annotations

import logging
from typing import Final

from homeassistant.const import Platform

LOGGER = logging.getLogger(__package__)

DOMAIN: Final = "sonnen_local"
MANUFACTURER: Final = "sonnen GmbH"
DEFAULT_NAME: Final = "sonnenBatterie"

PLATFORMS: Final = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
]

# Config entry data
CONF_TOKEN: Final = "token"

# Options
CONF_SCAN_INTERVAL: Final = "scan_interval"
CONF_SLOW_SCAN_INTERVAL: Final = "slow_scan_interval"
CONF_AUTO_MANUAL: Final = "auto_manual_mode"

DEFAULT_PORT: Final = 80
DEFAULT_SCAN_INTERVAL: Final = 15  # seconds; fast data (status, latestdata, powermeter, inverter)
DEFAULT_SLOW_SCAN_INTERVAL: Final = 120  # seconds; configurations, battery, io
MIN_SCAN_INTERVAL: Final = 5  # the battery runs a small embedded web server
DEFAULT_AUTO_MANUAL: Final = True
REQUEST_TIMEOUT: Final = 10

# API endpoints (relative to http://host:port/api/v2/)
EP_STATUS: Final = "status"
EP_LATESTDATA: Final = "latestdata"
EP_POWERMETER: Final = "powermeter"
EP_INVERTER: Final = "inverter"
EP_BATTERY: Final = "battery"
EP_IO: Final = "io"
EP_CONFIGURATIONS: Final = "configurations"

# Endpoints that are polled on every (fast) cycle / on the slow cycle
FAST_OPTIONAL_ENDPOINTS: Final = (EP_POWERMETER, EP_INVERTER)
SLOW_OPTIONAL_ENDPOINTS: Final = (EP_CONFIGURATIONS, EP_BATTERY, EP_IO)

# Configuration keys
CFG_OPERATING_MODE: Final = "EM_OperatingMode"
CFG_BACKUP_RESERVE: Final = "EM_USOC"
CFG_TOU_SCHEDULE: Final = "EM_ToU_Schedule"
CFG_INVERTER_MAX_POWER: Final = "IC_InverterMaxPower_w"
CFG_SOFTWARE: Final = "DE_Software"
CFG_MODULES: Final = "IC_BatteryModules"
CFG_MODULE_CAPACITY: Final = "CM_MarketingModuleCapacity"

# EM_OperatingMode values
OPERATING_MODES: Final[dict[str, str]] = {
    "1": "manual",
    "2": "automatic",
    "4": "testing",
    "6": "battery_module_extension",
    "10": "time_of_use",
    "11": "optimization",
}
OPERATING_MODE_VALUES: Final[dict[str, str]] = {v: k for k, v in OPERATING_MODES.items()}
# Modes a user may switch to from Home Assistant. Others are only shown.
SELECTABLE_OPERATING_MODES: Final = ("manual", "automatic", "time_of_use")

MODE_MANUAL: Final = "1"
MODE_AUTOMATIC: Final = "2"
MODE_TIME_OF_USE: Final = "10"

DEFAULT_MAX_POWER: Final = 10000  # W, used when IC_InverterMaxPower_w is unknown

# Services
SERVICE_SET_OPERATING_MODE: Final = "set_operating_mode"
SERVICE_CHARGE: Final = "charge"
SERVICE_DISCHARGE: Final = "discharge"
SERVICE_STOP: Final = "stop"
SERVICE_SET_BACKUP_RESERVE: Final = "set_backup_reserve"
SERVICE_SET_TOU_SCHEDULE: Final = "set_tou_schedule"
SERVICE_CLEAR_TOU_SCHEDULE: Final = "clear_tou_schedule"
SERVICE_GET_TOU_SCHEDULE: Final = "get_tou_schedule"
SERVICE_GET_CONFIGURATIONS: Final = "get_configurations"
SERVICE_SET_CONFIGURATION: Final = "set_configuration"

ATTR_CONFIG_ENTRY_ID: Final = "config_entry_id"
ATTR_MODE: Final = "mode"
ATTR_POWER: Final = "power"
ATTR_SWITCH_TO_MANUAL: Final = "switch_to_manual"
ATTR_RESERVE: Final = "reserve"
ATTR_SCHEDULE: Final = "schedule"
ATTR_SWITCH_TO_TOU: Final = "switch_to_time_of_use"
ATTR_KEY: Final = "key"
ATTR_VALUE: Final = "value"
