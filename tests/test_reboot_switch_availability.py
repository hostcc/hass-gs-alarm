# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Ilia Sotnikov
"""
Tests that the reboot switch stays available when the panel is unreachable.
"""
from __future__ import annotations
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import patch
import pytest

from pytest_homeassistant.common import MockConfigEntry

from homeassistant.core import HomeAssistant
from homeassistant.const import (
    ATTR_ENTITY_ID,
    SERVICE_TURN_ON,
    STATE_OFF,
    STATE_UNAVAILABLE,
)
from homeassistant.config_entries import ConfigEntryState
from homeassistant.components.switch.const import (
    DOMAIN as SWITCH_DOMAIN
)
from homeassistant.helpers import entity_registry as er

from pyg90alarm import G90TimeoutError

from custom_components.gs_alarm.const import DOMAIN, CONF_HOST_GUID
from .conftest import (
    AlarmMockT, DUMMY_HOST_INFO, hass_get_entity_id_by_unique_id,
    allow_callbacks_to_complete,
)


@asynccontextmanager
async def _reboot_switch_only_setup(
    hass: HomeAssistant, entry_id: str
) -> AsyncIterator[tuple[MockConfigEntry, SimpleNamespace]]:
    """
    Load a config entry with only the reboot switch while host info times
    out.
    """
    host_info = SimpleNamespace(available=False)

    async def _get_host_info(*_args: object, **_kwargs: object) -> object:
        if not host_info.available:
            raise G90TimeoutError
        return DUMMY_HOST_INFO

    config_entry = MockConfigEntry(
        domain=DOMAIN,
        data={'ip_addr': 'dummy-ip'},
        options={},
        title=DOMAIN,
        entry_id=entry_id,
    )
    config_entry.add_to_hass(hass)
    with patch(
        'pyg90alarm.G90Alarm.get_host_info',
        side_effect=_get_host_info,
    ):
        await hass.config_entries.async_setup(config_entry.entry_id)
        await allow_callbacks_to_complete(hass)
        yield config_entry, host_info


async def test_reboot_switch_available_when_setup_times_out(
    hass: HomeAssistant, mock_g90alarm: AlarmMockT
) -> None:
    """
    Tests that a host-info timeout still loads the reboot switch with a
    fallback unique ID, while other platforms stay absent.
    """
    config_entry = MockConfigEntry(
        domain=DOMAIN,
        data={'ip_addr': 'dummy-ip'},
        options={},
        title=DOMAIN,
        entry_id="test_reboot_setup_timeout",
    )
    config_entry.add_to_hass(hass)
    with patch(
        'pyg90alarm.G90Alarm.get_host_info',
        side_effect=G90TimeoutError,
    ):
        await hass.config_entries.async_setup(config_entry.entry_id)
        await allow_callbacks_to_complete(hass)

        assert config_entry.state == ConfigEntryState.LOADED

        entity_id = hass_get_entity_id_by_unique_id(
            hass, 'switch', 'test_reboot_setup_timeout_reboot'
        )
        state = hass.states.get(entity_id)
        assert state is not None
        assert state.state == STATE_OFF

        await hass.services.async_call(
            SWITCH_DOMAIN,
            SERVICE_TURN_ON,
            {ATTR_ENTITY_ID: entity_id},
            blocking=True,
        )
        mock_g90alarm.return_value.reboot.assert_called_once()

        assert hass.states.get('alarm_control_panel.dummy_guid') is None


@pytest.mark.usefixtures('mock_g90alarm')
async def test_reboot_switch_reuses_known_guid_after_setup_timeout(
    hass: HomeAssistant
) -> None:
    """
    Tests that a later setup timeout recreates the existing GUID reboot
    switch instead of a fallback one.
    """
    config_entry = MockConfigEntry(
        domain=DOMAIN,
        data={'ip_addr': 'dummy-ip'},
        options={},
        entry_id="test_reboot_known_guid_timeout",
    )
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await allow_callbacks_to_complete(hass)
    assert config_entry.data[CONF_HOST_GUID] == 'Dummy GUID'

    await hass.config_entries.async_unload(config_entry.entry_id)
    await allow_callbacks_to_complete(hass)

    with patch(
        'pyg90alarm.G90Alarm.get_host_info',
        side_effect=G90TimeoutError,
    ):
        await hass.config_entries.async_setup(config_entry.entry_id)
        await allow_callbacks_to_complete(hass)

        assert config_entry.state == ConfigEntryState.LOADED
        entity_id = hass_get_entity_id_by_unique_id(
            hass, 'switch', 'dummy_guid_reboot'
        )
        state = hass.states.get(entity_id)
        assert state is not None
        assert state.state == STATE_OFF


@pytest.mark.usefixtures('mock_g90alarm')
async def test_reboot_switch_reuses_guid_from_parent_device(
    hass: HomeAssistant
) -> None:
    """
    Tests that an older install with a GUID parent device recreates the
    GUID reboot switch after a rename, even when host_guid is not stored.
    """
    config_entry = MockConfigEntry(
        domain=DOMAIN,
        data={'ip_addr': 'dummy-ip'},
        options={},
        entry_id="test_reboot_parent_device_guid_timeout",
    )
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await allow_callbacks_to_complete(hass)
    assert config_entry.data[CONF_HOST_GUID] == 'Dummy GUID'

    await hass.config_entries.async_unload(config_entry.entry_id)
    await allow_callbacks_to_complete(hass)

    data = dict(config_entry.data)
    data.pop(CONF_HOST_GUID)
    hass.config_entries.async_update_entry(
        config_entry, data=data, title='Home Alarm'
    )

    with patch(
        'pyg90alarm.G90Alarm.get_host_info',
        side_effect=G90TimeoutError,
    ):
        await hass.config_entries.async_setup(config_entry.entry_id)
        await allow_callbacks_to_complete(hass)

        assert config_entry.state == ConfigEntryState.LOADED
        entity_id = hass_get_entity_id_by_unique_id(
            hass, 'switch', 'dummy_guid_reboot'
        )
        state = hass.states.get(entity_id)
        assert state is not None
        assert state.state == STATE_OFF


@pytest.mark.usefixtures('mock_g90alarm')
async def test_reboot_switch_ignores_renamed_title_without_guid(
    hass: HomeAssistant
) -> None:
    """
    Tests that a renamed entry title is not treated as the panel GUID when
    host_guid is absent and no parent device exists yet.
    """
    config_entry = MockConfigEntry(
        domain=DOMAIN,
        data={'ip_addr': 'dummy-ip'},
        options={},
        title='Home Alarm',
        entry_id="test_reboot_renamed_title_timeout",
    )
    config_entry.add_to_hass(hass)
    with patch(
        'pyg90alarm.G90Alarm.get_host_info',
        side_effect=G90TimeoutError,
    ):
        await hass.config_entries.async_setup(config_entry.entry_id)
        await allow_callbacks_to_complete(hass)

        assert config_entry.state == ConfigEntryState.LOADED
        fallback_id = hass_get_entity_id_by_unique_id(
            hass, 'switch', 'test_reboot_renamed_title_timeout_reboot'
        )
        state = hass.states.get(fallback_id)
        assert state is not None
        assert state.state == STATE_OFF
        entity_registry = er.async_get(hass)
        assert entity_registry.async_get_entity_id(
            'switch', DOMAIN, 'home_alarm_reboot'
        ) is None


async def test_reboot_switch_available_when_first_refresh_times_out(
    hass: HomeAssistant, mock_g90alarm: AlarmMockT
) -> None:
    """
    Tests that a first-refresh timeout leaves other entities unavailable
    while the reboot switch stays usable.
    """
    config_entry = MockConfigEntry(
        domain=DOMAIN,
        data={'ip_addr': 'dummy-ip'},
        options={},
        entry_id="test_reboot_first_refresh_timeout",
    )
    config_entry.add_to_hass(hass)
    with patch(
        'pyg90alarm.G90Alarm.get_sensors',
        side_effect=G90TimeoutError,
    ):
        await hass.config_entries.async_setup(config_entry.entry_id)
        await allow_callbacks_to_complete(hass)

        assert config_entry.state == ConfigEntryState.LOADED

        reboot_switch_id = hass_get_entity_id_by_unique_id(
            hass, 'switch', 'dummy_guid_reboot'
        )
        reboot_switch_state = hass.states.get(reboot_switch_id)
        assert reboot_switch_state is not None
        assert reboot_switch_state.state == STATE_OFF

        panel_state = hass.states.get('alarm_control_panel.dummy_guid')
        assert panel_state is not None
        assert panel_state.state == STATE_UNAVAILABLE

        await hass.services.async_call(
            SWITCH_DOMAIN,
            SERVICE_TURN_ON,
            {ATTR_ENTITY_ID: reboot_switch_id},
            blocking=True,
        )
        mock_g90alarm.return_value.reboot.assert_called_once()


@pytest.mark.usefixtures('mock_g90alarm')
async def test_reboot_switch_only_setup_recovers_when_panel_returns(
    hass: HomeAssistant
) -> None:
    """
    Tests that reboot-switch-only setup migrates the fallback reboot switch
    and loads the remaining platforms once the panel answers again.
    """
    async with _reboot_switch_only_setup(
        hass, "test_reboot_recover"
    ) as (config_entry, host_info):
        fallback_id = hass_get_entity_id_by_unique_id(
            hass, 'switch', 'test_reboot_recover_reboot'
        )
        assert hass.states.get(fallback_id) is not None

        host_info.available = True
        await config_entry.runtime_data.async_refresh()
        await allow_callbacks_to_complete(hass)

    assert config_entry.state == ConfigEntryState.LOADED
    assert config_entry.data[CONF_HOST_GUID] == 'Dummy GUID'
    entity_id = hass_get_entity_id_by_unique_id(
        hass, 'switch', 'dummy_guid_reboot'
    )
    assert entity_id == 'switch.dummy_guid_reboot'
    assert hass.states.get(fallback_id) is None
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == STATE_OFF
    assert hass.states.get('alarm_control_panel.dummy_guid') is not None


@pytest.mark.usefixtures('mock_g90alarm')
async def test_reboot_switch_recovery_keeps_customized_entity_id(
    hass: HomeAssistant
) -> None:
    """
    Tests that recovery keeps a customized reboot switch entity ID while
    still migrating the unique ID to the panel GUID.
    """
    custom_entity_id = 'switch.custom_reboot_panel'
    async with _reboot_switch_only_setup(
        hass, "test_reboot_recover_custom_id"
    ) as (config_entry, host_info):
        fallback_id = hass_get_entity_id_by_unique_id(
            hass, 'switch', 'test_reboot_recover_custom_id_reboot'
        )
        er.async_get(hass).async_update_entity(
            fallback_id, new_entity_id=custom_entity_id
        )
        await allow_callbacks_to_complete(hass)

        host_info.available = True
        await config_entry.runtime_data.async_refresh()
        await allow_callbacks_to_complete(hass)

    assert config_entry.state == ConfigEntryState.LOADED
    entity_id = hass_get_entity_id_by_unique_id(
        hass, 'switch', 'dummy_guid_reboot'
    )
    assert entity_id == custom_entity_id
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == STATE_OFF


@pytest.mark.usefixtures('mock_g90alarm')
async def test_reboot_switch_recovery_keeps_entity_id_when_guid_id_taken(
    hass: HomeAssistant
) -> None:
    """
    Tests that recovery keeps the current reboot switch entity ID when the
    GUID entity ID is already registered, while still migrating unique ID.
    """
    async with _reboot_switch_only_setup(
        hass, "test_reboot_recover_guid_id_taken"
    ) as (config_entry, host_info):
        fallback_id = hass_get_entity_id_by_unique_id(
            hass, 'switch', 'test_reboot_recover_guid_id_taken_reboot'
        )
        occupied = er.async_get(hass).async_get_or_create(
            SWITCH_DOMAIN,
            DOMAIN,
            'occupied_dummy_guid_reboot',
            suggested_object_id='dummy_guid_reboot',
        )
        assert occupied.entity_id == 'switch.dummy_guid_reboot'

        host_info.available = True
        await config_entry.runtime_data.async_refresh()
        await allow_callbacks_to_complete(hass)

    assert config_entry.state == ConfigEntryState.LOADED
    entity_id = hass_get_entity_id_by_unique_id(
        hass, 'switch', 'dummy_guid_reboot'
    )
    assert entity_id == fallback_id
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == STATE_OFF


async def test_entry_data_update_does_not_restart_notifications(
    hass: HomeAssistant, mock_g90alarm: AlarmMockT
) -> None:
    """
    Tests that storing the panel GUID does not reconfigure notifications.
    """
    config_entry = MockConfigEntry(
        domain=DOMAIN,
        data={'ip_addr': 'dummy-ip'},
        options={},
        entry_id="test_reboot_guid_persist_listener",
    )
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await allow_callbacks_to_complete(hass)

    listen_calls = mock_g90alarm.return_value.listen_notifications.call_count
    hass.config_entries.async_update_entry(
        config_entry,
        data={**config_entry.data, 'note': 'unchanged-options'},
    )
    await allow_callbacks_to_complete(hass)

    assert config_entry.state == ConfigEntryState.LOADED
    assert (
        mock_g90alarm.return_value.listen_notifications.call_count
        == listen_calls
    )


@pytest.mark.usefixtures('mock_g90alarm')
async def test_reboot_switch_only_recovery_keeps_switch_when_reload_times_out(
    hass: HomeAssistant
) -> None:
    """
    Tests that a timeout while recovering from reboot-switch-only setup
    keeps the reboot switch loaded.
    """
    config_entry = MockConfigEntry(
        domain=DOMAIN,
        data={'ip_addr': 'dummy-ip'},
        options={},
        title=DOMAIN,
        entry_id="test_reboot_recover_timeout",
    )
    config_entry.add_to_hass(hass)
    host_info_available = False
    notifications_available = True
    host_info = DUMMY_HOST_INFO

    async def _get_host_info(*_args: object, **_kwargs: object) -> object:
        if not host_info_available:
            raise G90TimeoutError
        return host_info

    async def _listen_notifications(
        *_args: object, **_kwargs: object
    ) -> None:
        if not notifications_available:
            raise G90TimeoutError

    with (
        patch(
            'pyg90alarm.G90Alarm.get_host_info',
            side_effect=_get_host_info,
        ),
        patch(
            'pyg90alarm.G90Alarm.listen_notifications',
            side_effect=_listen_notifications,
        ),
    ):
        await hass.config_entries.async_setup(config_entry.entry_id)
        await allow_callbacks_to_complete(hass)

        fallback_id = hass_get_entity_id_by_unique_id(
            hass, 'switch', 'test_reboot_recover_timeout_reboot'
        )
        assert hass.states.get(fallback_id) is not None

        host_info_available = True
        notifications_available = False
        await config_entry.runtime_data.async_refresh()
        await allow_callbacks_to_complete(hass)

        assert config_entry.state == ConfigEntryState.LOADED
        entity_id = hass_get_entity_id_by_unique_id(
            hass, 'switch', 'test_reboot_recover_timeout_reboot'
        )
        assert entity_id == fallback_id
        state = hass.states.get(entity_id)
        assert state is not None
        assert state.state == STATE_OFF
        assert hass.states.get('alarm_control_panel.dummy_guid') is None
