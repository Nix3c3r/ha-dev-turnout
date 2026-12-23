"""Look for new commits in the background, for the sensor."""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from typing import Any, override

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from . import repositories
from .const import (
    CONF_INSTALLED_SHA,
    CONF_NAME,
    CONF_REF,
    CONF_REPOSITORIES,
    DOMAIN,
)
from .git import BRANCH_PREFIX

_LOGGER = logging.getLogger(__name__)

UPDATE_INTERVAL = timedelta(minutes=15)

type DevTurnoutConfigEntry = ConfigEntry[DevTurnoutCoordinator]


class DevTurnoutCoordinator(DataUpdateCoordinator[dict[str, str | None]]):
    """Knows the newest commit of each repository, by domain.

    It only looks. Nothing is installed without the user.
    """

    config_entry: DevTurnoutConfigEntry

    def __init__(self, hass: HomeAssistant, entry: DevTurnoutConfigEntry) -> None:
        """Set up the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=UPDATE_INTERVAL,
        )
        # Repositories whose server did not answer the last time.
        self.failed: set[str] = set()

    @override
    async def _async_update_data(self) -> dict[str, str | None]:
        """Ask all servers. One that fails keeps its last known commit."""
        domains = list(self.config_entry.data[CONF_REPOSITORIES])
        await asyncio.gather(*(self._async_ask(domain) for domain in domains))
        return self.data or {}

    async def _async_ask(self, domain: str) -> None:
        try:
            await repositories.async_read_latest(self.hass, domain)
        except HomeAssistantError as err:
            if domain not in self.config_entry.data[CONF_REPOSITORIES]:
                return
            if domain not in self.failed:
                _LOGGER.warning("Cannot look for new commits of %s: %s", domain, err)
            self.failed.add(domain)
            self.async_update_listeners()

    @callback
    def async_set_latest(self, domain: str, sha: str | None) -> None:
        """Remember the newest commit; the panel finds out about it as well."""
        self.failed.discard(domain)
        self.data = {**(self.data or {}), domain: sha}
        self.async_update_listeners()

    @callback
    def async_forget(self, domain: str) -> None:
        """Forget a repository that was removed."""
        self.failed.discard(domain)
        self.data = {k: v for k, v in (self.data or {}).items() if k != domain}
        self.async_update_listeners()

    def outdated(self) -> list[dict[str, Any]]:
        """Return the repositories whose branch has another commit."""
        latest = self.data or {}
        return [
            {
                "domain": domain,
                "name": data[CONF_NAME],
                "branch": data[CONF_REF].removeprefix(BRANCH_PREFIX),
                "installed": data[CONF_INSTALLED_SHA],
                "latest": sha,
            }
            for domain, data in self.config_entry.data[CONF_REPOSITORIES].items()
            if data.get(CONF_INSTALLED_SHA)
            and (sha := latest.get(domain))
            and sha != data[CONF_INSTALLED_SHA]
        ]
