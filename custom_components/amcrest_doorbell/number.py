"""Number platform for Amcrest Doorbell."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import AmcrestDoorbellEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Amcrest Doorbell number entities."""
    runtime_data = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [
            AmcrestDoorbellSpeakerVolume1(runtime_data.coordinator),
            AmcrestDoorbellSpeakerVolume2(runtime_data.coordinator),
            AmcrestDoorbellMicrophoneVolume(runtime_data.coordinator),
        ]
    )


class _AmcrestDoorbellVolumeNumber(AmcrestDoorbellEntity, NumberEntity):
    """Base class for AD410 volume numbers."""

    _attr_native_min_value = 0
    _attr_native_max_value = 100
    _attr_native_step = 1
    _attr_mode = NumberMode.SLIDER
    _attr_native_unit_of_measurement = PERCENTAGE

    _data_key: str

    @property
    def native_value(self) -> float:
        """Return the current volume."""
        return float(self.coordinator.data.get(self._data_key, 0))


class AmcrestDoorbellSpeakerVolume1(_AmcrestDoorbellVolumeNumber):
    """Represent the first AD410 speaker output volume."""

    _attr_name = "Speaker volume 1"
    _attr_translation_key = "speaker_volume_1"
    _attr_icon = "mdi:volume-high"
    _data_key = "speaker_volume_1"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{self._device.serial_number}_speaker_volume_1"

    async def async_set_native_value(self, value: float) -> None:
        """Set the first speaker output volume."""
        await self.coordinator.client.async_set_audio_output_volume(0, int(value))
        await self.coordinator.async_request_refresh()


class AmcrestDoorbellSpeakerVolume2(_AmcrestDoorbellVolumeNumber):
    """Represent the second AD410 speaker output volume."""

    _attr_name = "Speaker volume 2"
    _attr_translation_key = "speaker_volume_2"
    _attr_icon = "mdi:volume-high"
    _data_key = "speaker_volume_2"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{self._device.serial_number}_speaker_volume_2"

    async def async_set_native_value(self, value: float) -> None:
        """Set the second speaker output volume."""
        await self.coordinator.client.async_set_audio_output_volume(1, int(value))
        await self.coordinator.async_request_refresh()


class AmcrestDoorbellMicrophoneVolume(_AmcrestDoorbellVolumeNumber):
    """Represent the AD410 microphone input volume."""

    _attr_name = "Microphone volume"
    _attr_translation_key = "microphone_volume"
    _attr_icon = "mdi:microphone"
    _data_key = "microphone_volume"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{self._device.serial_number}_microphone_volume"

    async def async_set_native_value(self, value: float) -> None:
        """Set the microphone input volume."""
        await self.coordinator.client.async_set_audio_input_volume(int(value))
        await self.coordinator.async_request_refresh()