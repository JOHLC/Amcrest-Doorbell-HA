# Amcrest Doorbell for Home Assistant

Connect an Amcrest AD410 doorbell to Home Assistant over the local network. Use the doorbell ring event to trigger an automation on each press, or use the binary sensors for button presses and motion. The integration also exposes controls for the ring, infrared, and white lights, motion detection, the logo overlay, and speaker and microphone volume.

## Install

1. [Open Amcrest Doorbell in Home Assistant Marketplace](https://my.home-assistant.io/redirect/marketplace_repository/?owner=JOHLC&repository=Amcrest-Doorbell-HA&category=integration). Confirm the custom repository and select **Install**. To add it manually, use `https://github.com/JOHLC/Amcrest-Doorbell-HA` and choose **Integration**.
2. Restart Home Assistant when prompted.
3. Open **Settings → Devices & services → Add integration** and select **Amcrest Doorbell**. Enter the doorbell’s local hostname or IP address, port (default `80`), and device credentials.

If the doorbell is already configured from a manual installation, keep its existing entry when you switch to Marketplace.

## Support

When reporting a problem, include the doorbell model and firmware, the Home Assistant version, the integration version, and the relevant log message. [Report an issue](https://github.com/JOHLC/Amcrest-Doorbell-HA/issues) · [Amcrest HTTP API documentation](https://support.amcrest.com/hc/en-us/articles/360001295952-Amcrest-HTTP-API-SDK)

The Amcrest icon and wordmark come from the [Home Assistant brands collection](https://github.com/home-assistant/brands/tree/master/core_integrations/amcrest).
