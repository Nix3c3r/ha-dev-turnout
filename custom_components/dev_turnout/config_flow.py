"""Config flow for Dev Turnout for Git: one config entry per managed integration."""

from __future__ import annotations

import logging
import re
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_PATH, CONF_TOKEN, CONF_URL
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .const import CONF_DOMAIN, CONF_REF, DOMAIN
from .git import (
    BRANCH_PREFIX,
    TAG_PREFIX,
    GitError,
    GitRemote,
    Integration,
    RemoteRefs,
    normalize_path,
    normalize_url,
    resolve_ref,
)

_LOGGER = logging.getLogger(__name__)

STEP_USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_URL): TextSelector(
            TextSelectorConfig(type=TextSelectorType.URL)
        ),
        vol.Optional(CONF_TOKEN): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD)
        ),
    }
)


class DevTurnoutConfigFlow(ConfigFlow, domain=DOMAIN):
    """Ask for the repository, then for the state and the integration in it."""

    VERSION = 1

    _remote: GitRemote
    _refs: RemoteRefs
    _ref: str
    _integrations: list[Integration]

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the URL and the token, and read the branches and tags."""
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                self._remote = GitRemote(
                    normalize_url(user_input[CONF_URL]),
                    user_input.get(CONF_TOKEN, "").strip() or None,
                )
                self._refs = await self.hass.async_add_executor_job(
                    self._remote.list_refs
                )
            except GitError as err:
                errors["base"] = err.key
            except Exception:
                _LOGGER.exception("Unexpected error while reading the repository")
                errors["base"] = "unknown"
            else:
                return await self.async_step_source()

        # Never send the token back to the browser.
        suggested = {k: v for k, v in (user_input or {}).items() if k != CONF_TOKEN}
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                STEP_USER_SCHEMA, suggested
            ),
            errors=errors,
        )

    async def async_step_source(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the ref and the path, and look for integrations there."""
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                path = normalize_path(user_input.get(CONF_PATH, ""))
                self._ref, sha = resolve_ref(user_input[CONF_REF], self._refs)
                found = await self.hass.async_add_executor_job(
                    self._remote.find_integrations, sha, path
                )
            except GitError as err:
                errors["base"] = err.key
            except Exception:
                _LOGGER.exception("Unexpected error while reading the commit")
                errors["base"] = "unknown"
            else:
                # Dev Turnout for Git must never overwrite itself.
                self._integrations = [i for i in found if i.domain != DOMAIN]
                if len(self._integrations) == 1:
                    return await self._async_create(self._integrations[0])
                if self._integrations:
                    return await self.async_step_integration()
                errors["base"] = "own_integration"

        default = vol.UNDEFINED if self._refs.default is None else self._refs.default
        schema = vol.Schema(
            {
                vol.Required(CONF_REF, default=default): SelectSelector(
                    SelectSelectorConfig(
                        options=_ref_options(self._refs),
                        custom_value=True,
                        mode=SelectSelectorMode.DROPDOWN,
                    )
                ),
                vol.Optional(CONF_PATH): TextSelector(),
            }
        )
        return self.async_show_form(
            step_id="source",
            data_schema=self.add_suggested_values_to_schema(schema, user_input),
            errors=errors,
        )

    async def async_step_integration(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask which one to manage when the repository has several."""
        by_path = {i.path: i for i in self._integrations}
        if user_input is not None:
            return await self._async_create(by_path[user_input[CONF_PATH]])

        options = [
            SelectOptionDict(value=i.path, label=f"{i.name} ({i.domain})")
            for i in self._integrations
        ]
        return self.async_show_form(
            step_id="integration",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_PATH): SelectSelector(
                        SelectSelectorConfig(options=options)
                    )
                }
            ),
        )

    async def _async_create(self, integration: Integration) -> ConfigFlowResult:
        """Create the entry; only one may manage a custom_components folder."""
        await self.async_set_unique_id(integration.domain)
        self._abort_if_unique_id_configured()

        data = {
            CONF_URL: self._remote.url,
            CONF_REF: self._ref,
            CONF_PATH: integration.path,
            CONF_DOMAIN: integration.domain,
        }
        if self._remote.token:
            data[CONF_TOKEN] = self._remote.token
        return self.async_create_entry(title=integration.name, data=data)


def _ref_options(remote: RemoteRefs) -> list[SelectOptionDict]:
    """List the default branch, the other branches, then the tags.

    Git does not send dates with the refs, so tags are sorted by the numbers in
    their names, highest first.
    """

    def names(prefix: str) -> list[str]:
        return [ref for ref in remote.refs if ref.startswith(prefix)]

    branches = sorted(names(BRANCH_PREFIX), key=lambda r: (r != remote.default, r))
    tags = sorted(names(TAG_PREFIX), key=_natural_key, reverse=True)
    return [
        SelectOptionDict(value=ref, label=f"branch: {ref.removeprefix(BRANCH_PREFIX)}")
        for ref in branches
    ] + [
        SelectOptionDict(value=ref, label=f"tag: {ref.removeprefix(TAG_PREFIX)}")
        for ref in tags
    ]


def _natural_key(ref: str) -> list[tuple[int, int, str]]:
    """Sort key that puts v0.10.0 after v0.9.0."""
    return [
        (1, int(part), "") if part.isdecimal() else (0, 0, part)
        for part in re.split(r"(\d+)", ref)
    ]
