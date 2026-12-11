"""Read-only AD410 volume settings."""

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, VOLUME_FIELDS
from .entity import AmcrestDoorbellVolumeEntity


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id].coordinator
    async_add_entities(AmcrestDoorbellVolumeSensor(coordinator, key) for key in VOLUME_FIELDS if key in coordinator.data)


class AmcrestDoorbellVolumeSensor(AmcrestDoorbellVolumeEntity, SensorEntity):
    """Report a named volume percentage read from the doorbell."""

    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_icon = "mdi:volume-high"
