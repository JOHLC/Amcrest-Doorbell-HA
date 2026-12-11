"""The Amcrest Doorbell integration."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime
import logging
import time
from typing import Any

from aiohttp import ClientSession, TCPConnector
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_PORT, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .client import (
    SSL_CONTEXT,
    AmcrestDoorbellAuthError,
    AmcrestDoorbellClient,
    AmcrestDoorbellConnectionError,
    AmcrestDoorbellDevice,
)
from .const import (
    DOORBELL_EVENT_RESET_SECONDS,
    DOMAIN,
    EVENT_CODE_DOORBELL,
    EVENT_CODE_MOTION,
    MOTION_EVENT_RESET_SECONDS,
    NAME,
    PLATFORMS,
    UPDATE_INTERVAL,
)
from .event_stream import is_ring_invite, parse_event_message

_LOGGER = logging.getLogger(__name__)


@dataclass(slots=True)
class AmcrestDoorbellRuntimeData:
    """Runtime state for a single config entry."""

    client: AmcrestDoorbellClient
    device: AmcrestDoorbellDevice
    session: ClientSession
    coordinator: "AmcrestDoorbellDataUpdateCoordinator"


class AmcrestDoorbellDataUpdateCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Coordinate state updates for the Amcrest Doorbell entities."""

    def __init__(self, hass: HomeAssistant, client: AmcrestDoorbellClient, device: AmcrestDoorbellDevice) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_{device.serial_number}",
            update_interval=UPDATE_INTERVAL,
        )
        self.client = client
        self.device = device
        self._event_listener_task: asyncio.Task | None = None
        self.stream_health_signal = f"{DOMAIN}_{device.serial_number}_stream_health"
        self.stream_connected = False
        self.last_heartbeat: str | None = None
        self.last_confirmed_ring: str | None = None
        self._next_heartbeat_update = 0.0
        self._doorbell_reset_handle: asyncio.TimerHandle | None = None
        self._motion_reset_handle: asyncio.TimerHandle | None = None

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            lighting_v2 = await self.client.async_get_lighting_v2()
            audio_output_volumes = await self.client.async_get_audio_output_volumes()
            audio_input_volume = await self.client.async_get_audio_input_volume()
            return {
                "motion_detection_enabled": await self.client.async_get_motion_detection_enabled(),
                "ring_light_enabled": await self.client.async_get_ring_light_enabled(),
                "logo_overlay_enabled": await self.client.async_get_logo_overlay_enabled(),
                "infrared_light_enabled": self._lighting_is_on(lighting_v2, 0),
                "infrared_light_brightness": self._lighting_brightness(lighting_v2, 0),
                "white_light_enabled": self._lighting_is_on(lighting_v2, 1),
                "white_light_brightness": self._lighting_brightness(lighting_v2, 1),
                "speaker_volume_1": audio_output_volumes[0],
                "speaker_volume_2": audio_output_volumes[1],
                "microphone_volume": audio_input_volume,
                "motion_detected": self.data.get("motion_detected", False) if self.data else False,
                "doorbell_pressed": self.data.get("doorbell_pressed", False) if self.data else False,
                "doorbell_event_id": self.data.get("doorbell_event_id", 0) if self.data else 0,
                "last_event": self.data.get("last_event") if self.data else None,
            }
        except AmcrestDoorbellAuthError as err:
            raise ConfigEntryAuthFailed from err
        except AmcrestDoorbellConnectionError as err:
            raise UpdateFailed(f"Error communicating with doorbell: {err}") from err

    async def async_start(self) -> None:
        """Start the event listener task."""
        if self._event_listener_task is None:
            self._event_listener_task = asyncio.create_task(self._async_event_listener())

    async def async_stop(self) -> None:
        """Stop the event listener task and clear timers."""
        if self._doorbell_reset_handle is not None:
            self._doorbell_reset_handle.cancel()
            self._doorbell_reset_handle = None
        if self._motion_reset_handle is not None:
            self._motion_reset_handle.cancel()
            self._motion_reset_handle = None
        if self._event_listener_task is not None:
            self._event_listener_task.cancel()
            try:
                await self._event_listener_task
            except asyncio.CancelledError:
                pass
            self._event_listener_task = None

    async def _async_event_listener(self) -> None:
        """Maintain the long-running event stream connection."""
        while True:
            try:
                await self.client.async_stream_events(self._handle_stream_message)
            except asyncio.CancelledError:
                raise
            except Exception as err:
                _LOGGER.debug("Amcrest Doorbell event stream ended unexpectedly: %s", err)
            finally:
                if self.stream_connected:
                    self.stream_connected = False
                    async_dispatcher_send(self.hass, self.stream_health_signal)
            await asyncio.sleep(5)

    def _handle_stream_message(self, message: str) -> None:
        """Publish liveness separately from the settings coordinator."""
        publish = not self.stream_connected
        if message == "Heartbeat":
            self.last_heartbeat = datetime.now(UTC).isoformat()
            now = self.hass.loop.time()
            if now >= self._next_heartbeat_update:
                self._next_heartbeat_update = now + 60
                publish = True
        else:
            event = parse_event_message(message)
            if event is None:
                return
            if is_ring_invite(event):
                self.last_confirmed_ring = datetime.now(UTC).isoformat()
                publish = True
            self._handle_event(event)
        self.stream_connected = True
        if publish:
            async_dispatcher_send(self.hass, self.stream_health_signal)

    @property
    def stream_timestamps(self) -> dict[str, str | None]:
        """Return the latest timestamps observed by this listener."""
        return {"last_heartbeat": self.last_heartbeat, "last_confirmed_ring": self.last_confirmed_ring}

    def _handle_event(self, event: dict[str, object]) -> None:
        """Update coordinator data based on an incoming event."""
        code = str(event.get("Code", ""))
        action = str(event.get("action", ""))
        updated = dict(self.data or {})
        updated["last_event"] = {"code": code, "action": action, "timestamp": int(time.time())}

        if code == EVENT_CODE_MOTION:
            if action == "Start":
                updated["motion_detected"] = True
            elif action == "Stop":
                updated["motion_detected"] = False
            elif action == "Pulse":
                updated["motion_detected"] = True
                self._schedule_event_reset("motion")

        if code == EVENT_CODE_DOORBELL or code in {"DoorbellPressed", "PhoneCallDetect", "BackKeyLight"}:
            updated["doorbell_pressed"] = True
            updated["doorbell_event_id"] = int(updated.get("doorbell_event_id", 0)) + 1
            self._schedule_event_reset("doorbell")

        self.async_set_updated_data(updated)

    def _schedule_event_reset(self, event_type: str) -> None:
        """Schedule a short-lived pulse reset for an event sensor."""
        if event_type == "doorbell":
            if self._doorbell_reset_handle is not None:
                self._doorbell_reset_handle.cancel()
            self._doorbell_reset_handle = self.hass.loop.call_later(
                DOORBELL_EVENT_RESET_SECONDS,
                lambda: self.hass.add_job(self._async_reset_event("doorbell_pressed")),
            )
            return

        if self._motion_reset_handle is not None:
            self._motion_reset_handle.cancel()
        self._motion_reset_handle = self.hass.loop.call_later(
            MOTION_EVENT_RESET_SECONDS,
            lambda: self.hass.add_job(self._async_reset_event("motion_detected")),
        )

    async def _async_reset_event(self, event_key: str) -> None:
        """Reset a pulsed event sensor state."""
        updated = dict(self.data or {})
        updated[event_key] = False
        self.async_set_updated_data(updated)

    @staticmethod
    def _lighting_brightness(data: dict[str, str], light_index: int) -> int | None:
        key = f"table.Lighting_V2[0][0][{light_index}].MiddleLight[0].Light"
        value = data.get(key)
        return int(value) if value is not None else None

    @staticmethod
    def _lighting_is_on(data: dict[str, str], light_index: int) -> bool:
        state = data.get(f"table.Lighting_V2[0][0][{light_index}].State")
        if state is not None:
            return state.lower() != "off"
        mode = data.get(f"table.Lighting_V2[0][0][{light_index}].Mode", "Off")
        return mode.lower() != "off"


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Set up the integration domain."""
    hass.data.setdefault(DOMAIN, {})
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Amcrest Doorbell from a config entry."""
    connector = TCPConnector(enable_cleanup_closed=True, ssl=SSL_CONTEXT)
    session = ClientSession(connector=connector)
    client = AmcrestDoorbellClient(
        host=entry.data[CONF_HOST],
        port=int(entry.data[CONF_PORT]),
        username=entry.data[CONF_USERNAME],
        password=entry.data[CONF_PASSWORD],
        session=session,
    )

    try:
        device = await client.async_get_device()
    except AmcrestDoorbellAuthError as err:
        await session.close()
        raise ConfigEntryAuthFailed from err
    except AmcrestDoorbellConnectionError as err:
        await session.close()
        raise ConfigEntryNotReady from err

    coordinator = AmcrestDoorbellDataUpdateCoordinator(hass, client, device)
    try:
        await coordinator.async_config_entry_first_refresh()
    except ConfigEntryAuthFailed:
        await session.close()
        raise
    except UpdateFailed as err:
        await session.close()
        raise ConfigEntryNotReady from err

    runtime_data = AmcrestDoorbellRuntimeData(
        client=client,
        device=device,
        session=session,
        coordinator=coordinator,
    )
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = runtime_data

    device_registry = dr.async_get(hass)
    device_registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, device.serial_number)},
        manufacturer=device.manufacturer,
        model=device.model,
        name=device.name,
        serial_number=device.serial_number,
        sw_version=device.sw_version,
        hw_version=device.hw_version,
    )

    _LOGGER.info("Set up %s for %s", NAME, device.name)
    await coordinator.async_start()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload an Amcrest Doorbell config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    runtime_data: AmcrestDoorbellRuntimeData | None = hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
    if runtime_data is not None:
        await runtime_data.coordinator.async_stop()
        await runtime_data.session.close()
    if not hass.data.get(DOMAIN):
        hass.data.pop(DOMAIN, None)
    return unload_ok
