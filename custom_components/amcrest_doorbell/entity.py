"""Base entity for Amcrest Doorbell."""

from __future__ import annotations

from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import ATTR_EVENT_ACTION, ATTR_EVENT_CODE, DOMAIN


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

    @property
    def extra_state_attributes(self) -> dict:
        """Return common diagnostic attributes for entities."""
        attributes: dict[str, object] = {}
        last_event = self.coordinator.data.get("last_event")
        if isinstance(last_event, dict):
            if last_event.get("code") is not None:
                attributes[ATTR_EVENT_CODE] = last_event["code"]
            if last_event.get("action") is not None:
                attributes[ATTR_EVENT_ACTION] = last_event["action"]
        return attributes


class AmcrestDoorbellDiagnosticEntity(AmcrestDoorbellEntity):
    """Base class for diagnostic-style entities."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC