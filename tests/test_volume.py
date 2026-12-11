"""Regression tests for AD410 volume capability discovery and device readback."""

import asyncio
import unittest
from unittest.mock import AsyncMock, Mock

from homeassistant.exceptions import HomeAssistantError

from custom_components.amcrest_doorbell import AmcrestDoorbellDataUpdateCoordinator
from custom_components.amcrest_doorbell.client import AmcrestDoorbellClient, AmcrestDoorbellError


class VolumeTests(unittest.IsolatedAsyncioTestCase):
    async def test_named_values_only(self):
        client = AmcrestDoorbellClient("localhost", 80, "", "", Mock())
        client._get = AsyncMock(return_value={
            "table.VideoTalkPhoneGeneral.TalkVolume": "0",
            "table.VideoTalkPhoneGeneral.RingVolume": "60",
            "table.AudioOutputVolume[0]": "100",
        })
        self.assertEqual(await client.async_get_doorbell_volumes(), {"talk_volume": 0, "ring_volume": 60})
        client._get.return_value = {"table.VideoTalkPhoneGeneral.TalkVolume": "invalid",
                                    "table.VideoTalkPhoneGeneral.RingVolume": "101"}
        self.assertEqual(await client.async_get_doorbell_volumes(), {})

    async def test_slider_writes_named_field_and_requires_acknowledgement(self):
        client = AmcrestDoorbellClient("localhost", 80, "", "", Mock())
        client._get = AsyncMock(return_value={"OK": "OK"})
        await client.async_set_doorbell_volume("ring_volume", 50)
        client._get.assert_awaited_with("/cgi-bin/configManager.cgi?action=setConfig&VideoTalkPhoneGeneral.RingVolume=50")
        client._get.return_value = {"Error": "Error"}
        with self.assertRaises(AmcrestDoorbellError):
            await client.async_set_doorbell_volume("talk_volume", 90)

    async def test_accepted_write_must_match_device_readback(self):
        coordinator = Mock()
        coordinator._settings_write_lock = asyncio.Lock()
        coordinator.client.async_set_doorbell_volume = AsyncMock()
        coordinator.async_refresh = AsyncMock()
        coordinator.last_update_success = True
        coordinator.data = {"talk_volume": 90}
        await AmcrestDoorbellDataUpdateCoordinator.async_set_setting(coordinator, "talk_volume", 90)
        coordinator.async_refresh.assert_awaited_once()
        with self.assertRaises(HomeAssistantError):
            await AmcrestDoorbellDataUpdateCoordinator.async_set_setting(coordinator, "talk_volume", 80)
        self.assertEqual(coordinator.data, {"talk_volume": 90})
