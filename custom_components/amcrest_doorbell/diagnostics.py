"""Diagnostics support for Amcrest Doorbell."""

from __future__ import annotations

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import DOMAIN, REDACTED_DIAGNOSTICS_KEYS


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: ConfigEntry) -> dict:
    """Return diagnostics for a config entry."""
    runtime_data = hass.data[DOMAIN][entry.entry_id]
    return {
        "entry": async_redact_data(dict(entry.data), REDACTED_DIAGNOSTICS_KEYS),
        "device": async_redact_data(runtime_data.device.as_dict(), REDACTED_DIAGNOSTICS_KEYS),
        "coordinator": {
            **runtime_data.coordinator.data,
            "last_event": runtime_data.coordinator.last_event,
            "motion_detected": runtime_data.coordinator.motion_detected,
            "doorbell_pressed": runtime_data.coordinator.doorbell_pressed,
        },
        "event_stream": {
            "connected": runtime_data.coordinator.stream_connected,
            **runtime_data.coordinator.stream_timestamps,
        },
    }
