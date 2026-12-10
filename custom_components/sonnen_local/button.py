"""Buttons for the sonnenBatterie integration."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from homeassistant.components.button import ButtonEntity, ButtonEntityDescription
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import MODE_AUTOMATIC
from .coordinator import SonnenConfigEntry, SonnenCoordinator
from .entity import SonnenEntity


@dataclass(frozen=True, kw_only=True)
class SonnenButtonDescription(ButtonEntityDescription):
    """Describes a sonnen button."""

    press_fn: Callable[[SonnenCoordinator], Awaitable[None]]


async def _resume_automatic(c: SonnenCoordinator) -> None:
    await c.async_stop()
    await c.async_set_operating_mode(MODE_AUTOMATIC)


BUTTONS: tuple[SonnenButtonDescription, ...] = (
    SonnenButtonDescription(
        key="stop_manual",
        translation_key="stop_manual",
        press_fn=lambda c: c.async_stop(),
    ),
    SonnenButtonDescription(
        key="resume_automatic",
        translation_key="resume_automatic",
        press_fn=_resume_automatic,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SonnenConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up buttons."""
    async_add_entities(SonnenButton(entry.runtime_data, d) for d in BUTTONS)


class SonnenButton(SonnenEntity, ButtonEntity):
    """Button entity."""

    entity_description: SonnenButtonDescription

    async def async_press(self) -> None:
        await self.entity_description.press_fn(self.coordinator)
