"""Tests for switching and updating, against a real Git server on localhost."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_PATH, CONF_URL
from homeassistant.core import HomeAssistant, State
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.typing import WebSocketGenerator

from custom_components.dev_turnout import installer
from custom_components.dev_turnout.const import (
    CONF_DOMAIN,
    CONF_INSTALLED_SHA,
    CONF_REF,
    DOMAIN,
)
from custom_components.dev_turnout.git import MAX_CHANGES

from .conftest import GitServer, commit, manifest

PATH = "custom_components/demo"
SELECT = "select.demo_state"
UPDATE = "update.demo_commit"


def files(text: str) -> dict[str, str]:
    """Return a repository content with one integration."""
    return {f"{PATH}/manifest.json": manifest("demo"), f"{PATH}/a.py": text}


async def setup(
    hass: HomeAssistant, git_server: GitServer, ref: str = "refs/heads/main"
) -> MockConfigEntry:
    """Install the integration from demo.git and return the entry."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Demo",
        unique_id="demo",
        data={
            CONF_URL: git_server.url("demo.git"),
            CONF_REF: ref,
            CONF_PATH: PATH,
            CONF_DOMAIN: "demo",
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def refresh(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Read the server again."""
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()


async def select(hass: HomeAssistant, option: str) -> None:
    """Select a state."""
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": SELECT, "option": option},
        blocking=True,
    )


def installed(hass: HomeAssistant) -> str:
    """Return the installed code."""
    return Path(hass.config.config_dir, PATH, "a.py").read_text()


def get(hass: HomeAssistant, entity_id: str) -> State:
    """Return a state that must exist."""
    state = hass.states.get(entity_id)
    assert state is not None
    return state


def versions(hass: HomeAssistant) -> tuple[str, Any, Any]:
    """Return the state of the update entity."""
    state = get(hass, UPDATE)
    return (
        state.state,
        state.attributes["installed_version"],
        state.attributes["latest_version"],
    )


async def test_switch(hass: HomeAssistant, git_server: GitServer) -> None:
    """Selecting a branch or tag installs it at once; updates follow the choice."""
    repo = git_server.add("demo.git")
    main = commit(repo, files("main"), "refs/heads/main")
    dev = commit(repo, files("dev"), "refs/heads/dev")
    tag = commit(repo, files("tag"), "refs/tags/v1")
    entry = await setup(hass, git_server)
    assert get(hass, SELECT).state == "branch: main"
    assert get(hass, SELECT).attributes["options"] == [
        "branch: main",
        "branch: dev",
        "tag: v1",
    ]
    assert versions(hass) == ("off", main[:7], main[:7])
    assert {e.unique_id for e in er.async_get(hass).entities.values()} == {
        "demo_state",
        "demo_commit",
    }

    ir.async_delete_issue(hass, DOMAIN, "restart_required_demo")
    await select(hass, "tag: v1")
    assert installed(hass) == "tag"
    assert entry.data[CONF_REF] == "refs/tags/v1"
    assert entry.data[CONF_INSTALLED_SHA] == tag
    assert get(hass, SELECT).state == "tag: v1"
    issue = ir.async_get(hass).async_get_issue(DOMAIN, "restart_required_demo")
    assert issue is not None
    assert issue.translation_placeholders["state"] == f"v1 ({tag[:7]})"

    # A moved tag is no update.
    commit(repo, files("moved"), "refs/tags/v1")
    await refresh(hass, entry)
    assert versions(hass) == ("off", tag[:7], tag[:7])

    # The branch moved after the last refresh: its new commit is no update.
    dev = commit(repo, files("dev 2"), "refs/heads/dev", parent=dev)
    await select(hass, "branch: dev")
    assert installed(hass) == "dev 2"
    assert versions(hass) == ("off", dev[:7], dev[:7])

    # The choice survives a reload without a new installation.
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert get(hass, SELECT).state == "branch: dev"
    assert entry.state is ConfigEntryState.LOADED


async def test_selecting_the_installed_state(
    hass: HomeAssistant, git_server: GitServer
) -> None:
    """Nothing is installed, so the backup stays."""
    repo = git_server.add("demo.git")
    commit(repo, files("main"), "refs/heads/main")
    entry = await setup(hass, git_server)
    commit(repo, files("new"), "refs/heads/main")
    await refresh(hass, entry)
    await select(hass, "branch: main")
    assert installed(hass) == "main"
    assert get(hass, UPDATE).state == "on"


async def test_failed_switch(hass: HomeAssistant, git_server: GitServer) -> None:
    """The error is shown, and the old state stays installed and selected."""
    repo = git_server.add("demo.git")
    commit(repo, files("main"), "refs/heads/main")
    commit(repo, {"README.md": "x"}, "refs/heads/empty")
    commit(repo, files("gone"), "refs/heads/gone")
    entry = await setup(hass, git_server)
    before = dict(entry.data)
    del repo.refs[b"refs/heads/gone"]

    for option, text in (
        ("branch: empty", "No manifest.json found"),
        ("branch: gone", "no such branch"),
    ):
        with pytest.raises(HomeAssistantError, match=text):
            await select(hass, option)
    commit(repo, files("dev"), "refs/heads/dev")
    await refresh(hass, entry)
    with (
        patch.object(installer, "_swap", side_effect=OSError("disk full")),
        pytest.raises(HomeAssistantError, match="disk full"),
    ):
        await select(hass, "branch: dev")
    assert entry.data == before
    assert installed(hass) == "main"
    assert get(hass, SELECT).state == "branch: main"


async def test_update(
    hass: HomeAssistant, git_server: GitServer, hass_ws_client: WebSocketGenerator
) -> None:
    """New commits of the branch are offered, listed and installed on request."""
    assert await async_setup_component(hass, "homeassistant", {})
    repo = git_server.add("demo.git")
    old = commit(repo, files("1"), "refs/heads/main")
    entry = await setup(hass, git_server)
    client = await hass_ws_client(hass)

    async def notes() -> str | None:
        await client.send_json_auto_id(
            {"type": "update/release_notes", "entity_id": UPDATE}
        )
        response = await client.receive_json()
        assert response["success"]
        return response["result"]

    assert await notes() is None
    middle = commit(repo, files("2"), parent=old, message="Fix <b> in a_b\n\nBody")
    new = commit(repo, files("3"), "refs/heads/main", parent=middle, message="Add x")

    # The documented way to look for commits without waiting.
    await hass.services.async_call(
        "homeassistant", "update_entity", {"entity_id": UPDATE}, blocking=True
    )
    await hass.async_block_till_done()
    assert versions(hass) == ("on", old[:7], new[:7])
    assert installed(hass) == "1"
    assert await notes() == (
        f"- `{new[:7]}` Add x\n- `{middle[:7]}` Fix \\<b\\> in a\\_b"
    )

    await hass.services.async_call(
        "update", "install", {"entity_id": UPDATE}, blocking=True
    )
    assert installed(hass) == "3"
    assert entry.data[CONF_INSTALLED_SHA] == new
    assert versions(hass) == ("off", new[:7], new[:7])

    # A branch that was reset is offered too, although it has no new commits.
    repo.refs[b"refs/heads/main"] = old.encode()
    await refresh(hass, entry)
    assert versions(hass) == ("on", new[:7], old[:7])
    assert await notes() is None

    tip = new
    for number in range(MAX_CHANGES + 5):
        tip = commit(repo, files(str(number)), parent=tip)
    repo.refs[b"refs/heads/main"] = tip.encode()
    await refresh(hass, entry)
    lines = (await notes() or "").splitlines()
    assert len(lines) == MAX_CHANGES + 1
    assert lines[-1] == "- …"


async def test_commit_and_deleted_branch(
    hass: HomeAssistant, git_server: GitServer
) -> None:
    """The chosen state is shown even if the server does not list it."""
    repo = git_server.add("demo.git")
    sha = commit(repo, files("1"), "refs/heads/main", "refs/heads/dev")
    entry = await setup(hass, git_server, sha)
    assert get(hass, SELECT).state == f"commit: {sha[:7]}"
    assert get(hass, SELECT).attributes["options"][0] == f"commit: {sha[:7]}"
    commit(repo, files("2"), "refs/heads/main")
    await refresh(hass, entry)
    assert versions(hass) == ("off", sha[:7], sha[:7])

    await select(hass, "branch: dev")
    del repo.refs[b"refs/heads/dev"]
    await refresh(hass, entry)
    assert get(hass, SELECT).state == "branch: dev"
    assert versions(hass) == ("unknown", sha[:7], None)


async def test_server_unreachable(hass: HomeAssistant, git_server: GitServer) -> None:
    """The entities are unavailable until the server answers again."""
    repo = git_server.add("demo.git")
    commit(repo, files("1"), "refs/heads/main")
    entry = await setup(hass, git_server)
    path = "/demo.git"
    del git_server.backend.repos[path]
    await refresh(hass, entry)
    assert get(hass, SELECT).state == get(hass, UPDATE).state == "unavailable"
    git_server.backend.repos[path] = repo
    await refresh(hass, entry)
    assert get(hass, SELECT).state == "branch: main"
    assert await hass.config_entries.async_unload(entry.entry_id)
