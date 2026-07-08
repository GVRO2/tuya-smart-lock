"""Tuya Smart Lock integration."""

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .const import (
    CONF_ACCESS_ID,
    CONF_ACCESS_SECRET,
    CONF_API_REGION,
    CONF_DEVICE_ID,
    CONF_ENABLE_LOCK,
    CONF_ENABLE_UNLOCK,
    CONF_FAIL_CLOSED_REMOTE_UNLOCK,
    CONF_POST_COMMAND_VERIFY_DELAY,
    CONF_RAISE_ON_UNVERIFIED_COMMAND,
    CONF_STATE_VERIFICATION_REQUIRED,
    DOMAIN,
)
from datetime import timedelta
from .tuya_api import TuyaCloudApi

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.LOCK]
SCAN_INTERVAL = timedelta(seconds=60)  # Conservative polling interval


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Tuya Smart Lock from a config entry."""
    hass.data.setdefault(DOMAIN, {})

    api = TuyaCloudApi(
        access_id=entry.data[CONF_ACCESS_ID],
        access_secret=entry.data[CONF_ACCESS_SECRET],
        region=entry.data[CONF_API_REGION],
    )

    device_id = entry.data[CONF_DEVICE_ID]

    # Create coordinator for status caching
    async def async_update_data():
        """Fetch status map from Tuya API."""
        return await api.async_get_status_map(device_id)

    coordinator = DataUpdateCoordinator(
        hass,
        _LOGGER,
        name=f"{DOMAIN}_{device_id}",
        update_method=async_update_data,
        update_interval=SCAN_INTERVAL,
    )

    # Fetch initial data
    await coordinator.async_config_entry_first_refresh()

    hass.data[DOMAIN][entry.entry_id] = {
        "api": api,
        "entry_data": entry.data,
        "coordinator": coordinator,
    }

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(async_update_options))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id, None)
    return unload_ok


async def async_update_options(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Update options."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Migrate old entry."""
    _LOGGER.debug("Migrating from version %s", entry.version)

    if entry.version == 1:
        new_options = dict(entry.options)
        new_options.setdefault(CONF_ENABLE_UNLOCK, False)
        new_options.setdefault(CONF_ENABLE_LOCK, True)
        new_options.setdefault(CONF_POST_COMMAND_VERIFY_DELAY, 5)
        new_options.setdefault(CONF_FAIL_CLOSED_REMOTE_UNLOCK, True)
        new_options.setdefault(CONF_STATE_VERIFICATION_REQUIRED, True)
        new_options.setdefault(CONF_RAISE_ON_UNVERIFIED_COMMAND, True)

        # Never auto-enable unlock on migration
        if CONF_ENABLE_UNLOCK in new_options:
            new_options[CONF_ENABLE_UNLOCK] = False

        hass.config_entries.async_update_entry(
            entry,
            data={**entry.data},
            options=new_options,
            version=2,
        )
        _LOGGER.info("Migration to version 2 successful")
        return True

    return False

