# SPDX-License-Identifier: MIT
# Copyright (c) 2022 Ilia Sotnikov
"""
Tests config flow for the custom component.
"""
from unittest.mock import Mock
import pytest

from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlowResult,
    FlowType,
)

from pytest_homeassistant.common import MockConfigEntry

from custom_components.gs_alarm.const import (
    DOMAIN,
    CONF_NOTIFICATIONS_PROTOCOL,
    CONF_OPT_NOTIFICATIONS_LOCAL,
    CONF_RESTORE_STATE_AT_STARTUP,
)
from .conftest import AlarmMockT, allow_callbacks_to_complete


async def _assert_chained_options_init(
    hass: HomeAssistant, result: ConfigFlowResult
) -> str:
    """
    Assert config flow created the entry and continued into options init.
    """
    assert result['type'] == FlowResultType.CREATE_ENTRY
    assert isinstance(result['result'], ConfigEntry)
    assert result['result'].domain == DOMAIN
    next_flow = result.get('next_flow')
    assert next_flow is not None
    assert next_flow[0] == FlowType.OPTIONS_FLOW

    options_result = await hass.config_entries.options.async_configure(
        next_flow[1]
    )
    assert options_result['type'] == FlowResultType.FORM
    assert options_result['step_id'] == 'init'
    return next_flow[1]


async def _add_manual_panel(hass: HomeAssistant) -> ConfigFlowResult:
    """
    Completes config flow for a manually entered panel host.
    """
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": "user"},
    )
    result = await hass.config_entries.flow.async_configure(
        flow_id=result['flow_id'],
        user_input={},
    )
    return await hass.config_entries.flow.async_configure(
        flow_id=result['flow_id'],
        user_input={'ip_addr': 'dummy-manual-host'},
    )


# Simulate single device discovered
@pytest.mark.g90discovery(result=[
    Mock(
        guid='Dummy guid',
        host='dummy-discovered-host',
        port=4321,
    )
])
async def test_config_flow_discovered_devices(
    hass: HomeAssistant, mock_g90alarm: AlarmMockT
) -> None:
    """
    Tests config flow with single discovered device.
    """
    # Initial step
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": "user"},
    )
    # Verify it results in form
    assert result['step_id'] == 'confirm'
    assert result['type'] == FlowResultType.FORM

    # Submission step
    result = await hass.config_entries.flow.async_configure(
        flow_id=result['flow_id'],
        user_input={},
    )

    # Verify it results in creating entity of proper type/domain
    # and continues into the notification options flow
    options_flow_id = await _assert_chained_options_init(hass, result)

    # Verify `G90Alarm` has been instantiated with proper host, port is ignored
    mock_g90alarm.assert_called_with(host='dummy-discovered-host')
    hass.config_entries.options.async_abort(options_flow_id)


async def test_config_flow_manual_device(
    hass: HomeAssistant, mock_g90alarm: AlarmMockT
) -> None:
    """
    Tests config flow with no discovered and single manually added device.
    """
    # Initial step
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": "user"},
    )
    # Verify it results in form
    assert result['step_id'] == 'confirm'
    assert result['type'] == FlowResultType.FORM

    # Submission step confirming to proceed with manual host
    result = await hass.config_entries.flow.async_configure(
        flow_id=result['flow_id'],
        user_input={},
    )
    assert result['type'] == FlowResultType.FORM
    assert result['step_id'] == 'custom_host'

    # Submittion step confirming the manual host
    result = await hass.config_entries.flow.async_configure(
        flow_id=result['flow_id'],
        user_input={'ip_addr': 'dummy-manual-host'},
    )

    # Verify it results in creating entity of proper type/domain
    # and continues into the notification options flow
    options_flow_id = await _assert_chained_options_init(hass, result)

    # Verify `G90Alarm` has been instantiated with proper host, port is ignored
    mock_g90alarm.assert_called_with(host='dummy-manual-host')
    hass.config_entries.options.async_abort(options_flow_id)


@pytest.mark.usefixtures('mock_g90alarm')
async def test_config_flow_manual_device_no_ip_addr(
    hass: HomeAssistant
) -> None:
    """
    Tests config flow wit manual device and omitted input for its hostname/IP
    address.
    """
    # Initial step
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": "user"},
    )
    # Verify it results in form
    assert result['step_id'] == 'confirm'
    assert result['type'] == FlowResultType.FORM

    # Submission step confirming to proceed with manual host
    result = await hass.config_entries.flow.async_configure(
        flow_id=result['flow_id'],
        user_input={},
    )
    assert result['type'] == FlowResultType.FORM
    assert result['step_id'] == 'custom_host'

    # Submission step confirming the manual host providing empty input
    result = await hass.config_entries.flow.async_configure(
        flow_id=result['flow_id'],
        user_input={'ip_addr': ''},
    )
    # Verify it results in form mentioning the error
    assert result['type'] == FlowResultType.FORM
    assert result['errors']


@pytest.mark.usefixtures('mock_g90alarm')
async def test_options_flow_restore_state_at_startup(
    hass: HomeAssistant,
) -> None:
    """
    Verifies restore_state_at_startup option is saved from options flow.
    """
    config_entry = MockConfigEntry(
        domain=DOMAIN,
        data={'ip_addr': 'dummy-ip'},
        options={},
        entry_id='test_options_restore_state',
    )
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)

    result = await hass.config_entries.options.async_init(
        config_entry.entry_id
    )
    assert result['type'] == FlowResultType.FORM
    assert result['step_id'] == 'init'

    result = await hass.config_entries.options.async_configure(
        result['flow_id'],
        user_input={
            CONF_NOTIFICATIONS_PROTOCOL: CONF_OPT_NOTIFICATIONS_LOCAL,
            CONF_RESTORE_STATE_AT_STARTUP: False,
        },
    )
    assert result['type'] == FlowResultType.CREATE_ENTRY
    assert result['data'][CONF_RESTORE_STATE_AT_STARTUP] is False


async def test_chained_options_flow_saves_local_notifications(
    hass: HomeAssistant, mock_g90alarm: AlarmMockT
) -> None:
    """
    Completing the chained options flow stores the selected protocol.
    """
    result = await _add_manual_panel(hass)
    options_flow_id = await _assert_chained_options_init(hass, result)
    entry = result['result']
    assert isinstance(entry, ConfigEntry)

    result = await hass.config_entries.options.async_configure(
        options_flow_id,
        user_input={
            CONF_NOTIFICATIONS_PROTOCOL: CONF_OPT_NOTIFICATIONS_LOCAL,
            CONF_RESTORE_STATE_AT_STARTUP: True,
        },
    )
    assert result['type'] == FlowResultType.CREATE_ENTRY
    await allow_callbacks_to_complete(hass)

    assert entry.options[CONF_NOTIFICATIONS_PROTOCOL] == (
        CONF_OPT_NOTIFICATIONS_LOCAL
    )
    mock_g90alarm.return_value.use_local_notifications.assert_called()


async def test_chained_options_flow_abort_keeps_entry(
    hass: HomeAssistant, mock_g90alarm: AlarmMockT
) -> None:
    """
    Dismissing the chained options flow leaves the entry with empty options.
    """
    result = await _add_manual_panel(hass)
    options_flow_id = await _assert_chained_options_init(hass, result)
    entry = result['result']
    assert isinstance(entry, ConfigEntry)

    hass.config_entries.options.async_abort(options_flow_id)

    stored = hass.config_entries.async_get_entry(entry.entry_id)
    assert stored is not None
    assert stored.options == {}
    mock_g90alarm.assert_called_with(host='dummy-manual-host')
