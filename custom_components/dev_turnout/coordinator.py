"""Watch the branches and tags of a repository and install states from it."""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from typing import override

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PATH, CONF_TOKEN, CONF_URL
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import CONF_DOMAIN, CONF_INSTALLED_SHA, CONF_REF, DOMAIN
from .git import BRANCH_PREFIX, TAG_PREFIX, GitError, GitRemote, RemoteRefs
from .installer import clone_path, install

_LOGGER = logging.getLogger(__name__)

UPDATE_INTERVAL = timedelta(minutes=15)

type DevTurnoutConfigEntry = ConfigEntry[DevTurnoutCoordinator]


class DevTurnoutCoordinator(DataUpdateCoordinator[RemoteRefs]):
    """Reads the refs regularly. Only the user starts an installation."""

    config_entry: DevTurnoutConfigEntry

    def __init__(self, hass: HomeAssistant, entry: DevTurnoutConfigEntry) -> None:
        """Set up the coordinator for one repository."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=entry.title,
            update_interval=UPDATE_INTERVAL,
        )
        self.domain: str = entry.data[CONF_DOMAIN]
        self._remote = GitRemote(entry.data[CONF_URL], entry.data.get(CONF_TOKEN))
        # The clone and the staging folder allow one writer only.
        self._lock = asyncio.Lock()

    @property
    def ref(self) -> str:
        """Return the chosen ref: a branch, a tag or a commit SHA."""
        return self.config_entry.data[CONF_REF]

    @property
    def installed_sha(self) -> str:
        """Return the SHA of the installed commit."""
        return self.config_entry.data[CONF_INSTALLED_SHA]

    @property
    def latest_sha(self) -> str | None:
        """Return the commit an update would install, None if the branch is gone.

        Only a branch gets updates; a tag or a commit stays as it was chosen.
        """
        if self.ref.startswith(BRANCH_PREFIX):
            return self.data.refs.get(self.ref)
        return self.installed_sha

    @override
    async def _async_update_data(self) -> RemoteRefs:
        try:
            return await self.hass.async_add_executor_job(self._remote.list_refs)
        except GitError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN, translation_key=err.key
            ) from err

    async def async_install(self, ref: str) -> None:
        """Install the current state of a ref, choose it and ask for a restart.

        After an error, both the installed files and the chosen ref are the old ones.
        """
        async with self._lock:
            try:
                installed = await self.hass.async_add_executor_job(
                    install,
                    self.hass.config.config_dir,
                    self._remote,
                    ref,
                    self.config_entry.data[CONF_PATH],
                    self.domain,
                )
            except GitError as err:
                raise _translated(err) from err
            except OSError as err:
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key="install_failed",
                    translation_placeholders={"error": str(err)},
                ) from err

            _LOGGER.info("Installed %s from %s at %s", self.domain, ref, installed.sha)
            self.hass.config_entries.async_update_entry(
                self.config_entry,
                data={
                    **self.config_entry.data,
                    CONF_REF: ref,
                    CONF_INSTALLED_SHA: installed.sha,
                },
            )
            # Not persistent, so the restart itself clears it.
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                f"restart_required_{self.domain}",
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
            # The refs the installation saw; older ones could offer a commit
            # that was just replaced as an update.
            self.async_set_updated_data(installed.refs)

    async def async_list_changes(self) -> list[tuple[str, str]]:
        """Return SHA and subject of the commits an update would add."""
        if (latest := self.latest_sha) is None or latest == self.installed_sha:
            return []
        async with self._lock:
            try:
                return await self.hass.async_add_executor_job(
                    self._remote.list_changes,
                    clone_path(self.hass.config.config_dir, self.domain),
                    self.installed_sha,
                    latest,
                )
            except GitError as err:
                raise _translated(err) from err


def _translated(err: GitError) -> HomeAssistantError:
    """Return the error with its message from the translations."""
    return HomeAssistantError(translation_domain=DOMAIN, translation_key=err.key)


def _describe(ref: str, sha: str) -> str:
    """Return a short text such as `main (a1b2c3d)`."""
    if ref == sha:
        return sha[:7]
    return f"{ref.removeprefix(BRANCH_PREFIX).removeprefix(TAG_PREFIX)} ({sha[:7]})"
