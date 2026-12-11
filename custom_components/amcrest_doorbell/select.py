"""AD410 human detection sensitivity."""

from homeassistant.components.select import SelectEntity

from .const import DOMAIN
from .entity import AmcrestDoorbellSettingEntity
from .settings import HUMAN_LEVELS


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id].coordinator
    if coordinator.device.model.upper() == "AD410":
        async_add_entities([HumanSensitivitySelect(coordinator, "human_sensitivity")])


class HumanSensitivitySelect(AmcrestDoorbellSettingEntity, SelectEntity):
    """Select the calibrated sensitivity of the human-only region rule."""

    _attr_options = list(HUMAN_LEVELS)

    @property
    def current_option(self) -> str | None:
        return self.coordinator.data.get(self._key)

    async def async_select_option(self, option: str) -> None:
        await self.coordinator.async_set_setting(self._key, option)
