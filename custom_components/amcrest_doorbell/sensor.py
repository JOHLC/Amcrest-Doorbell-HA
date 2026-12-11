"""Diagnostic sensors for device-reported settings and storage."""

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory, PERCENTAGE, UnitOfInformation
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, VOLUME_FIELDS
from .entity import AmcrestDoorbellDiagnosticEntity, AmcrestDoorbellSettingEntity


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id].coordinator
    sensors = [AmcrestDoorbellVolumeSensor(coordinator, key) for key in VOLUME_FIELDS if key in coordinator.data]
    if coordinator.device.model.upper() == "AD410":
        sensors.extend(AmcrestDoorbellStorageSensor(coordinator, key) for key in ("sd_card_used", "sd_card_available"))
        sensors.extend(AmcrestDoorbellStatusSensor(coordinator, key) for key in
                       ("doorbell_tone", "video_resolution", "night_vision_mode", "backlight_mode"))
        sensors.append(AmcrestDoorbellFrameRateSensor(coordinator, "frame_rate"))
        sensors.append(AmcrestDoorbellMACSensor(coordinator))
    async_add_entities(sensors)


class AmcrestDoorbellMACSensor(AmcrestDoorbellDiagnosticEntity, SensorEntity):
    """Report the wireless interface address independently of network integrations."""

    _attr_translation_key = "wireless_mac"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{self._device.serial_number}_wireless_mac"
        self._attr_native_value = self._device.wireless_mac


class AmcrestDoorbellStatusSensor(AmcrestDoorbellSettingEntity, SensorEntity):
    """Display the device's current configuration."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC


class AmcrestDoorbellStorageSensor(AmcrestDoorbellStatusSensor):
    """Report the mounted SD card's usage in GiB."""

    _attr_device_class = SensorDeviceClass.DATA_SIZE
    _attr_native_unit_of_measurement = UnitOfInformation.GIBIBYTES
    _attr_suggested_display_precision = 2


class AmcrestDoorbellFrameRateSensor(AmcrestDoorbellStatusSensor):
    """Report frames per second configured for the main stream."""

    _attr_native_unit_of_measurement = "fps"


class AmcrestDoorbellVolumeSensor(AmcrestDoorbellSettingEntity, SensorEntity):
    """Report a named volume percentage read from the doorbell."""

    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_icon = "mdi:volume-high"
