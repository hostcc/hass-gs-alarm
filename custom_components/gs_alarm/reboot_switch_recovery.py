# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Ilia Sotnikov
"""
Recovery helpers for reboot-switch-only setup.
"""
from __future__ import annotations
from typing import TYPE_CHECKING, TypedDict
import logging

from pyg90alarm import G90TimeoutError

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .const import DOMAIN
from .notifications import async_apply_notifications_protocol
from .switch import G90RebootSwitch
if TYPE_CHECKING:
    from . import GsAlarmConfigEntry

_LOGGER = logging.getLogger(__name__)
REBOOT_SWITCH_ONLY_PLATFORMS = ["switch"]


class _RebootSwitchRegistryUpdate(TypedDict, total=False):
    """Keyword arguments for migrating the reboot switch registry entry."""
    new_unique_id: str
    new_entity_id: str


def migrate_reboot_switch_identity(
    hass: HomeAssistant, entry: GsAlarmConfigEntry, guid: str
) -> None:
    """
    Move a fallback reboot switch and its device onto the panel GUID.

    The fallback entity ID is migrated when that rename is feasible.
    """
    fallback_unique_id = G90RebootSwitch.unique_id_for_identity(entry.entry_id)
    guid_unique_id = G90RebootSwitch.unique_id_for_identity(guid)
    fallback_entity_id = G90RebootSwitch.entity_id_for_identity(entry.entry_id)
    guid_entity_id = G90RebootSwitch.entity_id_for_identity(guid)
    entity_registry = er.async_get(hass)
    if fallback_unique_id != guid_unique_id:
        entity_id = entity_registry.async_get_entity_id(
            'switch', DOMAIN, fallback_unique_id
        )
        if entity_id is not None:
            update_kwargs: _RebootSwitchRegistryUpdate = {
                'new_unique_id': guid_unique_id
            }
            if (
                entity_id == fallback_entity_id
                and entity_registry.async_get(guid_entity_id) is None
                and hass.states.async_available(guid_entity_id)
            ):
                update_kwargs['new_entity_id'] = guid_entity_id
            entity_registry.async_update_entity(entity_id, **update_kwargs)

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


async def async_recover_from_reboot_switch_only(
    hass: HomeAssistant, entry: GsAlarmConfigEntry
) -> None:
    """
    Reload the entry after reboot-switch-only setup once the panel answers.
    """
    coordinator = entry.runtime_data
    try:
        if (
            entry.state is not ConfigEntryState.LOADED
            or coordinator.data is None
        ):
            return

        guid = coordinator.data.host_info.host_guid
        try:
            # Coordinator refresh can succeed while the notifications listener
            # is still down. Reloading in that case would time out during setup
            # and immediately recover again.
            await async_apply_notifications_protocol(
                coordinator.client, entry.options
            )
            coordinator.remember_guid(guid)
            migrate_reboot_switch_identity(hass, entry, guid)
            coordinator.persist_known_guid()
            await hass.config_entries.async_reload(entry.entry_id)
        except G90TimeoutError:
            _LOGGER.warning(
                "Timeout while recovering '%s'; keeping reboot switch only",
                coordinator.panel_log_id()
            )
        except Exception:  # pylint: disable=broad-exception-caught
            _LOGGER.exception(
                "Failed to reload '%s' after the panel became reachable",
                entry.entry_id
            )
    finally:
        coordinator.reboot_switch_recovery_in_progress = False


def async_setup_reboot_switch_only_recovery(
    hass: HomeAssistant, entry: GsAlarmConfigEntry
) -> None:
    """
    Poll the panel after reboot-switch-only setup and reload when data
    returns.
    """
    coordinator = entry.runtime_data

    @callback
    def _handle_coordinator_update() -> None:
        if coordinator.reboot_switch_recovery_in_progress:
            return
        if entry.state is not ConfigEntryState.LOADED:
            return
        if not coordinator.last_update_success or coordinator.data is None:
            return

        coordinator.reboot_switch_recovery_in_progress = True
        hass.async_create_task(
            async_recover_from_reboot_switch_only(hass, entry)
        )

    @callback
    def _handle_entry_loaded() -> None:
        if entry.state is not ConfigEntryState.LOADED:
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
