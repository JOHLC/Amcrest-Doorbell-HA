"""Event platform for Amcrest Doorbell."""

from __future__ import annotations

from typing import Any

from homeassistant.components.event import EventDeviceClass, EventEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import AmcrestDoorbellStreamEntity

try:
    from homeassistant.components.event import DoorbellEventType

    DOORBELL_RING_EVENT_TYPE = DoorbellEventType.RING
except ImportError:
    DOORBELL_RING_EVENT_TYPE = "ring"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Amcrest Doorbell event entities."""
    runtime_data = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([AmcrestDoorbellRingEvent(runtime_data.coordinator)])


class AmcrestDoorbellRingEvent(AmcrestDoorbellStreamEntity, EventEntity):
    """Represent doorbell ring presses as a Home Assistant event entity."""

    _attr_name = "Doorbell"
    _attr_translation_key = "doorbell"
    _attr_device_class = EventDeviceClass.DOORBELL
    _attr_event_types = [DOORBELL_RING_EVENT_TYPE]

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.device.serial_number}_doorbell"

    async def async_added_to_hass(self) -> None:
        """Handle entity added to Home Assistant."""
        await super().async_added_to_hass()
        self.async_on_remove(async_dispatcher_connect(
            self.hass, self.coordinator.signal("ring"), self._handle_ring
        ))

    @callback
    def _handle_ring(self, attributes: dict[str, Any]) -> None:
        """Publish one event for each accepted call invitation."""
        self._trigger_event(DOORBELL_RING_EVENT_TYPE, attributes)
        self.async_write_ha_state()
