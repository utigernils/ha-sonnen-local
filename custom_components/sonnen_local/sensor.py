"""Sensors for the sonnenBatterie integration."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
import re
import time
from typing import Any

from homeassistant.components.sensor import (
    RestoreSensor,
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfApparentPower,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfEnergy,
    UnitOfFrequency,
    UnitOfPower,
    UnitOfReactivePower,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.typing import StateType
from homeassistant.util import dt as dt_util

from .const import (
    CFG_BACKUP_RESERVE,
    CFG_OPERATING_MODE,
    CFG_TOU_SCHEDULE,
    EP_BATTERY,
    EP_CONFIGURATIONS,
    EP_INVERTER,
    EP_POWERMETER,
)
from .coordinator import SonnenConfigEntry, SonnenCoordinator
from .entity import SonnenEntity
from .helpers import slug, to_bool, to_float, to_int

# Values above this gap are not integrated (HA restart, battery offline, ...)
MAX_INTEGRATION_GAP = 300  # s

DIAG = EntityCategory.DIAGNOSTIC
MEAS = SensorStateClass.MEASUREMENT


@dataclass(frozen=True, kw_only=True)
class SonnenSensorDescription(SensorEntityDescription):
    """Describes a sonnen sensor."""

    value_fn: Callable[[SonnenCoordinator], StateType | datetime]
    exists_fn: Callable[[SonnenCoordinator], bool] = lambda _: True
    attrs_fn: Callable[[SonnenCoordinator], dict[str, Any] | None] | None = None


@dataclass(frozen=True, kw_only=True)
class SonnenEnergyDescription(SensorEntityDescription):
    """Energy sensor integrated from a power value (kWh)."""

    power_fn: Callable[[SonnenCoordinator], float | None]


# --------------------------------------------------------------------- helpers
def _status(key: str) -> Callable[[SonnenCoordinator], float | None]:
    return lambda c: to_float(c.status.get(key))


def _latest(key: str) -> Callable[[SonnenCoordinator], float | None]:
    return lambda c: to_float(c.latest.get(key))


def _has_status(key: str) -> Callable[[SonnenCoordinator], bool]:
    return lambda c: c.status.get(key) is not None


def _has_latest(key: str) -> Callable[[SonnenCoordinator], bool]:
    return lambda c: c.latest.get(key) is not None


def _grid(c: SonnenCoordinator) -> float | None:
    return to_float(c.status.get("GridFeedIn_W", c.latest.get("GridFeedIn_W")))


def _battery(c: SonnenCoordinator) -> float | None:
    return to_float(c.status.get("Pac_total_W", c.latest.get("Pac_total_W")))


def _production(c: SonnenCoordinator) -> float | None:
    value = to_float(c.status.get("Production_W", c.latest.get("Production_W")))
    # small negative values at night are measurement noise
    return None if value is None else max(value, 0.0)


def _consumption(c: SonnenCoordinator) -> float | None:
    return to_float(c.status.get("Consumption_W", c.latest.get("Consumption_W")))


def _positive(fn: Callable[[SonnenCoordinator], float | None], sign: int):
    def inner(c: SonnenCoordinator) -> float | None:
        value = fn(c)
        if value is None:
            return None
        return max(value * sign, 0.0)

    return inner


def _usable_remaining_wh(c: SonnenCoordinator) -> float | None:
    usoc = to_float(c.latest.get("USOC", c.status.get("USOC")))
    full = to_float(c.latest.get("FullChargeCapacity"))
    if usoc is None or not full:
        return None
    return round(usoc / 100 * full)


def _remaining_wh(c: SonnenCoordinator) -> float | None:
    for key in ("RemainingCapacity_Wh", "RemainingCapacity_W"):
        if (value := to_float(c.status.get(key))) is not None:
            return value
    return None


def _has_remaining(c: SonnenCoordinator) -> bool:
    return any(k in c.status for k in ("RemainingCapacity_Wh", "RemainingCapacity_W"))


def _battery_state(c: SonnenCoordinator) -> str | None:
    charging = to_bool(c.status.get("BatteryCharging"))
    discharging = to_bool(c.status.get("BatteryDischarging"))
    if charging is None and discharging is None:
        return None
    if charging:
        return "charging"
    if discharging:
        return "discharging"
    return "idle"


def _time_to_empty(c: SonnenCoordinator) -> float | None:
    power = _battery(c)
    energy = _usable_remaining_wh(c)
    if power is None or energy is None or power < 50:  # W, ignore standby noise
        return None
    return round(energy / power * 60)


def _time_to_full(c: SonnenCoordinator) -> float | None:
    power = _battery(c)
    full = to_float(c.latest.get("FullChargeCapacity"))
    energy = _usable_remaining_wh(c)
    if power is None or energy is None or not full or power > -50:
        return None
    return round(max(full - energy, 0) / -power * 60)


def _self_sufficiency(c: SonnenCoordinator) -> float | None:
    consumption = _consumption(c)
    grid = _grid(c)
    if consumption is None or grid is None or consumption <= 0:
        return None
    grid_import = max(-grid, 0.0)
    return round(max(0.0, min(100.0, (consumption - grid_import) / consumption * 100)), 1)


def _last_full_charge(c: SonnenCoordinator) -> datetime | None:
    seconds = to_float(c.ic_status.get("secondssincefullcharge"))
    if seconds is None:
        return None
    when = dt_util.utcnow() - timedelta(seconds=seconds)
    # round to the minute so the state does not change on every poll
    return when.replace(second=0, microsecond=0)


def _system_time(c: SonnenCoordinator) -> datetime | None:
    raw = c.latest.get("Timestamp") or c.status.get("Timestamp")
    if not raw:
        return None
    try:
        local = datetime.strptime(str(raw), "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None
    offset = to_float(c.latest.get("UTC_Offet", c.latest.get("UTC_Offset")))
    if offset is None:
        return dt_util.as_utc(local.replace(tzinfo=dt_util.get_default_time_zone()))
    return (local - timedelta(hours=offset)).replace(tzinfo=dt_util.UTC)


ECLIPSE_STATES = {
    "Pulsing White": "pulsing_white",
    "Pulsing Green": "pulsing_green",
    "Pulsing Orange": "pulsing_orange",
    "Solid Red": "solid_red",
    "Blinking Red": "blinking_red",
}


def _eclipse_led(c: SonnenCoordinator) -> str | None:
    led = c.ic_status.get("Eclipse Led")
    if not isinstance(led, dict):
        return None
    for key, state in ECLIPSE_STATES.items():
        if led.get(key) is True:
            return state
    return "off"


def _eclipse_attrs(c: SonnenCoordinator) -> dict[str, Any] | None:
    led = c.ic_status.get("Eclipse Led")
    if not isinstance(led, dict):
        return None
    return {k: v for k, v in led.items() if k not in ECLIPSE_STATES}


def _tou_attrs(c: SonnenCoordinator) -> dict[str, Any]:
    return {"schedule": c.tou_schedule}


# ------------------------------------------------------------ static sensors
SENSORS: tuple[SonnenSensorDescription, ...] = (
    # --- power flows
    SonnenSensorDescription(
        key="production_power",
        translation_key="production_power",
        native_unit_of_measurement=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER,
        state_class=MEAS,
        value_fn=_production,
    ),
    SonnenSensorDescription(
        key="consumption_power",
        translation_key="consumption_power",
        native_unit_of_measurement=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER,
        state_class=MEAS,
        value_fn=_consumption,
    ),
    SonnenSensorDescription(
        key="consumption_power_avg",
        translation_key="consumption_power_avg",
        native_unit_of_measurement=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER,
        state_class=MEAS,
        entity_registry_enabled_default=False,
        value_fn=_status("Consumption_Avg"),
        exists_fn=_has_status("Consumption_Avg"),
    ),
    SonnenSensorDescription(
        key="grid_power",
        translation_key="grid_power",
        native_unit_of_measurement=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER,
        state_class=MEAS,
        value_fn=_grid,
    ),
    SonnenSensorDescription(
        key="grid_import_power",
        translation_key="grid_import_power",
        native_unit_of_measurement=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER,
        state_class=MEAS,
        value_fn=_positive(_grid, -1),
    ),
    SonnenSensorDescription(
        key="grid_export_power",
        translation_key="grid_export_power",
        native_unit_of_measurement=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER,
        state_class=MEAS,
        value_fn=_positive(_grid, 1),
    ),
    SonnenSensorDescription(
        key="battery_power",
        translation_key="battery_power",
        native_unit_of_measurement=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER,
        state_class=MEAS,
        value_fn=_battery,
    ),
    SonnenSensorDescription(
        key="battery_charge_power",
        translation_key="battery_charge_power",
        native_unit_of_measurement=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER,
        state_class=MEAS,
        value_fn=_positive(_battery, -1),
    ),
    SonnenSensorDescription(
        key="battery_discharge_power",
        translation_key="battery_discharge_power",
        native_unit_of_measurement=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER,
        state_class=MEAS,
        value_fn=_positive(_battery, 1),
    ),
    SonnenSensorDescription(
        key="self_sufficiency",
        translation_key="self_sufficiency",
        native_unit_of_measurement=PERCENTAGE,
        state_class=MEAS,
        suggested_display_precision=0,
        value_fn=_self_sufficiency,
    ),
    SonnenSensorDescription(
        key="apparent_power",
        translation_key="apparent_power",
        native_unit_of_measurement=UnitOfApparentPower.VOLT_AMPERE,
        device_class=SensorDeviceClass.APPARENT_POWER,
        state_class=MEAS,
        entity_registry_enabled_default=False,
        value_fn=_status("Apparent_output"),
        exists_fn=_has_status("Apparent_output"),
    ),
    *(
        SonnenSensorDescription(
            key=f"apparent_power_l{n}",
            translation_key="apparent_power_phase",
            translation_placeholders={"phase": f"L{n}"},
            native_unit_of_measurement=UnitOfApparentPower.VOLT_AMPERE,
            device_class=SensorDeviceClass.APPARENT_POWER,
            state_class=MEAS,
            entity_registry_enabled_default=False,
            value_fn=_status(f"Sac{n}"),
            exists_fn=_has_status(f"Sac{n}"),
        )
        for n in (1, 2, 3)
    ),
    SonnenSensorDescription(
        key="setpoint",
        translation_key="setpoint",
        native_unit_of_measurement=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER,
        state_class=MEAS,
        entity_category=DIAG,
        value_fn=_latest("SetPoint_W"),
        exists_fn=_has_latest("SetPoint_W"),
    ),
    # --- state of charge / energy content
    SonnenSensorDescription(
        key="state_of_charge",
        translation_key="state_of_charge",
        native_unit_of_measurement=PERCENTAGE,
        device_class=SensorDeviceClass.BATTERY,
        state_class=MEAS,
        value_fn=lambda c: to_float(c.latest.get("USOC", c.status.get("USOC"))),
    ),
    SonnenSensorDescription(
        key="state_of_charge_real",
        translation_key="state_of_charge_real",
        native_unit_of_measurement=PERCENTAGE,
        device_class=SensorDeviceClass.BATTERY,
        state_class=MEAS,
        entity_category=DIAG,
        value_fn=lambda c: to_float(c.latest.get("RSOC", c.status.get("RSOC"))),
    ),
    SonnenSensorDescription(
        key="usable_remaining_energy",
        translation_key="usable_remaining_energy",
        native_unit_of_measurement=UnitOfEnergy.WATT_HOUR,
        suggested_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=2,
        device_class=SensorDeviceClass.ENERGY_STORAGE,
        state_class=MEAS,
        value_fn=_usable_remaining_wh,
    ),
    SonnenSensorDescription(
        key="remaining_energy",
        translation_key="remaining_energy",
        native_unit_of_measurement=UnitOfEnergy.WATT_HOUR,
        suggested_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=2,
        device_class=SensorDeviceClass.ENERGY_STORAGE,
        state_class=MEAS,
        entity_registry_enabled_default=False,
        value_fn=_remaining_wh,
        exists_fn=_has_remaining,
    ),
    SonnenSensorDescription(
        key="full_charge_capacity",
        translation_key="full_charge_capacity",
        native_unit_of_measurement=UnitOfEnergy.WATT_HOUR,
        suggested_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=2,
        device_class=SensorDeviceClass.ENERGY_STORAGE,
        state_class=MEAS,
        entity_category=DIAG,
        value_fn=_latest("FullChargeCapacity"),
        exists_fn=_has_latest("FullChargeCapacity"),
    ),
    SonnenSensorDescription(
        key="backup_buffer",
        translation_key="backup_buffer",
        native_unit_of_measurement=PERCENTAGE,
        entity_category=DIAG,
        entity_registry_enabled_default=False,
        value_fn=lambda c: to_float(
            c.configurations.get(CFG_BACKUP_RESERVE, c.status.get("BackupBuffer"))
        ),
        exists_fn=lambda c: "BackupBuffer" in c.status
        or CFG_BACKUP_RESERVE in c.configurations,
    ),
    SonnenSensorDescription(
        key="time_to_empty",
        translation_key="time_to_empty",
        native_unit_of_measurement=UnitOfTime.MINUTES,
        device_class=SensorDeviceClass.DURATION,
        suggested_display_precision=0,
        value_fn=_time_to_empty,
    ),
    SonnenSensorDescription(
        key="time_to_full",
        translation_key="time_to_full",
        native_unit_of_measurement=UnitOfTime.MINUTES,
        device_class=SensorDeviceClass.DURATION,
        suggested_display_precision=0,
        value_fn=_time_to_full,
    ),
    # --- electrical
    SonnenSensorDescription(
        key="ac_voltage",
        translation_key="ac_voltage",
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=MEAS,
        entity_category=DIAG,
        value_fn=_status("Uac"),
        exists_fn=_has_status("Uac"),
    ),
    SonnenSensorDescription(
        key="battery_voltage",
        translation_key="battery_voltage",
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=MEAS,
        entity_category=DIAG,
        value_fn=_status("Ubat"),
        exists_fn=_has_status("Ubat"),
    ),
    SonnenSensorDescription(
        key="grid_frequency",
        translation_key="grid_frequency",
        native_unit_of_measurement=UnitOfFrequency.HERTZ,
        device_class=SensorDeviceClass.FREQUENCY,
        state_class=MEAS,
        suggested_display_precision=2,
        entity_category=DIAG,
        value_fn=_status("Fac"),
        exists_fn=_has_status("Fac"),
    ),
    # --- system state
    SonnenSensorDescription(
        key="system_status",
        translation_key="system_status",
        value_fn=lambda c: c.status.get("SystemStatus"),
        exists_fn=_has_status("SystemStatus"),
    ),
    SonnenSensorDescription(
        key="battery_state",
        translation_key="battery_state",
        device_class=SensorDeviceClass.ENUM,
        options=["charging", "discharging", "idle"],
        value_fn=_battery_state,
    ),
    SonnenSensorDescription(
        key="last_full_charge",
        translation_key="last_full_charge",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=DIAG,
        value_fn=_last_full_charge,
        exists_fn=lambda c: "secondssincefullcharge" in c.ic_status,
    ),
    SonnenSensorDescription(
        key="system_time",
        translation_key="system_time",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=DIAG,
        entity_registry_enabled_default=False,
        value_fn=_system_time,
    ),
    SonnenSensorDescription(
        key="bms_state",
        translation_key="bms_state",
        entity_category=DIAG,
        value_fn=lambda c: c.ic_status.get("statebms"),
        exists_fn=lambda c: "statebms" in c.ic_status,
    ),
    SonnenSensorDescription(
        key="inverter_state",
        translation_key="inverter_state",
        entity_category=DIAG,
        value_fn=lambda c: c.ic_status.get("stateinverter"),
        exists_fn=lambda c: "stateinverter" in c.ic_status,
    ),
    SonnenSensorDescription(
        key="core_control_state",
        translation_key="core_control_state",
        entity_category=DIAG,
        value_fn=lambda c: c.ic_status.get("statecorecontrolmodule"),
        exists_fn=lambda c: "statecorecontrolmodule" in c.ic_status,
    ),
    SonnenSensorDescription(
        key="battery_modules",
        translation_key="battery_modules",
        entity_category=DIAG,
        value_fn=lambda c: to_int(c.ic_status.get("nrbatterymodules")),
        exists_fn=lambda c: "nrbatterymodules" in c.ic_status,
    ),
    SonnenSensorDescription(
        key="eclipse_led",
        translation_key="eclipse_led",
        device_class=SensorDeviceClass.ENUM,
        options=["off", *ECLIPSE_STATES.values()],
        entity_category=DIAG,
        value_fn=_eclipse_led,
        attrs_fn=_eclipse_attrs,
        exists_fn=lambda c: isinstance(c.ic_status.get("Eclipse Led"), dict),
    ),
    SonnenSensorDescription(
        key="operating_mode_raw",
        translation_key="operating_mode_raw",
        entity_category=DIAG,
        entity_registry_enabled_default=False,
        value_fn=lambda c: c.operating_mode,
    ),
    SonnenSensorDescription(
        key="tou_schedule",
        translation_key="tou_schedule",
        entity_category=DIAG,
        value_fn=lambda c: len(c.tou_schedule),
        attrs_fn=_tou_attrs,
        exists_fn=lambda c: CFG_TOU_SCHEDULE in c.configurations,
    ),
)

ENERGY_SENSORS: tuple[SonnenEnergyDescription, ...] = (
    SonnenEnergyDescription(
        key="grid_import_energy",
        translation_key="grid_import_energy",
        power_fn=_positive(_grid, -1),
    ),
    SonnenEnergyDescription(
        key="grid_export_energy",
        translation_key="grid_export_energy",
        power_fn=_positive(_grid, 1),
    ),
    SonnenEnergyDescription(
        key="battery_charge_energy",
        translation_key="battery_charge_energy",
        power_fn=_positive(_battery, -1),
    ),
    SonnenEnergyDescription(
        key="battery_discharge_energy",
        translation_key="battery_discharge_energy",
        power_fn=_positive(_battery, 1),
    ),
    SonnenEnergyDescription(
        key="production_energy",
        translation_key="production_energy",
        power_fn=_production,
    ),
    SonnenEnergyDescription(
        key="consumption_energy",
        translation_key="consumption_energy",
        power_fn=_consumption,
    ),
)

# ------------------------------------------------------- /api/v2/configurations
# key -> (translation_key, unit, device_class, enabled by default)
CONFIG_SENSORS: dict[str, tuple[str, str | None, SensorDeviceClass | None, bool]] = {
    "DE_Software": ("software_version", None, None, True),
    "IC_InverterMaxPower_w": ("inverter_max_power", UnitOfPower.WATT, SensorDeviceClass.POWER, True),
    "IC_BatteryModules": ("configured_battery_modules", None, None, True),
    "CM_MarketingModuleCapacity": ("module_capacity", UnitOfEnergy.WATT_HOUR, SensorDeviceClass.ENERGY_STORAGE, True),
    "CN_CascadingRole": ("cascading_role", None, None, False),
    "EM_Prognosis_Charging": ("prognosis_charging", None, None, False),
    "EM_RE_ENABLE_MICROGRID": ("microgrid_reenable", None, None, False),
    "EM_US_GEN_POWER_SET_POINT": ("generator_power_setpoint", UnitOfPower.WATT, SensorDeviceClass.POWER, False),
    "EM_USER_INPUT_TIME_ONE": ("user_input_time_one", None, None, False),
    "EM_USER_INPUT_TIME_TWO": ("user_input_time_two", None, None, False),
    "EM_USER_INPUT_TIME_THREE": ("user_input_time_three", None, None, False),
    "NVM_PfcFixedCosPhi": ("pfc_fixed_cos_phi", None, None, False),
    "NVM_PfcIsFixedCosPhiActive": ("pfc_fixed_cos_phi_active", None, None, False),
    "NVM_PfcIsFixedCosPhiLagging": ("pfc_fixed_cos_phi_lagging", None, None, False),
    "SH_HeaterOperatingMode": ("heater_operating_mode", None, None, False),
    "SH_HeaterTemperatureMin": ("heater_temperature_min", UnitOfTemperature.CELSIUS, SensorDeviceClass.TEMPERATURE, False),
    "SH_HeaterTemperatureMax": ("heater_temperature_max", UnitOfTemperature.CELSIUS, SensorDeviceClass.TEMPERATURE, False),
}
# shown by other entities (select, number, ToU sensor)
CONFIG_HANDLED_ELSEWHERE = {CFG_OPERATING_MODE, CFG_BACKUP_RESERVE, CFG_TOU_SCHEDULE}

# ---------------------------------------------------------------- /api/v2/battery
# key -> (translation_key, unit, device_class, state_class, enabled)
BATTERY_SENSORS: dict[str, tuple[str, str | None, SensorDeviceClass | None, SensorStateClass | None, bool]] = {
    "cyclecount": ("cycle_count", None, None, SensorStateClass.TOTAL_INCREASING, True),
    "fullchargecapacity": ("full_charge_capacity_ah", "Ah", None, MEAS, True),
    "remainingcapacity": ("remaining_capacity_ah", "Ah", None, MEAS, False),
    "usableremainingcapacity": ("usable_remaining_capacity_ah", "Ah", None, MEAS, False),
    "systemdcvoltage": ("system_dc_voltage", UnitOfElectricPotential.VOLT, SensorDeviceClass.VOLTAGE, MEAS, True),
    "systemcurrent": ("system_current", UnitOfElectricCurrent.AMPERE, SensorDeviceClass.CURRENT, MEAS, True),
    "chargecurrentlimit": ("charge_current_limit", UnitOfElectricCurrent.AMPERE, SensorDeviceClass.CURRENT, MEAS, False),
    "dischargecurrentlimit": ("discharge_current_limit", UnitOfElectricCurrent.AMPERE, SensorDeviceClass.CURRENT, MEAS, False),
    "maximumcelltemperature": ("max_cell_temperature", UnitOfTemperature.CELSIUS, SensorDeviceClass.TEMPERATURE, MEAS, True),
    "minimumcelltemperature": ("min_cell_temperature", UnitOfTemperature.CELSIUS, SensorDeviceClass.TEMPERATURE, MEAS, True),
    "maximumcellvoltage": ("max_cell_voltage", UnitOfElectricPotential.VOLT, SensorDeviceClass.VOLTAGE, MEAS, True),
    "minimumcellvoltage": ("min_cell_voltage", UnitOfElectricPotential.VOLT, SensorDeviceClass.VOLTAGE, MEAS, True),
    "maximummoduletemperature": ("max_module_temperature", UnitOfTemperature.CELSIUS, SensorDeviceClass.TEMPERATURE, MEAS, False),
    "minimummoduletemperature": ("min_module_temperature", UnitOfTemperature.CELSIUS, SensorDeviceClass.TEMPERATURE, MEAS, False),
    "maximummodulecurrent": ("max_module_current", UnitOfElectricCurrent.AMPERE, SensorDeviceClass.CURRENT, MEAS, False),
    "minimummodulecurrent": ("min_module_current", UnitOfElectricCurrent.AMPERE, SensorDeviceClass.CURRENT, MEAS, False),
    "maximummoduledcvoltage": ("max_module_dc_voltage", UnitOfElectricPotential.VOLT, SensorDeviceClass.VOLTAGE, MEAS, False),
    "minimummoduledcvoltage": ("min_module_dc_voltage", UnitOfElectricPotential.VOLT, SensorDeviceClass.VOLTAGE, MEAS, False),
    "relativestateofcharge": ("bms_state_of_charge", PERCENTAGE, SensorDeviceClass.BATTERY, MEAS, False),
    "stateofhealth": ("state_of_health", PERCENTAGE, None, MEAS, True),
    "systemstatus": ("bms_system_status", None, None, None, False),
}
# shown as binary sensors or meaningless
BATTERY_SKIP = {"balancechargerequest", "systemalarm", "systemwarning", "systemtime",
                "maximumcellvoltagenum", "minimumcellvoltagenum"}

# --------------------------------------------------------------- /api/v2/inverter
INVERTER_SENSORS: dict[str, tuple[str, str | None, SensorDeviceClass | None, bool]] = {
    "pac_total": ("inverter_ac_power", UnitOfPower.WATT, SensorDeviceClass.POWER, False),
    "pac_microgrid": ("inverter_microgrid_power", UnitOfPower.WATT, SensorDeviceClass.POWER, False),
    "pbat": ("inverter_battery_power", UnitOfPower.WATT, SensorDeviceClass.POWER, False),
    "sac_total": ("inverter_apparent_power", UnitOfApparentPower.VOLT_AMPERE, SensorDeviceClass.APPARENT_POWER, False),
    "iac_total": ("inverter_ac_current", UnitOfElectricCurrent.AMPERE, SensorDeviceClass.CURRENT, False),
    "uac": ("inverter_ac_voltage", UnitOfElectricPotential.VOLT, SensorDeviceClass.VOLTAGE, False),
    "fac": ("inverter_frequency", UnitOfFrequency.HERTZ, SensorDeviceClass.FREQUENCY, False),
    "ibat": ("inverter_battery_current", UnitOfElectricCurrent.AMPERE, SensorDeviceClass.CURRENT, False),
    "ubat": ("inverter_battery_voltage", UnitOfElectricPotential.VOLT, SensorDeviceClass.VOLTAGE, False),
    "tmax": ("inverter_max_temperature", UnitOfTemperature.CELSIUS, SensorDeviceClass.TEMPERATURE, True),
    "phi": ("inverter_phi", None, None, False),
}
PV_PATTERN = re.compile(r"^(ipv|upv|ppv)(\d*)(?:_dc)?$")
PV_QUANTITIES = {
    "ipv": ("pv_current", UnitOfElectricCurrent.AMPERE, SensorDeviceClass.CURRENT),
    "upv": ("pv_voltage", UnitOfElectricPotential.VOLT, SensorDeviceClass.VOLTAGE),
    "ppv": ("pv_power", UnitOfPower.WATT, SensorDeviceClass.POWER),
}

# ----------------------------------------------------------- /api/v2/powermeter
# field -> (translation suffix, unit, device_class, state_class, enabled)
METER_FIELDS: dict[str, tuple[str, str, SensorDeviceClass, SensorStateClass, bool]] = {
    "w_total": ("power", UnitOfPower.WATT, SensorDeviceClass.POWER, MEAS, True),
    "kwh_imported": ("energy_imported", UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING, True),
    "kwh_exported": ("energy_exported", UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING, False),
    "w_l1": ("power_l1", UnitOfPower.WATT, SensorDeviceClass.POWER, MEAS, False),
    "w_l2": ("power_l2", UnitOfPower.WATT, SensorDeviceClass.POWER, MEAS, False),
    "w_l3": ("power_l3", UnitOfPower.WATT, SensorDeviceClass.POWER, MEAS, False),
    "a_l1": ("current_l1", UnitOfElectricCurrent.AMPERE, SensorDeviceClass.CURRENT, MEAS, False),
    "a_l2": ("current_l2", UnitOfElectricCurrent.AMPERE, SensorDeviceClass.CURRENT, MEAS, False),
    "a_l3": ("current_l3", UnitOfElectricCurrent.AMPERE, SensorDeviceClass.CURRENT, MEAS, False),
    "v_l1_n": ("voltage_l1_n", UnitOfElectricPotential.VOLT, SensorDeviceClass.VOLTAGE, MEAS, False),
    "v_l2_n": ("voltage_l2_n", UnitOfElectricPotential.VOLT, SensorDeviceClass.VOLTAGE, MEAS, False),
    "v_l3_n": ("voltage_l3_n", UnitOfElectricPotential.VOLT, SensorDeviceClass.VOLTAGE, MEAS, False),
    "v_l1_l2": ("voltage_l1_l2", UnitOfElectricPotential.VOLT, SensorDeviceClass.VOLTAGE, MEAS, False),
    "v_l2_l3": ("voltage_l2_l3", UnitOfElectricPotential.VOLT, SensorDeviceClass.VOLTAGE, MEAS, False),
    "v_l3_l1": ("voltage_l3_l1", UnitOfElectricPotential.VOLT, SensorDeviceClass.VOLTAGE, MEAS, False),
    "va_total": ("apparent_power", UnitOfApparentPower.VOLT_AMPERE, SensorDeviceClass.APPARENT_POWER, MEAS, False),
    "var_total": ("reactive_power", UnitOfReactivePower.VOLT_AMPERE_REACTIVE, SensorDeviceClass.REACTIVE_POWER, MEAS, False),
}
METER_DIRECTIONS = ("production", "consumption")


def _meter_lookup(c: SonnenCoordinator, ident: tuple[Any, Any, Any]) -> dict[str, Any] | None:
    for meter in c.data.get(EP_POWERMETER) or []:
        if (meter.get("direction"), meter.get("channel"), meter.get("deviceid")) == ident:
            # a meter in error state reports 0 for everything
            if meter.get("error") not in (None, 0, "0"):
                return None
            return meter
    return None


def _meter_value_fn(ident: tuple[Any, Any, Any], field: str, counter: bool):
    def inner(c: SonnenCoordinator) -> float | None:
        meter = _meter_lookup(c, ident)
        if meter is None:
            return None
        value = to_float(meter.get(field))
        if value is None:
            return None
        if counter:
            # a drop to 0 would be seen as a meter reset -> report unknown instead
            return round(value, 3) if value > 0 else None
        return round(value, 2)

    return inner


def _meter_descriptions(c: SonnenCoordinator) -> list[SonnenSensorDescription]:
    meters: list[dict[str, Any]] = c.data.get(EP_POWERMETER) or []
    result: list[SonnenSensorDescription] = []
    for meter in meters:
        direction = str(meter.get("direction", "meter")).lower()
        ident = (meter.get("direction"), meter.get("channel"), meter.get("deviceid"))
        same = [m for m in meters if str(m.get("direction", "")).lower() == direction]
        prefix = direction if direction in METER_DIRECTIONS else "other"
        suffix = "_channel" if len(same) > 1 or prefix == "other" else ""
        placeholders = {
            "channel": f"{meter.get('channel')}/{meter.get('deviceid')}",
            "direction": direction,
        }
        for field, (name, unit, device_class, state_class, enabled) in METER_FIELDS.items():
            if field not in meter:
                continue
            key = slug(f"meter_{direction}_{meter.get('channel')}_{meter.get('deviceid')}_{field}")
            counter = state_class == SensorStateClass.TOTAL_INCREASING
            result.append(
                SonnenSensorDescription(
                    key=key,
                    translation_key=f"meter_{prefix}_{name}{suffix}",
                    translation_placeholders=placeholders,
                    native_unit_of_measurement=unit,
                    device_class=device_class,
                    state_class=state_class,
                    suggested_display_precision=2 if counter else (0 if unit == UnitOfPower.WATT else 1),
                    entity_registry_enabled_default=enabled,
                    entity_category=None if enabled else DIAG,
                    value_fn=_meter_value_fn(ident, field, counter),
                )
            )
    return result


def _dict_value_fn(endpoint: str, key: str):
    return lambda c: to_float((c.data.get(endpoint) or {}).get(key))


def _generic_value_fn(endpoint: str, key: str):
    def inner(c: SonnenCoordinator) -> StateType:
        value = (c.data.get(endpoint) or {}).get(key)
        if isinstance(value, (dict, list)):
            return None
        number = to_float(value)
        if number is not None and not isinstance(value, bool):
            return number
        return None if value is None else str(value)[:255]

    return inner


def _battery_descriptions(c: SonnenCoordinator) -> list[SonnenSensorDescription]:
    data = c.data.get(EP_BATTERY)
    if not isinstance(data, dict):
        return []
    result = []
    for key, value in data.items():
        if key in BATTERY_SKIP or isinstance(value, (dict, list)):
            continue
        if key in BATTERY_SENSORS:
            tkey, unit, dclass, sclass, enabled = BATTERY_SENSORS[key]
            result.append(
                SonnenSensorDescription(
                    key=f"battery_{key}",
                    translation_key=tkey,
                    native_unit_of_measurement=unit,
                    device_class=dclass,
                    state_class=sclass,
                    suggested_display_precision=3 if dclass == SensorDeviceClass.VOLTAGE and "cell" in key else None,
                    entity_category=DIAG,
                    entity_registry_enabled_default=enabled,
                    value_fn=_dict_value_fn(EP_BATTERY, key),
                )
            )
        else:
            result.append(
                SonnenSensorDescription(
                    key=f"battery_{slug(key)}",
                    name=f"Battery {key}",
                    entity_category=DIAG,
                    entity_registry_enabled_default=False,
                    value_fn=_generic_value_fn(EP_BATTERY, key),
                )
            )
    return result


def _inverter_descriptions(c: SonnenCoordinator) -> list[SonnenSensorDescription]:
    data = c.data.get(EP_INVERTER)
    if not isinstance(data, dict):
        return []
    result = []
    for key, value in data.items():
        if isinstance(value, (dict, list)):
            continue
        if key in INVERTER_SENSORS:
            tkey, unit, dclass, enabled = INVERTER_SENSORS[key]
            result.append(
                SonnenSensorDescription(
                    key=f"inverter_{key}",
                    translation_key=tkey,
                    native_unit_of_measurement=unit,
                    device_class=dclass,
                    state_class=MEAS,
                    entity_category=DIAG,
                    entity_registry_enabled_default=enabled,
                    value_fn=_dict_value_fn(EP_INVERTER, key),
                )
            )
        elif match := PV_PATTERN.match(key):
            quantity, number = match.group(1), match.group(2) or "1"
            tkey, unit, dclass = PV_QUANTITIES[quantity]
            result.append(
                SonnenSensorDescription(
                    key=f"inverter_{key}",
                    translation_key=tkey,
                    translation_placeholders={"string": number},
                    native_unit_of_measurement=unit,
                    device_class=dclass,
                    state_class=MEAS,
                    entity_category=DIAG,
                    entity_registry_enabled_default=number == "1",
                    value_fn=_dict_value_fn(EP_INVERTER, key),
                )
            )
        else:
            result.append(
                SonnenSensorDescription(
                    key=f"inverter_{slug(key)}",
                    name=f"Inverter {key}",
                    entity_category=DIAG,
                    entity_registry_enabled_default=False,
                    value_fn=_generic_value_fn(EP_INVERTER, key),
                )
            )
    return result


def _config_descriptions(c: SonnenCoordinator) -> list[SonnenSensorDescription]:
    data = c.configurations
    result = []
    for key in data:
        if key in CONFIG_HANDLED_ELSEWHERE:
            continue
        if key in CONFIG_SENSORS:
            tkey, unit, dclass, enabled = CONFIG_SENSORS[key]
            numeric = unit is not None
            result.append(
                SonnenSensorDescription(
                    key=f"config_{slug(key)}",
                    translation_key=tkey,
                    native_unit_of_measurement=unit,
                    device_class=dclass,
                    entity_category=DIAG,
                    entity_registry_enabled_default=enabled,
                    value_fn=_dict_value_fn(EP_CONFIGURATIONS, key)
                    if numeric
                    else _generic_value_fn(EP_CONFIGURATIONS, key),
                )
            )
        else:
            result.append(
                SonnenSensorDescription(
                    key=f"config_{slug(key)}",
                    name=f"Config {key}",
                    entity_category=DIAG,
                    entity_registry_enabled_default=False,
                    value_fn=_generic_value_fn(EP_CONFIGURATIONS, key),
                )
            )
    return result


# ------------------------------------------------------------------- platform
async def async_setup_entry(
    hass: HomeAssistant,
    entry: SonnenConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up sensors."""
    coordinator = entry.runtime_data
    descriptions: list[SonnenSensorDescription] = [
        d for d in SENSORS if d.exists_fn(coordinator)
    ]
    descriptions += _meter_descriptions(coordinator)
    descriptions += _battery_descriptions(coordinator)
    descriptions += _inverter_descriptions(coordinator)
    descriptions += _config_descriptions(coordinator)

    entities: list[SensorEntity] = [SonnenSensor(coordinator, d) for d in descriptions]

    # Integrated energy counters. If the battery has its own production /
    # consumption meter counters, the integrated ones start disabled.
    meter_dirs = {
        str(m.get("direction", "")).lower()
        for m in coordinator.data.get(EP_POWERMETER) or []
        if to_float(m.get("kwh_imported"))
    }
    for desc in ENERGY_SENSORS:
        if (desc.key == "production_energy" and "production" in meter_dirs) or (
            desc.key == "consumption_energy" and "consumption" in meter_dirs
        ):
            desc = replace(desc, entity_registry_enabled_default=False)
        entities.append(SonnenEnergySensor(coordinator, desc))

    async_add_entities(entities)


class SonnenSensor(SonnenEntity, SensorEntity):
    """Sensor reading a value from the coordinator data."""

    entity_description: SonnenSensorDescription

    @property
    def native_value(self) -> StateType | datetime:
        try:
            return self.entity_description.value_fn(self.coordinator)
        except (KeyError, TypeError, ValueError, ZeroDivisionError):
            return None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self.entity_description.attrs_fn is None:
            return None
        return self.entity_description.attrs_fn(self.coordinator)


class SonnenEnergySensor(SonnenEntity, RestoreSensor):
    """kWh counter integrated (trapezoidal) from a power value.

    The sonnen API only offers counters for production and consumption.
    These sensors give grid import/export and battery charge/discharge
    counters for the Home Assistant energy dashboard.
    """

    entity_description: SonnenEnergyDescription
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_suggested_display_precision = 2

    def __init__(self, coordinator: SonnenCoordinator, description: SonnenEnergyDescription) -> None:
        super().__init__(coordinator, description)
        self._total: float = 0.0
        self._last_power: float | None = None
        self._last_time: float | None = None

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (last := await self.async_get_last_sensor_data()) is not None:
            value = to_float(last.native_value)
            if value is not None and value >= 0:
                self._total = value
        self._attr_native_value = round(self._total, 4)
        self._sample()

    def _sample(self) -> None:
        now = time.monotonic()
        if not self.coordinator.last_update_success:
            self._last_power = None
            self._last_time = None
            return
        try:
            power = self.entity_description.power_fn(self.coordinator)
        except (KeyError, TypeError, ValueError):
            power = None
        if power is None:
            self._last_power = None
            self._last_time = None
            return
        if self._last_power is not None and self._last_time is not None:
            elapsed = now - self._last_time
            if 0 < elapsed <= MAX_INTEGRATION_GAP:
                self._total += (self._last_power + power) / 2 * elapsed / 3_600_000
        self._last_power = power
        self._last_time = now
        self._attr_native_value = round(self._total, 4)

    @callback
    def _handle_coordinator_update(self) -> None:
        self._sample()
        super()._handle_coordinator_update()
