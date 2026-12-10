"""Operating mode select for the sonnenBatterie integration."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity, SelectEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN, OPERATING_MODE_VALUES, OPERATING_MODES, SELECTABLE_OPERATING_MODES
from .coordinator import SonnenConfigEntry
from .entity import SonnenEntity

OPERATING_MODE = SelectEntityDescription(
    key="operating_mode",
    translation_key="operating_mode",
    entity_category=EntityCategory.CONFIG,
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SonnenConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the select entity."""
    async_add_entities([SonnenOperatingModeSelect(entry.runtime_data, OPERATING_MODE)])


class SonnenOperatingModeSelect(SonnenEntity, SelectEntity):
    """EM_OperatingMode: manual, automatic (self-consumption), time-of-use, ..."""

    @property
    def current_option(self) -> str | None:
        mode = self.coordinator.operating_mode
        if mode is None:
            return None
        return OPERATING_MODES.get(mode)

    @property
    def options(self) -> list[str]:
        options = list(SELECTABLE_OPERATING_MODES)
        # show modes set by the installer/VPP too, but only while active
        if (current := self.current_option) and current not in options:
            options.append(current)
        return options

    async def async_select_option(self, option: str) -> None:
        if option not in SELECTABLE_OPERATING_MODES:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="mode_not_selectable",
                translation_placeholders={"mode": option},
            )
        await self.coordinator.async_set_operating_mode(OPERATING_MODE_VALUES[option])
