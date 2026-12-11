"""Config flow for Amcrest Doorbell."""

from __future__ import annotations

import logging

from aiohttp import ClientSession, TCPConnector
import voluptuous as vol

from homeassistant import config_entries
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_PORT, CONF_USERNAME
from homeassistant.core import callback

from .client import (
    SSL_CONTEXT,
    AmcrestDoorbellAuthError,
    AmcrestDoorbellClient,
    AmcrestDoorbellConnectionError,
    AmcrestDoorbellDevice,
)
from .const import DEFAULT_PORT, DOMAIN

_LOGGER = logging.getLogger(__name__)


class AmcrestDoorbellFlowHandler(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle an Amcrest Doorbell config flow."""

    VERSION = 1
    CONNECTION_CLASS = config_entries.CONN_CLASS_LOCAL_POLL

    def __init__(self) -> None:
        self._errors: dict[str, str] = {}
        self._entry_data: dict[str, str | int] | None = None
        self._validated_device: AmcrestDoorbellDevice | None = None
        self._reauth_entry = None

    async def async_step_user(self, user_input: dict | None = None):
        """Handle a user-initiated flow."""
        self._errors = {}

        if user_input is not None:
            device = await self._async_validate_input(user_input)
            if device is not None:
                await self.async_set_unique_id(device.serial_number)
                self._abort_if_unique_id_configured(
                    updates={CONF_HOST: user_input[CONF_HOST], CONF_PORT: user_input[CONF_PORT]}
                )
                return self.async_create_entry(title=device.name, data=user_input)

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_HOST): str,
                    vol.Required(CONF_PORT, default=DEFAULT_PORT): int,
                    vol.Required(CONF_USERNAME): str,
                    vol.Required(CONF_PASSWORD): str,
                }
            ),
            errors=self._errors,
        )

    async def async_step_reauth(self, entry_data: dict):
        """Start reauthentication for an existing config entry."""
        self._reauth_entry = self.hass.config_entries.async_get_entry(self.context["entry_id"])
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict | None = None):
        """Confirm reauthentication credentials."""
        self._errors = {}

        if user_input is not None and self._reauth_entry is not None:
            merged_input = {
                CONF_HOST: self._reauth_entry.data[CONF_HOST],
                CONF_PORT: self._reauth_entry.data[CONF_PORT],
                CONF_USERNAME: user_input[CONF_USERNAME],
                CONF_PASSWORD: user_input[CONF_PASSWORD],
            }
            device = await self._async_validate_input(merged_input)
            if device is not None:
                self.hass.config_entries.async_update_entry(self._reauth_entry, data=merged_input)
                await self.hass.config_entries.async_reload(self._reauth_entry.entry_id)
                return self.async_abort(reason="reauth_successful")

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_USERNAME): str,
                    vol.Required(CONF_PASSWORD): str,
                }
            ),
            errors=self._errors,
        )

    async def _async_validate_input(self, user_input: dict) -> AmcrestDoorbellDevice | None:
        """Validate the provided connection details."""
        connector = TCPConnector(enable_cleanup_closed=True, ssl=SSL_CONTEXT)
        session = ClientSession(connector=connector)
        client = AmcrestDoorbellClient(
            host=user_input[CONF_HOST],
            port=int(user_input[CONF_PORT]),
            username=user_input[CONF_USERNAME],
            password=user_input[CONF_PASSWORD],
            session=session,
        )

        try:
            device = await client.async_get_device()
        except AmcrestDoorbellAuthError:
            self._errors["base"] = "auth"
            return None
        except AmcrestDoorbellConnectionError:
            self._errors["base"] = "cannot_connect"
            return None
        except Exception:
            _LOGGER.exception("Unexpected error while validating Amcrest Doorbell connection")
            self._errors["base"] = "unknown"
            return None
        finally:
            await session.close()

        self._validated_device = device
        return device

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: config_entries.ConfigEntry):
        """Return the options flow handler."""
        return AmcrestDoorbellOptionsFlowHandler(config_entry)


class AmcrestDoorbellOptionsFlowHandler(config_entries.OptionsFlow):
    """Empty options flow for future expansion."""

    def __init__(self, config_entry: config_entries.ConfigEntry) -> None:
        self.config_entry = config_entry

    async def async_step_init(self, user_input: dict | None = None):
        """No options are currently exposed."""
        return self.async_create_entry(title="", data={})