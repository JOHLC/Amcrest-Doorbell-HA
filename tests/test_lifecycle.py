"""Regression coverage for setup and failed or successful platform unload."""

import unittest
from unittest.mock import AsyncMock, Mock, patch

from custom_components import amcrest_doorbell as integration


class LifecycleTests(unittest.IsolatedAsyncioTestCase):
    async def test_failed_unload_preserves_runtime_until_successful_retry(self):
        hass = Mock(data={}, config_entries=AsyncMock())
        entry = Mock(entry_id="doorbell", data={"host": "localhost", "port": 80, "username": "", "password": ""})
        client = AsyncMock()
        client.async_get_device.return_value = Mock(model="AD410", serial_number="test")
        coordinator = AsyncMock()
        session = AsyncMock()
        with (
            patch.object(integration, "TCPConnector"),
            patch.object(integration, "ClientSession", return_value=session),
            patch.object(integration, "AmcrestDoorbellClient", return_value=client),
            patch.object(integration, "AmcrestDoorbellDataUpdateCoordinator", return_value=coordinator),
            patch.object(integration.dr, "async_get"),
            patch.object(integration.er, "async_get") as registry,
        ):
            def lookup(platform, domain, unique_id):
                if (platform, domain, unique_id) == ("sensor", integration.DOMAIN, "test_wireless_signal"):
                    return "sensor.renamed_signal"
                return None

            registry.return_value.async_get_entity_id.side_effect = lookup
            registry.return_value.async_get.return_value.config_entry_id = entry.entry_id
            self.assertTrue(await integration.async_setup_entry(hass, entry))
        registry.return_value.async_remove.assert_called_once_with("sensor.renamed_signal")
        coordinator.async_start.assert_awaited_once()
        hass.config_entries.async_unload_platforms.side_effect = [False, True]
        self.assertFalse(await integration.async_unload_entry(hass, entry))
        self.assertIs(hass.data[integration.DOMAIN][entry.entry_id].session, session)
        session.close.assert_not_awaited()
        coordinator.async_stop.assert_not_awaited()
        self.assertTrue(await integration.async_unload_entry(hass, entry))
        self.assertNotIn(integration.DOMAIN, hass.data)
        coordinator.async_stop.assert_awaited_once()
        session.close.assert_awaited_once()
