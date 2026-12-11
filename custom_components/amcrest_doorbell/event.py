"""Event platform for Amcrest Doorbell."""

from __future__ import annotations

from typing import Any

from homeassistant.components.event import EventDeviceClass, EventEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import AmcrestDoorbellEntity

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


class AmcrestDoorbellRingEvent(AmcrestDoorbellEntity, EventEntity):
    """Represent doorbell ring presses as a Home Assistant event entity."""

    _attr_name = "Doorbell"
    _attr_translation_key = "doorbell"
    _attr_device_class = EventDeviceClass.DOORBELL
    _attr_event_types = [DOORBELL_RING_EVENT_TYPE]
    _last_seen_event_id: int

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{self._device.serial_number}_doorbell"
        self._last_seen_event_id = 0

    async def async_added_to_hass(self) -> None:
        """Handle entity added to Home Assistant."""
        await super().async_added_to_hass()
        await EventEntity.async_added_to_hass(self)
        self._last_seen_event_id = int(self.coordinator.data.get("doorbell_event_id", 0))

    @callback
    def _handle_coordinator_update(self) -> None:
        """Trigger a ring event when the coordinator observes a doorbell press."""
        event_id = int(self.coordinator.data.get("doorbell_event_id", 0))
        if event_id > self._last_seen_event_id:
            self._last_seen_event_id = event_id
            self._trigger_event(DOORBELL_RING_EVENT_TYPE, self._event_data)

        super()._handle_coordinator_update()

    @property
    def _event_data(self) -> dict[str, Any]:
        """Return extra event payload for the most recent doorbell press."""
        last_event = self.coordinator.data.get("last_event")
        if not isinstance(last_event, dict):
            return {}
        return {
            key: value
            for key, value in last_event.items()
            if key in {"code", "action", "timestamp"} and value is not None
        }