"""Base entity for Amcrest Doorbell."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity, EntityCategory
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN


class AmcrestDoorbellEntity(CoordinatorEntity):
    """Base entity for Amcrest Doorbell entities."""

    _attr_has_entity_name = True

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator)
        self._device = coordinator.device

    @property
    def device_info(self) -> dict:
        """Return device registry information."""
        return {
            "identifiers": {(DOMAIN, self._device.serial_number)},
            "name": self._device.name,
            "manufacturer": self._device.manufacturer,
            "model": self._device.model,
            "serial_number": self._device.serial_number,
            "sw_version": self._device.sw_version,
            "hw_version": self._device.hw_version,
            "configuration_url": f"http://{self._device.host}:{self._device.port}",
        }


class AmcrestDoorbellStreamEntity(Entity):
    """A local push entity independent of settings polling."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, coordinator) -> None:
        self.coordinator = coordinator
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, coordinator.device.serial_number)})


class AmcrestDoorbellDiagnosticEntity(AmcrestDoorbellEntity):
    """Base class for diagnostic-style entities."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC


class AmcrestDoorbellSettingEntity(AmcrestDoorbellEntity):
    """Expose a setting from the latest device read."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator, key: str) -> None:
        super().__init__(coordinator)
        self._key = key
        self._attr_unique_id = f"{self._device.serial_number}_{key}"
        self._attr_translation_key = key

    @property
    def available(self) -> bool:
        return super().available and self._key in self.coordinator.data

    @property
    def native_value(self) -> int | float | str | None:
        return self.coordinator.data.get(self._key)
