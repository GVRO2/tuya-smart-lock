"""Constants for Tuya Smart Lock."""

from dataclasses import dataclass
from typing import Any, Literal

DOMAIN = "tuya_smart_lock"

CONF_ACCESS_ID = "access_id"
CONF_ACCESS_SECRET = "access_secret"
CONF_DEVICE_ID = "device_id"
CONF_DEVICE_NAME = "device_name"
CONF_API_REGION = "api_region"

# Security and verification options
CONF_ENABLE_UNLOCK = "enable_unlock"
CONF_ENABLE_LOCK = "enable_lock"
CONF_POST_COMMAND_VERIFY_DELAY = "post_command_verify_delay"
CONF_FAIL_CLOSED_REMOTE_UNLOCK = "fail_closed_remote_unlock"
CONF_STATE_VERIFICATION_REQUIRED = "state_verification_required"
CONF_RAISE_ON_UNVERIFIED_COMMAND = "raise_on_unverified_command"

# State verification types
LockPhysicalState = Literal["locked", "unlocked", "unknown"]


@dataclass(frozen=True)
class LockVerificationResult:
    """Result of lock state verification."""
    state: LockPhysicalState
    is_locked: bool | None
    supported: bool
    source: str | None
    raw_value: Any | None
    reason: str | None


def normalize_lock_state(value: Any) -> LockVerificationResult:
    """Normalize lock state value to LockVerificationResult.
    
    Args:
        value: Raw lock state value from Tuya API
        
    Returns:
        LockVerificationResult with normalized state
        
    Accepted locked values: False, "false", "locked", "lock", "closed", "close", 0, "0"
    Accepted unlocked values: True, "true", "unlocked", "unlock", "open", "opened", 1, "1"
    All other values return unknown state
    """
    # Locked values
    if value in (False, "false", "locked", "lock", "closed", "close", 0, "0"):
        return LockVerificationResult(
            state="locked",
            is_locked=True,
            supported=True,
            source="lock_motor_state",
            raw_value=value,
            reason=None,
        )
    
    # Unlocked values
    if value in (True, "true", "unlocked", "unlock", "open", "opened", 1, "1"):
        return LockVerificationResult(
            state="unlocked",
            is_locked=False,
            supported=True,
            source="lock_motor_state",
            raw_value=value,
            reason=None,
        )
    
    # Unknown values
    return LockVerificationResult(
        state="unknown",
        is_locked=None,
        supported=False,
        source=None,
        raw_value=value,
        reason="unrecognized_value",
    )

API_REGIONS = {
    "eu": "openapi.tuyaeu.com",
    "us": "openapi.tuyaus.com",
    "cn": "openapi.tuyacn.com",
    "in": "openapi.tuyain.com",
}

# Tuya device categories that are locks / access control
LOCK_CATEGORIES = {
    "mk",        # Access control
    "ms",        # Smart lock
    "jtmsbh",    # Smart lock (legacy)
    "jtmspro",   # Smart lock pro
    "gyms",      # Gym locker
    "hotelms",   # Hotel lock
    "videolock", # Video lock
    "photolock", # Photo lock
}

TICKET_ENDPOINT = "/v1.0/devices/{device_id}/door-lock/password-ticket"
DOOR_OPERATE_ENDPOINT = "/v1.0/smart-lock/devices/{device_id}/password-free/door-operate"
STATUS_ENDPOINT = "/v1.0/iot-03/devices/{device_id}/status"
DEVICES_ENDPOINT = "/v1.0/users/{uid}/devices"
REMOTE_UNLOCKS_ENDPOINT = "/v1.0/devices/{device_id}/door-lock/remote-unlocks"
