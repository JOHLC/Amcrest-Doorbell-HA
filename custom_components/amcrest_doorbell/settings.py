"""Interpret AD410 settings shared by readback and control entities."""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation


MOTION_WINDOW = "MotionDetect[0].MotionDetectWindow[0]"
MOTION_LEVELS = {1: (40, 20), 2: (40, 8), 3: (60, 8), 4: (70, 3), 5: (80, 1)}
HUMAN_LEVELS = {"low": "1", "medium": "6", "high": "10"}


TONE_FILES = {
    "Classic Doorbell": "Classic Doorbell.mp3",
    "Four-Tone Doorbell": "Four-Tone Doorbell.mp3",
    "Melody": "Melody.mp3",
}
NIGHT_MODES = {"on": ("ForceOn", "2"), "off": ("Off", "0"), "auto": ("Auto", "1")}
VIDEO_PRESETS = {"1080p": (1440, 1080, 1024), "2K": (2560, 1920, 2048)}
VIDEO_PROFILES = tuple(f"Encode[0].MainFormat[{i}].Video" for i in range(3))
IR_PROFILES = ("Lighting_V2[0][0][0]", "Lighting_V2[0][1][0]")


WHITE_SCHEDULE = "Lighting_V2[0][0][1].TimeSectionEnable"


def schedule_periods(lights: dict[str, str]) -> dict[str, list[str]] | None:
    """Read saved daily windows independently of the master enable flag."""
    if white_light_schedule(lights) is None:
        return None
    days = {}
    for index, day in enumerate(("Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday")):
        prefix = f"table.Lighting_V2[0][0][1].TimeSection[{index}]["
        rows = [value for key, value in sorted(lights.items()) if key.startswith(prefix)]
        if not rows:
            return None
        periods = []
        for row in rows:
            match = re.fullmatch(r"([01]) (\d{2}:\d{2}:\d{2})-(\d{2}:\d{2}:\d{2})", row)
            if not match:
                return None
            if match[1] == "1":
                periods.append(f"{match[2]}–{match[3]}")
        days[day] = periods
    return days


def white_light_schedule(lights: dict[str, str]) -> bool | None:
    """Return the enable flag only for the AD410 white light at this position."""
    if lights.get("table.Lighting_V2[0][0][1].LightType") != "WhiteLight":
        return None
    return read_bool(lights.get("table." + WHITE_SCHEDULE))


def deterrence_flags(motion: dict[str, str], rules: dict[str, str], rule: str | None) -> dict[str, str]:
    """Find the two local flash flags for motion and the identified human-only rule."""
    if rule is None:
        return {}
    motion_key = "MotionDetect[0].EventHandler.FlashEnable"
    human_key = rule.removeprefix("table.") + ".EventHandler.FlashEnable"
    flags = {motion_key: motion.get("table." + motion_key), human_key: rules.get("table." + human_key)}
    if any(read_bool(raw) is None for raw in flags.values()):
        return {}
    return {key: raw.lower() for key, raw in flags.items()}


def night_vision_settings(data: dict[str, str], image: dict[str, str]) -> dict:
    """The AD410 app updates the infrared lights in profiles zero and one."""
    if not all(data.get(f"table.{p}.LightType") == "InfraredLight" and f"table.{p}.Mode" in data for p in IR_PROFILES):
        return {}
    modes = {data[f"table.{p}.Mode"] for p in IR_PROFILES}
    color = image.get("table.VideoInOptions[0].DayNightColor")
    if color is None:
        return {}
    return {"night_vision_mode": next((key for key, (ir, daynight) in NIGHT_MODES.items()
                                      if modes == {ir} and daynight == color), None)}


def video_settings(data: dict[str, str]) -> dict:
    """Report camera encoder configuration and recognize a common resolution across app profiles."""
    prefix = f"table.{VIDEO_PROFILES[0]}"
    width, height, fps = (data.get(f"{prefix}.{field}", "") for field in ("Width", "Height", "FPS"))
    result = {}
    if fps.isdigit():
        result["frame_rate"] = int(fps)
    if width.isdigit() and height.isdigit():
        result["video_resolution"] = f"{width}×{height}"
    presets = set()
    for profile in VIDEO_PROFILES:
        try:
            presets.add(tuple(int(data[f"table.{profile}.{key}"]) for key in ("Width", "Height", "BitRate")))
        except (KeyError, ValueError):
            return result
    result["video_preset"] = next((name for name, preset in VIDEO_PRESETS.items() if presets == {preset}), None)
    return result


def motion_settings(data: dict[str, str]) -> dict:
    """Match only complete window-zero pairs observed in the mobile app."""
    result = {"motion_detection_enabled": read_bool(data.get("table.MotionDetect[0].Enable"))}
    prefix = f"table.{MOTION_WINDOW}"
    try:
        pair = int(data[prefix + ".Sensitive"]), int(data[prefix + ".Threshold"])
    except (KeyError, ValueError):
        return result
    result["motion_sensitivity"] = next((level for level, values in MOTION_LEVELS.items() if values == pair), None)
    return result


def sd_usage(data: dict[str, str]) -> dict[str, float]:
    """Report a single healthy mounted SD partition, in binary gigabytes."""
    partitions = [k.removesuffix(".Path") for k, v in data.items()
                  if v == "/mnt/sd" and re.fullmatch(r"list\.info\[\d+\]\.Detail\[\d+\]\.Path", k)]
    if len(partitions) != 1:
        return {}
    part = partitions[0]
    disk = part.split(".Detail[", 1)[0]
    if data.get(disk + ".State") != "Success" or read_bool(data.get(part + ".IsError")) is not False:
        return {}
    try:
        total = Decimal(data[part + ".TotalBytes"])
        used = Decimal(data[part + ".UsedBytes"])
        if not total.is_finite() or not used.is_finite() or total <= 0 or not 0 <= used <= total:
            return {}
    except (InvalidOperation, KeyError):
        return {}
    return {"sd_card_used": round(float(used / (1 << 30)), 2),
            "sd_card_available": round(float((total - used) / (1 << 30)), 2)}


def read_bool(value: str | None) -> bool | None:
    """Preserve a missing or invalid setting as unknown."""
    return {"true": True, "false": False}.get((value or "").lower())


def human_rule_prefix(data: dict[str, str]) -> str | None:
    """Identify a single channel-zero region rule configured exclusively for humans."""
    prefixes = []
    for field, value in data.items():
        if value != "CrossRegionDetection" or not re.fullmatch(r"table\.VideoAnalyseRule\[0\]\[\d+\]\.Type", field):
            continue
        prefix = field.removesuffix(".Type")
        objects = {v for k, v in data.items() if k.startswith(prefix + ".ObjectTypes[")}
        if objects == {"Human"} and read_bool(data.get(prefix + ".Enable")) is not None:
            prefixes.append(prefix)
    return prefixes[0] if len(prefixes) == 1 else None
