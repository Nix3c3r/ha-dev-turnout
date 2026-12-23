"""Sensor for notifications and automations: repositories with new commits."""

from __future__ import annotations

from typing import Any, override

from homeassistant.components.sensor import SensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, NAME
from .coordinator import DevTurnoutConfigEntry, DevTurnoutCoordinator
from .panel import URL_PATH

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: DevTurnoutConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the only sensor."""
    async_add_entities([NewCommitsSensor(entry.runtime_data)])


class NewCommitsSensor(CoordinatorEntity[DevTurnoutCoordinator], SensorEntity):
    """Counts the repositories whose branch has new commits."""

    _attr_has_entity_name = True
    _attr_translation_key = "new_commits"

    def __init__(self, coordinator: DevTurnoutCoordinator) -> None:
        """Set up the sensor and the only device."""
        super().__init__(coordinator)
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_new_commits"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry_id)},
            name=NAME,
            entry_type=DeviceEntryType.SERVICE,
            configuration_url=f"homeassistant://{URL_PATH}",
        )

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
