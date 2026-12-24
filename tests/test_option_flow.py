# SPDX-License-Identifier: MIT
# Copyright (c) 2024 Ilia Sotnikov
"""
Tests for option (configure) flow for the custom component.
"""
from unittest.mock import call
from typing import Dict, Any

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant.common import (
    MockConfigEntry,
)

from custom_components.gs_alarm.const import (
    DOMAIN,
    CONF_OPT_NOTIFICATIONS_LOCAL,
    CONF_OPT_NOTIFICATIONS_CLOUD,
    CONF_OPT_NOTIFICATIONS_CLOUD_UPSTREAM
)
from .conftest import AlarmMockT, allow_callbacks_to_complete


@pytest.mark.parametrize(
    "protocol,user_input,expected_call,expected_kwargs",
    [
        pytest.param(
            CONF_OPT_NOTIFICATIONS_LOCAL,
            {}, 'use_local_notifications', {},
            id="local_notifications"
        ),
        pytest.param(
            CONF_OPT_NOTIFICATIONS_CLOUD,
            {
                'cloud_ip': '127.0.0.1',
                'cloud_port': 4321,
                'cloud_local_port': 1234
            },
            'use_cloud_notifications',
            {
                'cloud_ip': '127.0.0.1',
                'cloud_port': 4321,
                'cloud_local_port': 1234,
                'upstream_host': None,
                'upstream_port': None
            },
            id="cloud_notifications"
        ),
        pytest.param(
            CONF_OPT_NOTIFICATIONS_CLOUD_UPSTREAM,
            {
                'cloud_ip': '127.0.0.1',
                'cloud_port': 4321,
                'cloud_local_port': 1234,
                'cloud_upstream_host': 'test-host.example.com',
                'cloud_upstream_port': 5678,
            },
            'use_cloud_notifications',
            {
                'cloud_ip': '127.0.0.1',
                'cloud_port': 4321,
                'cloud_local_port': 1234,
                'upstream_host': 'test-host.example.com',
                'upstream_port': 5678
            },
            id="cloud_upstream_notifications"
        ),
    ],
)
# pylint: disable=too-many-positional-arguments,too-many-arguments
async def test_config_flow_options_notifications_protocol(
    protocol: str,
    user_input: Dict[str, Any],
    expected_call: str,
    expected_kwargs: Dict[str, Any],
    hass: HomeAssistant, mock_g90alarm: AlarmMockT
) -> None:
    """
    Tests options flow for different notification protocols.
    """
    # Instantiate the component into HomeAssistant
    config_entry = MockConfigEntry(
        domain=DOMAIN,
        data={},
        options={},
    )
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)

    # Initial step
    result = await hass.config_entries.options.async_init(
        config_entry.entry_id,
        context={"source": "user"},
    )

    # Verify form
    assert result['step_id'] == 'init'
    assert result['type'] == FlowResultType.FORM

    # Submission step selecting the notifications protocol under test
    result = await hass.config_entries.options.async_configure(
        flow_id=result['flow_id'],
        user_input={
            'notifications_protocol': protocol,
        },
    )

    # Local notifications won't result in a second step
    if protocol != CONF_OPT_NOTIFICATIONS_LOCAL:
        # Verify it shows cloud configuration form
        assert result['step_id'] == protocol
        assert result['type'] == FlowResultType.FORM

        # Complete cloud configuration
        result = await hass.config_entries.options.async_configure(
            flow_id=result['flow_id'],
            user_input=user_input,
        )

    # Verify it creates entry
    assert result['type'] == FlowResultType.CREATE_ENTRY
    await allow_callbacks_to_complete(hass)

    # Since the test simulates initial component setup with no options
    # persisted, the `use_local_notifications()` method will be called
    # first (since local protocol is the default when no options set),
    # and then the method corresponds to selected protocol
    mock_calls = mock_g90alarm.return_value.mock_calls
    local_notifications_call_idx = mock_calls.index(
        call.use_local_notifications()
    )

    # Verify the call to setup the notifications for the protocol configured
    # has been made later than `use_local_notifications()` one (see above
    # for the explanation). In this context 'later' means 'appearing in mocked
    # calls list further towards the end'
    protocol_call_idx = mock_calls.index(
        getattr(call, expected_call)(**expected_kwargs),
        local_notifications_call_idx
    )
    assert protocol_call_idx >= local_notifications_call_idx

    # Verify listening for notifications immediately follows setting up
    # the notification protocol
    mock_g90alarm.return_value.assert_has_calls([
        getattr(call, expected_call)(**expected_kwargs),
        call.listen_notifications(),
    ])

    # For cloud protocols, verify that the cloud server address
    # has been set
    if protocol != CONF_OPT_NOTIFICATIONS_LOCAL:
        (
            mock_g90alarm.return_value
        ).set_cloud_server_address.assert_called_once_with(
            cloud_ip=user_input['cloud_ip'],
            cloud_port=user_input['cloud_port'],
        )


async def test_options_flow_cloud_saves_when_entry_not_loaded(
    hass: HomeAssistant, mock_g90alarm: AlarmMockT
) -> None:
    """
    Cloud options are stored even when setup left no runtime client.
    """
    config_entry = MockConfigEntry(
        domain=DOMAIN,
        data={'ip_addr': 'dummy-ip'},
        options={},
    )
    config_entry.add_to_hass(hass)

    result = await hass.config_entries.options.async_init(
        config_entry.entry_id,
        context={"source": "user"},
    )
    result = await hass.config_entries.options.async_configure(
        flow_id=result['flow_id'],
        user_input={
            'notifications_protocol': CONF_OPT_NOTIFICATIONS_CLOUD,
        },
    )
    result = await hass.config_entries.options.async_configure(
        flow_id=result['flow_id'],
        user_input={
            'cloud_ip': '127.0.0.1',
            'cloud_port': 4321,
            'cloud_local_port': 1234,
        },
    )

    assert result['type'] == FlowResultType.CREATE_ENTRY
    assert config_entry.options['notifications_protocol'] == (
        CONF_OPT_NOTIFICATIONS_CLOUD
    )
    assert config_entry.options['cloud_ip'] == '127.0.0.1'
    mock_g90alarm.return_value.set_cloud_server_address.assert_not_called()
