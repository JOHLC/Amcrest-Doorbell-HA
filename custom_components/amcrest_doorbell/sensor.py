"""Diagnostic sensors for device-reported settings and storage."""

from datetime import timedelta
import logging

from homeassistant.helpers.update_coordinator import CoordinatorEntity, DataUpdateCoordinator
from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory, UnitOfInformation
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import AmcrestDoorbellDiagnosticEntity, AmcrestDoorbellSettingEntity


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id].coordinator
    sensors = []
    if coordinator.device.model.upper() == "AD410":
        sensors.extend(AmcrestDoorbellStorageSensor(coordinator, key) for key in ("sd_card_used", "sd_card_available"))
        sensors.append(AmcrestDoorbellStatusSensor(coordinator, "video_resolution"))
        sensors.append(AmcrestDoorbellFrameRateSensor(coordinator, "frame_rate"))
        sensors.append(AmcrestDoorbellMACSensor(coordinator))
        sensors.append(ScheduleSensor(coordinator, "schedule_periods"))
    async_add_entities(sensors)
    if coordinator.device.model.upper() == "AD410":
        wifi = DataUpdateCoordinator(
            hass, logging.getLogger(__name__), name="AD410 wireless signal",
            update_method=coordinator.client.async_wifi_signal, update_interval=timedelta(minutes=30),
            always_update=False, config_entry=entry,
        )

        async_add_entities([WirelessSignalSensor(wifi, coordinator.device.serial_number)])


class WirelessSignalSensor(CoordinatorEntity, SensorEntity):
    """Read the connected access point on a separate, low-frequency schedule."""

    _attr_has_entity_name = True
    _attr_translation_key = "wireless_signal"
    _attr_device_class = SensorDeviceClass.SIGNAL_STRENGTH
    _attr_native_unit_of_measurement = "dBm"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator, serial):
        super().__init__(coordinator)
        self._attr_unique_id = f"{serial}_wireless_signal"
        self._attr_device_info = {"identifiers": {(DOMAIN, serial)}}

    @property
    def native_value(self):
        return self.coordinator.data

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        task = self.coordinator.config_entry.async_create_background_task(
            self.hass, self.coordinator.async_refresh(), "AD410 initial Wi-Fi scan"
        )
        self.async_on_remove(task.cancel)


class AmcrestDoorbellMACSensor(AmcrestDoorbellDiagnosticEntity, SensorEntity):
    """Report the wireless interface address independently of network integrations."""

    _attr_entity_registry_enabled_default = False
    _attr_translation_key = "wireless_mac"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{self._device.serial_number}_wireless_mac"
        self._attr_native_value = self._device.wireless_mac


class AmcrestDoorbellStatusSensor(AmcrestDoorbellSettingEntity, SensorEntity):
    """Display the device's current configuration."""

    _attr_entity_registry_enabled_default = False

    _attr_entity_category = EntityCategory.DIAGNOSTIC


class ScheduleSensor(AmcrestDoorbellStatusSensor):
    """Display the saved schedule with daily windows available as attributes."""

    @property
    def native_value(self) -> str | None:
        days = self.coordinator.data.get(self._key)
        if days is None:
            return None
        windows = list(days.values())
        if all(row == windows[0] for row in windows):
            return ", ".join(windows[0]) or "No active periods"
        return "Varies by day"

    @property
    def extra_state_attributes(self):
        return self.coordinator.data.get(self._key) or {}


class AmcrestDoorbellStorageSensor(AmcrestDoorbellStatusSensor):
    """Report the mounted SD card's usage in GiB."""

    _attr_entity_registry_enabled_default = True
    _attr_device_class = SensorDeviceClass.DATA_SIZE
    _attr_native_unit_of_measurement = UnitOfInformation.GIBIBYTES
    _attr_suggested_display_precision = 2


class AmcrestDoorbellFrameRateSensor(AmcrestDoorbellStatusSensor):
    """Report frames per second configured for the main stream."""

    _attr_native_unit_of_measurement = "fps"
