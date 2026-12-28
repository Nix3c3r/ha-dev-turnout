"""Repairs for Dev Turnout for Git: restart Home Assistant after a change.

The dialog works like the one of Home Assistant's own Marketplace.
"""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.components.homeassistant.const import SERVICE_HOMEASSISTANT_RESTART
from homeassistant.components.repairs import RepairsFlow, RepairsFlowResult
from homeassistant.config import async_check_ha_config_file
from homeassistant.core import DOMAIN as HOMEASSISTANT_DOMAIN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir

from .const import DOMAIN


class RestartRequiredFlow(RepairsFlow):
    """Restart Home Assistant after a confirmation."""

    async def async_step_init(
        self, user_input: dict[str, str] | None = None
    ) -> RepairsFlowResult:
        """Start with the confirmation."""
        return await self.async_step_confirm_restart()

    async def async_step_confirm_restart(
        self, user_input: dict[str, str] | None = None
    ) -> RepairsFlowResult:
        """Restart when the user confirms."""
        issue = ir.async_get(self.hass).async_get_issue(DOMAIN, self.issue_id)
        placeholders = issue.translation_placeholders if issue else None
        errors = {}
        if user_input is not None:
            # The restart refuses a broken configuration, but nobody waits for
            # its answer. Checked here, the user sees it and the issue stays.
            if await async_check_ha_config_file(self.hass):
                errors["base"] = "invalid_config"
            else:
                # Waiting for the restart would end the connection before the
                # dialog gets its answer, and it would show an error.
                await self.hass.services.async_call(
                    HOMEASSISTANT_DOMAIN, SERVICE_HOMEASSISTANT_RESTART
                )
                return self.async_create_entry(
                    data={}, description_placeholders=placeholders
                )
        return self.async_show_form(
            step_id="confirm_restart",
            data_schema=vol.Schema({}),
            errors=errors,
            description_placeholders=placeholders,
        )


async def async_create_fix_flow(
    hass: HomeAssistant, issue_id: str, data: dict[str, Any] | None
) -> RepairsFlow:
    """Return the flow for an issue; all issues here ask for a restart."""
    return RestartRequiredFlow()
