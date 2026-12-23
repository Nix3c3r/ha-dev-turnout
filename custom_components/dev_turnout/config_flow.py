"""Config flow for Dev Turnout for Git: repositories are added in the panel."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult

from .const import CONF_REPOSITORIES, DOMAIN, NAME


class DevTurnoutConfigFlow(ConfigFlow, domain=DOMAIN):
    """Create the entry without any questions; the manifest allows only one."""

    VERSION = 2

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Create the entry."""
        return self.async_create_entry(title=NAME, data={CONF_REPOSITORIES: {}})
