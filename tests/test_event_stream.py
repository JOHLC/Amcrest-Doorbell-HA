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
    def coordinator(self):
        with patch("custom_components.amcrest_doorbell.DataUpdateCoordinator.__init__", return_value=None):
            coordinator = AmcrestDoorbellDataUpdateCoordinator(Mock(), Mock(), Mock(serial_number="unit"))
        coordinator.hass = Mock()
        return coordinator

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
        coordinator = self.coordinator()
        coordinator.hass.loop.time.side_effect = [10, 15, 70]
        handle = coordinator._handle_stream_message
        with patch("custom_components.amcrest_doorbell.async_dispatcher_send") as notify:
            handle("noise")
            self.assertFalse(coordinator.stream_connected)
            for _ in range(3):
                handle("Heartbeat")
            self.assertTrue(coordinator.stream_connected)
            self.assertTrue(coordinator.last_heartbeat)
            self.assertEqual(notify.call_count, 3)  # One connection change, two health updates.
            for message in (
                "Code=_CallRemoveMask;action=Stop",
                "Code=PhoneCallDetect;action=Stop",
                'Code=_DoTalkAction_;action=Pulse;data={"Action":"Hangup","CallID":"Invite"}',
                "Code=CrossRegionDetection;action=Start",
            ):
                handle(message)
                self.assertIsNone(coordinator.last_confirmed_ring)
            self.assertEqual(notify.call_count, 3)
            handle('Code=_DoTalkAction_;action=Pulse;data={"Action":"Invite"}')
            self.assertTrue(coordinator.last_confirmed_ring)
            self.assertEqual(notify.call_count, 6)  # Pressed, ring, and last confirmed ring.

    async def test_background_messages_never_publish_or_refresh_settings(self):
        coordinator = self.coordinator()
        coordinator.stream_connected = True
        coordinator.async_set_updated_data = Mock()
        with patch("custom_components.amcrest_doorbell.async_dispatcher_send") as notify:
            for _ in range(1000):
                for code in ("NewFile", "VideoMotionInfo", "IntelliFrame", "CrossRegionDetection",
                             "RtspSessionState", "_CallRemoveMask", "PhoneCallDetect", "BackKeyLight"):
                    coordinator._handle_stream_message(f"Code={code};action=Start")
            notify.assert_not_called()
            coordinator.async_set_updated_data.assert_not_called()
            self.assertEqual(coordinator.last_event["code"], "BackKeyLight")

    async def test_motion_publishes_only_changes_and_cancels_stale_reset(self):
        coordinator = self.coordinator()
        with patch("custom_components.amcrest_doorbell.async_dispatcher_send") as notify:
            for action in ("Pulse", "Start", "Start", "Stop", "Stop"):
                coordinator._handle_event({"Code": "VideoMotion", "action": action})
            coordinator.hass.loop.call_later.return_value.cancel.assert_called_once()
            self.assertFalse(coordinator.motion_detected)
            self.assertEqual([call.args[1] for call in notify.call_args_list],
                             [coordinator.signal("motion_detected")] * 2)

    async def test_repeated_invites_and_distinct_presses_within_pulse(self):
        coordinator = self.coordinator()
        with patch("custom_components.amcrest_doorbell.async_dispatcher_send") as notify:
            for call_id, accepted in (("first", True), ("first", False), ("second", True)):
                event = {"Code": "_DoTalkAction_", "action": "Pulse",
                         "data": {"Action": "Invite", "CallID": call_id}}
                self.assertEqual(coordinator._handle_event(event), accepted)
            self.assertFalse(coordinator._handle_event({"Code": "_DoTalkAction_", "action": "Invite"}))
            self.assertTrue(coordinator.doorbell_pressed)
            coordinator._reset_pressed()
            self.assertFalse(coordinator.doorbell_pressed)
            self.assertEqual([call.args[1] for call in notify.call_args_list],
                             [coordinator.signal(k) for k in ("doorbell_pressed", "ring", "ring", "doorbell_pressed")])
            self.assertTrue(coordinator._handle_event({"Code": "_DoTalkAction_", "action": "Invite"}))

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
        self.assertEqual(notify.call_count, 2)
        retry.assert_awaited_once_with(5)
