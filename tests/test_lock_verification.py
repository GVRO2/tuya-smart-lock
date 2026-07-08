"""Tests for lock verification and security hardening."""

import asyncio
from dataclasses import dataclass
from typing import Any, Literal
from unittest.mock import AsyncMock, MagicMock, patch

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
    """Normalize lock state value to LockVerificationResult."""
    if value in (False, "false", "locked", "lock", "closed", "close", 0, "0"):
        return LockVerificationResult(
            state="locked", is_locked=True, supported=True,
            source="lock_motor_state", raw_value=value, reason=None,
        )
    if value in (True, "true", "unlocked", "unlock", "open", "opened", 1, "1"):
        return LockVerificationResult(
            state="unlocked", is_locked=False, supported=True,
            source="lock_motor_state", raw_value=value, reason=None,
        )
    return LockVerificationResult(
        state="unknown", is_locked=None, supported=False,
        source=None, raw_value=value, reason="unrecognized_value",
    )


# Import real TuyaSmartLock class
from custom_components.tuya_smart_lock.lock import TuyaSmartLock

from custom_components.tuya_smart_lock.tuya_api import TuyaCloudApi


@pytest.fixture
def mock_api():
    """Create a mock TuyaCloudApi."""
    api = MagicMock(spec=TuyaCloudApi)
    return api


@pytest.fixture
def mock_coordinator():
    """Create a mock coordinator."""
    coordinator = MagicMock()
    coordinator.data = {}
    coordinator.async_refresh = AsyncMock()
    return coordinator


@pytest.fixture
def lock_entity(mock_api, mock_coordinator):
    """Create a TuyaSmartLock entity for testing."""
    lock = TuyaSmartLock(
        api=mock_api,
        coordinator=mock_coordinator,
        device_id="test_device_id",
        device_name="Test Lock",
        device_category="jtmspro",
        auto_lock_time=3,
        enable_unlock=True,
        enable_lock=True,
        verify_delay=1,  # Short delay for tests
        fail_closed=True,
        state_verification_required=True,
        raise_on_unverified=True,
    )
    lock.hass = MagicMock()
    lock.hass.loop = MagicMock()
    lock.async_write_ha_state = MagicMock()
    return lock


class TestUnlockVerification:
    """Tests for unlock command verification."""

    @pytest.mark.asyncio
    async def test_unlock_api_success_status_still_locked(self, lock_entity, mock_api):
        """Test CA-001: unlock API success + status still locked → entity should not stay unlocked."""
        # Mock API responses
        mock_api.async_unlock.return_value = True
        mock_api.async_get_verified_lock_state.return_value = LockVerificationResult(
            state="locked",
            is_locked=True,
            supported=True,
            source="lock_motor_state",
            raw_value=False,
            reason=None,
        )

        with pytest.raises(Exception):  # Should raise due to raise_on_unverified=True
            await lock_entity.async_unlock()

        # Entity should remain locked despite API success
        assert lock_entity._attr_is_locked is True
        assert lock_entity._attr_extra_state_attributes["last_command_result"] == "verification_failed"
        assert lock_entity._attr_extra_state_attributes["last_verified_state"] == "locked"
        assert lock_entity._attr_extra_state_attributes["last_verification_error"] == "device_still_locked"

    @pytest.mark.asyncio
    async def test_unlock_api_success_status_unlocked(self, lock_entity, mock_api):
        """Test CA-006: unlock API success + status unlocked → entity can be unlocked."""
        mock_api.async_unlock.return_value = True
        mock_api.async_get_verified_lock_state.return_value = LockVerificationResult(
            state="unlocked",
            is_locked=False,
            supported=True,
            source="lock_motor_state",
            raw_value=True,
            reason=None,
        )

        await lock_entity.async_unlock()

        # Entity should be unlocked
        assert lock_entity._attr_is_locked is False
        assert lock_entity._attr_extra_state_attributes["last_command_result"] == "success"
        assert lock_entity._attr_extra_state_attributes["last_verified_state"] == "unlocked"
        assert lock_entity._attr_extra_state_attributes["last_verification_error"] is None

    @pytest.mark.asyncio
    async def test_unlock_api_success_status_unknown(self, lock_entity, mock_api):
        """Test CA-001: unlock API success + status unknown → state is None, not locked."""
        mock_api.async_unlock.return_value = True
        mock_api.async_get_verified_lock_state.return_value = LockVerificationResult(
            state="unknown",
            is_locked=None,
            supported=False,
            source=None,
            raw_value=None,
            reason="state_not_exposed_by_tuya",
        )

        with pytest.raises(Exception):  # Should raise due to raise_on_unverified=True
            await lock_entity.async_unlock()

        # Entity should be unknown, not locked
        assert lock_entity._attr_is_locked is None
        assert lock_entity._attr_extra_state_attributes["last_verified_state"] == "unknown"
        assert lock_entity._attr_extra_state_attributes["last_verification_error"] == "state_not_exposed_by_tuya"

    @pytest.mark.asyncio
    async def test_unlock_api_failure(self, lock_entity, mock_api):
        """Test: unlock API failure → entity stays locked."""
        mock_api.async_unlock.return_value = False
        lock_entity._attr_is_locked = True

        await lock_entity.async_unlock()

        # Entity should remain locked
        assert lock_entity._attr_is_locked is True
        assert lock_entity._attr_extra_state_attributes["last_command_result"] == "failed"
        assert lock_entity._attr_extra_state_attributes["last_verification_error"] == "api_failed"

    @pytest.mark.asyncio
    async def test_unlock_disabled_by_config(self, lock_entity, mock_api):
        """Test CA-003: enable_unlock=false blocks unlock command."""
        lock_entity._enable_unlock = False
        lock_entity._attr_is_locked = True

        await lock_entity.async_unlock()

        # API should not be called
        mock_api.async_unlock.assert_not_called()
        assert lock_entity._attr_extra_state_attributes["last_command_result"] == "disabled"


class TestLockVerification:
    """Tests for lock command verification."""

    @pytest.mark.asyncio
    async def test_lock_api_success_status_locked(self, lock_entity, mock_api):
        """Test CA-005: lock API success + status locked → entity locked."""
        mock_api.async_lock.return_value = True
        mock_api.async_get_verified_lock_state.return_value = LockVerificationResult(
            state="locked",
            is_locked=True,
            supported=True,
            source="lock_motor_state",
            raw_value=False,
            reason=None,
        )

        await lock_entity.async_lock()

        assert lock_entity._attr_is_locked is True
        assert lock_entity._attr_extra_state_attributes["last_command_result"] == "success"
        assert lock_entity._attr_extra_state_attributes["last_verified_state"] == "locked"

    @pytest.mark.asyncio
    async def test_lock_api_success_status_unlocked(self, lock_entity, mock_api):
        """Test CA-005: lock API success + status still unlocked → verification failed."""
        mock_api.async_lock.return_value = True
        mock_api.async_get_verified_lock_state.return_value = LockVerificationResult(
            state="unlocked",
            is_locked=False,
            supported=True,
            source="lock_motor_state",
            raw_value=True,
            reason=None,
        )

        with pytest.raises(Exception):  # Should raise due to raise_on_unverified=True
            await lock_entity.async_lock()

        # Entity should show as unlocked (verification failed)
        assert lock_entity._attr_is_locked is False
        assert lock_entity._attr_extra_state_attributes["last_verified_state"] == "unlocked"
        assert lock_entity._attr_extra_state_attributes["last_verification_error"] == "device_still_unlocked"

    @pytest.mark.asyncio
    async def test_lock_disabled_by_config(self, lock_entity, mock_api):
        """Test: enable_lock=false blocks lock command."""
        lock_entity._enable_lock = False

        await lock_entity.async_lock()

        # API should not be called
        mock_api.async_lock.assert_not_called()
        assert lock_entity._attr_extra_state_attributes["last_command_result"] == "disabled"

    @pytest.mark.asyncio
    async def test_lock_api_success_status_unknown(self, lock_entity, mock_api):
        """Test CA-001: lock API success + status unknown → state is None, not locked."""
        mock_api.async_lock.return_value = True
        mock_api.async_get_verified_lock_state.return_value = LockVerificationResult(
            state="unknown",
            is_locked=None,
            supported=False,
            source=None,
            raw_value=None,
            reason="state_not_exposed_by_tuya",
        )

        with pytest.raises(Exception):  # Should raise due to raise_on_unverified=True
            await lock_entity.async_lock()

        # Entity should be unknown, not locked
        assert lock_entity._attr_is_locked is None
        assert lock_entity._attr_extra_state_attributes["last_verified_state"] == "unknown"
        assert lock_entity._attr_extra_state_attributes["last_verification_error"] == "state_not_exposed_by_tuya"


class TestRemoteUnlockCheck:
    """Tests for remote unlock capability checking."""

    @pytest.mark.asyncio
    async def test_remote_unlock_check_failure_fail_closed(self):
        """Test CA-002: remote unlock check failure with fail_closed=True returns False."""
        api = TuyaCloudApi(access_id="test", access_secret="test")
        
        with patch.object(api, '_request', side_effect=Exception("Network error")):
            result = await api.async_check_remote_unlock("device_id", fail_closed=True)
            
            assert result is False

    @pytest.mark.asyncio
    async def test_remote_unlock_check_failure_fail_open(self):
        """Test: remote unlock check failure with fail_closed=False returns True (backward compat)."""
        api = TuyaCloudApi(access_id="test", access_secret="test")
        
        with patch.object(api, '_request', side_effect=Exception("Network error")):
            result = await api.async_check_remote_unlock("device_id", fail_closed=False)
            
            assert result is True

    @pytest.mark.asyncio
    async def test_remote_unlock_check_api_error_fail_closed(self):
        """Test: API returns error with fail_closed=True returns False."""
        api = TuyaCloudApi(access_id="test", access_secret="test")
        
        with patch.object(api, '_request', return_value={"success": False, "msg": "Error", "code": "500"}):
            result = await api.async_check_remote_unlock("device_id", fail_closed=True)
            
            assert result is False

    @pytest.mark.asyncio
    async def test_remote_unlock_check_enabled(self):
        """Test: remote unlock is enabled."""
        api = TuyaCloudApi(access_id="test", access_secret="test")
        
        with patch.object(api, '_request', return_value={
            "success": True,
            "result": [{"remote_unlock_type": "remoteUnlockWithoutPwd", "open": True}]
        }):
            result = await api.async_check_remote_unlock("device_id", fail_closed=True)
            
            assert result is True

    @pytest.mark.asyncio
    async def test_remote_unlock_check_disabled(self):
        """Test: remote unlock is disabled."""
        api = TuyaCloudApi(access_id="test", access_secret="test")
        
        with patch.object(api, '_request', return_value={
            "success": True,
            "result": [{"remote_unlock_type": "remoteUnlockWithoutPwd", "open": False}]
        }):
            result = await api.async_check_remote_unlock("device_id", fail_closed=True)
            
            assert result is False


class TestSanitizedLogging:
    """Tests for CA-004: logs should not leak secrets."""

    @pytest.mark.asyncio
    async def test_api_error_sanitized_logging(self, caplog):
        """Test CA-004: Tuya error response does not leak secrets in logs."""
        api = TuyaCloudApi(access_id="secret_access_id", access_secret="secret_access_key")
        api._token = "mock_token"
        
        with patch.object(api, '_ensure_token'):
            with patch('aiohttp.ClientSession') as mock_session:
                session = mock_session.return_value.__aenter__.return_value
                session.get = MagicMock()
                mock_response = MagicMock()
                mock_response.json = AsyncMock(return_value={
                    "success": False,
                    "code": "ERROR_CODE",
                    "msg": "Error message"
                })
                session.get.return_value.__aenter__.return_value = mock_response
                
                await api._request("GET", "/test")
        
        # Check that secrets are not in logs
        log_text = caplog.text
        assert "secret_access_id" not in log_text
        assert "secret_access_key" not in log_text
        assert "access_token" not in log_text
        # But error code and message should be present
        assert "ERROR_CODE" in log_text or "Error message" in log_text

    @pytest.mark.asyncio
    async def test_token_request_sanitized_logging(self, caplog):
        """Test: token request does not leak secrets."""
        api = TuyaCloudApi(access_id="secret_id", access_secret="secret_key")
        
        with patch('aiohttp.ClientSession') as mock_session:
            session = mock_session.return_value.__aenter__.return_value
            session.get = MagicMock()
            mock_response = MagicMock()
            mock_response.json = AsyncMock(return_value={
                "success": False,
                "msg": "Invalid credentials"
            })
            session.get.return_value.__aenter__.return_value = mock_response
            
            try:
                await api._ensure_token()
            except ConnectionError:
                pass
        
        log_text = caplog.text
        assert "secret_id" not in log_text
        assert "secret_key" not in log_text


class TestStatusMap:
    """Tests for status map functionality."""

    @pytest.mark.asyncio
    async def test_get_status_map_success(self):
        """Test: status map returns correct code->value mapping."""
        api = TuyaCloudApi(access_id="test", access_secret="test")
        
        with patch.object(api, '_request', return_value={
            "success": True,
            "result": [
                {"code": "lock_motor_state", "value": True},
                {"code": "battery_state", "value": 85},
                {"code": "alarm_lock", "value": False}
            ]
        }):
            result = await api.async_get_status_map("device_id")
            
            assert result["lock_motor_state"] is True
            assert result["battery_state"] == 85
            assert result["alarm_lock"] is False

    @pytest.mark.asyncio
    async def test_get_status_map_error(self):
        """Test: status map returns empty dict on error."""
        api = TuyaCloudApi(access_id="test", access_secret="test")
        
        with patch.object(api, '_request', return_value={"success": False}):
            result = await api.async_get_status_map("device_id")
            
            assert result == {}

    @pytest.mark.asyncio
    async def test_read_only_status_methods(self):
        """Test: read-only status methods return correct values."""
        api = TuyaCloudApi(access_id="test", access_secret="test")
        
        with patch.object(api, '_request', return_value={
            "success": True,
            "result": [
                {"code": "battery_state", "value": 75},
                {"code": "alarm_lock", "value": True},
                {"code": "reverse_lock", "value": False},
                {"code": "doorbell", "value": True},
                {"code": "hijack", "value": False},
                {"code": "unlock_fingerprint", "value": True},
                {"code": "unlock_password", "value": False},
                {"code": "unlock_card", "value": False},
                {"code": "unlock_app", "value": True}
            ]
        }):
            assert await api.async_get_battery_state("device_id") == 75
            assert await api.async_get_alarm_lock("device_id") is True
            assert await api.async_get_reverse_lock("device_id") is False
            assert await api.async_get_doorbell("device_id") is True
            assert await api.async_get_hijack("device_id") is False
            assert await api.async_get_unlock_fingerprint("device_id") is True
            assert await api.async_get_unlock_password("device_id") is False
            assert await api.async_get_unlock_card("device_id") is False
            assert await api.async_get_unlock_app("device_id") is True

    @pytest.mark.asyncio
    async def test_read_only_status_not_available(self):
        """Test: read-only status methods return None when not available."""
        api = TuyaCloudApi(access_id="test", access_secret="test")
        
        with patch.object(api, '_request', return_value={
            "success": True,
            "result": []
        }):
            assert await api.async_get_battery_state("device_id") is None
            assert await api.async_get_alarm_lock("device_id") is None


class TestCoordinatorIntegration:
    """Tests for DataUpdateCoordinator integration with lock entity."""

    @pytest.mark.asyncio
    async def test_coordinator_setup(self):
        """Test that DataUpdateCoordinator is created and initialized correctly on entry setup."""
        from custom_components.tuya_smart_lock import async_setup_entry
        from custom_components.tuya_smart_lock.const import DOMAIN
        
        hass = MagicMock()
        hass.data = {}
        hass.config_entries.async_forward_entry_setups = AsyncMock()
        
        entry = MagicMock()
        entry.entry_id = "test_entry"
        entry.data = {
            "access_id": "test_id",
            "access_secret": "test_secret",
            "api_region": "eu",
            "device_id": "test_dev_id",
            "device_name": "Test Name",
        }
        
        with patch("custom_components.tuya_smart_lock.DataUpdateCoordinator") as mock_coord_class:
            mock_coord = MagicMock()
            mock_coord.async_config_entry_first_refresh = AsyncMock()
            mock_coord_class.return_value = mock_coord
            
            await async_setup_entry(hass, entry)
            
            mock_coord_class.assert_called_once()
            args, kwargs = mock_coord_class.call_args
            from datetime import timedelta
            assert kwargs.get("update_interval") == timedelta(seconds=60)
            
            assert hass.data[DOMAIN]["test_entry"]["coordinator"] == mock_coord

    def test_coordinator_data_used_for_read_only_attributes(self, lock_entity):
        """Test that coordinator.data is used directly to update read-only attributes."""
        lock_entity.coordinator.data = {
            "battery_state": 42,
            "alarm_lock": True,
            "doorbell": False,
        }
        
        lock_entity._update_state_from_coordinator()
        
        assert lock_entity._attr_extra_state_attributes["battery_state"] == 42
        assert lock_entity._attr_extra_state_attributes["alarm_lock"] is True
        assert lock_entity._attr_extra_state_attributes["doorbell"] is False

    @pytest.mark.asyncio
    async def test_coordinator_refresh_after_command(self, lock_entity, mock_api):
        """Test that coordinator refresh is requested after lock/unlock command."""
        mock_api.async_lock.return_value = True
        mock_api.async_get_verified_lock_state.return_value = LockVerificationResult(
            state="locked", is_locked=True, supported=True, source="lock_motor_state", raw_value=False, reason=None
        )
        
        await lock_entity.async_lock()
        lock_entity.coordinator.async_refresh.assert_called_once()

    def test_coordinator_data_safety_checks(self, lock_entity):
        """Test that coordinator errors/empty data does not mark locked/unlocked falsely."""
        lock_entity._attr_is_locked = True
        
        lock_entity.coordinator.data = None
        lock_entity._update_state_from_coordinator()
        assert lock_entity._attr_is_locked is True
        
        lock_entity.coordinator.data = {"battery_state": 50}
        lock_entity._update_state_from_coordinator()
        assert lock_entity._attr_is_locked is None
