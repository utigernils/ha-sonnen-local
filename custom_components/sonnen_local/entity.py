"""Base entity for the sonnenBatterie integration."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import EntityDescription
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    CFG_MODULE_CAPACITY,
    CFG_MODULES,
    CFG_SOFTWARE,
    DEFAULT_NAME,
    DOMAIN,
    MANUFACTURER,
)
from .coordinator import SonnenCoordinator


def build_device_info(coordinator: SonnenCoordinator) -> DeviceInfo:
    """Device info for the battery."""
    configs = coordinator.configurations
    model = "sonnenBatterie"
    modules = configs.get(CFG_MODULES)
    capacity = configs.get(CFG_MODULE_CAPACITY)
    try:
        if modules and capacity:
            total_kwh = int(modules) * float(capacity) / 1000
            model = f"sonnenBatterie {total_kwh:g} kWh ({modules} modules)"
    except (TypeError, ValueError):
        pass
    return DeviceInfo(
        identifiers={(DOMAIN, coordinator.config_entry.entry_id)},
        name=coordinator.config_entry.title or DEFAULT_NAME,
        manufacturer=MANUFACTURER,
        model=model,
        sw_version=configs.get(CFG_SOFTWARE),
        configuration_url=coordinator.api.web_url,
    )


class SonnenEntity(CoordinatorEntity[SonnenCoordinator]):
    """Common base class."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: SonnenCoordinator, description: EntityDescription) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}_{description.key}"
        self._attr_device_info = build_device_info(coordinator)
