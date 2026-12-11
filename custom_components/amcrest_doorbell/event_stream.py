"""Read the text messages in the AD410 multipart event stream."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
import json
from typing import Protocol

STREAM_IDLE_SECONDS = 20
MAX_MESSAGE_BYTES = 1024 * 1024


class StreamReader(Protocol):
    async def readline(self) -> bytes: ...
    async def readexactly(self, n: int) -> bytes: ...


async def read_messages(stream: StreamReader, boundary: bytes) -> AsyncIterator[str]:
    """Read one complete part at a time, tolerating the AD410's extra blank lines."""
    marker = b"--" + boundary
    end_marker = marker + b"--"
    pending_marker = False
    while True:
        async with asyncio.timeout(STREAM_IDLE_SECONDS):
            if not pending_marker:
                while True:
                    line = await stream.readline()
                    if not line or line.rstrip(b"\r\n") == end_marker:
                        return
                    if line.rstrip(b"\r\n") == marker:
                        break
            pending_marker = False
            length = None
            while True:
                line = await stream.readline()
                if not line:
                    return
                if not line.strip():
                    break
                name, _, value = line.partition(b":")
                if name.lower() == b"content-length":
                    length = int(value)
                    if not 0 <= length <= MAX_MESSAGE_BYTES:
                        raise ValueError("Invalid event message length")
            final_part = False
            if length is not None:
                body = await stream.readexactly(length)
            else:
                # Some firmware omits Content-Length. Wait for a complete delimiter.
                body = bytearray()
                while True:
                    line = await stream.readline()
                    if not line:
                        return
                    delimiter = line.rstrip(b"\r\n")
                    if delimiter in (marker, end_marker):
                        final_part = delimiter == end_marker
                        pending_marker = not final_part
                        break
                    body.extend(line)
                    if len(body) > MAX_MESSAGE_BYTES:
                        raise ValueError("Event message exceeds size limit")
        yield body.decode("utf-8", errors="replace").strip()
        if final_part:
            return


def parse_event_message(message: str) -> dict[str, object] | None:
    """Read the event envelope and preserve any JSON payload as a single value."""
    if not message.startswith("Code="):
        return None
    fields, has_data, payload = message.partition(";data=")
    event: dict[str, object] = {}
    for field in fields.split(";"):
        key, separator, value = field.partition("=")
        if separator:
            event[key] = value
    if not event.get("Code") or not event.get("action"):
        return None
    if has_data:
        try:
            event["data"] = json.loads(payload)
        except ValueError:
            event["data"] = payload
    return event


def is_ring_invite(event: dict[str, object]) -> bool:
    """Recognize the AD410 call invitation from the button-press sequence."""
    if event["Code"] != "_DoTalkAction_":
        return False
    data = event.get("data")
    return event["action"] == "Invite" or (
        event["action"] == "Pulse" and isinstance(data, dict) and data.get("Action") == "Invite"
    )
