"""Select entity: choose the branch or tag that is installed."""

from __future__ import annotations

from typing import override

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import DevTurnoutConfigEntry, DevTurnoutCoordinator
from .entity import DevTurnoutEntity
from .git import ref_label, sort_refs

# The coordinator reads the server and allows one installation at a time.
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: DevTurnoutConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the select entity of a repository."""
    async_add_entities([StateSelect(entry.runtime_data)])


class StateSelect(DevTurnoutEntity, SelectEntity):
    """Installs a branch or tag as soon as it is selected."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: DevTurnoutCoordinator) -> None:
        """Set up the entity."""
        super().__init__(coordinator, "state")

    @property
    def _refs(self) -> dict[str, str]:
        """Return the refs by their labels.

        The chosen one is always included. It is missing on the server if it is
        a commit or a deleted branch.
        """
        refs = sort_refs(self.coordinator.data)
        if self.coordinator.ref not in refs:
            refs.insert(0, self.coordinator.ref)
        return {ref_label(ref): ref for ref in refs}

    @property
    @override
    def options(self) -> list[str]:
        """Return the branches and tags."""
        return list(self._refs)

    @property
    @override
    def current_option(self) -> str:
        """Return the installed one."""
        return ref_label(self.coordinator.ref)

    @override
    async def async_select_option(self, option: str) -> None:
        """Install the selected one.

        Nothing happens if it is installed already: that would only replace the
        backup of the previous state. New commits are up to the update entity.
        """
        if option != self.current_option:
            await self.coordinator.async_install(self._refs[option])
