"""Lock entity for Tuya Smart Lock."""

import asyncio
import logging
from datetime import datetime
from typing import Any

from homeassistant.components.lock import LockEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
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

_LOGGER = logging.getLogger(__name__)

DEFAULT_AUTO_LOCK_DELAY = 3
DEFAULT_VERIFY_DELAY = 5


def get_config_bool(entry: ConfigEntry, key: str, default: bool) -> bool:
    """Get boolean config value from options with fallback to data."""
    return entry.options.get(key, entry.data.get(key, default))


def get_config_int(entry: ConfigEntry, key: str, default: int) -> int:
    """Get integer config value from options with fallback to data."""
    return entry.options.get(key, entry.data.get(key, default))


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up lock entity from config entry."""
    data = hass.data[DOMAIN][entry.entry_id]
    api = data["api"]
    coordinator = data["coordinator"]
    entry_data = data["entry_data"]
    device_id = entry_data[CONF_DEVICE_ID]
    device_name = entry_data[CONF_DEVICE_NAME]
    device_category = entry_data.get("category", "unknown")

    # Read configuration options with fallback to data
    enable_unlock = get_config_bool(entry, CONF_ENABLE_UNLOCK, False)
    enable_lock = get_config_bool(entry, CONF_ENABLE_LOCK, True)
    verify_delay = get_config_int(entry, CONF_POST_COMMAND_VERIFY_DELAY, DEFAULT_VERIFY_DELAY)
    fail_closed = get_config_bool(entry, CONF_FAIL_CLOSED_REMOTE_UNLOCK, True)
    state_verification_required = get_config_bool(entry, CONF_STATE_VERIFICATION_REQUIRED, True)
    raise_on_unverified = get_config_bool(entry, CONF_RAISE_ON_UNVERIFIED_COMMAND, True)

    # Read auto_lock_time from device (for informational purposes only)
    auto_lock_time = await api.async_get_auto_lock_time(device_id)
    if auto_lock_time is None:
        auto_lock_time = DEFAULT_AUTO_LOCK_DELAY

    async_add_entities([
        TuyaSmartLock(
            api,
            coordinator,
            device_id,
            device_name,
            device_category,
            auto_lock_time,
            enable_unlock,
            enable_lock,
            verify_delay,
            fail_closed,
            state_verification_required,
            raise_on_unverified,
        )
    ])


class TuyaSmartLock(CoordinatorEntity, LockEntity):
    """Lock entity that controls a Tuya smart lock via Cloud API."""

    _attr_has_entity_name = True
    _attr_name = None
    _attr_should_poll = False

    def __init__(
        self,
        api,
        coordinator,
        device_id: str,
        device_name: str,
        device_category: str,
        auto_lock_time: int,
        enable_unlock: bool = False,
        enable_lock: bool = True,
        verify_delay: int = 5,
        fail_closed: bool = True,
        state_verification_required: bool = True,
        raise_on_unverified: bool = True,
    ) -> None:
        CoordinatorEntity.__init__(self, coordinator)
        self._api = api
        self._coordinator = coordinator
        self._device_id = device_id
        self._device_name = device_name
        self._device_category = device_category
        self._auto_lock_time = auto_lock_time
        self._enable_unlock = enable_unlock
        self._enable_lock = enable_lock
        self._verify_delay = verify_delay
        self._fail_closed = fail_closed
        self._state_verification_required = state_verification_required
        self._raise_on_unverified = raise_on_unverified
        self._attr_unique_id = f"tuya_smart_lock_{device_id}"
        self._attr_is_locked = None  # Start as unknown, not locked
        self._attr_is_locking = False
        self._attr_is_unlocking = False
        
        # Extra attributes for debugging and verification
        self._attr_extra_state_attributes = {
            "last_command_result": None,
            "last_command_api_result": None,
            "last_verified_state": None,
            "last_verification_error": None,
            "last_status_refresh": None,
            "state_verification_supported": None,
            "state_source": None,
            "raw_lock_state": None,
            "auto_lock_time": auto_lock_time,
            "device_category": device_category,
            "experimental_device_category": device_category in ("jtmspro", "videolock", "photolock"),
        }
        self._update_state_from_coordinator()

    @property
    def device_info(self):
        """Link to the existing Tuya device if present, otherwise create our own."""
        return {
            "identifiers": {("tuya", self._device_id)},
            "name": self._device_name,
            "manufacturer": "Tuya",
            "model": self._device_category,
        }

    async def async_added_to_hass(self) -> None:
        """When entity is added to hass."""
        await super().async_added_to_hass()

    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        self._update_state_from_coordinator()
        self.async_write_ha_state()

    async def async_lock(self, **kwargs) -> None:
        """Lock the door with post-command verification."""
        if not self._enable_lock:
            _LOGGER.warning("Lock command is disabled in configuration")
            self._attr_extra_state_attributes["last_command_result"] = "disabled"
            self.async_write_ha_state()
            return

        self._attr_is_locking = True
        self._attr_extra_state_attributes["last_command_result"] = "in_progress"
        self._attr_extra_state_attributes["last_command_api_result"] = None
        self.async_write_ha_state()

        try:
            api_success = await self._api.async_lock(self._device_id)
            self._attr_extra_state_attributes["last_command_api_result"] = "success" if api_success else "failed"
            
            if api_success:
                # Wait for device to process command
                await asyncio.sleep(self._verify_delay)

                # Refresh coordinator to get latest state
                await self._coordinator.async_refresh()

                # Verify actual state from coordinator
                if self._state_verification_required:
                    verification = await self._api.async_get_verified_lock_state(
                        self._device_id, status_map=self.coordinator.data
                    )
                    self._update_verification_attributes(verification)

                    if verification.state == "locked":
                        # Confirmed locked
                        self._attr_is_locked = True
                        self._attr_extra_state_attributes["last_command_result"] = "success"
                        self._attr_extra_state_attributes["last_verification_error"] = None
                        _LOGGER.info("Lock command verified: device is locked")
                    elif verification.state == "unlocked":
                        # Still unlocked - verification failed
                        self._attr_is_locked = False
                        self._attr_extra_state_attributes["last_command_result"] = "verification_failed"
                        self._attr_extra_state_attributes["last_verification_error"] = "device_still_unlocked"
                        _LOGGER.warning(
                            "Lock command succeeded but verification failed: device still unlocked"
                        )
                        if self._raise_on_unverified:
                            raise HomeAssistantError(
                                "Command was sent to Tuya Cloud, but physical lock state could not be verified."
                            )
                    else:  # unknown
                        # Unknown state - do not assume locked
                        self._attr_is_locked = None
                        self._attr_extra_state_attributes["last_command_result"] = "unverified"
                        self._attr_extra_state_attributes["last_verification_error"] = verification.reason or "state_unavailable"
                        _LOGGER.warning(
                            "Lock command succeeded but verification failed: %s", verification.reason
                        )
                        if self._raise_on_unverified:
                            raise HomeAssistantError(
                                "Command was sent to Tuya Cloud, but physical lock state could not be verified."
                            )
                else:
                    # Verification disabled - trust API but still log
                    self._attr_is_locked = True
                    self._attr_extra_state_attributes["last_command_result"] = "success"
                    self._attr_extra_state_attributes["last_verified_state"] = "unverified"
                    _LOGGER.warning("Lock command sent without state verification")
            else:
                self._attr_extra_state_attributes["last_command_result"] = "failed"
                self._attr_extra_state_attributes["last_verification_error"] = "api_failed"
                _LOGGER.error("Lock command failed")
        except HomeAssistantError:
            raise
        except Exception as err:
            self._attr_extra_state_attributes["last_command_result"] = "error"
            self._attr_extra_state_attributes["last_verification_error"] = str(err)
            _LOGGER.error("Lock command error: %s", err)
        finally:
            self._attr_is_locking = False
            self.async_write_ha_state()

    async def async_unlock(self, **kwargs) -> None:
        """Unlock the door with post-command verification."""
        if not self._enable_unlock:
            _LOGGER.warning("Unlock command is disabled in configuration")
            self._attr_extra_state_attributes["last_command_result"] = "disabled"
            self.async_write_ha_state()
            return

        self._attr_is_unlocking = True
        self._attr_extra_state_attributes["last_command_result"] = "in_progress"
        self._attr_extra_state_attributes["last_command_api_result"] = None
        self.async_write_ha_state()

        try:
            api_success = await self._api.async_unlock(self._device_id)
            self._attr_extra_state_attributes["last_command_api_result"] = "success" if api_success else "failed"
            
            if api_success:
                # Wait for device to process command
                await asyncio.sleep(self._verify_delay)

                # Refresh coordinator to get latest state
                await self._coordinator.async_refresh()

                # Verify actual state from coordinator
                if self._state_verification_required:
                    verification = await self._api.async_get_verified_lock_state(
                        self._device_id, status_map=self.coordinator.data
                    )
                    self._update_verification_attributes(verification)

                    if verification.state == "unlocked":
                        # Confirmed unlocked
                        self._attr_is_locked = False
                        self._attr_extra_state_attributes["last_command_result"] = "success"
                        self._attr_extra_state_attributes["last_verification_error"] = None
                        _LOGGER.info("Unlock command verified: device is unlocked")
                    elif verification.state == "locked":
                        # Still locked - verification failed
                        self._attr_is_locked = True
                        self._attr_extra_state_attributes["last_command_result"] = "verification_failed"
                        self._attr_extra_state_attributes["last_verification_error"] = "device_still_locked"
                        _LOGGER.warning(
                            "Unlock command succeeded but verification failed: device still locked"
                        )
                        if self._raise_on_unverified:
                            raise HomeAssistantError(
                                "Command was sent to Tuya Cloud, but physical lock state could not be verified."
                            )
                    else:  # unknown
                        # Unknown state - do not assume unlocked
                        self._attr_is_locked = None
                        self._attr_extra_state_attributes["last_command_result"] = "unverified"
                        self._attr_extra_state_attributes["last_verification_error"] = verification.reason or "state_unavailable"
                        _LOGGER.warning(
                            "Unlock command succeeded but verification failed: %s", verification.reason
                        )
                        if self._raise_on_unverified:
                            raise HomeAssistantError(
                                "Command was sent to Tuya Cloud, but physical lock state could not be verified."
                            )
                else:
                    # Verification disabled - trust API but still log
                    self._attr_is_locked = False
                    self._attr_extra_state_attributes["last_command_result"] = "success"
                    self._attr_extra_state_attributes["last_verified_state"] = "unverified"
                    _LOGGER.warning("Unlock command sent without state verification")
            else:
                self._attr_extra_state_attributes["last_command_result"] = "failed"
                self._attr_extra_state_attributes["last_verification_error"] = "api_failed"
                _LOGGER.error("Unlock command failed")
        except HomeAssistantError:
            raise
        except Exception as err:
            self._attr_extra_state_attributes["last_command_result"] = "error"
            self._attr_extra_state_attributes["last_verification_error"] = str(err)
            _LOGGER.error("Unlock command error: %s", err)
        finally:
            self._attr_is_unlocking = False
            self.async_write_ha_state()

    def _update_verification_attributes(self, verification: Any) -> None:
        """Update verification attributes from LockVerificationResult."""
        self._attr_extra_state_attributes["last_verified_state"] = verification.state
        self._attr_extra_state_attributes["state_verification_supported"] = verification.supported
        self._attr_extra_state_attributes["state_source"] = verification.source
        self._attr_extra_state_attributes["raw_lock_state"] = verification.raw_value
        self._attr_extra_state_attributes["last_status_refresh"] = datetime.now().isoformat()

    def _update_state_from_coordinator(self) -> None:
        """Update state and read-only attributes from coordinator data."""
        if not self.coordinator.data:
            return

        status_map = self.coordinator.data

        # Update diagnostic attributes from coordinator cache
        self._attr_extra_state_attributes["battery_state"] = status_map.get("battery_state")
        self._attr_extra_state_attributes["alarm_lock"] = status_map.get("alarm_lock")
        self._attr_extra_state_attributes["reverse_lock"] = status_map.get("reverse_lock")
        self._attr_extra_state_attributes["doorbell"] = status_map.get("doorbell")
        self._attr_extra_state_attributes["hijack"] = status_map.get("hijack")
        self._attr_extra_state_attributes["unlock_fingerprint"] = status_map.get("unlock_fingerprint")
        self._attr_extra_state_attributes["unlock_password"] = status_map.get("unlock_password")
        self._attr_extra_state_attributes["unlock_card"] = status_map.get("unlock_card")
        self._attr_extra_state_attributes["unlock_app"] = status_map.get("unlock_app")
        self._attr_extra_state_attributes["last_status_refresh"] = datetime.now().isoformat()

        # Update lock state only if lock_motor_state is present in coordinator data
        if "lock_motor_state" in status_map:
            raw_value = status_map["lock_motor_state"]
            from .const import normalize_lock_state
            verification = normalize_lock_state(raw_value)
            
            self._attr_extra_state_attributes["last_verified_state"] = verification.state
            self._attr_extra_state_attributes["state_verification_supported"] = verification.supported
            self._attr_extra_state_attributes["state_source"] = verification.source
            self._attr_extra_state_attributes["raw_lock_state"] = verification.raw_value
            
            if verification.state == "locked":
                self._attr_is_locked = True
            elif verification.state == "unlocked":
                self._attr_is_locked = False
            else:
                self._attr_is_locked = None
        else:
            # Device doesn't expose lock_motor_state (e.g. jtmspro), keep it unknown (None)
            self._attr_is_locked = None
            self._attr_extra_state_attributes["last_verified_state"] = "unknown"
            self._attr_extra_state_attributes["state_verification_supported"] = False


