"""Constants for the Amcrest Doorbell integration."""

from datetime import timedelta

DOMAIN = "amcrest_doorbell"
NAME = "Amcrest Doorbell"
MANUFACTURER = "Amcrest"

ATTR_EVENT_CODE = "event_code"
ATTR_EVENT_ACTION = "event_action"

ACTIVE_PROFILE_INDEX = 0

BINARY_SENSOR = "binary_sensor"
EVENT = "event"
LIGHT = "light"
NUMBER = "number"
SWITCH = "switch"
PLATFORMS = [BINARY_SENSOR, EVENT, LIGHT, NUMBER, SWITCH]

DEFAULT_PORT = 80
REQUEST_TIMEOUT_SECONDS = 10
SETUP_TIMEOUT_SECONDS = 15
UPDATE_INTERVAL = timedelta(minutes=1)

DOORBELL_EVENT_RESET_SECONDS = 10
MOTION_EVENT_RESET_SECONDS = 5

EVENT_CODE_DOORBELL = "_CallRemoveMask"
EVENT_CODE_MOTION = "VideoMotion"

CONF_SERIAL_NUMBER = "serial_number"
CONF_DEVICE_NAME = "device_name"
CONF_MODEL = "model"

REDACTED_DIAGNOSTICS_KEYS = {"host", "username", "password"}