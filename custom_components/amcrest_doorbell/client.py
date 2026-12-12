"""API client for Amcrest doorbells."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, dataclass
import asyncio
import re
import ssl
import socket
from urllib.parse import quote, urlencode

import aiohttp
import async_timeout
from aiohttp import ClientResponseError, ClientSession
from aiohttp.helpers import parse_mimetype

from .const import MANUFACTURER, REQUEST_TIMEOUT_SECONDS, VOLUME_FIELDS
from .digest import DigestAuth
from .settings import (
    HUMAN_LEVELS, IR_PROFILES, MOTION_LEVELS, MOTION_WINDOW, NIGHT_MODES, TONE_FILES, VIDEO_PRESETS, VIDEO_PROFILES,
    WHITE_SCHEDULE, deterrence_flags, human_rule_prefix, motion_settings, night_vision_settings,
    read_bool, sd_usage, video_settings, white_light_schedule,
)
from .event_stream import STREAM_IDLE_SECONDS, read_messages

TITLE_OVERLAYS = {"timestamp_overlay": "TimeTitle", "camera_name_overlay": "ChannelTitle"}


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

    wireless_mac: str | None = None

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

        model = device_type.get("type") or system_info.get("deviceType") or "Unknown"
        mac = None
        if model.upper() == "AD410":
            interfaces = await self._optional_get("/cgi-bin/netApp.cgi?action=getInterfaces")
            wireless = [interfaces.get(k.removesuffix(".Type") + ".PhysicalAddress", "")
                        for k, v in interfaces.items() if k.endswith(".Type") and v == "Wireless"]
            if len(wireless) == 1 and re.fullmatch(r"(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}", wireless[0]):
                mac = wireless[0].lower()

        return AmcrestDoorbellDevice(
            host=self._host,
            port=self._port,
            name=machine_name.get("name") or device_type.get("type") or self._host,
            manufacturer=MANUFACTURER,
            model=model,
            wireless_mac=mac,
            serial_number=serial_number,
            hw_version=system_info.get("hardwareVersion"),
            sw_version=software_version.get("version"),
        )

    async def async_reboot(self) -> None:
        """Send the AD410 restart command once, only on an explicit button press."""
        result = await self._get("/cgi-bin/magicBox.cgi?action=reboot")
        if "OK" not in result:
            raise AmcrestDoorbellError("The doorbell did not acknowledge the restart")

    async def _optional_get(self, path: str) -> dict[str, str]:
        """Let an unavailable optional endpoint affect only its own readings."""
        try:
            return await self._get(path)
        except ClientResponseError as err:
            if err.status in (401, 403):
                raise
        except (aiohttp.ClientError, TimeoutError):
            pass
        return {}

    async def _optional_config(self, group: str) -> dict[str, str]:
        return await self._optional_get(f"/cgi-bin/configManager.cgi?action=getConfig&name={group}")

    async def async_get_detection_settings(self) -> dict:
        motion = await self._get("/cgi-bin/configManager.cgi?action=getConfig&name=MotionDetect")
        result = motion_settings(motion)
        rules = await self._optional_config("VideoAnalyseRule")
        prefix = human_rule_prefix(rules)
        flags = deterrence_flags(motion, rules, prefix)
        if flags:
            values = set(flags.values())
            result["deterrence_on_motion"] = read_bool(values.pop()) if len(values) == 1 else None
        if prefix:
            result["human_detection"] = read_bool(rules[prefix + ".Enable"])
            sensitivity = rules.get(prefix + ".Config.Sensitivity")
            if sensitivity is not None:
                result["human_sensitivity"] = next((k for k, v in HUMAN_LEVELS.items() if v == sensitivity), None)
        record = await self._optional_config("Record")
        if (enabled := read_bool(record.get("table.Record[0].SaveAudio"))) is not None:
            result["record_audio"] = enabled
        return result

    async def async_get_image_settings(self, lights: dict[str, str]) -> dict:
        image = await self._optional_config("VideoInOptions")
        result = night_vision_settings(lights, image)
        if (scheduled := white_light_schedule(lights)) is not None:
            result["night_light_schedule"] = scheduled
        wdr = image.get("table.VideoInOptions[0].WideDynamicRange")
        if wdr in ("0", "1"):
            result["wdr_enabled"] = wdr == "1"
        return result

    async def async_set_setting(
        self, key: str, value: bool | int | str, *, brightness: int | None = None
    ) -> None:
        """Write only the specific option, preserving schedules and detection regions."""
        if key == "record_audio" and isinstance(value, bool):
            fields = {"Record[0].SaveAudio": str(value).lower()}
        elif key == "dst_enabled" and isinstance(value, bool):
            fields = {"Locales.DSTEnable": str(value).lower()}
        elif key == "white_light_mode" and value in ("off", "steady", "strobe"):
            prefix = "Lighting_V2[0][0][1]"
            if value == "steady":
                current = await self.async_get_lighting_v2()
                if current.get("table." + prefix + ".Mode") == "ForceOn" and current.get("table." + prefix + ".State") == "Flicker":
                    # Changing State in place can stop the LED while still reporting On.
                    await self._write_fields(key, {prefix + ".Mode": "Off"})
            fields = {prefix + ".Mode": "Off" if value == "off" else "ForceOn"}
            if value != "off":
                fields[prefix + ".State"] = "Flicker" if value == "strobe" else "On"
                if brightness is not None:
                    fields[prefix + ".MiddleLight[0].Light"] = brightness
        elif key in TITLE_OVERLAYS and isinstance(value, bool):
            prefix = f"VideoWidget[0].{TITLE_OVERLAYS[key]}"
            fields = {prefix + "." + flag: str(value).lower() for flag in ("EncodeBlend", "PreviewBlend")}
        elif key == "night_light_schedule" and isinstance(value, bool):
            if white_light_schedule(await self.async_get_lighting_v2()) is None:
                raise AmcrestDoorbellError("Could not identify the white light schedule")
            fields = {WHITE_SCHEDULE: str(value).lower()}
        elif key == "deterrence_on_motion" and isinstance(value, bool):
            await self._set_deterrence(value)
            return
        elif key == "doorbell_tone" and value in TONE_FILES:
            fields = {"VideoTalkPhoneGeneral.RingFile": TONE_FILES[value]}
        elif key == "night_vision_mode" and value in NIGHT_MODES:
            lights = await self.async_get_lighting_v2()
            image = await self._optional_config("VideoInOptions")
            if "night_vision_mode" not in night_vision_settings(lights, image):
                raise AmcrestDoorbellError("Could not identify the infrared and image profiles")
            ir, color = NIGHT_MODES[value]
            fields = {p + ".Mode": ir for p in IR_PROFILES}
            color_field = "VideoInOptions[0].DayNightColor"
            if brightness is not None:
                if value != "on" or not 0 <= brightness <= 100:
                    raise ValueError("Infrared brightness requires On mode and a level from 0 to 100")
                fields.update({p + ".MiddleLight[0].Light": brightness for p in IR_PROFILES})
            if image.get("table." + color_field) != color:
                await self._write_fields(key, {color_field: color})
            if any(lights.get("table." + field) != str(setting) for field, setting in fields.items()):
                await self._write_fields(key, fields)
            if brightness is not None:
                actual = await self._read_fields(fields)
                if any(actual[field] != str(setting) for field, setting in fields.items()):
                    raise AmcrestDoorbellError("The device did not confirm the requested infrared brightness")
            return
        elif key == "wdr_enabled" and isinstance(value, bool):
            fields = {"VideoInOptions[0].WideDynamicRange": int(value)}
        elif key == "video_preset" and value in VIDEO_PRESETS:
            width, height, rate = VIDEO_PRESETS[value]
            size = f"{width}x{height}"
            caps = await self._optional_get("/cgi-bin/encode.cgi?action=getConfigCaps&channel=1")
            for i in range(len(VIDEO_PROFILES)):
                if size not in caps.get(f"caps.MainFormat[{i}].Video.ResolutionTypes", "").split(","):
                    raise AmcrestDoorbellError("The encoder does not advertise this resolution for every app profile")
            preset = {"resolution": size, "Width": width, "Height": height, "BitRate": rate}
            fields = {f"{p}.{k}": v for p in VIDEO_PROFILES for k, v in preset.items()}
        elif key == "motion_sensitivity" and type(value) is int and value in MOTION_LEVELS:
            sensitivity, threshold = MOTION_LEVELS[value]
            fields = {MOTION_WINDOW + ".Sensitive": sensitivity, MOTION_WINDOW + ".Threshold": threshold}
        elif (key == "human_detection" and isinstance(value, bool)) or (key == "human_sensitivity" and value in HUMAN_LEVELS):
            rules = await self._optional_config("VideoAnalyseRule")
            if not (rule := human_rule_prefix(rules)):
                raise AmcrestDoorbellError("Could not identify a unique human detection rule")
            prefix = rule.removeprefix("table.")
            if key == "human_detection":
                fields = {prefix + ".Enable": str(value).lower()}
            else:
                fields = {prefix + ".Config.Sensitivity": HUMAN_LEVELS[value]}
        else:
            raise ValueError("Unsupported doorbell setting or value")
        await self._write_fields(key, fields)
        if brightness is not None:
            actual = await self._read_fields(fields)
            if any(actual[field] != str(setting) for field, setting in fields.items()):
                raise AmcrestDoorbellError(f"The device did not confirm the requested {key} and brightness")

    async def _read_fields(self, fields: dict) -> dict[str, str | None]:
        """Read the specific fields back once per distinct config table."""
        raw = {}
        tables = dict.fromkeys(field.split("[", 1)[0].split(".", 1)[0] for field in fields)
        for table in tables:
            raw.update(await self._get(f"/cgi-bin/configManager.cgi?action=getConfig&name={table}"))
        return {field: raw.get("table." + field) for field in fields}

    async def _write_fields(self, key: str, fields: dict) -> None:
        # The AD410 treats a plus sign as a literal character in tone filenames.
        query = urlencode(fields, safe="[].", quote_via=quote)
        try:
            response = await self._get(f"/cgi-bin/configManager.cgi?action=setConfig&{query}")
        except (TimeoutError, aiohttp.ClientConnectionError) as err:
            # Image pipeline changes may still be applying when the HTTP response is lost.
            if key == "night_vision_mode":
                try:
                    async with asyncio.timeout(12):
                        while True:
                            try:
                                actual = await self._read_fields(fields)
                            except (TimeoutError, aiohttp.ClientConnectionError):
                                actual = {}
                            if all(actual.get(field) == str(value) for field, value in fields.items()):
                                return
                            await asyncio.sleep(1)
                except TimeoutError:
                    raise AmcrestDoorbellError(f"The device did not confirm {key} after the timeout") from err
            # The camera can apply a write before losing its response.
            try:
                actual = await self._read_fields(fields)
            except (TimeoutError, aiohttp.ClientError) as read_err:
                raise AmcrestDoorbellError(f"Lost the response to {key} and could not read it back") from read_err
            if all(actual[field] == str(value) for field, value in fields.items()):
                return
            raise AmcrestDoorbellError(f"Lost the response to {key} and the device did not confirm it") from err
        if "OK" not in response:
            raise AmcrestDoorbellError(f"The doorbell rejected {key}")

    async def _get_deterrence_flags(self) -> dict[str, str]:
        motion = await self._optional_config("MotionDetect")
        rules = await self._optional_config("VideoAnalyseRule")
        return deterrence_flags(motion, rules, human_rule_prefix(rules))

    async def _set_deterrence(self, enabled: bool) -> None:
        original = await self._get_deterrence_flags()
        if not original:
            raise AmcrestDoorbellError("Could not identify both motion and human deterrence settings")
        target = dict.fromkeys(original, str(enabled).lower())
        try:
            for field, value in target.items():
                if original[field] != value:
                    await self._write_fields("motion lighting", {field: value})
        except (AmcrestDoorbellError, aiohttp.ClientError, TimeoutError) as err:
            failure = err
        else:
            failure = None
        current = await self._get_deterrence_flags()
        if current == target:
            return
        if current.keys() == original.keys():
            for field, old_value in original.items():
                if current[field] == target[field] and current[field] != old_value:
                    await self._write_fields("restore previous motion lighting", {field: old_value})
        raise AmcrestDoorbellError("The device did not confirm both motion lighting flags") from failure

    async def async_get_device_diagnostics(self) -> dict:
        result = sd_usage(await self._optional_get("/cgi-bin/storageDevice.cgi?action=getDeviceAllInfo"))
        encode = await self._optional_config("Encode")
        result.update(video_settings(encode))
        locales = await self._optional_config("Locales")
        if (dst := read_bool(locales.get("table.Locales.DSTEnable"))) is not None:
            result["dst_enabled"] = dst
        return result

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

    async def async_get_video_overlays(self) -> dict[str, bool | None]:
        """Read the overlay flags for encoded video and local preview in one request."""
        data = await self._get("/cgi-bin/configManager.cgi?action=getConfig&name=VideoWidget")
        result = {}
        for key, title in {"logo_overlay_enabled": "PictureTitle", **TITLE_OVERLAYS}.items():
            prefix = f"table.VideoWidget[0].{title}."
            flags = [read_bool(data.get(prefix + name)) for name in ("EncodeBlend", "PreviewBlend")]
            if None not in flags:
                result[key] = flags[0] if flags[0] == flags[1] else None
        return result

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

    async def async_get_doorbell_volumes(self) -> dict[str, int | str | None]:
        """Read the named volume levels and tone file from the doorbell."""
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
        if tone := data.get("table.VideoTalkPhoneGeneral.RingFile"):
            levels["doorbell_tone"] = next((label for label, file in TONE_FILES.items() if file == tone), None)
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

    async def async_wifi_signal(self) -> int | None:
        rows = await self._get("/cgi-bin/wlan.cgi?action=scanWlanDevices", timeout=25)
        connected = [k.removesuffix(".ApConnected") for k, value in rows.items()
                     if re.fullmatch(r"wlanDevice\[\d+\]\.ApConnected", k) and value == "2"]
        if len(connected) != 1:
            return None
        try:
            signal = int(rows[connected[0] + ".RSSIQuality"])
        except (KeyError, ValueError):
            return None
        return signal if -100 <= signal < 0 else None

    async def _get(self, path: str, *, timeout: int = REQUEST_TIMEOUT_SECONDS) -> dict[str, str]:
        """Issue a GET request and parse the key/value response."""
        async with async_timeout.timeout(timeout):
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
