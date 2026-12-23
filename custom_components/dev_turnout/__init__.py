"""Dev Turnout for Git: install any state of an integration from a Git repository."""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import (
    ConfigEntryError,
    ConfigEntryNotReady,
    HomeAssistantError,
)

from .const import CONF_INSTALLED_SHA
from .coordinator import DevTurnoutConfigEntry, DevTurnoutCoordinator
from .git import CannotConnect
from .installer import is_installed

PLATFORMS = [Platform.SELECT, Platform.UPDATE]


async def async_setup_entry(hass: HomeAssistant, entry: DevTurnoutConfigEntry) -> bool:
    """Install the integration, unless that was done before.

    A branch is not followed here: a restart must not change installed code.
    """
    coordinator = DevTurnoutCoordinator(hass, entry)
    if CONF_INSTALLED_SHA in entry.data and await hass.async_add_executor_job(
        is_installed, hass.config.config_dir, coordinator.domain
    ):
        await coordinator.async_config_entry_first_refresh()
    else:
        try:
            await coordinator.async_install(coordinator.ref)
        except HomeAssistantError as err:
            retry = isinstance(err.__cause__, CannotConnect)
            raise (ConfigEntryNotReady if retry else ConfigEntryError)(
                translation_domain=err.translation_domain,
                translation_key=err.translation_key,
                translation_placeholders=err.translation_placeholders,
            ) from err

    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: DevTurnoutConfigEntry) -> bool:
    """Unload a repository. The clone and the integration stay."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
