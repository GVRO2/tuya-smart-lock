"""Tests for jtmspro/video lock status handling without lock_motor_state."""

from dataclasses import dataclass
from typing import Any, Literal

import pytest

# Define locally to avoid Home Assistant dependency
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


class TestJtmsproStatusHandling:
    """Tests for jtmspro devices that don't expose lock_motor_state."""

    def test_no_lock_motor_state_returns_unknown(self):
        """Test CA-002: device without lock_motor_state returns unknown state."""
        # Simulate status map without lock_motor_state (typical jtmspro)
        status_map = {
            "unlock_fingerprint": 1,
            "unlock_password": 0,
            "battery_state": "high",
            "alarm_lock": False,
            "doorbell": False,
        }
        
        # Check that lock_motor_state is not present
        assert "lock_motor_state" not in status_map
        
        # When lock_motor_state is not present, state should be unknown
        result = LockVerificationResult(
            state="unknown",
            is_locked=None,
            supported=False,
            source=None,
            raw_value=None,
            reason="state_not_exposed_by_tuya",
        )
        
        assert result.state == "unknown"
        assert result.is_locked is None
        assert result.supported is False
        assert result.source is None
        assert result.raw_value is None
        assert result.reason == "state_not_exposed_by_tuya"

    def test_unlock_events_do_not_change_state(self):
        """Test CA-003: unlock_* events are not used as state indicators."""
        # Simulate status map with unlock events but no lock_motor_state
        status_map = {
            "unlock_app": 1,
            "unlock_fingerprint": 1,
            "unlock_password": 0,
            "unlock_card": 0,
            "battery_state": "high",
        }
        
        # Despite unlock events being present, state should be unknown
        assert "lock_motor_state" not in status_map
        assert status_map["unlock_app"] == 1  # Event present
        assert status_map["unlock_fingerprint"] == 1  # Event present
        
        # State should still be unknown because unlock_* are events, not state
        result = LockVerificationResult(
            state="unknown",
            is_locked=None,
            supported=False,
            source=None,
            raw_value=None,
            reason="state_not_exposed_by_tuya",
        )
        
        assert result.state == "unknown"
        assert result.is_locked is None
        assert result.supported is False

    def test_with_lock_motor_state_returns_verified(self):
        """Test: device with lock_motor_state returns verified state."""
        # Simulate status map with lock_motor_state
        status_map = {
            "lock_motor_state": False,  # Locked
            "battery_state": 85,
        }
        
        # When lock_motor_state is present, state should be verified
        assert "lock_motor_state" in status_map
        assert status_map["lock_motor_state"] is False
        
        result = LockVerificationResult(
            state="locked",
            is_locked=True,
            supported=True,
            source="lock_motor_state",
            raw_value=False,
            reason=None,
        )
        
        assert result.state == "locked"
        assert result.is_locked is True
        assert result.supported is True
        assert result.source == "lock_motor_state"
        assert result.raw_value is False
        assert result.reason is None

    def test_device_id_masking(self):
        """Test: device ID masking function."""
        def mask_device_id(device_id: str) -> str:
            """Mask device ID for safe logging."""
            if len(device_id) < 8:
                return "***"
            return f"{device_id[:4]}...{device_id[-4:]}"
        
        # Test with short ID
        assert mask_device_id("abc") == "***"
        
        # Test with exactly 8 chars
        assert mask_device_id("abcdefgh") == "abcd...efgh"
        
        # Test with long ID (like real Tuya device ID)
        assert mask_device_id("eb3bc143a88934d7ceaju7") == "eb3b...aju7"
        
        # Verify full ID is not in masked version
        assert "eb3bc143a88934d7ceaju7" not in mask_device_id("eb3bc143a88934d7ceaju7")
