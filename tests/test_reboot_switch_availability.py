# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Ilia Sotnikov
"""
Tests that the reboot switch stays available when the panel is unreachable.
"""
from __future__ import annotations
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

from pyg90alarm import G90HostInfo, G90TimeoutError

from custom_components.gs_alarm.const import DOMAIN, CONF_HOST_GUID
from .conftest import (
    AlarmMockT, hass_get_entity_id_by_unique_id, allow_callbacks_to_complete,
)


def _dummy_host_info() -> G90HostInfo:
    """
    Host info returned by the mocked panel after it becomes reachable.
    """
    return G90HostInfo(
        host_guid='Dummy GUID',
        product_name='Dummy product',
        wifi_protocol_version='1.0-test',
        cloud_protocol_version='1.1-test',
        mcu_hw_version='1.0-test',
        wifi_hw_version='1.0-test',
        gsm_status_data=0,
        wifi_status_data=0,
        gprs_3g_active_data=1,
        wifi_setup_progress_data=0,
        battery_voltage='4567',
        gsm_signal_level=100,
        wifi_signal_level=100,
    )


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
async def test_reboot_switch_reuses_guid_from_entry_title(
    hass: HomeAssistant
) -> None:
    """
    Tests that an existing entry titled with the panel GUID recreates the
    GUID reboot switch when setup times out before host_guid is stored.
    """
    config_entry = MockConfigEntry(
        domain=DOMAIN,
        data={'ip_addr': 'dummy-ip'},
        options={},
        title='Dummy GUID',
        entry_id="test_reboot_title_guid_timeout",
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
            hass, 'switch', 'dummy_guid_reboot'
        )
        state = hass.states.get(entity_id)
        assert state is not None
        assert state.state == STATE_OFF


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
    config_entry = MockConfigEntry(
        domain=DOMAIN,
        data={'ip_addr': 'dummy-ip'},
        options={},
        title=DOMAIN,
        entry_id="test_reboot_recover",
    )
    config_entry.add_to_hass(hass)
    host_info_available = False
    host_info = _dummy_host_info()

    async def _get_host_info(*_args: object, **_kwargs: object) -> object:
        if not host_info_available:
            raise G90TimeoutError
        return host_info

    with patch(
        'pyg90alarm.G90Alarm.get_host_info',
        side_effect=_get_host_info,
    ):
        await hass.config_entries.async_setup(config_entry.entry_id)
        await allow_callbacks_to_complete(hass)

        fallback_id = hass_get_entity_id_by_unique_id(
            hass, 'switch', 'test_reboot_recover_reboot'
        )
        assert hass.states.get(fallback_id) is not None

        host_info_available = True
        await config_entry.runtime_data.async_refresh()
        await allow_callbacks_to_complete(hass)

    assert config_entry.state == ConfigEntryState.LOADED
    assert config_entry.data[CONF_HOST_GUID] == 'Dummy GUID'
    entity_id = hass_get_entity_id_by_unique_id(
        hass, 'switch', 'dummy_guid_reboot'
    )
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == STATE_OFF
    assert hass.states.get('alarm_control_panel.dummy_guid') is not None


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
    host_info = _dummy_host_info()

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
        state = hass.states.get(entity_id)
        assert state is not None
        assert state.state == STATE_OFF
        assert hass.states.get('alarm_control_panel.dummy_guid') is None
