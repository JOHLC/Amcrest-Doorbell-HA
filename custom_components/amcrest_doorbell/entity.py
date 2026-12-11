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
