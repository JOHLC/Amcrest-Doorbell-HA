"""Interpret AD410 settings shared by readback and control entities."""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation


MOTION_WINDOW = "MotionDetect[0].MotionDetectWindow[0]"
MOTION_LEVELS = {1: (40, 20), 2: (40, 8), 3: (60, 8), 4: (70, 3), 5: (80, 1)}
HUMAN_LEVELS = {"low": "1", "medium": "6", "high": "10"}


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
