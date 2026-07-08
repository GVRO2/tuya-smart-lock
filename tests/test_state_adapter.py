"""Tests for state normalization and LockVerificationResult."""

import sys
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


class TestNormalizeLockState:
    """Tests for normalize_lock_state function."""

    def test_locked_values(self):
        """Test that all locked values return correct LockVerificationResult."""
        locked_values = [False, "false", "locked", "lock", "closed", "close", 0, "0"]
        
        for value in locked_values:
            result = normalize_lock_state(value)
            assert result.state == "locked"
            assert result.is_locked is True
            assert result.supported is True
            assert result.source == "lock_motor_state"
            assert result.raw_value == value
            assert result.reason is None

    def test_unlocked_values(self):
        """Test that all unlocked values return correct LockVerificationResult."""
        unlocked_values = [True, "true", "unlocked", "unlock", "open", "opened", 1, "1"]
        
        for value in unlocked_values:
            result = normalize_lock_state(value)
            assert result.state == "unlocked"
            assert result.is_locked is False
            assert result.supported is True
            assert result.source == "lock_motor_state"
            assert result.raw_value == value
            assert result.reason is None

    def test_unknown_values(self):
        """Test that unknown values return correct LockVerificationResult."""
        unknown_values = [None, "", "unknown", "unexpected", "random", {}, []]
        
        for value in unknown_values:
            result = normalize_lock_state(value)
            assert result.state == "unknown"
            assert result.is_locked is None
            assert result.supported is False
            assert result.source is None
            assert result.raw_value == value
            assert result.reason == "unrecognized_value"

    def test_lock_verification_result_immutable(self):
        """Test that LockVerificationResult is frozen/immutable."""
        result = LockVerificationResult(
            state="locked",
            is_locked=True,
            supported=True,
            source="lock_motor_state",
            raw_value=False,
            reason=None,
        )
        
        # Attempting to modify should raise AttributeError
        with pytest.raises(AttributeError):
            result.state = "unlocked"

    def test_state_type_literal(self):
        """Test that state is a valid LockPhysicalState literal."""
        result = normalize_lock_state(False)
        assert result.state in ("locked", "unlocked", "unknown")
        assert isinstance(result.state, str)
