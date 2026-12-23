"""Dev Turnout for Git: install any state of an integration from a Git repository."""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PATH, CONF_TOKEN, CONF_URL
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryError, ConfigEntryNotReady
from homeassistant.helpers import issue_registry as ir

from .const import CONF_DOMAIN, CONF_INSTALLED_SHA, CONF_REF, DOMAIN
from .git import BRANCH_PREFIX, TAG_PREFIX, CannotConnect, GitError, GitRemote
from .installer import install, is_installed

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Install the integration, unless that was done before.

    A branch is not followed here: a restart must not change installed code.
    """
    if CONF_INSTALLED_SHA not in entry.data or not await hass.async_add_executor_job(
        is_installed, hass.config.config_dir, entry.data[CONF_DOMAIN]
    ):
        await _async_install(hass, entry)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a repository. The clone and the integration stay."""
    return True


async def _async_install(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Install the state of the entry and ask for a restart."""
    domain = entry.data[CONF_DOMAIN]
    ref = entry.data[CONF_REF]
    try:
        installed = await hass.async_add_executor_job(
            install,
            hass.config.config_dir,
            GitRemote(entry.data[CONF_URL], entry.data.get(CONF_TOKEN)),
            ref,
            entry.data[CONF_PATH],
            domain,
        )
    except CannotConnect as err:
        raise ConfigEntryNotReady(
            translation_domain=DOMAIN, translation_key=err.key
        ) from err
    except GitError as err:
        raise ConfigEntryError(
            translation_domain=DOMAIN, translation_key=err.key
        ) from err
    except OSError as err:
        raise ConfigEntryError(
            translation_domain=DOMAIN,
            translation_key="install_failed",
            translation_placeholders={"error": str(err)},
        ) from err

    _LOGGER.info("Installed %s from %s at %s", domain, ref, installed.sha)
    hass.config_entries.async_update_entry(
        entry, data={**entry.data, CONF_INSTALLED_SHA: installed.sha}
    )
    # Not persistent, so the restart itself clears it.
    ir.async_create_issue(
        hass,
        DOMAIN,
        f"restart_required_{domain}",
        is_fixable=True,
        is_persistent=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key="restart_required",
        translation_placeholders={
            "name": installed.integration.name,
            "version": installed.integration.version,
            "state": _describe(ref, installed.sha),
        },
    )


def _describe(ref: str, sha: str) -> str:
    """Return a short text such as `main (a1b2c3d)`."""
    if ref == sha:
        return sha[:7]
    return f"{ref.removeprefix(BRANCH_PREFIX).removeprefix(TAG_PREFIX)} ({sha[:7]})"
