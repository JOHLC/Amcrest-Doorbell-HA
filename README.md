# Amcrest Doorbell for Home Assistant

Connect an Amcrest AD410 doorbell to Home Assistant over the local network. Use the doorbell ring event to trigger an automation on each press, or use the binary sensors for button presses and motion. The integration also exposes controls for the ring, infrared, and white lights, motion detection, the logo overlay, and speaker and microphone volume.

## Install

1. [Open Amcrest Doorbell in Home Assistant Marketplace](https://my.home-assistant.io/redirect/marketplace_repository/?owner=JOHLC&repository=Amcrest-Doorbell-HA&category=integration). Confirm the custom repository and select **Install**. To add it manually, use `https://github.com/JOHLC/Amcrest-Doorbell-HA` and choose **Integration**.
2. Restart Home Assistant when prompted.
3. Open **Settings → Devices & services → Add integration** and select **Amcrest Doorbell**. Enter the doorbell’s local hostname or IP address, port (default `80`), and device credentials.

If the doorbell is already configured from a manual installation, keep its existing entry when you switch to Marketplace.

## Talk and ring volume

**Talk volume** and **Ring volume** set the corresponding `VideoTalkPhoneGeneral` fields on doorbells that report them. After a write, Home Assistant reads the configuration again. The slider and its **Reported talk volume** or **Reported ring volume** sensor display the value returned by the doorbell. Changes made outside Home Assistant appear on its next settings poll (about one minute).

These named controls replace **Speaker volume 1** and **Speaker volume 2**, which addressed separate generic outputs. Automations that used the old sliders can select the named control for the intended function.

On an AD410 running firmware `1.000.00AC002.0.R`, changing each HA slider independently and reopening Amcrest Smart Home confirmed these app labels:

| Home Assistant slider | Read-only sensor | Firmware field | Amcrest Smart Home |
| --- | --- | --- | --- |
| Talk volume | Reported talk volume | `VideoTalkPhoneGeneral.TalkVolume` | Speaker volume |
| Ring volume | Reported ring volume | `VideoTalkPhoneGeneral.RingVolume` | Siren volume |

Each test changed only its matching app value. The generic audio outputs and the separate `Sound.AlarmSoundVolume` field stayed at their original values. These checks verified the setting displayed in the app without activating the siren or making a call.

## Event stream diagnostics

The motion sensor follows `VideoMotion` state transitions. The doorbell event and pressed sensor use the same explicit `_DoTalkAction_` invitation as **Last confirmed ring**. A repeated invitation for the same call during the ten-second press pulse counts once. Other camera messages stay internal. Download the integration diagnostics to see the most recent event code, action, and receive time.

Open the doorbell device under **Settings → Devices & services → Amcrest Doorbell**. Under **Diagnostic**, **Event stream** shows whether Home Assistant is receiving heartbeats or events. The integration requests a heartbeat every five seconds. If the stream closes or a message stalls for 20 seconds, the sensor disconnects and the integration retries after five seconds.

**Last heartbeat** shows when Home Assistant received a heartbeat, even when the doorbell is quiet. Its displayed timestamp refreshes at most once a minute during normal operation. Download the integration diagnostics to see the latest heartbeat. **Last confirmed ring** records the most recent doorbell call invitation (`_DoTalkAction_` with `Invite`) received by this integration. It stays empty until the first invitation and is restored across normal Home Assistant restarts.

## Support

When reporting a problem, include the doorbell model and firmware, the Home Assistant version, the integration version, and the relevant log message. [Report an issue](https://github.com/JOHLC/Amcrest-Doorbell-HA/issues) · [Amcrest HTTP API documentation](https://support.amcrest.com/hc/en-us/articles/360001295952-Amcrest-HTTP-API-SDK)

The Amcrest icon and wordmark come from the [Home Assistant brands collection](https://github.com/home-assistant/brands/tree/master/core_integrations/amcrest).
