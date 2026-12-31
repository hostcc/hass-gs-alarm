# SPDX-License-Identifier: MIT
# Copyright (c) 2025 Ilia Sotnikov
"""
Data update coordinator for the `gs-alarm` integration.
"""
from __future__ import annotations
from typing import List, TYPE_CHECKING, Optional
import logging
from dataclasses import dataclass
from datetime import datetime

from pyg90alarm import (
    G90Alarm, G90Error, G90TimeoutError,
    G90Sensor, G90Device, G90HostInfo, G90HostStatus,
    G90AlertConfigFlags, G90HostConfig, G90NetConfig, G90AlarmPhones,
    G90SiaConfig, G90CidConfig,
)

from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    UpdateFailed
)
from homeassistant.util import slugify
from .const import DOMAIN, SCAN_INTERVAL, CONF_HOST_GUID, CONF_IP_ADDR
if TYPE_CHECKING:
    from . import GsAlarmConfigEntry

_LOGGER = logging.getLogger(__name__)


@dataclass
class GsAlarmData:
    """
    Class to hold alarm panel data.
    """
    # pylint: disable=too-many-instance-attributes
    sensors: List[G90Sensor]
    devices: List[G90Device]
    host_info: G90HostInfo
    host_status: G90HostStatus
    alert_config_flags: G90AlertConfigFlags
    host_config: G90HostConfig
    net_config: G90NetConfig
    alarm_phones: G90AlarmPhones
    sia_config: Optional[G90SiaConfig]
    cid_config: Optional[G90CidConfig]
    last_device_packet_time: Optional[datetime]
    last_upstream_packet_time: Optional[datetime]


class GsAlarmCoordinator(DataUpdateCoordinator[GsAlarmData]):
    """
    Data update coordinator.

    :param hass: Home Assistant instance
    :param entry: Configuration entry for the G90 Alarm integration
    :param g90_client: Instance of the G90Alarm client
    """
    # pylint: disable=too-many-arguments, too-many-positional-arguments
    def __init__(
        self, hass: HomeAssistant, entry: GsAlarmConfigEntry,
        g90_client: G90Alarm
    ) -> None:
        # No `setup()` method is used currently as it is called too late,
        # `init_essential_data` is used instead (see below)
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_coordinator",
            config_entry=entry,
            update_method=self.update,
            update_interval=SCAN_INTERVAL,
        )
        self.client = g90_client
        # True while setup loaded only the reboot switch after a panel timeout
        self.reboot_switch_only = False
        self._known_guid: Optional[str] = self._guid_from_config_entry()

    def _guid_from_config_entry(self) -> Optional[str]:
        """
        Return a previously stored panel GUID, if one is already known.
        """
        if self.config_entry is None:
            return None

        stored_guid = self.config_entry.data.get(CONF_HOST_GUID)
        if isinstance(stored_guid, str) and stored_guid:
            return stored_guid

        # Successful setup stores the GUID as the entry title. Config flow
        # titles a new entry with the domain name until that first success.
        title = self.config_entry.title
        if title and title != DOMAIN:
            return title

        return None

    @property
    def known_guid(self) -> Optional[str]:
        """
        Panel GUID when it is known from live data or a previous setup.
        """
        if self.data is not None and self.data.host_info:
            return self.data.host_info.host_guid
        return self._known_guid

    def remember_guid(self, guid: str) -> None:
        """
        Remember the panel GUID after a successful host-info fetch.
        """
        self._known_guid = guid

    def panel_host(self) -> str:
        """
        Configured panel host, used when the GUID is not known yet.
        """
        if self.config_entry is None:
            return 'unknown'

        host = self.config_entry.data.get(CONF_IP_ADDR)
        if isinstance(host, str) and host:
            return host
        return 'unknown'

    def panel_log_id(self) -> str:
        """
        Identifier for logs when host info may be unavailable.
        """
        return self.known_guid or self.panel_host()

    def reboot_switch_identity_key(self) -> str:
        """
        Stable key for the reboot switch and its parent device.

        Uses the panel GUID when it is known, otherwise the config entry ID.
        """
        if self.config_entry is None:
            raise ValueError("Coordinator config entry is not set")
        return self.known_guid or self.config_entry.entry_id

    @staticmethod
    def reboot_switch_unique_id_for(identity: str) -> str:
        """
        Unique ID of the reboot switch for a GUID or fallback identity.
        """
        return slugify(f'{identity}_reboot')

    def reboot_switch_unique_id(self) -> str:
        """
        Unique ID of the reboot switch for the current identity.
        """
        return self.reboot_switch_unique_id_for(
            self.reboot_switch_identity_key()
        )

    async def get_sia_config(self) -> Optional[G90SiaConfig]:
        """
        Get the SIA configuration.
        """
        try:
            return await self.client.sia_config()
        except ValueError:
            _LOGGER.debug("Panel does not support SIA configuration")
            return None

    async def get_cid_config(self) -> Optional[G90CidConfig]:
        """
        Get the CID configuration.
        """
        try:
            return await self.client.cid_config()
        except ValueError:
            _LOGGER.debug("Panel does not support CID configuration")
            return None

    async def init_essential_data(self) -> None:
        """
        Initialize the coordinator by fetching the essential data.

        The main purpose of this method is to fetch the essential data to
        support creating entities depend on this data. As an example, the GUID
        is used in most of unique IDs - the `update()` method will also trigger
        callbacks for sensor and device lists, in turn resulting in entity
        creation but the GUID might be fetched later than that due to
        asynchronous nature of the callbacks and `pyg90alarm` library.

        This logic would fit the constructor, however invoking async methods
        there will lead to complications, hence a separate method is used.
        """
        _LOGGER.info("Initializing coordinator with essential data")
        host_info = await self.client.get_host_info()
        self.remember_guid(host_info.host_guid)
        host_status = await self.client.get_host_status()
        host_config = await self.client.host_config()
        net_config = await self.client.net_config()
        alarm_phones = await self.client.alarm_phones()
        sia_config = await self.get_sia_config()
        cid_config = await self.get_cid_config()
        self.async_set_updated_data(
            GsAlarmData(
                sensors=[],
                devices=[],
                host_info=host_info,
                host_status=host_status,
                alert_config_flags=G90AlertConfigFlags(0),
                host_config=host_config,
                net_config=net_config,
                alarm_phones=alarm_phones,
                sia_config=sia_config,
                cid_config=cid_config,
                last_device_packet_time=None,
                last_upstream_packet_time=None,
            )
        )
        _LOGGER.debug("Coordinator data: %s", self.data)

    async def update(self) -> GsAlarmData:
        """
        Update the coordinator data.
        """
        _LOGGER.debug("Updating coordinator")
        try:
            host_info = await self.client.get_host_info()
            self.remember_guid(host_info.host_guid)
            data = GsAlarmData(
                sensors=await self.client.get_sensors(),
                devices=await self.client.get_devices(),
                host_info=host_info,
                host_status=await self.client.get_host_status(),
                alert_config_flags=await self.client.get_alert_config(),
                host_config=await self.client.host_config(),
                net_config=await self.client.net_config(),
                alarm_phones=await self.client.alarm_phones(),
                sia_config=await self.get_sia_config(),
                cid_config=await self.get_cid_config(),
                last_device_packet_time=self.client.last_device_packet_time,
                last_upstream_packet_time=(
                    self.client.last_upstream_packet_time
                ),
            )
            _LOGGER.debug("Coordinator data: %s", data)
            return data
        except G90TimeoutError as exc:
            raise UpdateFailed(
                f"Timeout updating panel '{self.panel_log_id()}'",
                # Instruct coordinator to retry after the scan interval upon
                # timeout
                retry_after=SCAN_INTERVAL.total_seconds()
            ) from exc
        except G90Error as exc:
            raise UpdateFailed(f"Error: {repr(exc)}") from exc
