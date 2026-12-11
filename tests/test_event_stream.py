"""Regression tests for AD410 event stream framing and health."""

import asyncio
import unittest
from unittest.mock import Mock, patch

from aiohttp import ClientSession, web
from aiohttp.test_utils import TestServer

from custom_components.amcrest_doorbell import AmcrestDoorbellDataUpdateCoordinator
from custom_components.amcrest_doorbell.client import AmcrestDoorbellClient
from custom_components.amcrest_doorbell import event_stream


class EventStreamTests(unittest.IsolatedAsyncioTestCase):
    async def test_ad410_heartbeat_framing(self):
        # The AD410 sends two CRLFs after each length-delimited heartbeat.
        part = b"--test\r\nContent-Type: text/plain\r\nContent-Length: 9\r\n\r\nHeartbeat\r\n\r\n"

        async def serve(request):
            response = web.StreamResponse(headers={"Content-Type": 'multipart/x-mixed-replace; boundary="test"'})
            await response.prepare(request)
            body = part * 2 + b"--test--\r\n"
            for offset in range(0, len(body), 3):
                await response.write(body[offset:offset + 3])
            return response

        app = web.Application()
        app.router.add_get("/cgi-bin/eventManager.cgi", serve)
        async with TestServer(app) as server, ClientSession() as session:
            client = AmcrestDoorbellClient(server.host, server.port, "", "", session)
            messages = []
            await client.async_stream_events(messages.append)
        self.assertEqual(messages, ["Heartbeat", "Heartbeat"])

    async def test_missing_length_and_multiline_ring(self):
        stream = asyncio.StreamReader()
        stream.feed_data(
            b'--a\r\nContent-Type: text/plain\r\n\r\nCode=_DoTalkAction_;action=Pulse;data={\n'
            b'"Action":"Invite","CallID":"a;b=c"\n}\r\n--a\r\n\r\nHeartbeat\r\n--a--\r\n'
        )
        stream.feed_eof()
        ring, heartbeat = [message async for message in event_stream.read_messages(stream, b"a")]
        self.assertEqual(heartbeat, "Heartbeat")
        event = event_stream.parse_event_message(ring)
        self.assertEqual(event["data"]["CallID"], "a;b=c")
        self.assertTrue(event_stream.is_ring_invite(event))

    async def test_incomplete_message_times_out(self):
        stream = asyncio.StreamReader()
        stream.feed_data(b"--a\r\nContent-Length: 9\r\n\r\nHeart")
        with patch.object(event_stream, "STREAM_IDLE_SECONDS", 0.01), self.assertRaises(TimeoutError):
            await anext(event_stream.read_messages(stream, b"a"))

    async def test_health_and_ring_updates(self):
        # Exercise the listener independently of HA scheduling and entity registration.
        coordinator = Mock()
        coordinator.stream_connected = False
        coordinator.last_confirmed_ring = None
        coordinator._next_heartbeat_update = 0
        coordinator.hass.loop.time.side_effect = [10, 15, 70]
        handle = AmcrestDoorbellDataUpdateCoordinator._handle_stream_message
        with patch("custom_components.amcrest_doorbell.async_dispatcher_send") as notify:
            handle(coordinator, "noise")
            self.assertFalse(coordinator.stream_connected)
            for _ in range(3):
                handle(coordinator, "Heartbeat")
            self.assertTrue(coordinator.stream_connected)
            self.assertTrue(coordinator.last_heartbeat)
            self.assertEqual(notify.call_count, 2)
            coordinator._handle_event.assert_not_called()
            for message in (
                "Code=_CallRemoveMask;action=Stop",
                "Code=PhoneCallDetect;action=Stop",
                'Code=_DoTalkAction_;action=Pulse;data={"Action":"Hangup","CallID":"Invite"}',
                "Code=CrossRegionDetection;action=Start",
            ):
                handle(coordinator, message)
                self.assertIsNone(coordinator.last_confirmed_ring)
            handle(coordinator, 'Code=_DoTalkAction_;action=Pulse;data={"Action":"Invite"}')
            self.assertTrue(coordinator.last_confirmed_ring)
            self.assertEqual(notify.call_count, 3)

    async def test_clean_eof_disconnects_before_retry(self):
        coordinator = Mock()
        coordinator.stream_connected = True

        async def eof(callback):
            return

        coordinator.client.async_stream_events = eof
        with (
            patch("custom_components.amcrest_doorbell.async_dispatcher_send") as notify,
            patch("custom_components.amcrest_doorbell.asyncio.sleep", side_effect=asyncio.CancelledError) as retry,
            self.assertRaises(asyncio.CancelledError),
        ):
            await AmcrestDoorbellDataUpdateCoordinator._async_event_listener(coordinator)
        self.assertFalse(coordinator.stream_connected)
        notify.assert_called_once()
        retry.assert_awaited_once_with(5)
