"""Binary sensors for the sonnenBatterie integration."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import EP_BATTERY, EP_IO
from .coordinator import SonnenConfigEntry, SonnenCoordinator
from .entity import SonnenEntity
from .helpers import slug, to_bool

DIAG = EntityCategory.DIAGNOSTIC


@dataclass(frozen=True, kw_only=True)
class SonnenBinaryDescription(BinarySensorEntityDescription):
    """Describes a sonnen binary sensor."""

    value_fn: Callable[[SonnenCoordinator], bool | None]
    exists_fn: Callable[[SonnenCoordinator], bool] = lambda _: True
    attrs_fn: Callable[[SonnenCoordinator], dict[str, Any] | None] | None = None


def _status_flag(key: str) -> Callable[[SonnenCoordinator], bool | None]:
    return lambda c: to_bool(c.status.get(key))


def _has_status(key: str) -> Callable[[SonnenCoordinator], bool]:
    return lambda c: key in c.status


def _battery_flag(key: str) -> Callable[[SonnenCoordinator], bool | None]:
    return lambda c: to_bool((c.data.get(EP_BATTERY) or {}).get(key))


def _has_battery(key: str) -> Callable[[SonnenCoordinator], bool]:
    return lambda c: key in (c.data.get(EP_BATTERY) or {})


def _grid_connected(c: SonnenCoordinator) -> bool | None:
    status = c.status.get("SystemStatus")
    if status is None:
        return None
    return str(status).lower() == "ongrid"


def _problems(c: SonnenCoordinator) -> list[str]:
    problems: list[str] = []
    system_status = c.status.get("SystemStatus")
    if system_status is not None and str(system_status).lower() not in ("ongrid", "offgrid"):
        problems.append(f"SystemStatus: {system_status}")
    shutdown = c.ic_status.get("DC Shutdown Reason")
    if isinstance(shutdown, dict):
        problems += [f"DC Shutdown Reason: {k}" for k, v in shutdown.items() if v is True]
    led = c.ic_status.get("Eclipse Led")
    if isinstance(led, dict):
        problems += [f"Eclipse Led: {k}" for k in ("Solid Red", "Blinking Red") if led.get(k) is True]
    battery = c.data.get(EP_BATTERY) or {}
    if to_bool(battery.get("systemalarm")):
        problems.append("Battery: system alarm")
    return problems


BINARY_SENSORS: tuple[SonnenBinaryDescription, ...] = (
    SonnenBinaryDescription(
        key="problem",
        translation_key="problem",
        device_class=BinarySensorDeviceClass.PROBLEM,
        value_fn=lambda c: bool(_problems(c)),
        attrs_fn=lambda c: {"problems": _problems(c)},
    ),
    SonnenBinaryDescription(
        key="grid_connected",
        translation_key="grid_connected",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        value_fn=_grid_connected,
        exists_fn=_has_status("SystemStatus"),
    ),
    SonnenBinaryDescription(
        key="charging",
        translation_key="charging",
        device_class=BinarySensorDeviceClass.BATTERY_CHARGING,
        value_fn=_status_flag("BatteryCharging"),
        exists_fn=_has_status("BatteryCharging"),
    ),
    SonnenBinaryDescription(
        key="discharging",
        translation_key="discharging",
        value_fn=_status_flag("BatteryDischarging"),
        exists_fn=_has_status("BatteryDischarging"),
    ),
    *(
        SonnenBinaryDescription(
            key=slug(flag),
            translation_key=slug(flag),
            value_fn=_status_flag(flag),
            exists_fn=_has_status(flag),
        )
        for flag in (
            "FlowConsumptionBattery",
            "FlowConsumptionGrid",
            "FlowConsumptionProduction",
            "FlowGridBattery",
            "FlowProductionBattery",
            "FlowProductionGrid",
        )
    ),
    SonnenBinaryDescription(
        key="discharge_not_allowed",
        translation_key="discharge_not_allowed",
        entity_category=DIAG,
        value_fn=_status_flag("dischargeNotAllowed"),
        exists_fn=_has_status("dischargeNotAllowed"),
    ),
    SonnenBinaryDescription(
        key="generator_autostart",
        translation_key="generator_autostart",
        entity_category=DIAG,
        entity_registry_enabled_default=False,
        value_fn=_status_flag("generator_autostart"),
        exists_fn=_has_status("generator_autostart"),
    ),
    SonnenBinaryDescription(
        key="system_installed",
        translation_key="system_installed",
        entity_category=DIAG,
        entity_registry_enabled_default=False,
        value_fn=_status_flag("IsSystemInstalled"),
        exists_fn=_has_status("IsSystemInstalled"),
    ),
    SonnenBinaryDescription(
        key="microgrid_enabled",
        translation_key="microgrid_enabled",
        entity_category=DIAG,
        value_fn=lambda c: to_bool(
            (c.ic_status.get("Microgrid Status") or {}).get("Microgrid Enabled")
        ),
        exists_fn=lambda c: "Microgrid Enabled" in (c.ic_status.get("Microgrid Status") or {}),
    ),
    SonnenBinaryDescription(
        key="battery_system_alarm",
        translation_key="battery_system_alarm",
        device_class=BinarySensorDeviceClass.PROBLEM,
        entity_category=DIAG,
        value_fn=_battery_flag("systemalarm"),
        exists_fn=_has_battery("systemalarm"),
    ),
    SonnenBinaryDescription(
        key="battery_system_warning",
        translation_key="battery_system_warning",
        device_class=BinarySensorDeviceClass.PROBLEM,
        entity_category=DIAG,
        value_fn=_battery_flag("systemwarning"),
        exists_fn=_has_battery("systemwarning"),
    ),
    SonnenBinaryDescription(
        key="balance_charge_request",
        translation_key="balance_charge_request",
        entity_category=DIAG,
        value_fn=_battery_flag("balancechargerequest"),
        exists_fn=_has_battery("balancechargerequest"),
    ),
)


def _ic_flag_fn(group: str, flag: str) -> Callable[[SonnenCoordinator], bool | None]:
    return lambda c: to_bool((c.ic_status.get(group) or {}).get(flag))


def _ic_status_descriptions(c: SonnenCoordinator) -> list[SonnenBinaryDescription]:
    """Every flag of latestdata.ic_status (shutdown reasons, microgrid, ...).

    These are low level diagnostics, so they start disabled.
    """
    result = []
    for group, flags in c.ic_status.items():
        if not isinstance(flags, dict) or group == "Eclipse Led":
            continue
        for flag, value in flags.items():
            if not isinstance(value, bool):
                continue
            result.append(
                SonnenBinaryDescription(
                    key=f"ic_{slug(group)}_{slug(flag)}",
                    name=f"{group}: {flag}",
                    device_class=BinarySensorDeviceClass.PROBLEM
                    if group == "DC Shutdown Reason"
                    else None,
                    entity_category=DIAG,
                    entity_registry_enabled_default=False,
                    value_fn=_ic_flag_fn(group, flag),
                )
            )
    return result


def _io_descriptions(c: SonnenCoordinator) -> list[SonnenBinaryDescription]:
    """Digital inputs/outputs from /api/v2/io."""
    data = c.data.get(EP_IO)
    if not isinstance(data, dict):
        return []
    result = []
    for name, item in data.items():
        if not isinstance(item, dict) or "status" not in item:
            continue

        def value_fn(coord: SonnenCoordinator, _name: str = name) -> bool | None:
            return to_bool(((coord.data.get(EP_IO) or {}).get(_name) or {}).get("status"))

        def attrs_fn(coord: SonnenCoordinator, _name: str = name) -> dict[str, Any]:
            entry = (coord.data.get(EP_IO) or {}).get(_name) or {}
            return {k: v for k, v in entry.items() if k != "status"}

        result.append(
            SonnenBinaryDescription(
                key=f"io_{slug(name)}",
                translation_key="io",
                translation_placeholders={"name": name},
                entity_category=DIAG,
                entity_registry_enabled_default=False,
                value_fn=value_fn,
                attrs_fn=attrs_fn,
            )
        )
    return result


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SonnenConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up binary sensors."""
    coordinator = entry.runtime_data
    descriptions = [d for d in BINARY_SENSORS if d.exists_fn(coordinator)]
    descriptions += _ic_status_descriptions(coordinator)
    descriptions += _io_descriptions(coordinator)
    async_add_entities(SonnenBinarySensor(coordinator, d) for d in descriptions)


class SonnenBinarySensor(SonnenEntity, BinarySensorEntity):
    """Binary sensor."""

    entity_description: SonnenBinaryDescription

    @property
    def is_on(self) -> bool | None:
        return self.entity_description.value_fn(self.coordinator)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self.entity_description.attrs_fn is None:
            return None
        return self.entity_description.attrs_fn(self.coordinator)
