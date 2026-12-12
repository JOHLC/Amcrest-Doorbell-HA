"""Binary sensor platform for Amcrest Doorbell."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import AmcrestDoorbellDataUpdateCoordinator
from .const import DOMAIN
from .entity import AmcrestDoorbellDiagnosticEntity, AmcrestDoorbellStreamEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Amcrest Doorbell binary sensors."""
    runtime_data = hass.data[DOMAIN][entry.entry_id]
    coordinator = runtime_data.coordinator
    entities = [
        AmcrestDoorbellButtonBinarySensor(coordinator),
        AmcrestDoorbellMotionBinarySensor(coordinator),
        AmcrestDoorbellStreamBinarySensor(coordinator),
    ]
    if coordinator.device.model.upper() == "AD410":
        entities.append(InfraredActiveSensor(coordinator))
    async_add_entities(entities)


class InfraredActiveSensor(AmcrestDoorbellDiagnosticEntity, BinarySensorEntity):
    """Report the AD410 IR lamp status from the current settings poll."""

    _attr_translation_key = "infrared_active"
    _attr_entity_registry_enabled_default = False
    _attr_icon = "mdi:weather-night"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{self._device.serial_number}_infrared_active"

    @property
    def is_on(self) -> bool | None:
        return self.coordinator.data.get("infrared_light_enabled")


class AmcrestDoorbellStreamBinarySensor(BinarySensorEntity, RestoreEntity):
    """Report event stream health independently of settings polling."""

    _attr_entity_registry_enabled_default = False
    _attr_translation_key = "event_stream"
    _attr_has_entity_name = True
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_should_poll = False
    _unrecorded_attributes = frozenset({"last_heartbeat"})

    def __init__(self, coordinator: AmcrestDoorbellDataUpdateCoordinator) -> None:
        self.coordinator = coordinator
        serial = coordinator.device.serial_number
        self._attr_unique_id = f"{serial}_event_stream"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, serial)})

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        previous = await self.async_get_last_state()
        if previous:
            if self.coordinator.last_confirmed_ring is None:
                self.coordinator.last_confirmed_ring = previous.attributes.get("last_confirmed_ring")
            if self.coordinator.last_heartbeat is None:
                self.coordinator.last_heartbeat = previous.attributes.get("last_heartbeat")
        self.async_on_remove(async_dispatcher_connect(
            self.hass, self.coordinator.stream_health_signal, self.async_write_ha_state
        ))

    @property
    def is_on(self) -> bool:
        return self.coordinator.stream_connected

    @property
    def extra_state_attributes(self) -> dict[str, str | None]:
        return self.coordinator.stream_timestamps


class _StreamBinarySensor(AmcrestDoorbellStreamEntity, BinarySensorEntity):
    """Update on a relevant transition or a change in stream availability."""

    _topic: str

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        for topic in (self._topic, "connection"):
            self.async_on_remove(async_dispatcher_connect(
                self.hass, self.coordinator.signal(topic), self.async_write_ha_state
            ))

    @property
    def available(self) -> bool:
        return self.coordinator.stream_connected


class AmcrestDoorbellButtonBinarySensor(_StreamBinarySensor):
    """Represent the AD410 doorbell press event."""

    _attr_entity_registry_enabled_default = False
    _attr_name = "Doorbell pressed"
    _attr_translation_key = "doorbell_pressed"
    _attr_device_class = BinarySensorDeviceClass.OCCUPANCY
    _attr_icon = "mdi:doorbell-video"
    _topic = "doorbell_pressed"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.device.serial_number}_doorbell_pressed"

    @property
    def is_on(self) -> bool:
        """Return whether the doorbell was just pressed."""
        return self.coordinator.doorbell_pressed


class AmcrestDoorbellMotionBinarySensor(_StreamBinarySensor):
    """Represent AD410 motion events from the event stream."""

    _attr_name = "Motion event"
    _attr_translation_key = "motion_event"
    _attr_device_class = BinarySensorDeviceClass.MOTION
    _topic = "motion_detected"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.device.serial_number}_motion_event"

    @property
    def is_on(self) -> bool:
        """Return whether a motion event is active."""
        return self.coordinator.motion_detected
