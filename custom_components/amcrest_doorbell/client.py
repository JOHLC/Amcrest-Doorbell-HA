"""API client for Amcrest doorbells."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, dataclass
import ssl
import socket

import aiohttp
import async_timeout
from aiohttp import ClientResponseError, ClientSession
from aiohttp.helpers import parse_mimetype

from .const import MANUFACTURER, REQUEST_TIMEOUT_SECONDS, VOLUME_FIELDS
from .digest import DigestAuth
from .event_stream import STREAM_IDLE_SECONDS, read_messages

SSL_CONTEXT = ssl.create_default_context()
SSL_CONTEXT.set_ciphers("DEFAULT")
SSL_CONTEXT.check_hostname = False
SSL_CONTEXT.verify_mode = ssl.CERT_NONE


class AmcrestDoorbellError(Exception):
    """Base exception for the Amcrest Doorbell integration."""


class AmcrestDoorbellAuthError(AmcrestDoorbellError):
    """Raised when authentication fails."""


class AmcrestDoorbellConnectionError(AmcrestDoorbellError):
    """Raised when the device cannot be reached."""


@dataclass(slots=True)
class AmcrestDoorbellDevice:
    """Describes a discovered Amcrest doorbell."""

    host: str
    port: int
    name: str
    manufacturer: str
    model: str
    serial_number: str
    hw_version: str | None = None
    sw_version: str | None = None

    def as_dict(self) -> dict:
        """Return the device info as a dictionary."""
        return asdict(self)


class AmcrestDoorbellClient:
    """Small client focused on setup-time AD410 identity calls."""

    def __init__(self, host: str, port: int, username: str, password: str, session: ClientSession) -> None:
        self._host = host.rstrip("/")
        self._port = port
        self._username = username
        self._password = password
        self._session = session
        protocol = "https" if int(port) == 443 else "http"
        self._base_url = f"{protocol}://{self._host}:{self._port}"

    async def async_get_device(self) -> AmcrestDoorbellDevice:
        """Fetch the basic device information required for setup."""
        try:
            system_info = await self._get("/cgi-bin/magicBox.cgi?action=getSystemInfo")
            machine_name = await self._get("/cgi-bin/magicBox.cgi?action=getMachineName")
            device_type = await self._get("/cgi-bin/magicBox.cgi?action=getDeviceType")
            software_version = await self._get("/cgi-bin/magicBox.cgi?action=getSoftwareVersion")
        except ClientResponseError as err:
            if err.status == 401:
                raise AmcrestDoorbellAuthError from err
            raise AmcrestDoorbellConnectionError from err
        except (aiohttp.ClientError, socket.gaierror, TimeoutError) as err:
            raise AmcrestDoorbellConnectionError from err

        serial_number = system_info.get("serialNumber")
        if not serial_number:
            raise AmcrestDoorbellConnectionError("Device did not return a serial number")

        return AmcrestDoorbellDevice(
            host=self._host,
            port=self._port,
            name=machine_name.get("name") or device_type.get("type") or self._host,
            manufacturer=MANUFACTURER,
            model=device_type.get("type") or system_info.get("deviceType") or "Unknown",
            serial_number=serial_number,
            hw_version=system_info.get("hardwareVersion"),
            sw_version=software_version.get("version"),
        )

    async def async_get_motion_detection_enabled(self) -> bool:
        """Return whether motion detection is enabled."""
        data = await self._get("/cgi-bin/configManager.cgi?action=getConfig&name=MotionDetect")
        return data.get("table.MotionDetect[0].Enable", "false").lower() == "true"

    async def async_set_motion_detection_enabled(self, enabled: bool) -> None:
        """Enable or disable motion detection."""
        enabled_str = str(enabled).lower()
        await self._get(
            "/cgi-bin/configManager.cgi?action=setConfig"
            f"&MotionDetect[0].Enable={enabled_str}"
            "&MotionDetect[0].DetectVersion=V3.0"
        )

    async def async_get_ring_light_enabled(self) -> bool:
        """Return whether the ring light is enabled."""
        data = await self._get("/cgi-bin/configManager.cgi?action=getConfig&name=LightGlobal[0].Enable")
        return data.get("table.LightGlobal[0].Enable", "false").lower() == "true"

    async def async_set_ring_light_enabled(self, enabled: bool) -> None:
        """Enable or disable the ring light."""
        enabled_str = str(enabled).lower()
        await self._get(f"/cgi-bin/configManager.cgi?action=setConfig&LightGlobal[0].Enable={enabled_str}")

    async def async_get_logo_overlay_enabled(self) -> bool:
        """Return whether the Amcrest logo overlay is enabled."""
        data = await self._get("/cgi-bin/configManager.cgi?action=getConfig&name=VideoWidget")
        return (
            data.get("table.VideoWidget[0].PictureTitle.EncodeBlend", "false").lower() == "true"
            and data.get("table.VideoWidget[0].PictureTitle.PreviewBlend", "false").lower() == "true"
        )

    async def async_set_logo_overlay_enabled(self, enabled: bool) -> None:
        """Enable or disable the Amcrest logo overlay."""
        enabled_str = str(enabled).lower()
        await self._get(
            "/cgi-bin/configManager.cgi?action=setConfig"
            f"&VideoWidget[0].PictureTitle.EncodeBlend={enabled_str}"
            f"&VideoWidget[0].PictureTitle.PreviewBlend={enabled_str}"
        )

    async def async_get_lighting_v2(self) -> dict[str, str]:
        """Return the Lighting_V2 configuration."""
        return await self._get("/cgi-bin/configManager.cgi?action=getConfig&name=Lighting_V2")

    async def async_get_doorbell_volumes(self) -> dict[str, int]:
        """Return only the named percentage settings actually reported by the doorbell."""
        try:
            data = await self._get("/cgi-bin/configManager.cgi?action=getConfig&name=VideoTalkPhoneGeneral")
        except ClientResponseError as err:
            if err.status in (400, 404, 405, 501):
                return {}
            raise
        levels = {}
        for key, field in VOLUME_FIELDS.items():
            try:
                level = int(data[f"table.VideoTalkPhoneGeneral.{field}"])
            except (KeyError, ValueError):
                continue
            if 0 <= level <= 100:
                levels[key] = level
        return levels

    async def async_get_audio_input_volume(self) -> int:
        """Return the audio input volume value."""
        data = await self._get("/cgi-bin/configManager.cgi?action=getConfig&name=AudioInputVolume")
        return int(data.get("table.AudioInputVolume[0]", "0"))

    async def async_set_doorbell_volume(self, key: str, volume: int) -> None:
        """Set a named volume and require the device's acknowledgement."""
        field = VOLUME_FIELDS[key]
        if not 0 <= volume <= 100:
            raise ValueError("Volume must be between 0 and 100")
        result = await self._get(f"/cgi-bin/configManager.cgi?action=setConfig&VideoTalkPhoneGeneral.{field}={volume}")
        if "OK" not in result:
            raise AmcrestDoorbellError(f"The doorbell rejected the {field} setting")

    async def async_set_audio_input_volume(self, volume: int) -> None:
        """Set the audio input volume value."""
        await self._get(f"/cgi-bin/configManager.cgi?action=setConfig&AudioInputVolume[0]={volume}")

    async def async_set_lighting_v2_mode(
        self,
        light_index: int,
        mode: str,
        brightness: int | None = None,
    ) -> None:
        """Set the Lighting_V2 mode and optionally brightness for the active profile."""
        command = f"/cgi-bin/configManager.cgi?action=setConfig&Lighting_V2[0][0][{light_index}].Mode={mode}"
        if brightness is not None:
            command += f"&Lighting_V2[0][0][{light_index}].MiddleLight[0].Light={brightness}"
        await self._get(command)

    async def async_stream_events(self, on_receive: Callable[[str], None]) -> None:
        """Deliver complete MIME messages until the stream closes or goes idle."""
        response = None
        try:
            auth = DigestAuth(self._username, self._password, self._session)
            response = await auth.request(
                "GET",
                f"{self._base_url}/cgi-bin/eventManager.cgi?action=attach&codes=[All]&heartbeat=5",
                timeout=aiohttp.ClientTimeout(total=None, connect=REQUEST_TIMEOUT_SECONDS, sock_read=STREAM_IDLE_SECONDS),
            )
            response.raise_for_status()
            mime = parse_mimetype(response.headers.get("Content-Type", ""))
            boundary = mime.parameters.get("boundary")
            if mime.type != "multipart" or not boundary:
                raise AmcrestDoorbellConnectionError("Missing multipart event stream boundary")
            async for message in read_messages(response.content, boundary.encode("ascii")):
                on_receive(message)
        finally:
            if response is not None:
                response.close()

    async def _get(self, path: str) -> dict[str, str]:
        """Issue a GET request and parse the key/value response."""
        async with async_timeout.timeout(REQUEST_TIMEOUT_SECONDS):
            response = None
            try:
                auth = DigestAuth(self._username, self._password, self._session)
                response = await auth.request("GET", f"{self._base_url}{path}")
                response.raise_for_status()
                return self._parse_response(await response.text())
            finally:
                if response is not None:
                    response.close()

    @staticmethod
    def _parse_response(data: str) -> dict[str, str]:
        """Convert Dahua/Amcrest key/value CGI output into a dictionary."""
        parsed: dict[str, str] = {}
        for line in data.splitlines():
            key, separator, value = line.partition("=")
            if separator:
                parsed[key] = value
            elif line:
                parsed[line] = line
        return parsed
