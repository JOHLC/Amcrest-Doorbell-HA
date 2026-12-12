"""AD410 device controls."""

from homeassistant.components.button import ButtonDeviceClass, ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import AmcrestDoorbellEntity


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id].coordinator
    if coordinator.device.model.upper() == "AD410":
        async_add_entities([AmcrestDoorbellRestartButton(coordinator)])


class AmcrestDoorbellRestartButton(AmcrestDoorbellEntity, ButtonEntity):
    """Restart the camera when explicitly pressed."""

    _attr_device_class = ButtonDeviceClass.RESTART
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "restart_doorbell"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.device.serial_number}_restart_doorbell"

    async def async_press(self) -> None:
        await self.coordinator.client.async_reboot()
