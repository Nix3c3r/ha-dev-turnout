"""Base entity of Dev Turnout for Git: one device per managed integration."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import DevTurnoutCoordinator


class DevTurnoutEntity(CoordinatorEntity[DevTurnoutCoordinator]):
    """An entity of a managed integration."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: DevTurnoutCoordinator, key: str) -> None:
        """Set the names and the device; the key is unique per integration."""
        super().__init__(coordinator)
        self._attr_translation_key = key
        self._attr_unique_id = f"{coordinator.domain}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.domain)},
            name=coordinator.config_entry.title,
            entry_type=DeviceEntryType.SERVICE,
        )
