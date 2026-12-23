"""Tests for the config flow, against a real Git server on localhost."""

from __future__ import annotations

from typing import Any
from unittest.mock import patch

import pytest
from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.const import CONF_PATH, CONF_TOKEN, CONF_URL
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.dev_turnout.config_flow import _ref_options
from custom_components.dev_turnout.const import CONF_DOMAIN, CONF_REF, DOMAIN
from custom_components.dev_turnout.git import GitRemote, RemoteRefs

from .conftest import TOKEN, GitServer, commit, manifest


def files(*domains: str) -> dict[str, str]:
    """Return a repository content with these integrations."""
    return {f"custom_components/{d}/manifest.json": manifest(d) for d in domains}


async def start(hass: HomeAssistant, user_input: dict[str, Any]) -> dict[str, Any]:
    """Open the flow and submit the first step."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    return await submit(hass, result, user_input)


async def submit(
    hass: HomeAssistant, result: dict[str, Any], user_input: dict[str, Any]
) -> dict[str, Any]:
    """Submit the current step."""
    return await hass.config_entries.flow.async_configure(result["flow_id"], user_input)


async def test_private_repository(hass: HomeAssistant, git_server: GitServer) -> None:
    """The only integration is detected; the token is kept in the entry."""
    repo = git_server.add("private-demo.git")
    commit(repo, files("demo_one"), "refs/heads/main", "refs/tags/v1")
    url = git_server.url("private-demo.git")

    result = await start(hass, {CONF_URL: f"{url}/", CONF_TOKEN: TOKEN})
    assert result["step_id"] == "source"
    defaults = {str(k): k.default for k in result["data_schema"].schema}
    assert defaults[CONF_REF]() == "refs/heads/main"

    result = await submit(hass, result, {CONF_REF: "refs/tags/v1"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Demo_One"
    assert result["data"] == {
        CONF_URL: url,
        CONF_TOKEN: TOKEN,
        CONF_REF: "refs/tags/v1",
        CONF_PATH: "custom_components/demo_one",
        CONF_DOMAIN: "demo_one",
    }

    await hass.async_block_till_done()
    entry = result["result"]
    assert entry.unique_id == "demo_one"
    assert entry.state is ConfigEntryState.LOADED
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_commit_and_path(hass: HomeAssistant, git_server: GitServer) -> None:
    """A commit SHA and an explicit path can be entered."""
    repo = git_server.add("demo.git")
    sha = commit(repo, {"src/demo/manifest.json": manifest("demo")}, "refs/heads/main")

    result = await start(hass, {CONF_URL: git_server.url("demo.git")})
    result = await submit(hass, result, {CONF_REF: sha, CONF_PATH: "/src/demo/"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_REF] == sha
    assert result["data"][CONF_PATH] == "src/demo"
    assert CONF_TOKEN not in result["data"]


async def test_several_integrations(hass: HomeAssistant, git_server: GitServer) -> None:
    """The user chooses one, and cannot choose Dev Turnout for Git itself."""
    repo = git_server.add("demo.git")
    commit(repo, files("demo_one", "demo_two", DOMAIN), "refs/heads/main")

    result = await start(hass, {CONF_URL: git_server.url("demo.git")})
    result = await submit(hass, result, {CONF_REF: "main"})
    assert result["step_id"] == "integration"
    (selector,) = result["data_schema"].schema.values()
    assert [o["value"] for o in selector.config["options"]] == [
        "custom_components/demo_one",
        "custom_components/demo_two",
    ]

    result = await submit(hass, result, {CONF_PATH: "custom_components/demo_two"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_DOMAIN] == "demo_two"
    assert result["data"][CONF_REF] == "refs/heads/main"


async def test_already_configured(hass: HomeAssistant, git_server: GitServer) -> None:
    """Two entries must not manage the same folder, even from two repositories."""
    for name, expected in (
        ("a.git", FlowResultType.CREATE_ENTRY),
        ("b.git", FlowResultType.ABORT),
    ):
        commit(git_server.add(name), files("demo_one"), "refs/heads/main")
        result = await start(hass, {CONF_URL: git_server.url(name)})
        result = await submit(hass, result, {CONF_REF: "main"})
        assert result["type"] is expected
    assert result["reason"] == "already_configured"


async def test_recovers_from_errors(hass: HomeAssistant, git_server: GitServer) -> None:
    """Every error keeps the form open, and the token is not sent back."""
    repo = git_server.add("private-demo.git")
    commit(repo, files(DOMAIN), "refs/heads/main")
    commit(repo, files("demo_one"), "refs/heads/dev")
    url = git_server.url("private-demo.git")

    result = await start(hass, {CONF_URL: "ssh://git@example.com/demo.git"})
    assert result["errors"] == {"base": "invalid_url"}
    result = await submit(hass, result, {CONF_URL: url, CONF_TOKEN: "wrong"})
    assert result["errors"] == {"base": "invalid_auth"}
    suggested = {
        str(k): (k.description or {}).get("suggested_value")
        for k in result["data_schema"].schema
    }
    assert suggested == {CONF_URL: url, CONF_TOKEN: None}

    result = await submit(hass, result, {CONF_URL: url, CONF_TOKEN: TOKEN})
    for user_input, error in (
        ({CONF_REF: "missing"}, "invalid_ref"),
        ({CONF_REF: "1" * 40}, "commit_not_found"),
        ({CONF_REF: "dev", CONF_PATH: "../x"}, "invalid_path"),
        ({CONF_REF: "dev", CONF_PATH: "src"}, "integration_not_found"),
        ({CONF_REF: "main"}, "own_integration"),
    ):
        result = await submit(hass, result, user_input)
        assert result["step_id"] == "source"
        assert result["errors"] == {"base": error}
    result = await submit(hass, result, {CONF_REF: "dev"})
    assert result["type"] is FlowResultType.CREATE_ENTRY


@pytest.mark.parametrize("method", ["list_refs", "find_integrations"])
async def test_unexpected_error(
    hass: HomeAssistant,
    git_server: GitServer,
    caplog: pytest.LogCaptureFixture,
    method: str,
) -> None:
    """An unexpected error is logged without the token."""
    commit(git_server.add("private-demo.git"), files("demo_one"), "refs/heads/main")
    with patch.object(GitRemote, method, side_effect=RuntimeError("boom")):
        result = await start(
            hass, {CONF_URL: git_server.url("private-demo.git"), CONF_TOKEN: TOKEN}
        )
        if method == "find_integrations":
            result = await submit(hass, result, {CONF_REF: "main"})
    assert result["errors"] == {"base": "unknown"}
    assert "boom" in caplog.text
    assert TOKEN not in caplog.text


def test_ref_options() -> None:
    """The default branch comes first and tags are in version order."""
    names = ("heads/a", "heads/main", "tags/v0.9.0", "tags/v0.10.0")
    remote = RemoteRefs({f"refs/{n}": "1" * 40 for n in names}, "refs/heads/main")
    assert [o["label"] for o in _ref_options(remote)] == [
        "branch: main",
        "branch: a",
        "tag: v0.10.0",
        "tag: v0.9.0",
    ]
