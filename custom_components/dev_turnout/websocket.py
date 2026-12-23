"""WebSocket commands for the panel. All of them are for administrators only.

Home Assistant answers a HomeAssistantError with its translation key.
"""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.components.websocket_api import ActiveConnection
from homeassistant.core import HomeAssistant, callback

from . import repositories
from .const import DOMAIN

# The token is sent when a repository is added, and never sent back.
_REMOTE = {
    vol.Required("url"): str,
    vol.Optional("token", default=""): vol.All(str, vol.Strip),
}


@callback
def async_register(hass: HomeAssistant) -> None:
    """Register the commands."""
    for command in (ws_list, ws_refs, ws_add, ws_check, ws_install, ws_remove):
        websocket_api.async_register_command(hass, command)


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/list"})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_list(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """List the repositories."""
    connection.send_result(msg["id"], await repositories.async_list(hass))


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/refs", **_REMOTE})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_refs(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Read the branches and tags of a new repository."""
    connection.send_result(
        msg["id"],
        await repositories.async_read_refs(hass, msg["url"], msg["token"] or None),
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/add",
        **_REMOTE,
        vol.Required("ref"): str,
        vol.Optional("path", default=""): str,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_add(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Add and install a repository, or return the integrations to choose from."""
    choices = await repositories.async_add(
        hass, msg["url"], msg["token"] or None, msg["ref"], msg["path"]
    )
    connection.send_result(msg["id"], {"choices": choices})


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/check", vol.Required("domain"): str}
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_check(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Ask the server of a repository for its refs and for new commits."""
    connection.send_result(
        msg["id"], await repositories.async_check(hass, msg["domain"])
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/install",
        vol.Required("domain"): str,
        vol.Required("ref"): str,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_install(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Install the current state of a branch, a tag or a commit."""
    await repositories.async_switch(hass, msg["domain"], msg["ref"])
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/remove",
        vol.Required("domain"): str,
        vol.Optional("clone", default=False): bool,
        vol.Optional("integration", default=False): bool,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_remove(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Remove a repository from the list, and its files only on request."""
    await repositories.async_remove(
        hass, msg["domain"], clone=msg["clone"], integration=msg["integration"]
    )
    connection.send_result(msg["id"])
