"""Light platform for Amcrest Doorbell."""

from __future__ import annotations

from homeassistant.components.light import ATTR_BRIGHTNESS, ATTR_EFFECT, ColorMode, LightEntity, LightEntityFeature
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import AmcrestDoorbellEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Amcrest Doorbell light entities."""
    runtime_data = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [
            AmcrestDoorbellRingLight(runtime_data.coordinator),
            AmcrestDoorbellInfraredLight(runtime_data.coordinator),
            AmcrestDoorbellWhiteLight(runtime_data.coordinator),
        ]
    )


class AmcrestDoorbellRingLight(AmcrestDoorbellEntity, LightEntity):
    """Represent the AD410 ring light."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_name = "Doorbell button light"
    _attr_translation_key = "ring_light"
    _attr_color_mode = ColorMode.ONOFF
    _attr_supported_color_modes = {ColorMode.ONOFF}
    _attr_icon = "mdi:bell-ring-outline"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{self._device.serial_number}_ring_light"

    @property
    def is_on(self) -> bool:
        """Return whether the ring light is enabled."""
        return self.coordinator.data.get("ring_light_enabled", False)

    async def async_turn_on(self, **kwargs) -> None:
        """Enable the ring light."""
        await self.coordinator.client.async_set_ring_light_enabled(True)
        await self.coordinator.async_request_refresh()

    async def async_turn_off(self, **kwargs) -> None:
        """Disable the ring light."""
        await self.coordinator.client.async_set_ring_light_enabled(False)
        await self.coordinator.async_request_refresh()


class _AmcrestDoorbellLightingV2Base(AmcrestDoorbellEntity, LightEntity):
    """Base class for Lighting_V2-backed lights."""

    _attr_color_mode = ColorMode.BRIGHTNESS
    _attr_supported_color_modes = {ColorMode.BRIGHTNESS}

    _data_key_enabled: str
    _data_key_brightness: str
    _light_index: int
    _on_mode: str

    @property
    def is_on(self) -> bool | None:
        """Return the power state from the latest light readback."""
        return self.coordinator.data.get(self._data_key_enabled)

    @property
    def brightness(self) -> int | None:
        """Return brightness in Home Assistant scale."""
        raw_brightness = self.coordinator.data.get(self._data_key_brightness)
        if raw_brightness is None:
            return None
        return int((int(raw_brightness) / 100) * 255)

    async def async_turn_on(self, **kwargs) -> None:
        """Turn on the light."""
        hass_brightness = kwargs.get(ATTR_BRIGHTNESS)
        brightness = 100 if hass_brightness is None else int((hass_brightness / 255) * 100)
        await self.coordinator.client.async_set_lighting_v2_mode(self._light_index, self._on_mode, brightness)
        await self.coordinator.async_request_refresh()

    async def async_turn_off(self, **kwargs) -> None:
        """Turn off the light."""
        await self.coordinator.client.async_set_lighting_v2_mode(self._light_index, "Off")
        await self.coordinator.async_request_refresh()


class AmcrestDoorbellInfraredLight(_AmcrestDoorbellLightingV2Base):
    """Represent the AD410 infrared light control from Lighting_V2."""

    _attr_name = "Infrared light"
    _attr_translation_key = "infrared_light"
    _attr_icon = "mdi:weather-night"
    _data_key_enabled = "infrared_light_enabled"
    _data_key_brightness = "infrared_light_brightness"
    _light_index = 0
    _on_mode = "Manual"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{self._device.serial_number}_infrared_light"
        if self._device.model.upper() == "AD410":
            self._attr_supported_color_modes = {ColorMode.ONOFF}
            self._attr_color_mode = ColorMode.ONOFF

    @property
    def brightness(self) -> int | None:
        return None if self._device.model.upper() == "AD410" else super().brightness

    async def async_turn_on(self, **kwargs) -> None:
        if self._device.model.upper() != "AD410":
            await super().async_turn_on(**kwargs)
            return
        await self.coordinator.async_set_setting("night_vision_mode", "on")

    async def async_turn_off(self, **kwargs) -> None:
        if self._device.model.upper() != "AD410":
            await super().async_turn_off(**kwargs)
            return
        await self.coordinator.async_set_setting("night_vision_mode", "off")


class AmcrestDoorbellWhiteLight(_AmcrestDoorbellLightingV2Base):
    """Represent the AD410 white light control from Lighting_V2."""

    _attr_name = "Floodlight"
    _attr_translation_key = "white_light"
    _attr_icon = "mdi:lightbulb-spot"
    _data_key_enabled = "white_light_enabled"
    _data_key_brightness = "white_light_brightness"
    _light_index = 1
    _on_mode = "ForceOn"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{self._device.serial_number}_white_light"
        if self._device.model.upper() == "AD410":
            self._attr_supported_features = LightEntityFeature.EFFECT
            self._attr_effect_list = ["Steady", "Strobe"]

    @property
    def effect(self) -> str | None:
        if self._device.model.upper() == "AD410":
            return {"steady": "Steady", "strobe": "Strobe"}.get(self.coordinator.data.get("white_light_mode"))
        return None

    async def async_turn_on(self, **kwargs) -> None:
        if self._device.model.upper() != "AD410":
            await super().async_turn_on(**kwargs)
            return
        level = kwargs.get(ATTR_BRIGHTNESS)
        effect = kwargs.get(ATTR_EFFECT, self.effect if level is not None and self.effect else "Steady")
        if effect not in self._attr_effect_list:
            raise ValueError(f"Unsupported white light effect: {effect}")
        await self.coordinator.async_set_setting(
            "white_light_mode", effect.lower(), brightness=None if level is None else round(level * 100 / 255)
        )

    async def async_turn_off(self, **kwargs) -> None:
        if self._device.model.upper() != "AD410":
            await super().async_turn_off(**kwargs)
            return
        await self.coordinator.async_set_setting("white_light_mode", "off")
