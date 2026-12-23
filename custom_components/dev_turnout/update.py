"""Update entity: install the new commits of all repositories together."""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any, override

from homeassistant.components.update import UpdateEntity, UpdateEntityFeature
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import repositories
from .const import CONF_INSTALLED_SHA, CONF_NAME, CONF_REPOSITORIES, DOMAIN
from .coordinator import DevTurnoutConfigEntry, DevTurnoutCoordinator
from .entity import DevTurnoutEntity

PARALLEL_UPDATES = 0

_MARKDOWN = re.compile(r"([\\`*_\[\]<>&#])")


async def async_setup_entry(
    hass: HomeAssistant,
    entry: DevTurnoutConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the only update entity."""
    async_add_entities([RepositoriesUpdate(entry.runtime_data)])


class RepositoriesUpdate(DevTurnoutEntity, UpdateEntity):
    """Offers the new commits of all repositories as one update.

    The versions are texts such as `Demo a1b2c3d, Other d4e5f6a`. They name the
    repositories with new commits, or all of them if there are none.
    """

    _attr_supported_features = (
        UpdateEntityFeature.INSTALL | UpdateEntityFeature.RELEASE_NOTES
    )

    def __init__(self, coordinator: DevTurnoutCoordinator) -> None:
        """Set up the entity."""
        super().__init__(coordinator, "repositories")

    @property
    @override
    def installed_version(self) -> str | None:
        """Return the installed commits."""
        if outdated := self.coordinator.outdated():
            return _version((r["name"], r["installed"]) for r in outdated)
        managed = self.coordinator.config_entry.data[CONF_REPOSITORIES].values()
        return _version(
            (data[CONF_NAME], data[CONF_INSTALLED_SHA])
            for data in managed
            if data.get(CONF_INSTALLED_SHA)
        )

    @property
    @override
    def latest_version(self) -> str | None:
        """Return the newest commits, unknown until the servers were asked."""
        if self.coordinator.data is None:
            return None
        if outdated := self.coordinator.outdated():
            return _version((r["name"], r["latest"]) for r in outdated)
        return self.installed_version

    @override
    def version_is_newer(self, latest_version: str, installed_version: str) -> bool:
        """Offer every other commit: SHAs have no order, and a branch may go back."""
        return True

    @override
    async def async_install(
        self, version: str | None, backup: bool, **kwargs: Any
    ) -> None:
        """Install one repository after the other.

        One that fails keeps its files and stays in the list; the others are
        installed anyway, and the error names those that failed.
        """
        errors = []
        for repository in self.coordinator.outdated():
            domain = repository["domain"]
            # The panel may have updated or removed it in the meantime.
            if domain not in {r["domain"] for r in self.coordinator.outdated()}:
                continue
            try:
                await repositories.async_update(self.hass, domain)
            except HomeAssistantError as err:
                errors.append(f"{repository['name']}: {err}")
        if errors:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="update_failed",
                translation_placeholders={"errors": "; ".join(errors)},
            )

    @override
    async def async_release_notes(self) -> str | None:
        """List the new commits of each repository, newest first."""
        lines = []
        for repository in self.coordinator.outdated():
            lines += [f"### {_escape(repository['name'])}", ""]
            try:
                check = await repositories.async_check(self.hass, repository["domain"])
            except HomeAssistantError as err:
                lines += [_escape(str(err)), ""]
                continue
            lines += [
                f"- `{change['sha'][:7]}` {_escape(change['subject'])}"
                for change in check["changes"]
            ]
            if check["more_changes"]:
                lines.append("- …")
            lines.append("")
        return "\n".join(lines).strip() or None


def _version(commits: Iterable[tuple[str, str]]) -> str | None:
    return ", ".join(f"{name} {sha[:7]}" for name, sha in commits) or None


def _escape(text: str) -> str:
    return _MARKDOWN.sub(r"\\\1", text)
