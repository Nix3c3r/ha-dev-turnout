"""Update entity: install new commits of the chosen branch."""

from __future__ import annotations

import re
from typing import Any, override

from homeassistant.components.update import UpdateEntity, UpdateEntityFeature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import DevTurnoutConfigEntry, DevTurnoutCoordinator
from .entity import DevTurnoutEntity
from .git import MAX_CHANGES

# The coordinator reads the server and allows one installation at a time.
PARALLEL_UPDATES = 0

_MARKDOWN = re.compile(r"([\\`*_\[\]<>&])")


async def async_setup_entry(
    hass: HomeAssistant,
    entry: DevTurnoutConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the update entity of a repository."""
    async_add_entities([CommitUpdate(entry.runtime_data)])


class CommitUpdate(DevTurnoutEntity, UpdateEntity):
    """Compares the installed commit with the newest one of the branch."""

    _attr_supported_features = (
        UpdateEntityFeature.INSTALL | UpdateEntityFeature.RELEASE_NOTES
    )

    def __init__(self, coordinator: DevTurnoutCoordinator) -> None:
        """Set up the entity."""
        super().__init__(coordinator, "commit")
        self._attr_title = coordinator.config_entry.title

    @property
    @override
    def installed_version(self) -> str:
        """Return the short SHA of the installed commit."""
        return self.coordinator.installed_sha[:7]

    @property
    @override
    def latest_version(self) -> str | None:
        """Return the short SHA of the newest commit."""
        sha = self.coordinator.latest_sha
        return None if sha is None else sha[:7]

    @override
    def version_is_newer(self, latest_version: str, installed_version: str) -> bool:
        """Offer every other commit: SHAs have no order, and a branch may go back."""
        return True

    @override
    async def async_install(
        self, version: str | None, backup: bool, **kwargs: Any
    ) -> None:
        """Install the newest commit of the branch."""
        await self.coordinator.async_install(self.coordinator.ref)

    @override
    async def async_release_notes(self) -> str | None:
        """List the new commits, newest first."""
        changes = await self.coordinator.async_list_changes()
        lines = [
            f"- `{sha[:7]}` {_MARKDOWN.sub(r'\\\1', subject)}"
            for sha, subject in changes[:MAX_CHANGES]
        ]
        if len(changes) > MAX_CHANGES:
            lines.append("- …")
        return "\n".join(lines) or None
