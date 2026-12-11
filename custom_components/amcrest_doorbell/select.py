"""Configuration selectors for verified AD410 app settings."""

from homeassistant.components.select import SelectEntity

from .const import DOMAIN
from .entity import AmcrestDoorbellSettingEntity
from .settings import HUMAN_LEVELS, NIGHT_MODES, TONE_FILES, VIDEO_PRESETS


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id].coordinator
    if coordinator.device.model.upper() == "AD410":
        async_add_entities([
            DoorbellSelect(coordinator, "human_sensitivity", HUMAN_LEVELS),
            DoorbellSelect(coordinator, "doorbell_tone", TONE_FILES),
            DoorbellSelect(coordinator, "video_preset", VIDEO_PRESETS),
            DoorbellSelect(coordinator, "night_vision_mode", NIGHT_MODES),
        ])


class DoorbellSelect(AmcrestDoorbellSettingEntity, SelectEntity):
    """Apply a known option and show the configuration read back from the unit."""

    def __init__(self, coordinator, key, options) -> None:
        super().__init__(coordinator, key)
        self._attr_options = list(options)

    @property
    def current_option(self) -> str | None:
        return self.coordinator.data.get(self._key)

    async def async_select_option(self, option: str) -> None:
        await self.coordinator.async_set_setting(self._key, option)
