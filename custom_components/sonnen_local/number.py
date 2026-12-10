"""Number entities: backup reserve and manual charge/discharge power."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from homeassistant.components.number import (
    NumberDeviceClass,
    NumberEntity,
    NumberEntityDescription,
    NumberMode,
)
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfPower
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CFG_BACKUP_RESERVE
from .coordinator import SonnenConfigEntry, SonnenCoordinator
from .entity import SonnenEntity
from .helpers import to_float


@dataclass(frozen=True, kw_only=True)
class SonnenNumberDescription(NumberEntityDescription):
    """Describes a sonnen number."""

    value_fn: Callable[[SonnenCoordinator], float | None]
    set_fn: Callable[[SonnenCoordinator, float], Awaitable[None]]
    exists_fn: Callable[[SonnenCoordinator], bool] = lambda _: True
    max_from_inverter: bool = False


NUMBERS: tuple[SonnenNumberDescription, ...] = (
    SonnenNumberDescription(
        key="backup_reserve",
        translation_key="backup_reserve",
        native_unit_of_measurement=PERCENTAGE,
        native_min_value=0,
        native_max_value=100,
        native_step=1,
        mode=NumberMode.SLIDER,
        entity_category=EntityCategory.CONFIG,
        value_fn=lambda c: to_float(
            c.configurations.get(CFG_BACKUP_RESERVE, c.status.get("BackupBuffer"))
        ),
        set_fn=lambda c, v: c.async_set_backup_reserve(int(v)),
        exists_fn=lambda c: CFG_BACKUP_RESERVE in c.configurations or "BackupBuffer" in c.status,
    ),
    SonnenNumberDescription(
        key="charge_power",
        translation_key="charge_power",
        native_unit_of_measurement=UnitOfPower.WATT,
        device_class=NumberDeviceClass.POWER,
        native_min_value=0,
        native_step=50,
        mode=NumberMode.BOX,
        max_from_inverter=True,
        value_fn=lambda c: c.charge_setpoint,
        set_fn=lambda c, v: c.async_setpoint("charge", int(v)),
    ),
    SonnenNumberDescription(
        key="discharge_power",
        translation_key="discharge_power",
        native_unit_of_measurement=UnitOfPower.WATT,
        device_class=NumberDeviceClass.POWER,
        native_min_value=0,
        native_step=50,
        mode=NumberMode.BOX,
        max_from_inverter=True,
        value_fn=lambda c: c.discharge_setpoint,
        set_fn=lambda c, v: c.async_setpoint("discharge", int(v)),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SonnenConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up number entities."""
    coordinator = entry.runtime_data
    async_add_entities(
        SonnenNumber(coordinator, d) for d in NUMBERS if d.exists_fn(coordinator)
    )


class SonnenNumber(SonnenEntity, NumberEntity):
    """Number entity."""

    entity_description: SonnenNumberDescription

    @property
    def native_max_value(self) -> float:
        if self.entity_description.max_from_inverter:
            return float(self.coordinator.max_power)
        return super().native_max_value

    @property
    def native_value(self) -> float | None:
        return self.entity_description.value_fn(self.coordinator)

    async def async_set_native_value(self, value: float) -> None:
        await self.entity_description.set_fn(self.coordinator, value)
