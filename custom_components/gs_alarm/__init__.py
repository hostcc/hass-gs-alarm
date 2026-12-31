# SPDX-License-Identifier: MIT
# Copyright (c) 2021 Ilia Sotnikov
"""
The `gs_alarm` integration.
"""
from __future__ import annotations
from typing import Any, cast, TYPE_CHECKING
from types import MappingProxyType
import asyncio
import logging

from pyg90alarm import (
    G90Alarm, G90Error, G90TimeoutError,
)
from homeassistant.config_entries import ConfigEntry, ConfigEntryState

from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import (
    ConfigEntryNotReady, ConfigEntryError
)
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .const import (
    DOMAIN,
    CONF_IP_ADDR,
    CONF_HOST_GUID,
    CONF_NOTIFICATIONS_PROTOCOL,
    CONF_CLOUD_IP,
    CONF_CLOUD_PORT,
    CONF_CLOUD_LOCAL_PORT,
    CONF_CLOUD_UPSTREAM_HOST,
    CONF_CLOUD_UPSTREAM_PORT,
    CONF_OPT_NOTIFICATIONS_LOCAL,
    CONF_OPT_NOTIFICATIONS_CLOUD,
    CONF_OPT_NOTIFICATIONS_CLOUD_UPSTREAM,
)
from .coordinator import GsAlarmCoordinator
if TYPE_CHECKING:
    type GsAlarmConfigEntry = ConfigEntry[GsAlarmCoordinator]

_LOGGER = logging.getLogger(__name__)
PLATFORMS = [
    "alarm_control_panel", "switch", "binary_sensor", "sensor", "select",
    "button", "text", "number"
]
REBOOT_SWITCH_ONLY_PLATFORMS = ["switch"]


async def _options_notifications_protocol(
    g90_client: G90Alarm, options: MappingProxyType[str, Any]
) -> None:
    """
    Configure the selected notifications protocol during options (configure)
    flow
    """
    # Protocol defaults to local notifications if not set in the options
    # (e.g. during initial component setup)
    notifications_protocol = options.get(
        CONF_NOTIFICATIONS_PROTOCOL, CONF_OPT_NOTIFICATIONS_LOCAL
    )

    # Local notifications protocol has been selected
    if notifications_protocol == CONF_OPT_NOTIFICATIONS_LOCAL:
        _LOGGER.debug(
            'Using local notifications protocol'
        )
        await g90_client.use_local_notifications()

    if notifications_protocol in [CONF_OPT_NOTIFICATIONS_CLOUD,
                                  CONF_OPT_NOTIFICATIONS_CLOUD_UPSTREAM]:
        # Cloud notifications protocol requires local host and IP/port to be
        # set
        cloud_ip = options.get(CONF_CLOUD_IP)
        cloud_port = options.get(CONF_CLOUD_PORT)
        cloud_local_port = options.get(CONF_CLOUD_LOCAL_PORT)
        if (
            cloud_ip is None
            or cloud_port is None
            or cloud_local_port is None
        ):
            raise ConfigEntryError(
                translation_key="invalid_cloud_notifications_options",
                translation_domain=DOMAIN
            )

    # Cloud notifications protocol has been selected
    if notifications_protocol == CONF_OPT_NOTIFICATIONS_CLOUD:
        _LOGGER.debug(
            'Using cloud notifications protocol:'
            ' cloud IP %s, cloud port %d, local port %d',
            cloud_ip, cloud_port, cloud_local_port
        )
        await g90_client.use_cloud_notifications(
            cloud_ip=cast(str, cloud_ip),
            cloud_port=cast(int, cloud_port),
            cloud_local_port=cast(int, cloud_local_port),
            upstream_host=None,
            upstream_port=None
        )

    # Chained cloud notifications protocol has been selected
    if notifications_protocol == CONF_OPT_NOTIFICATIONS_CLOUD_UPSTREAM:
        cloud_upstream_host = options.get(CONF_CLOUD_UPSTREAM_HOST)
        cloud_upstream_port = options.get(CONF_CLOUD_UPSTREAM_PORT)

        _LOGGER.debug(
            'Using chained cloud notifications protocol:'
            " cloud IP: %s, cloud port: %d, local port %d, host '%s', port %d",
            cloud_ip, cloud_port, cloud_local_port,
            cloud_upstream_host, cloud_upstream_port
        )
        await g90_client.use_cloud_notifications(
            cloud_ip=cast(str, cloud_ip),
            cloud_port=cast(int, cloud_port),
            cloud_local_port=cast(int, cloud_local_port),
            upstream_host=cloud_upstream_host,
            upstream_port=cloud_upstream_port
        )

    # Start listening for notifications
    await g90_client.listen_notifications()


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
        await _options_notifications_protocol(g90_client, entry.options)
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


def _persist_panel_guid(
    hass: HomeAssistant, entry: GsAlarmConfigEntry, guid: str
) -> None:
    """
    Store the panel GUID on the config entry and use it as the title.
    """
    data = dict(entry.data)
    if data.get(CONF_HOST_GUID) == guid and entry.title == guid:
        return

    data[CONF_HOST_GUID] = guid
    hass.config_entries.async_update_entry(entry, data=data, title=guid)


def _migrate_reboot_switch_identity(
    hass: HomeAssistant, entry: GsAlarmConfigEntry, guid: str
) -> None:
    """
    Move a fallback reboot switch and its device onto the panel GUID.
    """
    fallback_unique_id = GsAlarmCoordinator.reboot_switch_unique_id_for(
        entry.entry_id
    )
    guid_unique_id = GsAlarmCoordinator.reboot_switch_unique_id_for(guid)
    entity_registry = er.async_get(hass)
    if fallback_unique_id != guid_unique_id:
        entity_id = entity_registry.async_get_entity_id(
            'switch', DOMAIN, fallback_unique_id
        )
        if entity_id is not None:
            entity_registry.async_update_entity(
                entity_id, new_unique_id=guid_unique_id
            )

    device_registry = dr.async_get(hass)
    device = device_registry.async_get_device_by_identifier(
        (DOMAIN, entry.entry_id), entry.entry_id
    )
    if device is not None:
        device_registry.async_update_device(
            device.id,
            new_identifiers={(DOMAIN, guid)},
            name=guid,
            serial_number=guid,
        )


async def _async_recover_from_reboot_switch_only(
    hass: HomeAssistant, entry: GsAlarmConfigEntry
) -> None:
    """
    Reload the entry after reboot-switch-only setup once the panel answers.
    """
    coordinator = entry.runtime_data
    if (
        entry.state is not ConfigEntryState.LOADED
        or coordinator.data is None
    ):
        coordinator.reboot_switch_only = True
        return

    guid = coordinator.data.host_info.host_guid
    try:
        # Coordinator refresh can succeed while the notifications listener
        # is still down. Reloading in that case would time out during setup
        # and immediately recover again.
        await _options_notifications_protocol(
            coordinator.client, entry.options
        )
        coordinator.remember_guid(guid)
        _migrate_reboot_switch_identity(hass, entry, guid)
        _persist_panel_guid(hass, entry, guid)
        await hass.config_entries.async_reload(entry.entry_id)
    except G90TimeoutError:
        _LOGGER.warning(
            "Timeout while recovering '%s'; keeping reboot switch only",
            coordinator.panel_log_id()
        )
        coordinator.reboot_switch_only = True
    except Exception:  # pylint: disable=broad-exception-caught
        _LOGGER.exception(
            "Failed to reload '%s' after the panel became reachable",
            entry.entry_id
        )
        coordinator.reboot_switch_only = True


def _async_setup_reboot_switch_only_recovery(
    hass: HomeAssistant, entry: GsAlarmConfigEntry
) -> None:
    """
    Poll the panel after reboot-switch-only setup and reload when data
    returns.
    """
    coordinator = entry.runtime_data
    coordinator.reboot_switch_only = True

    @callback
    def _handle_coordinator_update() -> None:
        if not coordinator.reboot_switch_only:
            return
        if entry.state is not ConfigEntryState.LOADED:
            return
        if not coordinator.last_update_success or coordinator.data is None:
            return

        coordinator.reboot_switch_only = False
        hass.async_create_task(
            _async_recover_from_reboot_switch_only(hass, entry)
        )

    @callback
    def _handle_entry_loaded() -> None:
        if (
            entry.state is not ConfigEntryState.LOADED
            or not coordinator.reboot_switch_only
        ):
            return
        if coordinator.last_update_success and coordinator.data is not None:
            _handle_coordinator_update()
            return
        # Try immediately after setup instead of waiting for the scan interval.
        hass.async_create_task(coordinator.async_request_refresh())

    entry.async_on_unload(
        coordinator.async_add_listener(_handle_coordinator_update)
    )
    entry.async_on_unload(entry.async_on_state_change(_handle_entry_loaded))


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

        reboot_switch_only = False
        try:
            # Start the notifications listener before any local UDP commands.
            # Some panel firmware times out on those commands if the cloud
            # server is not connected, which is the case until this listener
            # is bound.
            await _options_notifications_protocol(g90_client, entry.options)
            # Fetch essential data into the coordinator, since setting up the
            # below platforms depend on it to generate IDs and device info
            await coordinator.init_essential_data()
        except G90TimeoutError:
            _LOGGER.warning(
                "Timeout while connecting to '%s'; loading reboot switch only",
                host
            )
            reboot_switch_only = True
            coordinator.reboot_switch_only = True
    except G90Error as exc:
        raise ConfigEntryError(f"'{host}': {repr(exc)}") from exc

    if coordinator.known_guid is not None:
        # Persist before the options listener is registered so the title/data
        # update does not restart the notifications listener.
        _persist_panel_guid(hass, entry, coordinator.known_guid)

    if reboot_switch_only:
        await hass.config_entries.async_forward_entry_setups(
            entry, REBOOT_SWITCH_ONLY_PLATFORMS
        )
        _async_setup_reboot_switch_only_recovery(hass, entry)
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
