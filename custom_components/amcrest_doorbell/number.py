"""Number platform for Amcrest Doorbell."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, VOLUME_FIELDS
from .entity import AmcrestDoorbellEntity, AmcrestDoorbellSettingEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Amcrest Doorbell number entities."""
    coordinator = hass.data[DOMAIN][entry.entry_id].coordinator
    controls = [AmcrestDoorbellVolumeNumber(coordinator, key) for key in VOLUME_FIELDS if key in coordinator.data]
    if coordinator.device.model.upper() == "AD410":
        controls.append(AmcrestDoorbellMotionSensitivity(coordinator, "motion_sensitivity"))
    async_add_entities([*controls, AmcrestDoorbellMicrophoneVolume(coordinator)])


class AmcrestDoorbellMotionSensitivity(AmcrestDoorbellSettingEntity, NumberEntity):
    """Select one of the five app-calibrated motion levels."""

    _attr_native_min_value = 1
    _attr_native_max_value = 5
    _attr_native_step = 1
    _attr_mode = NumberMode.SLIDER

    async def async_set_native_value(self, value: float) -> None:
        if not float(value).is_integer():
            raise ValueError("Motion sensitivity must be a whole number")
        await self.coordinator.async_set_setting(self._key, int(value))


class _VolumeNumber(NumberEntity):
    """Percentage slider used by AD410 volume controls."""

    _attr_native_min_value = 0
    _attr_native_max_value = 100
    _attr_native_step = 1
    _attr_mode = NumberMode.SLIDER
    _attr_native_unit_of_measurement = PERCENTAGE


class AmcrestDoorbellVolumeNumber(AmcrestDoorbellSettingEntity, _VolumeNumber):
    """Set the named setting used by the corresponding read-only sensor."""

    _attr_icon = "mdi:volume-high"

    async def async_set_native_value(self, value: float) -> None:
        await self.coordinator.async_set_setting(self._key, int(value))


class AmcrestDoorbellMicrophoneVolume(AmcrestDoorbellEntity, _VolumeNumber):
    """Represent the AD410 microphone input volume."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_name = "Microphone input volume"
    _attr_translation_key = "microphone_volume"
    _attr_icon = "mdi:microphone"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{self._device.serial_number}_microphone_volume"

    @property
    def native_value(self) -> float:
        return float(self.coordinator.data.get("microphone_volume", 0))

    async def async_set_native_value(self, value: float) -> None:
        """Set the microphone input volume."""
        await self.coordinator.client.async_set_audio_input_volume(int(value))
        await self.coordinator.async_request_refresh()
