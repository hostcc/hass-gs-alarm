# SPDX-License-Identifier: MIT
# Copyright (c) 2022 Ilia Sotnikov
"""
Tests for loading/unloading the custom component.
"""
import re
import socket
from typing import Any
from datetime import timedelta
from unittest.mock import ANY, call, patch
import pytest
from pytest_unordered import unordered

from pytest_homeassistant.common import (
    MockConfigEntry,
    async_fire_time_changed,
)
from homeassistant.core import HomeAssistant
from homeassistant.util import dt
from homeassistant.config_entries import ConfigEntryState
import homeassistant.helpers.device_registry as dr

from pyg90alarm import G90TimeoutError, G90Error
from custom_components.gs_alarm.const import DOMAIN
from .conftest import (
    AlarmMockT, hass_get_state_by_unique_id, entry_ids_for_integration_devices,
    allow_callbacks_to_complete, SIA_SUPPORTED_PARAMS, CID_SUPPORTED_PARAMS,
)

_NOTIFICATIONS_PROTOCOL_OPTIONS = [
    pytest.param(
        {
            'notifications_protocol': 'local',
        },
        id="local_notifications"
    ), pytest.param(
        {
            'notifications_protocol': 'cloud',
            'cloud_ip': '127.0.0.1',
            'cloud_port': 9000,
            'cloud_local_port': 9000,
        },
        id="cloud_notifications"
    ), pytest.param(
        {
            'notifications_protocol': 'cloud_upstream',
            'cloud_ip': '127.0.0.1',
            'cloud_port': 9000,
            'cloud_local_port': 9000,
            'cloud_upstream_host': '127.0.0.1',
            'cloud_upstream_port': 9000,
        },
        id="cloud_upstream_notifications"
    ),
]


# pylint: disable=too-many-locals
@pytest.mark.parametrize("sia_supported", SIA_SUPPORTED_PARAMS)
@pytest.mark.parametrize("cid_supported", CID_SUPPORTED_PARAMS)
@pytest.mark.parametrize("options", _NOTIFICATIONS_PROTOCOL_OPTIONS)
async def test_setup_unload_and_reload_entry_afresh(
    hass: HomeAssistant, mock_g90alarm: AlarmMockT,
    sia_supported: bool,
    cid_supported: bool,
    options: dict[str, Any]
) -> None:
    """
    Tests the custom integration load and then unloads properly, simulating it
    just been added to HASS with different notification protocols persisted in
    options.
    """
    config_entry = MockConfigEntry(
        domain=DOMAIN,
        data={'ip_addr': 'dummy-ip'},
        options=options,
        entry_id="test"
    )
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await allow_callbacks_to_complete(hass)

    # Simulate some time has passed for HomeAssistant to invoke
    # update for components
    async_fire_time_changed(hass, dt.utcnow() + timedelta(hours=1))
    await allow_callbacks_to_complete(hass)

    assert config_entry.title == 'Dummy GUID'

    mock_g90alarm.assert_called_once_with(host='dummy-ip')

    # Verify entities and devices have been added with proper IDs and names
    assert entry_ids_for_integration_devices(hass, config_entry.entry_id) == [
        {
            'device': 'Dummy GUID',
            'device_id': ANY,
            'entities': unordered([{
                'unique_id': 'dummy_guid',
                'entity_id': 'alarm_control_panel.dummy_guid',
                'name': None,
            }, {
                'unique_id': 'dummy_guid_alert_config_flag_ac_power_failure',
                'entity_id':
                    'switch.dummy_guid_alert_config_flag_ac_power_failure',
                'name': 'Alert: AC power failure',
            }, {
                'unique_id': 'dummy_guid_alert_config_flag_ac_power_recover',
                'entity_id':
                    'switch.dummy_guid_alert_config_flag_ac_power_recover',
                'name': 'Alert: AC power recover',
            }, {
                'unique_id': 'dummy_guid_alert_config_flag_arm_disarm',
                'entity_id':
                    'switch.dummy_guid_alert_config_flag_arm_disarm',
                'name': 'Alert: Arm/disarm',
            }, {
                'unique_id': 'dummy_guid_alert_config_flag_host_low_voltage',
                'entity_id':
                    'switch.dummy_guid_alert_config_flag_host_low_voltage',
                'name': 'Alert: Host low voltage',
            }, {
                'unique_id': 'dummy_guid_alert_config_flag_sensor_low_voltage',
                'entity_id':
                    'switch.dummy_guid_alert_config_flag_sensor_low_voltage',
                'name': 'Alert: Sensor low voltage',
            }, {
                'unique_id': 'dummy_guid_alert_config_flag_wifi_available',
                'entity_id':
                    'switch.dummy_guid_alert_config_flag_wifi_available',
                'name': 'Alert: WiFi available',
            }, {
                'unique_id': 'dummy_guid_alert_config_flag_wifi_unavailable',
                'entity_id':
                    'switch.dummy_guid_alert_config_flag_wifi_unavailable',
                'name': 'Alert: WiFi unavailable',
            }, {
                'unique_id': 'dummy_guid_alert_config_flag_door_open',
                'entity_id': 'switch.dummy_guid_alert_config_flag_door_open',
                'name': 'Alert: Door open',
            }, {
                'unique_id': 'dummy_guid_alert_config_flag_door_close',
                'entity_id': 'switch.dummy_guid_alert_config_flag_door_close',
                'name': 'Alert: Door close',
            }, {
                'unique_id': 'dummy_guid_alert_config_flag_sms_push',
                'entity_id': 'switch.dummy_guid_alert_config_flag_sms_push',
                'name': 'Alert: SMS push',
            }, {
                'unique_id': 'dummy_guid_reboot',
                'entity_id': 'switch.dummy_guid_reboot',
                'name': 'Reboot panel',
            }, {
                'unique_id': 'dummy_guid_sensor_wifi_signal',
                'entity_id': 'sensor.dummy_guid_wifi_signal',
                'name': 'WiFi signal',
            }, {
                'unique_id': 'dummy_guid_sensor_wifi_status',
                'entity_id': 'binary_sensor.dummy_guid_wifi_status',
                'name': 'WiFi status',
            }, {
                'unique_id': 'dummy_guid_sensor_gsm_signal',
                'entity_id': 'sensor.dummy_guid_gsm_signal',
                'name': 'GSM signal',
            }, {
                'unique_id': 'dummy_guid_sensor_gsm_status',
                'entity_id': 'binary_sensor.dummy_guid_gsm_status',
                'name': 'GSM status',
            }, {
                'unique_id': 'dummy_guid_sensor_notifications_protocol',
                'entity_id': 'binary_sensor.dummy_guid_notifications_protocol',
                'name': 'Notifications protocol',
            }, {
                'unique_id': 'dummy_guid_new_sensor_type',
                'entity_id': 'select.dummy_guid_new_sensor_type',
                'name': 'New sensor: type',
            }, {
                'unique_id': 'dummy_guid_new_sensor_name',
                'entity_id': 'text.dummy_guid_new_sensor_name',
                'name': 'New sensor: name',
            }, {
                'unique_id': 'dummy_guid_new_sensor_register',
                'entity_id': 'button.dummy_guid_new_sensor_register',
                'name': 'New sensor: register',
            }, {
                'unique_id': 'dummy_guid_new_device_type',
                'entity_id': 'select.dummy_guid_new_device_type',
                'name': 'New relay: type',
            }, {
                'unique_id': 'dummy_guid_new_device_name',
                'entity_id': 'text.dummy_guid_new_device_name',
                'name': 'New relay: name',
            }, {
                'unique_id': 'dummy_guid_new_device_register',
                'entity_id': 'button.dummy_guid_new_device_register',
                'name': 'New relay: register',
            }, {
                'unique_id': 'dummy_guid_simulate_alerts_from_history',
                'entity_id':
                    'switch.dummy_guid_simulate_alerts_from_history',
                'name': 'Simulate alerts from history',
            }, {
                'unique_id': 'dummy_guid_sms_alert_when_armed',
                'entity_id': 'switch.dummy_guid_sms_alert_when_armed',
                'name': 'SMS alerts only when armed',
            }, {
                'unique_id': 'dummy_guid_ap_enabled',
                'entity_id': 'switch.dummy_guid_ap_enabled',
                'name': 'Access point: enabled',
            }, {
                'unique_id': 'dummy_guid_gprs_enabled',
                'entity_id': 'switch.dummy_guid_gprs_enabled',
                'name': 'Cellular: GPRS/3G enabled',
            }, {
                'unique_id': 'dummy_guid_alarm_volume_level',
                'entity_id': 'select.dummy_guid_alarm_volume_level',
                'name': 'Volume: Alarm',
            }, {
                'unique_id': 'dummy_guid_speech_volume_level',
                'entity_id': 'select.dummy_guid_speech_volume_level',
                'name': 'Volume: Speech',
            }, {
                'unique_id': 'dummy_guid_key_tone_volume_level',
                'entity_id': 'select.dummy_guid_key_tone_volume_level',
                'name': 'Volume: Key tone',
            }, {
                'unique_id': 'dummy_guid_ring_volume_level',
                'entity_id': 'select.dummy_guid_ring_volume_level',
                'name': 'Volume: Ring',
            }, {
                'unique_id': 'dummy_guid_speech_language',
                'entity_id': 'select.dummy_guid_speech_language',
                'name': 'Speech: Language',
            }, {
                'unique_id': 'dummy_guid_apn_auth',
                'entity_id': 'select.dummy_guid_apn_auth',
                'name': 'Cellular: APN Authentication',
            }, {
                'unique_id': 'dummy_guid_panel_password',
                'entity_id': 'text.dummy_guid_panel_password',
                'name': 'Panel: Password',
            }, {
                'unique_id': 'dummy_guid_panel_phone_number',
                'entity_id': 'text.dummy_guid_panel_phone_number',
                'name': 'Panel: Phone number',
            }, {
                'unique_id': 'dummy_guid_phone_number_1',
                'entity_id': 'text.dummy_guid_phone_number_1',
                'name': 'Alarm: Phone 1',
            }, {
                'unique_id': 'dummy_guid_phone_number_2',
                'entity_id': 'text.dummy_guid_phone_number_2',
                'name': 'Alarm: Phone 2',
            }, {
                'unique_id': 'dummy_guid_phone_number_3',
                'entity_id': 'text.dummy_guid_phone_number_3',
                'name': 'Alarm: Phone 3',
            }, {
                'unique_id': 'dummy_guid_phone_number_4',
                'entity_id': 'text.dummy_guid_phone_number_4',
                'name': 'Alarm: Phone 4',
            }, {
                'unique_id': 'dummy_guid_phone_number_5',
                'entity_id': 'text.dummy_guid_phone_number_5',
                'name': 'Alarm: Phone 5',
            }, {
                'unique_id': 'dummy_guid_phone_number_6',
                'entity_id': 'text.dummy_guid_phone_number_6',
                'name': 'Alarm: Phone 6',
            }, {
                'unique_id': 'dummy_guid_sms_push_number_1',
                'entity_id': 'text.dummy_guid_sms_push_number_1',
                'name': 'Alarm: SMS push phone 1',
            }, {
                'unique_id': 'dummy_guid_sms_push_number_2',
                'entity_id': 'text.dummy_guid_sms_push_number_2',
                'name': 'Alarm: SMS push phone 2',
            }, {
                'unique_id': 'dummy_guid_ap_password',
                'entity_id': 'text.dummy_guid_ap_password',
                'name': 'Access point: Password',
            }, {
                'unique_id': 'dummy_guid_apn_name',
                'entity_id': 'text.dummy_guid_apn_name',
                'name': 'Cellular: APN Name',
            }, {
                'unique_id': 'dummy_guid_apn_user',
                'entity_id': 'text.dummy_guid_apn_user',
                'name': 'Cellular: APN User',
            }, {
                'unique_id': 'dummy_guid_apn_password',
                'entity_id': 'text.dummy_guid_apn_password',
                'name': 'Cellular: APN Password',
            }, {
                'unique_id': 'dummy_guid_alarm_siren_duration',
                'entity_id': 'number.dummy_guid_alarm_siren_duration',
                'name': 'Duration: Alarm siren',
            }, {
                'unique_id': 'dummy_guid_arm_delay',
                'entity_id': 'number.dummy_guid_arm_delay',
                'name': 'Delay: Arm',
            }, {
                'unique_id': 'dummy_guid_alarm_delay',
                'entity_id': 'number.dummy_guid_alarm_delay',
                'name': 'Delay: Alarm',
            }, {
                'unique_id': 'dummy_guid_backlight_duration',
                'entity_id': 'number.dummy_guid_backlight_duration',
                'name': 'Duration: Backlight',
            }, {
                'unique_id': 'dummy_guid_ring_duration',
                'entity_id': 'number.dummy_guid_ring_duration',
                'name': 'Duration: Ring',
            }, {
                'unique_id': 'dummy_guid_timezone_offset_m',
                'entity_id': 'number.dummy_guid_timezone_offset_m',
                'name': 'Timezone offset',
            }, {
                'unique_id': 'dummy_guid_sensor_cellular_operator',
                'entity_id': 'sensor.dummy_guid_cellular_operator',
                'name': 'Cellular operator',
            }, {
                'unique_id': 'dummy_guid_sensor_gprs_3g_active',
                'entity_id': 'binary_sensor.dummy_guid_gprs_3g_active',
                'name': 'GPRS/3G active',
            }, {
                'unique_id': 'dummy_guid_sensor_battery_voltage',
                'entity_id': 'sensor.dummy_guid_battery_voltage',
                'name': 'Battery voltage',
            },
                # Test for CID sensors if CID is supported
            ] + ([{
                'unique_id': 'dummy_guid_cid_enabled',
                'entity_id': 'switch.dummy_guid_cid_enabled',
                'name': 'CID: Enabled',
            }, {
                'unique_id': 'dummy_guid_cid_user',
                'entity_id': 'text.dummy_guid_cid_user',
                'name': 'CID: User',
            }, {
                'unique_id': 'dummy_guid_cid_phone1',
                'entity_id': 'text.dummy_guid_cid_phone1',
                'name': 'CID: Phone 1',
            }, {
                'unique_id': 'dummy_guid_cid_phone2',
                'entity_id': 'text.dummy_guid_cid_phone2',
                'name': 'CID: Phone 2',
            }] if cid_supported else []
                # Test for SIA sensors if SIA is supported
            ) + ([{
                'unique_id': 'dummy_guid_sia_enabled',
                'entity_id': 'switch.dummy_guid_sia_enabled',
                'name': 'SIA: Enabled',
            }, {
                'unique_id': 'dummy_guid_sia_encryption',
                'entity_id': 'switch.dummy_guid_sia_encryption',
                'name': 'SIA: Encryption',
            }, {
                'unique_id': 'dummy_guid_sia_host',
                'entity_id': 'text.dummy_guid_sia_host',
                'name': 'SIA: Host',
            }, {
                'unique_id': 'dummy_guid_sia_port',
                'entity_id': 'number.dummy_guid_sia_port',
                'name': 'SIA: Port',
            }, {
                'unique_id': 'dummy_guid_sia_heartbeat_interval',
                'entity_id': 'number.dummy_guid_sia_heartbeat_interval',
                'name': 'SIA: Heartbeat interval',
            }, {
                'unique_id': 'dummy_guid_sia_account',
                'entity_id': 'text.dummy_guid_sia_account',
                'name': 'SIA: Account',
            }, {
                'unique_id': 'dummy_guid_sia_receiver',
                'entity_id': 'text.dummy_guid_sia_receiver',
                'name': 'SIA: Receiver',
            }, {
                'unique_id': 'dummy_guid_sia_prefix',
                'entity_id': 'text.dummy_guid_sia_prefix',
                'name': 'SIA: Prefix',
            }, {
                'unique_id': 'dummy_guid_sia_aes_key',
                'entity_id': 'text.dummy_guid_sia_aes_key',
                'name': 'SIA: AES key',
            }] if sia_supported else [])
            )
        },
        {
            'device': 'Dummy sensor',
            'device_id': ANY,
            'entities': unordered([{
                'unique_id': 'dummy_guid_sensor_0',
                'entity_id': 'binary_sensor.dummy_guid_dummy_sensor',
                'name': None,
            }, {
                'unique_id': 'dummy_guid_sensor_0_enabled',
                'entity_id': 'switch.dummy_guid_dummy_sensor_enabled',
                'name': 'Enabled',
            }, {
                'unique_id': 'dummy_guid_sensor_0_arm_delay',
                'entity_id': 'switch.dummy_guid_dummy_sensor_arm_delay',
                'name': 'Arm delay',
            }, {
                'unique_id': 'dummy_guid_sensor_0_detect_door',
                'entity_id': 'switch.dummy_guid_dummy_sensor_detect_door',
                'name': 'Check active when arming',
            }, {
                'unique_id': 'dummy_guid_sensor_0_door_chime',
                'entity_id': 'switch.dummy_guid_dummy_sensor_door_chime',
                'name': 'Door chime',
            }, {
                'unique_id': 'dummy_guid_sensor_0_independent_zone',
                'entity_id': 'switch.dummy_guid_dummy_sensor_independent_zone',
                'name': 'Disarm from app only',
            }, {
                'unique_id': 'dummy_guid_sensor_0_alert_mode',
                'entity_id': 'select.dummy_guid_dummy_sensor_alert_mode',
                'name': 'Alert mode',
            }, {
                'unique_id': 'dummy_guid_sensor_0_tampered',
                'entity_id': 'binary_sensor.dummy_guid_dummy_sensor_tampered',
                'name': 'Tampered',
            }, {
                'unique_id': 'dummy_guid_sensor_0_low_battery',
                'entity_id':
                    'binary_sensor.dummy_guid_dummy_sensor_low_battery',
                'name': 'Low battery',
            }, {
                'unique_id': 'dummy_guid_sensor_0_open_when_armed',
                'entity_id':
                    'binary_sensor.dummy_guid_dummy_sensor_open_when_armed',
                'name': 'Active when arming',
            }, {
                'unique_id': 'dummy_guid_sensor_0_delete',
                'entity_id': 'button.dummy_guid_dummy_sensor_delete',
                'name': 'Delete',
            }, {
                'unique_id': 'dummy_guid_sensor_0_panel_name',
                'entity_id': 'text.dummy_guid_dummy_sensor_panel_name',
                'name': 'Panel name',
            }, ])
        },
        {
            'device': 'Dummy switch 1',
            'device_id': ANY,
            'entities': unordered([{
                'unique_id': 'dummy_guid_switch_0_1',
                'entity_id': 'switch.dummy_guid_dummy_switch_1',
                'name': None,
            }, {
                'unique_id': 'dummy_guid_switch_0_delete',
                'entity_id': 'button.dummy_guid_dummy_switch_1_delete',
                'name': 'Delete',
            }, {
                'unique_id': 'dummy_guid_switch_0_panel_name',
                'entity_id': 'text.dummy_guid_dummy_switch_1_panel_name',
                'name': 'Panel name',
            }, ])
        },
        {
            'device': 'Dummy switch 2 multi-node',
            'device_id': ANY,
            'entities': unordered([{
                'unique_id': 'dummy_guid_switch_1_1',
                'entity_id': 'switch.dummy_guid_dummy_switch_2_multi_node_1',
                'name': 'Dummy switch 2 multi-node#1',
            }, {
                'unique_id': 'dummy_guid_switch_1_2',
                'entity_id': 'switch.dummy_guid_dummy_switch_2_multi_node_2',
                'name': 'Dummy switch 2 multi-node#2',
            }, {
                'unique_id': 'dummy_guid_switch_1_delete',
                'entity_id':
                    'button.dummy_guid_dummy_switch_2_multi_node_1_delete',
                'name': 'Delete',
            }, {
                'unique_id': 'dummy_guid_switch_1_panel_name',
                'entity_id':
                    'text.dummy_guid_dummy_switch_2_multi_node_1_panel_name',
                'name': 'Panel name',
            }, ])
        },
        {
            'device': 'Dummy switch 3 multi-node',
            'device_id': ANY,
            'entities': unordered([
                {
                    'unique_id': 'dummy_guid_switch_2_1',
                    'entity_id':
                        'switch.dummy_guid_dummy_switch_3_multi_node_1',
                    'name': 'Dummy switch 3 multi-node#1',
                }, {
                    'unique_id': 'dummy_guid_switch_2_2',
                    'entity_id':
                        'switch.dummy_guid_dummy_switch_3_multi_node_2',
                    'name': 'Dummy switch 3 multi-node#2',
                }, {
                    'unique_id': 'dummy_guid_switch_2_delete',
                    'entity_id':
                        'button.dummy_guid_dummy_switch_3_multi_node_1_delete',
                    'name': 'Delete',
                }, {
                    'unique_id': 'dummy_guid_switch_2_panel_name',
                    'entity_id':
                        'text'
                        '.dummy_guid_dummy_switch_3_multi_node_1_panel_name',
                    'name': 'Panel name',
                },
            ])
        },
    ]

    devices = dr.async_entries_for_config_entry(
        dr.async_get(hass), config_entry.entry_id
    )
    panel = next(device for device in devices if device.name == 'Dummy GUID')
    assert panel.via_device_id is None
    child_devices = [device for device in devices if device.id != panel.id]
    assert child_devices
    for device in child_devices:
        assert device.via_device_id == panel.id

    # Verify the switches and selects correspond to the binary sensor have
    # proper states
    for platform, unique_id, expected_state in [
        ('switch', 'dummy_guid_sensor_0_enabled', 'on'),
        ('switch', 'dummy_guid_sensor_0_arm_delay', 'off'),
        ('switch', 'dummy_guid_sensor_0_detect_door', 'off'),
        ('switch', 'dummy_guid_sensor_0_door_chime', 'off'),
        ('switch', 'dummy_guid_sensor_0_independent_zone', 'off'),
        ('select', 'dummy_guid_sensor_0_alert_mode', 'alert_when_away'),
    ]:
        entity = hass_get_state_by_unique_id(
            hass, platform, unique_id
        )
        assert entity.state == expected_state

    # Verify binary sensor has expected extra attributes
    dummy_sensor = hass_get_state_by_unique_id(
        hass, 'binary_sensor', 'dummy_guid_sensor_0'
    )

    assert 'wireless' in dummy_sensor.attributes
    assert 'panel_sensor_number' in dummy_sensor.attributes
    assert 'protocol' in dummy_sensor.attributes
    assert 'flags' in dummy_sensor.attributes

    # Verify `G90Alarm` sensors received the HASS entity IDs as `extra_data`
    for sensor in await mock_g90alarm.return_value.get_sensors():
        assert re.search(r'^(sensor|binary_sensor)\..+$', sensor.extra_data)

    mock_g90alarm.return_value.listen_notifications.assert_called_once()

    # Unload the integration
    await hass.config_entries.async_unload(config_entry.entry_id)
    await allow_callbacks_to_complete(hass)


async def test_setup_does_not_unpack_device_info(
    hass: HomeAssistant, mock_g90alarm: AlarmMockT,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """
    Tests that parent device registration does not unpack DeviceInfo as a
    mapping, which Home Assistant deprecates for dataclass device infos.
    """
    config_entry = MockConfigEntry(
        domain=DOMAIN,
        data={'ip_addr': 'dummy-ip'},
        options={},
        entry_id="test-device-info"
    )
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await allow_callbacks_to_complete(hass)

    assert 'device infos are dataclasses' not in caplog.text
    mock_g90alarm.assert_called_once_with(host='dummy-ip')


async def test_setup_set_cloud_server_address_not_called(
    hass: HomeAssistant, mock_g90alarm: AlarmMockT
) -> None:
    """
    Verifies that during integration setup there is no call to configure cloud
    server address - that should only be a part of options flow when cloud
    notifications protocol is selected.
    """
    config_entry = MockConfigEntry(
        domain=DOMAIN,
        data={'ip_addr': 'dummy-ip'},
        options={
            'notifications_protocol': 'cloud',
            'cloud_ip': '127.0.0.1',
            'cloud_port': 9000,
            'cloud_local_port': 9000,
        },
        entry_id="test"
    )
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await allow_callbacks_to_complete(hass)

    mock_g90alarm.return_value.set_cloud_server_address.assert_not_called()


def _tcp_port_accepts_connections(port: int) -> bool:
    """
    Returns whether a TCP listener currently accepts connections on `port`.
    """
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex(('127.0.0.1', port)) == 0


@pytest.mark.parametrize("options", _NOTIFICATIONS_PROTOCOL_OPTIONS)
async def test_setup_starts_notifications_before_udp_commands(
    hass: HomeAssistant, mock_g90alarm: AlarmMockT,
    options: dict[str, Any],
) -> None:
    """
    Verifies the notifications listener starts before local UDP commands.
    """
    config_entry = MockConfigEntry(
        domain=DOMAIN,
        data={'ip_addr': 'dummy-ip'},
        options=options,
        entry_id="test-listen-order"
    )
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await allow_callbacks_to_complete(hass)

    mock_calls = mock_g90alarm.return_value.mock_calls
    if options['notifications_protocol'] == 'local':
        protocol_call = call.use_local_notifications()
    else:
        protocol_call = call.use_cloud_notifications(
            cloud_ip=options['cloud_ip'],
            cloud_port=options['cloud_port'],
            cloud_local_port=options['cloud_local_port'],
            upstream_host=options.get('cloud_upstream_host'),
            upstream_port=options.get('cloud_upstream_port'),
        )

    assert (
        mock_calls.index(protocol_call)
        < mock_calls.index(call.listen_notifications())
        < mock_calls.index(call.get_host_info())
    )
    mock_g90alarm.return_value.listen_notifications.assert_called_once()


@pytest.mark.parametrize("failed_g90_method", [
    'get_host_info',
    'get_sensors',
])
async def test_setup_timeout_keeps_notifications_listener(
    hass: HomeAssistant, mock_g90alarm: AlarmMockT,
    failed_g90_method: str,
) -> None:
    """
    Verifies a panel timeout after the listener starts keeps the entry loaded
    and does not close the notifications listener.
    """
    config_entry = MockConfigEntry(
        domain=DOMAIN,
        data={'ip_addr': 'dummy-ip'},
        options={
            'notifications_protocol': 'local',
        },
        entry_id="test-listen-fail"
    )
    config_entry.add_to_hass(hass)
    with patch(
        f'pyg90alarm.G90Alarm.{failed_g90_method}',
        side_effect=G90TimeoutError,
    ):
        await hass.config_entries.async_setup(config_entry.entry_id)
    await allow_callbacks_to_complete(hass)

    mock_client = mock_g90alarm.return_value
    assert config_entry.state == ConfigEntryState.LOADED
    mock_client.listen_notifications.assert_called()
    mock_client.close_notifications.assert_not_called()


async def test_setup_error_closes_notifications_listener(
    hass: HomeAssistant, mock_g90alarm: AlarmMockT,
) -> None:
    """
    Verifies a setup error after the listener starts still closes it.
    """
    config_entry = MockConfigEntry(
        domain=DOMAIN,
        data={'ip_addr': 'dummy-ip'},
        options={
            'notifications_protocol': 'local',
        },
        entry_id="test-listen-error"
    )
    config_entry.add_to_hass(hass)
    with patch(
        'pyg90alarm.G90Alarm.get_host_info',
        side_effect=G90Error,
    ):
        await hass.config_entries.async_setup(config_entry.entry_id)
    await allow_callbacks_to_complete(hass)

    mock_client = mock_g90alarm.return_value
    assert config_entry.state == ConfigEntryState.SETUP_ERROR
    mock_client.listen_notifications.assert_called()
    mock_client.close_notifications.assert_called()


@pytest.mark.g90real_notifications
@pytest.mark.usefixtures('mock_g90alarm', 'socket_enabled')
async def test_cloud_listener_binds_and_rebinds_same_port(
    hass: HomeAssistant, unused_tcp_port: int,
) -> None:
    """
    Verifies cloud listener bind, options restart, unload and reload reuse
    the same TCP port without leaving it occupied.
    """
    port = unused_tcp_port
    config_entry = MockConfigEntry(
        domain=DOMAIN,
        data={'ip_addr': 'dummy-ip'},
        options={
            'notifications_protocol': 'cloud',
            'cloud_ip': '127.0.0.1',
            'cloud_port': port,
            'cloud_local_port': port,
        },
        entry_id="test-real-listen"
    )
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await allow_callbacks_to_complete(hass)

    assert config_entry.state == ConfigEntryState.LOADED
    assert _tcp_port_accepts_connections(port)

    # Change a non-port option so the update listener restarts notifications
    # on the same TCP port.
    hass.config_entries.async_update_entry(
        config_entry,
        options={
            'notifications_protocol': 'cloud',
            'cloud_ip': '127.0.0.1',
            'cloud_port': port,
            'cloud_local_port': port,
            'restore_state_at_startup': True,
        },
    )
    await allow_callbacks_to_complete(hass)

    assert config_entry.state == ConfigEntryState.LOADED
    assert _tcp_port_accepts_connections(port)

    await hass.config_entries.async_unload(config_entry.entry_id)
    await allow_callbacks_to_complete(hass)
    assert not _tcp_port_accepts_connections(port)

    await hass.config_entries.async_setup(config_entry.entry_id)
    await allow_callbacks_to_complete(hass)
    assert config_entry.state == ConfigEntryState.LOADED
    assert _tcp_port_accepts_connections(port)

    await hass.config_entries.async_unload(config_entry.entry_id)
    await allow_callbacks_to_complete(hass)


@pytest.mark.g90real_notifications
@pytest.mark.usefixtures('mock_g90alarm', 'socket_enabled')
async def test_setup_timeout_keeps_cloud_listener_port(
    hass: HomeAssistant, unused_tcp_port: int,
) -> None:
    """
    Verifies a setup timeout after listen keeps the TCP port bound while
    the reboot-switch-only entry stays loaded, and unload still releases it.
    """
    port = unused_tcp_port
    config_entry = MockConfigEntry(
        domain=DOMAIN,
        data={'ip_addr': 'dummy-ip'},
        options={
            'notifications_protocol': 'cloud',
            'cloud_ip': '127.0.0.1',
            'cloud_port': port,
            'cloud_local_port': port,
        },
        entry_id="test-real-listen-retry"
    )
    config_entry.add_to_hass(hass)

    with patch(
        'pyg90alarm.G90Alarm.get_host_info',
        side_effect=G90TimeoutError,
    ):
        await hass.config_entries.async_setup(config_entry.entry_id)
        await allow_callbacks_to_complete(hass)

    assert config_entry.state == ConfigEntryState.LOADED
    assert _tcp_port_accepts_connections(port)

    await hass.config_entries.async_unload(config_entry.entry_id)
    await allow_callbacks_to_complete(hass)
    assert not _tcp_port_accepts_connections(port)


@pytest.mark.g90real_notifications
@pytest.mark.usefixtures('mock_g90alarm', 'socket_enabled')
async def test_failed_setup_releases_cloud_listener_port(
    hass: HomeAssistant, unused_tcp_port: int,
) -> None:
    """
    Verifies a setup error after listen releases the TCP port.
    """
    port = unused_tcp_port
    config_entry = MockConfigEntry(
        domain=DOMAIN,
        data={'ip_addr': 'dummy-ip'},
        options={
            'notifications_protocol': 'cloud',
            'cloud_ip': '127.0.0.1',
            'cloud_port': port,
            'cloud_local_port': port,
        },
        entry_id="test-real-listen-error"
    )
    config_entry.add_to_hass(hass)

    with patch(
        'pyg90alarm.G90Alarm.get_host_info',
        side_effect=G90Error,
    ):
        await hass.config_entries.async_setup(config_entry.entry_id)
        await allow_callbacks_to_complete(hass)

    assert config_entry.state == ConfigEntryState.SETUP_ERROR
    assert not _tcp_port_accepts_connections(port)
