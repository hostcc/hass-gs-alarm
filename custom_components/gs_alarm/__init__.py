# SPDX-License-Identifier: MIT
# Copyright (c) 2021 Ilia Sotnikov
"""
The `gs_alarm` integration.
"""
from __future__ import annotations
from typing import TYPE_CHECKING
import asyncio
import logging

from pyg90alarm import (
    G90Alarm, G90Error, G90TimeoutError,
)
from homeassistant.config_entries import ConfigEntry

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import (
    ConfigEntryNotReady, ConfigEntryError
)

from .const import CONF_IP_ADDR
from .coordinator import GsAlarmCoordinator
from .notifications import async_apply_notifications_protocol
from .reboot_switch_recovery import (
    REBOOT_SWITCH_ONLY_PLATFORMS,
    async_setup_reboot_switch_only_recovery,
)
if TYPE_CHECKING:
    type GsAlarmConfigEntry = ConfigEntry[GsAlarmCoordinator]

_LOGGER = logging.getLogger(__name__)
PLATFORMS = [
    "alarm_control_panel", "switch", "binary_sensor", "sensor", "select",
    "button", "text", "number"
]


async def options_update_listener(
    _hass: HomeAssistant, entry: GsAlarmConfigEntry
) -> None:
    """
    Handles options update.
    """
    try:
        g90_client = entry.runtime_data.client
        _LOGGER.debug(
            'Updating alarm panel from config_entry options %s',
            entry.options
        )

        # Configure the selected notifications protocol
        await async_apply_notifications_protocol(g90_client, entry.options)
    except G90TimeoutError as exc:
        raise ConfigEntryNotReady(
            f"Timeout while connecting to '{g90_client.host}'"
        ) from exc
    except G90Error as exc:
        raise ConfigEntryError(f"'{g90_client.host}': {repr(exc)}") from exc


def _async_add_options_update_listener(entry: GsAlarmConfigEntry) -> None:
    """
    Reconfigure notifications only when config entry options change.

    Home Assistant also notifies update listeners when entry data or title
    change. Those updates must not restart the notifications listener.
    """
    applied_options = dict(entry.options)

    async def _listener(
        hass: HomeAssistant, updated_entry: GsAlarmConfigEntry
    ) -> None:
        nonlocal applied_options
        current_options = dict(updated_entry.options)
        if current_options == applied_options:
            return
        await options_update_listener(hass, updated_entry)
        applied_options = current_options

    entry.async_on_unload(entry.add_update_listener(_listener))


async def async_setup_entry(
    hass: HomeAssistant, entry: GsAlarmConfigEntry
) -> bool:
    """
    Sets up gs_alarm from a config entry.
    """
    host = entry.data.get(CONF_IP_ADDR, None)
    try:
        g90_client = G90Alarm(host)

        # Home Assistant runs on_unload callbacks when setup fails and after
        # a successful unload. Close the listener here so neither path can
        # leave the notifications port bound.
        entry.async_on_unload(g90_client.close_notifications)

        coordinator = GsAlarmCoordinator(hass, entry, g90_client)
        entry.runtime_data = coordinator

        try:
            # Start the notifications listener before any local UDP commands.
            # Some panel firmware times out on those commands if the cloud
            # server is not connected, which is the case until this listener
            # is bound.
            await async_apply_notifications_protocol(g90_client, entry.options)
            # Fetch essential data into the coordinator, since setting up the
            # below platforms depend on it to generate IDs and device info
            await coordinator.init_essential_data()
        except G90TimeoutError:
            _LOGGER.warning(
                "Timeout while connecting to '%s'; loading reboot switch only",
                host
            )
    except G90Error as exc:
        raise ConfigEntryError(f"'{host}': {repr(exc)}") from exc

    # Persist before the options listener is registered so the title/data
    # update does not restart the notifications listener.
    coordinator.persist_known_guid()

    if coordinator.data is None:
        await hass.config_entries.async_forward_entry_setups(
            entry, REBOOT_SWITCH_ONLY_PLATFORMS
        )
        async_setup_reboot_switch_only_recovery(hass, entry)
        _async_add_options_update_listener(entry)
        return True

    # Should be called before coordinator initial refresh to have callbacks
    # registered for sensor and device lists, otherwise corresponding HASS
    # entities won't get added
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    # Refresh without failing setup: other entities become unavailable, while
    # the reboot switch stays usable.
    await coordinator.async_refresh()

    _async_add_options_update_listener(entry)

    return True


async def async_unload_entry(
    hass: HomeAssistant, entry: GsAlarmConfigEntry
) -> bool:
    """
    Unloads the config entry.
    """
    _LOGGER.debug('Unloading platforms')
    unload_ok = all(
        await asyncio.gather(
            *(
                hass.config_entries.async_forward_entry_unload(
                    entry, platform
                )
                for platform in PLATFORMS
            )
        )
    )
    _LOGGER.debug(
        'Platforms unloaded %ssuccessfully', '' if unload_ok else 'un'
    )
    if unload_ok:
        # Ensure task simulating alerts from history is stopped
        await entry.runtime_data.client.stop_simulating_alerts_from_history()
        _LOGGER.debug('Custom component unloaded')

    return unload_ok
