"""Base entity: all entities belong to the only device."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, NAME
from .coordinator import DevTurnoutCoordinator
from .panel import URL_PATH


class DevTurnoutEntity(CoordinatorEntity[DevTurnoutCoordinator]):
    """An entity for all repositories together."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: DevTurnoutCoordinator, key: str) -> None:
        """Set the name and the device."""
        super().__init__(coordinator)
        entry_id = coordinator.config_entry.entry_id
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry_id)},
            name=NAME,
            entry_type=DeviceEntryType.SERVICE,
            configuration_url=f"homeassistant://{URL_PATH}",
        )
