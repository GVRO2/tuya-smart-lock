"""Config flow for Tuya Smart Lock."""

import logging

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResult

from .const import (
    CONF_ACCESS_ID,
    CONF_ACCESS_SECRET,
    CONF_API_REGION,
    CONF_DEVICE_ID,
    CONF_DEVICE_NAME,
    CONF_ENABLE_LOCK,
    CONF_ENABLE_UNLOCK,
    CONF_FAIL_CLOSED_REMOTE_UNLOCK,
    CONF_POST_COMMAND_VERIFY_DELAY,
    CONF_RAISE_ON_UNVERIFIED_COMMAND,
    CONF_STATE_VERIFICATION_REQUIRED,
    DOMAIN,
)
from .tuya_api import TuyaCloudApi

_LOGGER = logging.getLogger(__name__)

REGIONS = {
    "eu": "Europe",
    "us": "Americas",
    "cn": "China",
    "in": "India",
}


class TuyaSmartLockConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Tuya Smart Lock."""

    VERSION = 2

    @staticmethod
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> config_entries.OptionsFlow:
        """Get the options flow for this handler."""
        return TuyaSmartLockOptionsFlow(config_entry)

    def __init__(self) -> None:
        self._api: TuyaCloudApi | None = None
        self._credentials: dict = {}
        self._discovered_devices: list[dict] = []
        self._selected_device: dict | None = None

    async def async_step_user(self, user_input: dict | None = None):
        """Step 1: Collect Tuya Cloud credentials."""
        errors = {}

        if user_input is not None:
            api = TuyaCloudApi(
                access_id=user_input[CONF_ACCESS_ID],
                access_secret=user_input[CONF_ACCESS_SECRET],
                region=user_input[CONF_API_REGION],
            )

            if await api.async_test_credentials():
                self._api = api
                self._credentials = user_input
                return await self.async_step_select_device()

            errors["base"] = "invalid_auth"

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_ACCESS_ID): str,
                    vol.Required(CONF_ACCESS_SECRET): str,
                    vol.Required(CONF_API_REGION, default="eu"): vol.In(REGIONS),
                }
            ),
            errors=errors,
        )

    async def async_step_select_device(self, user_input: dict | None = None):
        """Step 2: Discover and select a lock device."""
        errors = {}

        if user_input is not None:
            device_id = user_input[CONF_DEVICE_ID]

            # Find device from discovered list
            selected_device = None
            for device in self._discovered_devices:
                if device["id"] == device_id:
                    selected_device = device
                    break
            
            if not selected_device:
                errors["base"] = "device_not_found"
            else:
                self._selected_device = selected_device
                return await self.async_step_options()

        # Discover devices
        if not self._discovered_devices:
            self._discovered_devices = await self._api.async_discover_devices()

        if not self._discovered_devices:
            return self.async_abort(reason="no_devices_found")

        # Build device selection list
        device_options = {
            device["id"]: f"{device['name']} ({device['category']})"
            for device in self._discovered_devices
        }

        return self.async_show_form(
            step_id="select_device",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_DEVICE_ID): vol.In(device_options),
                }
            ),
            errors=errors,
        )

    async def async_step_options(self, user_input: dict | None = None) -> FlowResult:
        """Step 3: Configure security and verification options."""
        errors = {}

        if user_input is not None:
            device_id = self._selected_device["id"]
            device_name = self._selected_device["name"]
            device_category = self._selected_device["category"]
            
            enable_unlock = user_input.get(CONF_ENABLE_UNLOCK, False)
            fail_closed = user_input.get(CONF_FAIL_CLOSED_REMOTE_UNLOCK, True)
            
            # If unlock is enabled, check remote unlock capability
            if enable_unlock:
                remote_unlock_enabled = await self._api.async_check_remote_unlock(
                    device_id, fail_closed=fail_closed
                )
                
                if not remote_unlock_enabled:
                    errors["base"] = "remote_unlock_disabled"
                    _LOGGER.warning(
                        "Remote unlock not available for device %s (category: %s)",
                        device_id,
                        device_category
                    )
                else:
                    # Mark jtmspro devices as experimental if remote unlock is enabled
                    if device_category in ("jtmspro", "videolock"):
                        _LOGGER.info(
                            "Device %s (category: %s) with remote unlock enabled - marked as experimental",
                            device_id,
                            device_category
                        )
            
            if not errors:
                # Set unique ID and check not already configured
                await self.async_set_unique_id(device_id)
                self._abort_if_unique_id_configured()

                return self.async_create_entry(
                    title=device_name,
                    data={
                        CONF_ACCESS_ID: self._credentials[CONF_ACCESS_ID],
                        CONF_ACCESS_SECRET: self._credentials[CONF_ACCESS_SECRET],
                        CONF_API_REGION: self._credentials[CONF_API_REGION],
                        CONF_DEVICE_ID: device_id,
                        CONF_DEVICE_NAME: device_name,
                        "category": device_category,
                    },
                    options={
                        CONF_ENABLE_UNLOCK: enable_unlock,
                        CONF_ENABLE_LOCK: user_input.get(CONF_ENABLE_LOCK, True),
                        CONF_POST_COMMAND_VERIFY_DELAY: user_input.get(
                            CONF_POST_COMMAND_VERIFY_DELAY, 5
                        ),
                        CONF_FAIL_CLOSED_REMOTE_UNLOCK: fail_closed,
                        CONF_STATE_VERIFICATION_REQUIRED: user_input.get(
                            CONF_STATE_VERIFICATION_REQUIRED, True
                        ),
                        CONF_RAISE_ON_UNVERIFIED_COMMAND: user_input.get(
                            CONF_RAISE_ON_UNVERIFIED_COMMAND, True
                        ),
                    },
                )

        # Show options form
        return self.async_show_form(
            step_id="options",
            data_schema=vol.Schema(
                {
                    vol.Optional(
                        CONF_ENABLE_UNLOCK,
                        default=False,
                    ): bool,
                    vol.Optional(
                        CONF_ENABLE_LOCK,
                        default=True,
                    ): bool,
                    vol.Optional(
                        CONF_POST_COMMAND_VERIFY_DELAY,
                        default=5,
                    ): vol.All(vol.Coerce(int), vol.Range(min=1, max=30)),
                    vol.Optional(
                        CONF_FAIL_CLOSED_REMOTE_UNLOCK,
                        default=True,
                    ): bool,
                    vol.Optional(
                        CONF_STATE_VERIFICATION_REQUIRED,
                        default=True,
                    ): bool,
                    vol.Optional(
                        CONF_RAISE_ON_UNVERIFIED_COMMAND,
                        default=True,
                    ): bool,
                }
            ),
            errors=errors,
        )


class TuyaSmartLockOptionsFlow(config_entries.OptionsFlow):
    """Handle options flow for Tuya Smart Lock."""

    def __init__(self, config_entry: config_entries.ConfigEntry) -> None:
        """Initialize options flow."""
        self._config_entry = config_entry

    async def async_step_init(self, user_input: dict | None = None) -> FlowResult:
        """Manage the options."""
        errors = {}

        if user_input is not None:
            enable_unlock = user_input.get(CONF_ENABLE_UNLOCK, False)
            fail_closed = user_input.get(CONF_FAIL_CLOSED_REMOTE_UNLOCK, True)
            
            # If unlock is being enabled, verify remote unlock capability
            if enable_unlock and not self._config_entry.options.get(CONF_ENABLE_UNLOCK, False):
                # Need API instance to check
                api = TuyaCloudApi(
                    access_id=self._config_entry.data[CONF_ACCESS_ID],
                    access_secret=self._config_entry.data[CONF_ACCESS_SECRET],
                    region=self._config_entry.data[CONF_API_REGION],
                )
                
                device_id = self._config_entry.data[CONF_DEVICE_ID]
                remote_unlock_enabled = await api.async_check_remote_unlock(
                    device_id, fail_closed=fail_closed
                )
                
                if not remote_unlock_enabled:
                    errors["base"] = "remote_unlock_disabled"
                    _LOGGER.warning(
                        "Remote unlock not available for device %s - cannot enable unlock",
                        device_id
                    )
            
            if not errors:
                return self.async_create_entry(title="", data=user_input)

        # Show options form with current values
        options = self._config_entry.options
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Optional(
                        CONF_ENABLE_UNLOCK,
                        default=options.get(CONF_ENABLE_UNLOCK, False),
                    ): bool,
                    vol.Optional(
                        CONF_ENABLE_LOCK,
                        default=options.get(CONF_ENABLE_LOCK, True),
                    ): bool,
                    vol.Optional(
                        CONF_POST_COMMAND_VERIFY_DELAY,
                        default=options.get(CONF_POST_COMMAND_VERIFY_DELAY, 5),
                    ): vol.All(vol.Coerce(int), vol.Range(min=1, max=30)),
                    vol.Optional(
                        CONF_FAIL_CLOSED_REMOTE_UNLOCK,
                        default=options.get(CONF_FAIL_CLOSED_REMOTE_UNLOCK, True),
                    ): bool,
                    vol.Optional(
                        CONF_STATE_VERIFICATION_REQUIRED,
                        default=options.get(CONF_STATE_VERIFICATION_REQUIRED, True),
                    ): bool,
                    vol.Optional(
                        CONF_RAISE_ON_UNVERIFIED_COMMAND,
                        default=options.get(CONF_RAISE_ON_UNVERIFIED_COMMAND, True),
                    ): bool,
                }
            ),
            errors=errors,
        )
