"""Sensor for notifications and automations: repositories with new commits."""

from __future__ import annotations

from typing import Any, override

from homeassistant.components.sensor import SensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import DevTurnoutConfigEntry, DevTurnoutCoordinator
from .entity import DevTurnoutEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: DevTurnoutConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the only sensor."""
    async_add_entities([NewCommitsSensor(entry.runtime_data)])


class NewCommitsSensor(DevTurnoutEntity, SensorEntity):
    """Counts the repositories whose branch has new commits."""

    def __init__(self, coordinator: DevTurnoutCoordinator) -> None:
        """Set up the sensor."""
        super().__init__(coordinator, "new_commits")

    @property
    @override
    def native_value(self) -> int | None:
        """Return the number, unknown until the servers were asked."""
        if self.coordinator.data is None:
            return None
        return len(self.coordinator.outdated())

    @property
    @override
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the repositories, and those whose server did not answer."""
        return {
            "repositories": self.coordinator.outdated(),
            "failed": sorted(self.coordinator.failed),
        }
