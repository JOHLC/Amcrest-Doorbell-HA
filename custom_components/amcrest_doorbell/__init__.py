"""The Amcrest Doorbell integration."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime
import logging
from time import monotonic
from typing import Any

from aiohttp import ClientError, ClientSession, TCPConnector
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_PORT, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady, HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .client import (
    SSL_CONTEXT,
    AmcrestDoorbellAuthError,
    AmcrestDoorbellClient,
    AmcrestDoorbellConnectionError,
    AmcrestDoorbellDevice,
    AmcrestDoorbellError,
)
from .const import (
    DOORBELL_EVENT_RESET_SECONDS,
    DOMAIN,
    EVENT_CODE_MOTION,
    MOTION_EVENT_RESET_SECONDS,
    NAME,
    PLATFORMS,
    UPDATE_INTERVAL,
    VOLUME_FIELDS,
)
from .settings import schedule_periods
from .event_stream import is_ring_invite, parse_event_message

_LOGGER = logging.getLogger(__name__)
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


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
            always_update=False,
        )
        self.client = client
        self._settings_write_lock = asyncio.Lock()
        self._ir_revision = 0
        self._next_diagnostics_read = 0.0
        self._diagnostics: dict[str, Any] = {}
        self.device = device
        self._event_listener_task: asyncio.Task | None = None
        self.stream_health_signal = f"{DOMAIN}_{device.serial_number}_stream_health"
        self.stream_connected = False
        self.last_heartbeat: str | None = None
        self.last_confirmed_ring: str | None = None
        self._next_heartbeat_update = 0.0
        self.motion_detected = False
        self.doorbell_pressed = False
        self.last_event: dict[str, Any] | None = None
        self._last_call_id: str | None = None
        self._doorbell_reset_handle: asyncio.TimerHandle | None = None
        self._motion_reset_handle: asyncio.TimerHandle | None = None

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            revision = self._ir_revision
            lighting_v2 = await self.client.async_get_lighting_v2()
            doorbell_volumes = await self.client.async_get_doorbell_volumes()
            audio_input_volume = await self.client.async_get_audio_input_volume()
            if self.device.model.upper() == "AD410":
                detection = await self.client.async_get_detection_settings()
                detection.update(await self.client.async_get_image_settings(lighting_v2))
                if monotonic() >= self._next_diagnostics_read:
                    self._diagnostics = await self.client.async_get_device_diagnostics()
                    self._next_diagnostics_read = monotonic() + 300
            else:
                detection = {"motion_detection_enabled": await self.client.async_get_motion_detection_enabled()}
            data = {
                "schedule_periods": schedule_periods(lighting_v2),
                **detection,
                **self._diagnostics,
                "ring_light_enabled": await self.client.async_get_ring_light_enabled(),
                **await self.client.async_get_video_overlays(),
                "infrared_light_enabled": self._lighting_is_on(lighting_v2, 0),
                "infrared_light_brightness": self._lighting_brightness(lighting_v2, 0),
                "white_light_enabled": self._lighting_is_on(lighting_v2, 1),
                "white_light_mode": self._white_light_mode(lighting_v2),
                "white_light_brightness": self._lighting_brightness(lighting_v2, 1),
                **doorbell_volumes,
                "microphone_volume": audio_input_volume,
            }
            if revision != self._ir_revision:
                for key in ("infrared_light_enabled", "night_vision_mode"):
                    data[key] = self.data.get(key)
            return data
        except AmcrestDoorbellAuthError as err:
            raise ConfigEntryAuthFailed from err
        except AmcrestDoorbellConnectionError as err:
            raise UpdateFailed(f"Error communicating with doorbell: {err}") from err

    async def async_set_setting(
        self, key: str, value: bool | int | str, *, brightness: int | None = None
    ) -> None:
        """Serialize changes and confirm each through a fresh device read."""
        async with self._settings_write_lock:
            try:
                if key in VOLUME_FIELDS:
                    await self.client.async_set_doorbell_volume(key, value)
                elif brightness is None:
                    await self.client.async_set_setting(key, value)
                else:
                    await self.client.async_set_setting(key, value, brightness=brightness)
            except (AmcrestDoorbellError, ClientError, TimeoutError) as err:
                await self.async_refresh()
                if key == "night_vision_mode" and brightness is None and self.last_update_success and self.data.get(key) == value:
                    return
                detail = str(err) or type(err).__name__
                raise HomeAssistantError(f"Could not confirm {key}: {detail}") from err
            if key == "night_vision_mode" and self.last_update_success:
                try:
                    lights = await self.client.async_get_lighting_v2()
                    image = await self.client.async_get_image_settings(lights)
                except (ClientError, TimeoutError, AmcrestDoorbellError):
                    image = {}
                if image.get(key) == value:
                    self._ir_revision += 1
                    self.async_set_updated_data({**self.data, key: value,
                                                 "infrared_light_enabled": self._lighting_is_on(lights, 0)})
                    return
            if key in {"dst_enabled", "video_preset"}:
                self._next_diagnostics_read = 0.0
            await self.async_refresh()
            if not self.last_update_success or self.data.get(key) != value:
                raise HomeAssistantError(f"The doorbell did not confirm {key} at {value}")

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
                    self.motion_detected = False
                    async_dispatcher_send(self.hass, self.signal("connection"))
                    async_dispatcher_send(self.hass, self.stream_health_signal)
            await asyncio.sleep(5)

    def _handle_stream_message(self, message: str) -> None:
        """Publish liveness separately from the settings coordinator."""
        event = None
        if message != "Heartbeat":
            event = parse_event_message(message)
            if event is None:
                return
        was_connected = self.stream_connected
        self.stream_connected = True
        publish = False
        if event is None:
            self.last_heartbeat = datetime.now(UTC).isoformat()
            now = self.hass.loop.time()
            if now >= self._next_heartbeat_update:
                self._next_heartbeat_update = now + 60
                publish = True
        else:
            publish = self._handle_event(event)
        if not was_connected:
            async_dispatcher_send(self.hass, self.signal("connection"))
        if publish or not was_connected:
            async_dispatcher_send(self.hass, self.stream_health_signal)

    @property
    def stream_timestamps(self) -> dict[str, str | None]:
        """Return the latest timestamps observed by this listener."""
        return {"last_heartbeat": self.last_heartbeat, "last_confirmed_ring": self.last_confirmed_ring}

    def signal(self, topic: str) -> str:
        """Address only listeners for this device and topic."""
        return f"{DOMAIN}_{self.device.serial_number}_{topic}"

    def _handle_event(self, event: dict[str, object]) -> bool:
        """Route meaningful events and return whether a new ring was confirmed."""
        now = datetime.now(UTC)
        self.last_event = {"code": event["Code"], "action": event["action"], "timestamp": int(now.timestamp())}
        if event["Code"] == EVENT_CODE_MOTION:
            action = event["action"]
            if action in ("Start", "Stop", "Pulse"):
                if self._motion_reset_handle is not None:
                    self._motion_reset_handle.cancel()
                    self._motion_reset_handle = None
                self._set_motion(action != "Stop")
                if action == "Pulse":
                    self._motion_reset_handle = self.hass.loop.call_later(
                        MOTION_EVENT_RESET_SECONDS, self._set_motion, False
                    )
            return False
        if not is_ring_invite(event):
            return False

        data = event.get("data")
        raw_id = data.get("CallID") if isinstance(data, dict) else None
        call_id = str(raw_id) if isinstance(raw_id, (str, int)) else None
        if self.doorbell_pressed and (not call_id or not self._last_call_id or call_id == self._last_call_id):
            if call_id:
                self._last_call_id = call_id
            return False
        self._last_call_id = call_id
        self.last_confirmed_ring = now.isoformat()
        if self._doorbell_reset_handle is not None:
            self._doorbell_reset_handle.cancel()
        self._doorbell_reset_handle = self.hass.loop.call_later(DOORBELL_EVENT_RESET_SECONDS, self._reset_pressed)
        if not self.doorbell_pressed:
            self.doorbell_pressed = True
            async_dispatcher_send(self.hass, self.signal("doorbell_pressed"))
        async_dispatcher_send(self.hass, self.signal("ring"), self.last_event)
        return True

    def _set_motion(self, detected: bool) -> None:
        if self.motion_detected != detected:
            self.motion_detected = detected
            async_dispatcher_send(self.hass, self.signal("motion_detected"))

    def _reset_pressed(self) -> None:
        self._doorbell_reset_handle = None
        self.doorbell_pressed = False
        async_dispatcher_send(self.hass, self.signal("doorbell_pressed"))

    @staticmethod
    def _lighting_brightness(data: dict[str, str], light_index: int) -> int | None:
        key = f"table.Lighting_V2[0][0][{light_index}].MiddleLight[0].Light"
        value = data.get(key)
        return int(value) if value is not None else None

    @staticmethod
    def _white_light_mode(data: dict[str, str]) -> str | None:
        prefix = "table.Lighting_V2[0][0][1]"
        if data.get(prefix + ".Mode") == "Off":
            return "off"
        if data.get(prefix + ".Mode") == "ForceOn":
            return {"On": "steady", "Flicker": "strobe"}.get(data.get(prefix + ".State"))
        return None

    @staticmethod
    def _lighting_is_on(data: dict[str, str], light_index: int) -> bool | None:
        prefix = f"table.Lighting_V2[0][0][{light_index}]"
        mode = data.get(prefix + ".Mode")
        if mode == "Off":
            return False
        if mode == "ForceOn":
            return True
        return {"On": True, "Off": False, "Flicker": True}.get(data.get(prefix + ".State"))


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
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    registry = er.async_get(hass)
    retired = [
        ("number", "speaker_volume_1"),
        ("number", "speaker_volume_2"),
        ("sensor", "talk_volume"),
        ("sensor", "ring_volume"),
        ("binary_sensor", "dst_enabled"),
        ("sensor", "doorbell_tone"),
        ("sensor", "night_vision_mode"),
        ("sensor", "backlight_mode"),
    ]
    if device.model.upper() == "AD410":
        retired.extend([("light", "infrared_light"), ("sensor", "wireless_signal")])
    for platform, legacy_key in retired:
        entity_id = registry.async_get_entity_id(platform, DOMAIN, f"{device.serial_number}_{legacy_key}")
        if entity_id and registry.async_get(entity_id).config_entry_id == entry.entry_id:
            registry.async_remove(entity_id)
    await coordinator.async_start()
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload an Amcrest Doorbell config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if not unload_ok:
        return False
    runtime_data: AmcrestDoorbellRuntimeData | None = hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
    if runtime_data is not None:
        await runtime_data.coordinator.async_stop()
        await runtime_data.session.close()
    if not hass.data.get(DOMAIN):
        hass.data.pop(DOMAIN, None)
    return unload_ok
