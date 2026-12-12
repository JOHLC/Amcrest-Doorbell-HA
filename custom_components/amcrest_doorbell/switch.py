"""Switch platform for Amcrest Doorbell."""

from __future__ import annotations

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import AmcrestDoorbellEntity, AmcrestDoorbellSettingEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Amcrest Doorbell switch entities."""
    runtime_data = hass.data[DOMAIN][entry.entry_id]
    coordinator = runtime_data.coordinator
    entities = [AmcrestDoorbellMotionDetectionSwitch(coordinator), AmcrestDoorbellLogoOverlaySwitch(coordinator)]
    if coordinator.device.model.upper() == "AD410":
        keys = (
            "record_audio", "human_detection", "dst_enabled", "wdr_enabled",
            "deterrence_on_motion", "night_light_schedule",
        )
        keys += tuple(key for key in ("timestamp_overlay", "camera_name_overlay") if key in coordinator.data)
        entities.extend(AmcrestDoorbellSettingSwitch(coordinator, key) for key in keys)
    async_add_entities(entities)


class AmcrestDoorbellSettingSwitch(AmcrestDoorbellSettingEntity, SwitchEntity):
    """Expose a boolean confirmed by a configuration read after each write."""

    def __init__(self, coordinator, key: str) -> None:
        super().__init__(coordinator, key)
        if key in {"dst_enabled", "timestamp_overlay", "camera_name_overlay"}:
            self._attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def is_on(self) -> bool | None:
        return self.coordinator.data.get(self._key)

    async def async_turn_on(self, **kwargs) -> None:
        await self.coordinator.async_set_setting(self._key, True)

    async def async_turn_off(self, **kwargs) -> None:
        await self.coordinator.async_set_setting(self._key, False)


class AmcrestDoorbellMotionDetectionSwitch(AmcrestDoorbellEntity, SwitchEntity):
    """Control AD410 motion detection."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_name = "Motion detection"
    _attr_translation_key = "motion_detection"
    _attr_icon = "mdi:motion-sensor"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{self._device.serial_number}_motion_detection"

    @property
    def is_on(self) -> bool:
        """Return whether motion detection is enabled."""
        return self.coordinator.data.get("motion_detection_enabled", False)

    async def async_turn_on(self, **kwargs) -> None:
        """Enable motion detection."""
        await self.coordinator.client.async_set_motion_detection_enabled(True)
        await self.coordinator.async_request_refresh()

    async def async_turn_off(self, **kwargs) -> None:
        """Disable motion detection."""
        await self.coordinator.client.async_set_motion_detection_enabled(False)
        await self.coordinator.async_request_refresh()


class AmcrestDoorbellLogoOverlaySwitch(AmcrestDoorbellEntity, SwitchEntity):
    """Control the AD410 logo overlay."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_name = "Logo overlay"
    _attr_translation_key = "logo_overlay"
    _attr_icon = "mdi:card-text-outline"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{self._device.serial_number}_logo_overlay"

    @property
    def is_on(self) -> bool:
        """Return whether the logo overlay is enabled."""
        return self.coordinator.data.get("logo_overlay_enabled", False)

    async def async_turn_on(self, **kwargs) -> None:
        """Enable the logo overlay."""
        await self.coordinator.client.async_set_logo_overlay_enabled(True)
        await self.coordinator.async_request_refresh()

    async def async_turn_off(self, **kwargs) -> None:
        """Disable the logo overlay."""
        await self.coordinator.client.async_set_logo_overlay_enabled(False)
        await self.coordinator.async_request_refresh()
