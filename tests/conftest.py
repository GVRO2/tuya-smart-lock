import sys
from unittest.mock import MagicMock

# Define Mock classes to avoid Home Assistant dependencies in tests
class MockLockEntity:
    """Mock LockEntity to avoid HA dependency."""
    def __init__(self, *args, **kwargs):
        self.hass = None
        self._attr_unique_id = None
        self._attr_is_locked = None
        self._attr_is_locking = False
        self._attr_is_unlocking = False
        self._attr_extra_state_attributes = {}

    async def async_added_to_hass(self) -> None:
        pass

    def async_write_ha_state(self) -> None:
        pass

    def async_on_remove(self, func) -> None:
        pass


class MockCoordinatorEntity:
    """Mock CoordinatorEntity to avoid HA dependency."""
    def __init__(self, coordinator, *args, **kwargs):
        self.coordinator = coordinator
        self.hass = None

    async def async_added_to_hass(self) -> None:
        pass

    def async_write_ha_state(self) -> None:
        pass


class MockHomeAssistantError(Exception):
    """Mock HomeAssistantError."""
    pass


# centralize sys.modules mocks
mock_lock = MagicMock()
mock_lock.LockEntity = MockLockEntity
sys.modules["homeassistant.components.lock"] = mock_lock

mock_config_entries = MagicMock()
mock_config_entries.ConfigEntry = MagicMock
sys.modules["homeassistant.config_entries"] = mock_config_entries

mock_core = MagicMock()
mock_core.HomeAssistant = MagicMock
sys.modules["homeassistant.core"] = mock_core

mock_exceptions = MagicMock()
mock_exceptions.HomeAssistantError = MockHomeAssistantError
sys.modules["homeassistant.exceptions"] = mock_exceptions

mock_entity_platform = MagicMock()
mock_entity_platform.AddEntitiesCallback = MagicMock
sys.modules["homeassistant.helpers.entity_platform"] = mock_entity_platform

mock_update_coordinator = MagicMock()
mock_update_coordinator.CoordinatorEntity = MockCoordinatorEntity
mock_update_coordinator.DataUpdateCoordinator = MagicMock
sys.modules["homeassistant.helpers.update_coordinator"] = mock_update_coordinator

mock_const = MagicMock()
mock_const.Platform = MagicMock()
sys.modules["homeassistant.const"] = mock_const

mock_entity = MagicMock()
sys.modules["homeassistant.helpers.entity"] = mock_entity
