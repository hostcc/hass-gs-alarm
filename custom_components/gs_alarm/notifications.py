# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Ilia Sotnikov
"""
Notifications protocol setup for the `gs_alarm` integration.
"""
from __future__ import annotations
from typing import Any, Mapping, cast
import logging

from pyg90alarm import G90Alarm

from homeassistant.exceptions import ConfigEntryError

from .const import (
    DOMAIN,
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

_LOGGER = logging.getLogger(__name__)


async def async_apply_notifications_protocol(
    g90_client: G90Alarm, options: Mapping[str, Any]
) -> None:
    """
    Configure the selected notifications protocol and start the listener.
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
