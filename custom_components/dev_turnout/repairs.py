"""Repairs for Dev Turnout for Git: restart Home Assistant after an installation."""

from __future__ import annotations

from typing import Any

from homeassistant.components.homeassistant.const import SERVICE_HOMEASSISTANT_RESTART
from homeassistant.components.repairs import (
    ConfirmRepairFlow,
    RepairsFlow,
    RepairsFlowResult,
)
from homeassistant.core import DOMAIN as HOMEASSISTANT_DOMAIN
from homeassistant.core import HomeAssistant


class RestartRequiredFlow(ConfirmRepairFlow):
    """Restart Home Assistant after a confirmation."""

    async def async_step_confirm(
        self, user_input: dict[str, str] | None = None
    ) -> RepairsFlowResult:
        """Restart when the user confirms."""
        if user_input is not None:
            # The service checks the configuration and refuses to restart with
            # a broken one; the issue then stays open.
            await self.hass.services.async_call(
                HOMEASSISTANT_DOMAIN, SERVICE_HOMEASSISTANT_RESTART, blocking=True
            )
        return await super().async_step_confirm(user_input)


async def async_create_fix_flow(
    hass: HomeAssistant, issue_id: str, data: dict[str, Any] | None
) -> RepairsFlow:
    """Return the flow for an issue; all issues here ask for a restart."""
    return RestartRequiredFlow()
