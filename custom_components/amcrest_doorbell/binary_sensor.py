"""Binary sensor platform for Amcrest Doorbell."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import AmcrestDoorbellEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Amcrest Doorbell binary sensors."""
    runtime_data = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [
            AmcrestDoorbellButtonBinarySensor(runtime_data.coordinator),
            AmcrestDoorbellMotionBinarySensor(runtime_data.coordinator),
        ]
    )


class AmcrestDoorbellButtonBinarySensor(AmcrestDoorbellEntity, BinarySensorEntity):
    """Represent the AD410 doorbell press event."""

    _attr_name = "Doorbell pressed"
    _attr_translation_key = "doorbell_pressed"
    _attr_device_class = BinarySensorDeviceClass.OCCUPANCY
    _attr_icon = "mdi:doorbell-video"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{self._device.serial_number}_doorbell_pressed"

    @property
    def is_on(self) -> bool:
        """Return whether the doorbell was just pressed."""
        return self.coordinator.data.get("doorbell_pressed", False)


class AmcrestDoorbellMotionBinarySensor(AmcrestDoorbellEntity, BinarySensorEntity):
    """Represent AD410 motion events from the event stream."""

    _attr_name = "Motion event"
    _attr_translation_key = "motion_event"
    _attr_device_class = BinarySensorDeviceClass.MOTION

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{self._device.serial_number}_motion_event"

    @property
    def is_on(self) -> bool:
        """Return whether a motion event is active."""
        return self.coordinator.data.get("motion_detected", False)