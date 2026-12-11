"""AD410 app calibration and optional device capabilities."""

import unittest
from unittest.mock import AsyncMock, Mock

from custom_components.amcrest_doorbell.client import AmcrestDoorbellClient, AmcrestDoorbellError
from custom_components.amcrest_doorbell.settings import MOTION_WINDOW, human_rule_prefix, motion_settings, sd_usage


def human_rule(index, target="Human"):
    prefix = f"table.VideoAnalyseRule[0][{index}]"
    return {prefix + ".Type": "CrossRegionDetection", prefix + ".ObjectTypes[0]": target,
            prefix + ".Enable": "false", prefix + ".Config.Sensitivity": "6"}


class SettingsTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.client = AmcrestDoorbellClient("localhost", 80, "", "", Mock())

    async def test_motion_round_trip_and_other_pairs(self):
        for level, (sensitivity, threshold) in enumerate([(40, 20), (40, 8), (60, 8), (70, 3), (80, 1)], start=1):
            self.client._get = AsyncMock(return_value={"OK": "OK"})
            await self.client.async_set_setting("motion_sensitivity", level)
            command = self.client._get.await_args.args[0]
            self.assertEqual(command.split("&")[1:], [f"{MOTION_WINDOW}.Sensitive={sensitivity}",
                                                       f"{MOTION_WINDOW}.Threshold={threshold}"])
            data = {f"table.{MOTION_WINDOW}.Sensitive": str(sensitivity), f"table.{MOTION_WINDOW}.Threshold": str(threshold)}
            self.assertEqual(motion_settings(data)["motion_sensitivity"], level)
        data[f"table.{MOTION_WINDOW}.Threshold"] = "5"
        self.assertIsNone(motion_settings(data)["motion_sensitivity"])

    async def test_rule_selection_and_human_levels(self):
        rules = {**human_rule(0, "Vehicle"), **human_rule(2)}
        self.assertEqual(human_rule_prefix(rules), "table.VideoAnalyseRule[0][2]")
        for choice, value in (("low", "1"), ("medium", "6"), ("high", "10")):
            self.client._get = AsyncMock(side_effect=[rules, {"OK": "OK"}])
            await self.client.async_set_setting("human_sensitivity", choice)
            self.assertTrue(self.client._get.await_args.args[0].endswith(f"&VideoAnalyseRule[0][2].Config.Sensitivity={value}"))
        self.client._get = AsyncMock(return_value={**rules, **human_rule(3)})
        with self.assertRaises(AmcrestDoorbellError):
            await self.client.async_set_setting("human_detection", False)
        self.client._get.assert_awaited_once()
        mixed = {**human_rule(1), "table.VideoAnalyseRule[0][1].ObjectTypes[1]": "Vehicle"}
        self.assertIsNone(human_rule_prefix(mixed))

    async def test_record_and_manual_reboot(self):
        self.client._get = AsyncMock(return_value={"OK": "OK"})
        await self.client.async_set_setting("record_audio", False)
        self.client._get.assert_awaited_with("/cgi-bin/configManager.cgi?action=setConfig&Record[0].SaveAudio=false")
        await self.client.async_reboot()
        self.client._get.assert_awaited_with("/cgi-bin/magicBox.cgi?action=reboot")
        self.client._get.return_value = {"Error": "Error"}
        with self.assertRaises(AmcrestDoorbellError):
            await self.client.async_set_setting("record_audio", True)

    def test_sd_empty_full_missing_and_bad_readings(self):
        part = "list.info[0].Detail[0]"
        data = {"list.info[0].State": "Success", part + ".Path": "/mnt/sd", part + ".IsError": "false",
                part + ".TotalBytes": "2147483648.000000", part + ".UsedBytes": "0.000000"}
        self.assertEqual(sd_usage(data), {"sd_card_used": 0, "sd_card_available": 2})
        data[part + ".UsedBytes"] = "2147483648"
        self.assertEqual(sd_usage(data)["sd_card_available"], 0)
        for key, value in ((".UsedBytes", "99999999999"), (".IsError", "true"), (".Path", "/mnt/other"),
                           (".TotalBytes", "NaN"), (".UsedBytes", "")):
            self.assertEqual(sd_usage({**data, part + key: value}), {})
        self.assertEqual(sd_usage({}), {})
