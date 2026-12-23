"""Dev Turnout for Git: install any state of an integration from a Git repository.

There is one config entry, which stores all repositories, and a panel to manage
them. One device has a sensor and an update entity for all of them.
"""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.typing import ConfigType

from . import panel, websocket
from .const import CONF_NAME, CONF_REPOSITORIES, DOMAIN, NAME
from .coordinator import DevTurnoutConfigEntry, DevTurnoutCoordinator

PLATFORMS = [Platform.SENSOR, Platform.UPDATE]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register what cannot be removed again, and convert old entries."""
    await _async_merge_old_entries(hass)
    websocket.async_register(hass)
    await panel.async_serve(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: DevTurnoutConfigEntry) -> bool:
    """Show the panel and look for new commits from now on."""
    entry.runtime_data = DevTurnoutCoordinator(hass, entry)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await panel.async_show(hass)
    # In the background: a slow server must not delay the start.
    entry.async_create_background_task(
        hass, entry.runtime_data.async_refresh(), f"{DOMAIN} first refresh"
    )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: DevTurnoutConfigEntry) -> bool:
    """Hide the panel. The clones and the integrations stay."""
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    panel.async_hide(hass)
    return True


async def _async_merge_old_entries(hass: HomeAssistant) -> None:
    """Turn the entries of version 1, one per repository, into a single one."""
    # Keep an enabled one if there is any.
    entries = sorted(
        hass.config_entries.async_entries(DOMAIN),
        key=lambda entry: entry.disabled_by is not None,
    )
    if all(entry.version > 1 for entry in entries):
        return

    repositories = {}
    for entry in entries:
        if entry.version > 1:
            repositories |= entry.data[CONF_REPOSITORIES]
            continue
        data = dict(entry.data)
        domain = data.pop("domain")
        repositories[domain] = {CONF_NAME: entry.title, **data}

    keep, *others = entries
    hass.config_entries.async_update_entry(
        keep,
        title=NAME,
        data={CONF_REPOSITORIES: repositories},
        unique_id=None,
        version=2,
    )
    er.async_get(hass).async_clear_config_entry(keep.entry_id)
    dr.async_get(hass).async_clear_config_entry(keep.entry_id)
    for entry in others:
        await hass.config_entries.async_remove(entry.entry_id)
