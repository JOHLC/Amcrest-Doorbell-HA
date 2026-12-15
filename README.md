# Amcrest Doorbell for Home Assistant

Connect an Amcrest AD410 doorbell to Home Assistant over the local network. The doorbell event is the device’s main entity and fires on each confirmed ring. A separate binary sensor reports motion. The legacy button-press binary sensor is available for existing automations and defaults to disabled on new installations.

## Install

1. [Open Amcrest Doorbell in Home Assistant Marketplace](https://my.home-assistant.io/redirect/marketplace_repository/?owner=JOHLC&repository=Amcrest-Doorbell-HA&category=integration). Confirm the custom repository and select **Install**. To add it manually, use `https://github.com/JOHLC/Amcrest-Doorbell-HA` and choose **Integration**.
2. Restart Home Assistant when prompted.
3. Open **Settings → Devices & services → Add integration** and select **Amcrest Doorbell**. Enter the doorbell’s local hostname or IP address, port (default `80`), and device credentials.

If the doorbell is already configured from a manual installation, keep its existing entry when you switch to Marketplace.

## Speaker and siren volume

**Speaker volume** and **Siren volume** set the corresponding `VideoTalkPhoneGeneral` fields. After a write, Home Assistant reads the configuration again. Each slider displays the value returned by the doorbell. For templates and automations that previously read the reported-volume sensors, use the corresponding number entity. Changes made outside Home Assistant appear on its next settings poll (about one minute). Existing Talk and Ring entity IDs continue to work.

These named controls replace **Speaker volume 1** and **Speaker volume 2**, which addressed separate generic outputs. Automations that used the old sliders can select the named control for the intended function.

On an AD410 running firmware `1.000.00AC002.0.R`, changing each HA slider independently and reopening Amcrest Smart Home confirmed these app labels:

| Home Assistant slider | Firmware field | Amcrest Smart Home |
| --- | --- | --- |
| Speaker volume | `VideoTalkPhoneGeneral.TalkVolume` | Speaker volume |
| Siren volume | `VideoTalkPhoneGeneral.RingVolume` | Siren volume |

Each test changed only its matching app value. The generic audio outputs and the separate `Sound.AlarmSoundVolume` field stayed at their original values. These checks verified the setting displayed in the app without activating the siren or making a call.

## AD410 settings and SD card

**Doorbell button light** controls the illuminated ring around the physical button. **Floodlight** controls the white lamp, with Steady and Strobe effects. **Timestamp overlay** and **Camera name overlay** control their respective video labels. **Record audio** controls the local recording audio flag. **Microphone input volume** adjusts the input at the door. **Speaker volume** controls playback at the door.

**Human detection** controls the channel's human-only region rule. **Human Detection sensitivity** offers Low, Medium, and High. **Motion sensitivity** offers the five app levels and changes the sensitivity and threshold together in the first motion window. These mappings were measured on firmware `1.000.00AC002.0.R`. An unrecognized pair shows as unknown. After a write, Home Assistant reads the setting back. The human controls require exactly one matching rule.

The AD410 Wi-Fi signal sensor has been retired. Its active network scan could briefly interrupt live video and recordings. Use the signal level reported by your access point if you need this diagnostic. The wireless MAC address sensor remains available.

**SD card used** and **SD card available** report GiB for the mounted card. Storage and encoder diagnostics refresh every five minutes. **Video resolution** and **Video frame rate** display the dimensions and configured FPS reported by the main encoder.

**Doorbell tone** selects Classic Doorbell, Four-Tone Doorbell, or Melody. **Night vision mode** sets On, Off, or Auto for the infrared lights and the camera’s color mode together. **Wide dynamic range (WDR)** controls image processing in high-contrast scenes. **Daylight saving time** sets the local camera clock’s DST flag.

**Motion lighting** controls the flash flags on motion and on the human-only detection rule. If the two flags disagree, its state is unknown until they agree again. **Floodlight schedule** enables or disables the saved floodlight time windows. The Night light schedule periods sensor reports the saved times even while disabled. Its attributes list the windows for each day. Edit the times in the Amcrest app.

Use **Night vision mode** to select On, Off, or Auto. The **Infrared active** diagnostic shows the lamp status reported by the camera in Auto and follows the forced setting in On or Off. It uses the existing settings poll. When upgrading from a version with an AD410 Infrared light entity, migrate any light actions to the night vision selector and use the diagnostic for state conditions.

**Video resolution preset** applies the same encoder profiles as the app. The 1080p preset uses 1440×1080 at 1024 kbps and 2K uses 2560×1920 at 2048 kbps. The selector checks the camera’s advertised resolutions before writing. It leaves frame rate and the substream alone. Settings are read back after a change. **Restart doorbell** sends a manual reboot command.

## Event stream diagnostics

The motion sensor follows `VideoMotion` state transitions. The doorbell event and pressed sensor use the same explicit `_DoTalkAction_` invitation as **Last confirmed ring**. A repeated invitation for the same call during the ten-second press pulse counts once. Other camera messages stay internal. Download the integration diagnostics to see the most recent event code, action, and receive time.

Open the doorbell device under **Settings → Devices & services → Amcrest Doorbell**. Under **Diagnostic**, **Event stream** shows whether Home Assistant is receiving heartbeats or events. The integration requests a heartbeat every five seconds. If the stream closes or a message stalls for 20 seconds, the sensor disconnects and the integration retries after five seconds.

**Last heartbeat** shows when Home Assistant received a heartbeat, even when the doorbell is quiet. Its displayed timestamp refreshes at most once a minute during normal operation. Download the integration diagnostics to see the latest heartbeat. **Last confirmed ring** records the most recent doorbell call invitation (`_DoTalkAction_` with `Invite`) received by this integration. It stays empty until the first invitation and is restored across normal Home Assistant restarts.

## Support

When reporting a problem, include the doorbell model and firmware, the Home Assistant version, the integration version, and the relevant log message. [Report an issue](https://github.com/JOHLC/Amcrest-Doorbell-HA/issues) · [Amcrest HTTP API documentation](https://support.amcrest.com/hc/en-us/articles/360001295952-Amcrest-HTTP-API-SDK)

The integration code is available under the [MIT License](LICENSE). The Amcrest icon and wordmark come from the [Home Assistant brands collection](https://github.com/home-assistant/brands/tree/master/core_integrations/amcrest) and are excluded from the code license.
