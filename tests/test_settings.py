"""AD410 app calibration and optional device capabilities."""

import unittest
from unittest.mock import AsyncMock, Mock
from urllib.parse import parse_qs, urlsplit

from custom_components.amcrest_doorbell import AmcrestDoorbellDataUpdateCoordinator
from custom_components.amcrest_doorbell.client import AmcrestDoorbellClient, AmcrestDoorbellError
from custom_components.amcrest_doorbell.settings import MOTION_WINDOW, human_rule_prefix, motion_settings, sd_usage


def human_rule(index, target="Human"):
    prefix = f"table.VideoAnalyseRule[0][{index}]"
    return {prefix + ".Type": "CrossRegionDetection", prefix + ".ObjectTypes[0]": target,
            prefix + ".Enable": "false", prefix + ".Config.Sensitivity": "6"}


class SettingsTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.client = AmcrestDoorbellClient("localhost", 80, "", "", Mock())

    async def test_white_light_modes_and_retained_strobe_while_off(self):
        prefix = "Lighting_V2[0][0][1]"
        for choice, mode, state in (("steady", "ForceOn", "On"), ("strobe", "ForceOn", "Flicker"), ("off", "Off", "Flicker")):
            self.client.async_get_lighting_v2 = AsyncMock(return_value={})
            self.client._get = AsyncMock(return_value={"OK": "OK"})
            await self.client.async_set_setting("white_light_mode", choice)
            query = parse_qs(urlsplit(self.client._get.await_args.args[0]).query)
            expected = {"action": ["setConfig"], prefix + ".Mode": [mode]}
            if choice != "off":
                expected[prefix + ".State"] = [state]
            self.assertEqual(query, expected)
            raw = {"table." + prefix + ".Mode": mode, "table." + prefix + ".State": state}
            self.assertEqual(AmcrestDoorbellDataUpdateCoordinator._white_light_mode(raw), choice)

    async def test_strobe_to_steady_cycles_power(self):
        prefix = "Lighting_V2[0][0][1]"
        self.client.async_get_lighting_v2 = AsyncMock(return_value={
            "table." + prefix + ".Mode": "ForceOn", "table." + prefix + ".State": "Flicker",
        })
        self.client._get = AsyncMock(return_value={"OK": "OK"})
        await self.client.async_set_setting("white_light_mode", "steady")
        commands = [parse_qs(urlsplit(call.args[0]).query) for call in self.client._get.await_args_list]
        self.assertEqual(commands, [
            {"action": ["setConfig"], prefix + ".Mode": ["Off"]},
            {"action": ["setConfig"], prefix + ".Mode": ["ForceOn"], prefix + ".State": ["On"]},
        ])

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

    async def test_tones_encode_filenames_and_read_back_labels(self):
        for label in ("Classic Doorbell", "Four-Tone Doorbell", "Melody"):
            self.client._get = AsyncMock(return_value={"OK": "OK"})
            await self.client.async_set_setting("doorbell_tone", label)
            query = urlsplit(self.client._get.await_args.args[0]).query
            self.assertNotIn("+", query)
            if " " in label:
                self.assertIn("%20", query)
            args = parse_qs(query)
            self.assertEqual(args["VideoTalkPhoneGeneral.RingFile"], [label + ".mp3"])
            self.client._get.return_value = {"table.VideoTalkPhoneGeneral.RingFile": label + ".mp3"}
            self.assertEqual((await self.client.async_get_doorbell_volumes())["doorbell_tone"], label)
        with self.assertRaises(ValueError):
            await self.client.async_set_setting("doorbell_tone", "custom.mp3")

    async def test_night_vision_matches_ir_and_camera_color(self):
        for label, ir, color in (("on", "ForceOn", "2"), ("off", "Off", "0"), ("auto", "Auto", "1")):
            lights = {}
            for profile in (0, 1):
                prefix = f"table.Lighting_V2[0][{profile}][0]"
                lights[prefix + ".LightType"] = "InfraredLight"
                lights[prefix + ".Mode"] = ir
            image = {"table.VideoInOptions[0].DayNightColor": color, "table.VideoInOptions[0].WideDynamicRange": "0"}
            self.client._get = AsyncMock(return_value=image)
            self.assertEqual(await self.client.async_get_image_settings(lights), {"night_vision_mode": label, "wdr_enabled": False})
            self.client._get.side_effect = [lights, image]
            await self.client.async_set_setting("night_vision_mode", label)
            self.assertFalse(any("setConfig" in call.args[0] for call in self.client._get.await_args_list))
        self.client._get = AsyncMock(return_value=image)
        lights["table.Lighting_V2[0][0][0].Mode"] = "Off"
        self.assertIsNone((await self.client.async_get_image_settings(lights))["night_vision_mode"])
        lights["table.Lighting_V2[0][0][0].LightType"] = "WhiteLight"
        self.assertNotIn("night_vision_mode", await self.client.async_get_image_settings(lights))

    async def test_wdr_and_dst_fields(self):
        for key, field, enabled in (("dst_enabled", "Locales.DSTEnable", "true"),
                                    ("wdr_enabled", "VideoInOptions[0].WideDynamicRange", "1")):
            self.client._get = AsyncMock(return_value={"OK": "OK"})
            await self.client.async_set_setting(key, True)
            self.assertEqual(parse_qs(urlsplit(self.client._get.await_args.args[0]).query)[field], [enabled])

    async def test_encoder_profiles_and_device_reported_fps(self):
        from custom_components.amcrest_doorbell.settings import video_settings

        caps = {f"caps.MainFormat[{i}].Video.ResolutionTypes": "1440x1080,2560x1920" for i in range(3)}
        for label, w, h, rate in (("2K", "2560", "1920", "2048"), ("1080p", "1440", "1080", "1024")):
            self.client._get = AsyncMock(side_effect=[caps, {"OK": "OK"}])
            await self.client.async_set_setting("video_preset", label)
            fields = parse_qs(urlsplit(self.client._get.await_args.args[0]).query)
            fields.pop("action")
            expected = {f"Encode[0].MainFormat[{i}].Video.{key}": [value] for i in range(3)
                        for key, value in (("Width", w), ("Height", h), ("resolution", w + "x" + h), ("BitRate", rate))}
            self.assertEqual(fields, expected)
            data = {"table." + k: v[0] for k, v in fields.items()}
            self.assertNotIn("frame_rate", video_settings(data))
            data["table.Encode[0].MainFormat[0].Video.FPS"] = "12"
            self.assertEqual(video_settings(data), {"video_preset": label, "video_resolution": w + "×" + h, "frame_rate": 12})
        caps.pop("caps.MainFormat[1].Video.ResolutionTypes")
        self.client._get = AsyncMock(return_value=caps)
        with self.assertRaises(AmcrestDoorbellError):
            await self.client.async_set_setting("video_preset", "2K")
        self.client._get.assert_awaited_once()

    async def test_ad410_diagnostics_use_only_the_existing_coordinator(self):
        """An extra signal coordinator can interrupt RTSP with active Wi-Fi scans."""
        from custom_components.amcrest_doorbell.const import DOMAIN
        from custom_components.amcrest_doorbell.sensor import async_setup_entry

        coordinator = Mock(device=Mock(model="AD410", serial_number="test"))
        hass = Mock(data={DOMAIN: {"doorbell": Mock(coordinator=coordinator)}})
        entities = []
        await async_setup_entry(hass, Mock(entry_id="doorbell"), entities.extend)
        self.assertTrue(all(entity.coordinator is coordinator for entity in entities))
        self.assertCountEqual(
            [entity.unique_id for entity in entities],
            ["test_sd_card_used", "test_sd_card_available", "test_video_resolution",
             "test_frame_rate", "test_wireless_mac", "test_schedule_periods"],
        )

    def test_saved_schedule_independent_of_enabled_state(self):
        from custom_components.amcrest_doorbell.settings import schedule_periods

        prefix = "table.Lighting_V2[0][0][1]."
        rows = {prefix + "LightType": "WhiteLight", prefix + "TimeSectionEnable": "false"}
        for day in range(7):
            rows[prefix + f"TimeSection[{day}][0]"] = "1 17:00:00-24:00:00"
            rows[prefix + f"TimeSection[{day}][1]"] = "0 00:00:00-24:00:00"
        self.assertEqual(schedule_periods(rows)["Sunday"], ["17:00:00–24:00:00"])
        self.assertEqual(len(schedule_periods(rows)), 7)
        rows[prefix + "TimeSection[6][0]"] = "bad"
        self.assertIsNone(schedule_periods(rows))

    def test_off_mode_wins_over_stale_lamp_state(self):
        prefix = "table.Lighting_V2[0][0][0]"
        power = AmcrestDoorbellDataUpdateCoordinator._lighting_is_on
        for mode, state, expected in (("Off", "On", False), ("ForceOn", "Off", True),
                                      ("Auto", "Off", False), ("Auto", "On", True),
                                      ("Auto", "unknown", None)):
            self.assertIs(power({prefix + ".Mode": mode, prefix + ".State": state}, 0), expected)

    async def test_timeout_after_infrared_write_reads_back_without_resending(self):
        def lights(mode):
            return {f"table.Lighting_V2[0][{i}][0].{field}": value for i in (0, 1)
                    for field, value in (("LightType", "InfraredLight"), ("Mode", mode), ("State", "On"))}
        image = "table.VideoInOptions[0].DayNightColor"
        self.client._get = AsyncMock(side_effect=[
            lights("Auto"), {image: "1"}, TimeoutError(), {image: "1"}, {image: "0"}, {"OK": "OK"},
        ])
        await self.client.async_set_setting("night_vision_mode", "off")
        writes = [parse_qs(urlsplit(call.args[0]).query) for call in self.client._get.await_args_list
                  if "action=setConfig" in call.args[0]]
        self.assertEqual(writes, [
            {"action": ["setConfig"], "VideoInOptions[0].DayNightColor": ["0"]},
            {"action": ["setConfig"], "Lighting_V2[0][0][0].Mode": ["Off"], "Lighting_V2[0][1][0].Mode": ["Off"]},
        ])

    async def test_infrared_brightness_confirms_both_ir_profiles(self):
        lights = {f"table.Lighting_V2[0][{i}][0].{k}": raw for i in (0, 1)
                  for k, raw in (("LightType", "InfraredLight"), ("Mode", "ForceOn"),
                                 ("MiddleLight[0].Light", "30"))}
        image = {"table.VideoInOptions[0].DayNightColor": "2"}
        for accepted in (True, False):
            actual = dict(lights)
            if not accepted:
                actual["table.Lighting_V2[0][1][0].MiddleLight[0].Light"] = "20"
            self.client._get = AsyncMock(side_effect=[lights, image, actual])
            if accepted:
                await self.client.async_set_setting("night_vision_mode", "on", brightness=30)
            else:
                with self.assertRaisesRegex(AmcrestDoorbellError, "brightness"):
                    await self.client.async_set_setting("night_vision_mode", "on", brightness=30)

    async def test_deterrence_uses_only_motion_and_unique_human_rule(self):
        motion_key = "MotionDetect[0].EventHandler.FlashEnable"
        human_key = "VideoAnalyseRule[0][2].EventHandler.FlashEnable"
        def tables(motion, human):
            return [{"table." + motion_key: motion},
                    {**human_rule(1, "Vehicle"), **human_rule(2), "table." + human_key: human}]
        for enabled in (True, False):
            wanted = str(enabled).lower()
            old = str(not enabled).lower()
            self.client._get = AsyncMock(side_effect=[*tables(old, old), {"OK": "OK"}, {"OK": "OK"}, *tables(wanted, wanted)])
            await self.client.async_set_setting("deterrence_on_motion", enabled)
            writes = [parse_qs(urlsplit(call.args[0]).query) for call in self.client._get.await_args_list[2:4]]
            self.assertEqual(writes, [{"action": ["setConfig"], motion_key: [wanted]},
                                      {"action": ["setConfig"], human_key: [wanted]}])
        self.client._get = AsyncMock(side_effect=[*tables("false", "false"), {"OK": "OK"}, {"OK": "OK"},
                                                 *tables("true", "false"), {"OK": "OK"}])
        with self.assertRaisesRegex(AmcrestDoorbellError, "both motion lighting flags"):
            await self.client.async_set_setting("deterrence_on_motion", True)
        self.assertTrue(self.client._get.await_args.args[0].endswith(motion_key + "=false"))
        self.client._get = AsyncMock(side_effect=[*tables("true", "false"), {}])
        self.assertIsNone((await self.client.async_get_detection_settings())["deterrence_on_motion"])

    async def test_title_overlays_are_independent(self):
        self.client._get = AsyncMock(return_value={
            "table.VideoWidget[0].TimeTitle.EncodeBlend": "true",
            "table.VideoWidget[0].TimeTitle.PreviewBlend": "true",
            "table.VideoWidget[0].ChannelTitle.EncodeBlend": "false",
            "table.VideoWidget[0].ChannelTitle.PreviewBlend": "true",
        })
        self.assertEqual(await self.client.async_get_video_overlays(),
                         {"timestamp_overlay": True, "camera_name_overlay": None})
        for key, title in (("timestamp_overlay", "TimeTitle"), ("camera_name_overlay", "ChannelTitle")):
            self.client._get = AsyncMock(return_value={"OK": "OK"})
            await self.client.async_set_setting(key, False)
            self.assertEqual(parse_qs(urlsplit(self.client._get.await_args.args[0]).query), {
                "action": ["setConfig"], f"VideoWidget[0].{title}.EncodeBlend": ["false"],
                f"VideoWidget[0].{title}.PreviewBlend": ["false"],
            })

    async def test_schedule_only_changes_white_light_enable(self):
        p = "Lighting_V2[0][0][1]"
        lights = {"table." + p + ".LightType": "WhiteLight", "table." + p + ".TimeSectionEnable": "false",
                  "table." + p + ".TimeSection[0][0]": "1 17:00:00-24:00:00"}
        self.client._get = AsyncMock(side_effect=[lights, {"OK": "OK"}])
        await self.client.async_set_setting("night_light_schedule", True)
        fields = parse_qs(urlsplit(self.client._get.await_args.args[0]).query)
        self.assertEqual(fields, {"action": ["setConfig"], p + ".TimeSectionEnable": ["true"]})
        lights["table." + p + ".LightType"] = "InfraredLight"
        self.client._get = AsyncMock(return_value=lights)
        with self.assertRaisesRegex(AmcrestDoorbellError, "white light schedule"):
            await self.client.async_set_setting("night_light_schedule", False)
        self.client._get.assert_awaited_once()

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
