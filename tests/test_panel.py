"""Tests for the entry, the panel commands and the sensor, with a real Git server."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from dulwich.repo import Repo
from homeassistant.components.frontend import DATA_PANELS
from homeassistant.config_entries import SOURCE_USER, ConfigEntry, ConfigEntryState
from homeassistant.const import CONF_PATH, CONF_TOKEN, CONF_URL
from homeassistant.core import HomeAssistant, State
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)
from pytest_homeassistant_custom_component.typing import (
    ClientSessionGenerator,
    WebSocketGenerator,
)

from custom_components.dev_turnout import installer
from custom_components.dev_turnout.const import (
    CONF_INSTALLED_SHA,
    CONF_NAME,
    CONF_REF,
    CONF_REPOSITORIES,
    DOMAIN,
    NAME,
)
from custom_components.dev_turnout.coordinator import UPDATE_INTERVAL
from custom_components.dev_turnout.git import MAX_CHANGES, GitRemote

from .conftest import TOKEN, GitServer, commit, manifest

SENSOR = "sensor.dev_turnout_for_git_repositories_with_new_commits"
UPDATE = "update.dev_turnout_for_git_repository_updates"

type Call = Callable[..., Awaitable[dict[str, Any]]]


def files(*domains: str, text: str = "") -> dict[str, str]:
    """Return a repository content with these integrations."""
    result = {}
    for domain in domains:
        result[f"custom_components/{domain}/manifest.json"] = manifest(domain)
        result[f"custom_components/{domain}/a.py"] = text
    return result


def installed(hass: HomeAssistant, domain: str = "demo") -> str:
    """Return the installed code."""
    path = Path(hass.config.config_dir, "custom_components", domain, "a.py")
    return path.read_text()


def sensor(hass: HomeAssistant) -> State:
    """Return the state of the sensor."""
    state = hass.states.get(SENSOR)
    assert state is not None
    return state


@pytest.fixture
async def entry(hass: HomeAssistant) -> ConfigEntry:
    """Add Dev Turnout for Git, which needs no input."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == NAME
    await hass.async_block_till_done(wait_background_tasks=True)
    return result["result"]


@pytest.fixture
async def call(
    hass: HomeAssistant, entry: ConfigEntry, hass_ws_client: WebSocketGenerator
) -> Call:
    """Return a function that sends a command like the panel."""
    client = await hass_ws_client(hass)

    async def send(command: str, **data: Any) -> dict[str, Any]:
        await client.send_json_auto_id({"type": f"{DOMAIN}/{command}", **data})
        response = await client.receive_json()
        assert TOKEN not in str(response)
        return response

    return send


async def ok(response: Awaitable[dict[str, Any]]) -> Any:
    """Return the result of a command that must succeed."""
    answer = await response
    assert answer["success"], answer
    return answer["result"]


async def error(response: Awaitable[dict[str, Any]]) -> str:
    """Return the translation key of a command that must fail."""
    answer = await response
    assert not answer["success"]
    return answer["error"].get("translation_key") or answer["error"]["code"]


async def test_entry_and_panel(
    hass: HomeAssistant, entry: ConfigEntry, hass_client: ClientSessionGenerator
) -> None:
    """There is one entry, one device and a panel for administrators."""
    assert entry.state is ConfigEntryState.LOADED
    assert entry.data == {CONF_REPOSITORIES: {}}
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["reason"] == "single_instance_allowed"

    panel = hass.data[DATA_PANELS]["dev-turnout"]
    assert panel.require_admin
    client = await hass_client()
    response = await client.get(panel.config["_panel_custom"]["module_url"])
    assert response.status == 200
    assert "dev-turnout-panel" in await response.text()

    devices = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    assert [d.name for d in devices] == [NAME]
    assert sensor(hass).state == "0"

    assert await hass.config_entries.async_reload(entry.entry_id)
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert "dev-turnout" not in hass.data[DATA_PANELS]


async def test_add_private(
    hass: HomeAssistant, entry: ConfigEntry, git_server: GitServer, call: Call
) -> None:
    """The token is stored in the entry and never returned."""
    repo = git_server.add("private-demo.git")
    main = commit(repo, files("demo", text="main"), "refs/heads/main")
    commit(repo, files("demo", text="v1"), "refs/tags/v1")
    url = git_server.url("private-demo.git")
    remote = {"url": f"{url}/", "token": f" {TOKEN} "}

    assert await ok(call("refs", **remote)) == {
        "refs": ["refs/heads/main", "refs/tags/v1"],
        "default": "refs/heads/main",
    }
    assert await ok(call("add", **remote, ref="refs/heads/main")) == {"choices": []}
    assert installed(hass) == "main"
    assert entry.data[CONF_REPOSITORIES] == {
        "demo": {
            CONF_NAME: "Demo",
            CONF_URL: url,
            CONF_TOKEN: TOKEN,
            CONF_REF: "refs/heads/main",
            CONF_PATH: "custom_components/demo",
            CONF_INSTALLED_SHA: main,
        }
    }
    assert await ok(call("list")) == [
        {
            "domain": "demo",
            "name": "Demo",
            "url": url,
            "path": "custom_components/demo",
            "ref": "refs/heads/main",
            "has_token": True,
            "installed_sha": main,
            "in_use": False,
        }
    ]

    installer._remove(Path(hass.config.config_dir, "custom_components/demo"))
    assert (await ok(call("list")))[0]["installed_sha"] is None


async def test_several_integrations(
    hass: HomeAssistant, git_server: GitServer, call: Call
) -> None:
    """The user chooses one, and cannot choose Dev Turnout for Git itself."""
    repo = git_server.add("demo.git")
    commit(repo, files("one", "two", DOMAIN), "refs/heads/main")
    request = {"url": git_server.url("demo.git"), "ref": "main"}
    result = await ok(call("add", **request))
    assert result["choices"] == [
        {"path": f"custom_components/{d}", "name": d.title(), "domain": d}
        for d in ("one", "two")
    ]
    assert await ok(call("list")) == []

    await ok(call("add", **request, path="custom_components/two"))
    assert [r["domain"] for r in await ok(call("list"))] == ["two"]


async def test_add_errors(
    hass: HomeAssistant,
    entry: ConfigEntry,
    git_server: GitServer,
    call: Call,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Nothing is stored after an error."""
    repo = git_server.add("private-demo.git")
    url = git_server.url("private-demo.git")
    commit(repo, files(DOMAIN), "refs/heads/main")
    commit(repo, files("demo"), "refs/heads/dev")
    for data, key in (
        ({"url": "ssh://git@example.com/demo.git"}, "invalid_url"),
        ({"url": url, "token": "wrong"}, "invalid_auth"),
    ):
        assert await error(call("refs", **data)) == key
    remote = {"url": url, "token": TOKEN}
    for data, key in (
        ({"ref": "missing"}, "invalid_ref"),
        ({"ref": "1" * 40}, "commit_not_found"),
        ({"ref": "dev", "path": "../x"}, "invalid_path"),
        ({"ref": "dev", "path": "src"}, "integration_not_found"),
        ({"ref": "main"}, "own_integration"),
    ):
        assert await error(call("add", **remote, **data)) == key
    with patch.object(installer, "_swap", side_effect=OSError("disk full")):
        assert await error(call("add", **remote, ref="dev")) == "install_failed"
    with patch.object(GitRemote, "list_refs", side_effect=RuntimeError("boom")):
        assert await error(call("add", **remote, ref="dev")) == "unknown_error"
    assert TOKEN not in caplog.text
    assert entry.data == {CONF_REPOSITORIES: {}}

    await ok(call("add", **remote, ref="dev"))
    assert await error(call("add", **remote, ref="dev")) == "already_configured"


async def test_switch_and_update(
    hass: HomeAssistant, entry: ConfigEntry, git_server: GitServer, call: Call
) -> None:
    """New commits of a branch are listed and installed only on request."""
    repo = git_server.add("demo.git")
    old = commit(repo, files("demo", text="1"), "refs/heads/main")
    tag = commit(repo, files("demo", text="tag"), "refs/tags/v1")
    await ok(call("add", url=git_server.url("demo.git"), ref="main"))
    result = await ok(call("check", domain="demo"))
    assert result == {
        "refs": ["refs/heads/main", "refs/tags/v1"],
        "latest_sha": old,
        "changes": [],
        "more_changes": False,
    }

    new = commit(
        repo, files("demo", text="2"), "refs/heads/main", parent=old, message="Add x\n"
    )
    result = await ok(call("check", domain="demo"))
    assert result["latest_sha"] == new
    assert result["changes"] == [{"sha": new, "subject": "Add x"}]
    # The sensor learns it from the panel as well.
    assert sensor(hass).state == "1"
    assert installed(hass) == "1"

    await ok(call("install", domain="demo", ref="refs/heads/main"))
    assert installed(hass) == "2"
    assert sensor(hass).state == "0"

    ir.async_delete_issue(hass, DOMAIN, "restart_required_demo")
    await ok(call("install", domain="demo", ref="refs/tags/v1"))
    assert installed(hass) == "tag"
    issue = ir.async_get(hass).async_get_issue(DOMAIN, "restart_required_demo")
    assert issue is not None
    assert issue.translation_key == "restart_required_update"
    assert issue.translation_placeholders["state"] == f"v1 ({tag[:7]})"

    # A moved tag is no update.
    commit(repo, files("demo", text="moved"), "refs/tags/v1")
    assert (await ok(call("check", domain="demo")))["latest_sha"] == tag
    assert sensor(hass).state == "0"

    # A commit without a branch, by its SHA.
    await ok(call("install", domain="demo", ref=old))
    assert installed(hass) == "1"
    assert entry.data[CONF_REPOSITORIES]["demo"][CONF_REF] == old

    before = entry.data
    commit(repo, {"README.md": "x"}, "refs/heads/empty")
    for ref, key in (("empty", "integration_not_found"), ("gone", "invalid_ref")):
        assert await error(call("install", domain="demo", ref=ref)) == key
    assert entry.data == before
    assert installed(hass) == "1"


async def test_unusual_branches(git_server: GitServer, call: Call) -> None:
    """Long lists are cut; reset and deleted branches are reported."""
    repo = git_server.add("demo.git")
    old = commit(repo, files("demo"), "refs/heads/main", "refs/heads/dev")
    await ok(call("add", url=git_server.url("demo.git"), ref="dev"))
    tip = old
    for number in range(MAX_CHANGES + 5):
        tip = commit(repo, files("demo", text=str(number)), parent=tip)
    repo.refs[b"refs/heads/dev"] = tip.encode()
    result = await ok(call("check", domain="demo"))
    assert len(result["changes"]) == MAX_CHANGES
    assert result["more_changes"]

    await ok(call("install", domain="demo", ref="dev"))
    repo.refs[b"refs/heads/dev"] = old.encode()
    result = await ok(call("check", domain="demo"))
    assert (result["latest_sha"], result["changes"]) == (old, [])

    del repo.refs[b"refs/heads/dev"]
    assert (await ok(call("check", domain="demo")))["latest_sha"] is None


async def test_clone_is_tidied(
    hass: HomeAssistant, git_server: GitServer, call: Call
) -> None:
    """An installation drops the commits of deleted branches in the background."""
    repo = git_server.add("demo.git")
    main = commit(repo, files("demo"), "refs/heads/main")
    used = commit(repo, files("demo", text="1"), "refs/heads/used", parent=main)
    gone = commit(repo, files("demo", text="2"), "refs/heads/gone", parent=main)
    await ok(call("add", url=git_server.url("demo.git"), ref="used"))
    del repo.refs[b"refs/heads/used"]
    del repo.refs[b"refs/heads/gone"]
    await ok(call("install", domain="demo", ref="main"))
    await hass.async_block_till_done(wait_background_tasks=True)
    with Repo(str(Path(hass.config.config_dir, ".git_repos/demo"))) as clone:
        assert main.encode() in clone.object_store
        # Installed until now.
        assert used.encode() in clone.object_store
        assert gone.encode() not in clone.object_store


async def test_remove(
    hass: HomeAssistant, entry: ConfigEntry, git_server: GitServer, call: Call
) -> None:
    """The files stay, and the repository can be added again."""
    repo = git_server.add("demo.git")
    commit(repo, files("demo", text="1"), "refs/heads/main")
    request = {"url": git_server.url("demo.git"), "ref": "main"}
    await ok(call("add", **request))
    commit(repo, files("demo", text="2"), "refs/heads/main")
    await ok(call("check", domain="demo"))
    await ok(call("remove", domain="demo"))
    assert entry.data == {CONF_REPOSITORIES: {}}
    assert sensor(hass).state == "0"
    assert installed(hass) == "1"
    for command in ("check", "remove"):
        assert await error(call(command, domain="demo")) == "not_managed"
    await ok(call("add", **request))
    assert installed(hass) == "2"


async def test_remove_files(
    hass: HomeAssistant, entry: ConfigEntry, git_server: GitServer, call: Call
) -> None:
    """The clone and the integration are deleted only on request."""
    commit(git_server.add("demo.git"), files("demo", text="1"), "refs/heads/main")
    request = {"url": git_server.url("demo.git"), "ref": "main"}
    clone = Path(hass.config.config_dir, ".git_repos/demo")
    components = Path(hass.config.config_dir, "custom_components")
    issues = ir.async_get(hass)

    await ok(call("add", **request))
    await ok(call("remove", domain="demo", clone=True))
    assert not clone.exists()
    assert installed(hass) == "1"
    assert issues.async_get_issue(DOMAIN, "restart_required_demo")

    # Never loaded, so there is nothing to restart for.
    await ok(call("add", **request))
    await ok(call("remove", domain="demo", integration=True))
    assert clone.exists()
    assert not (components / "demo").exists()
    assert (components / ".backup/demo/a.py").read_text() == "1"
    assert issues.async_get_issue(DOMAIN, "restart_required_demo") is None

    await ok(call("add", **request))
    hass.config.components.add("demo")
    MockConfigEntry(domain="demo").add_to_hass(hass)
    assert (await ok(call("list")))[0]["in_use"]
    both = {"domain": "demo", "clone": True, "integration": True}
    with patch.object(installer, "_swap", side_effect=OSError("boom")):
        assert await error(call("remove", **both)) == "install_failed"
    assert "demo" in entry.data[CONF_REPOSITORIES]
    assert clone.exists()
    await ok(call("remove", **both))
    assert not clone.exists()
    assert not (components / "demo").exists()
    issue = issues.async_get_issue(DOMAIN, "restart_required_demo")
    assert issue is not None
    assert issue.translation_key == "restart_required_uninstall"
    assert await ok(call("list")) == []

    # Files that are gone already do not block the removal.
    await ok(call("add", **request))
    installer._remove(components / "demo")
    installer._remove(clone)
    await ok(call("remove", **both))


async def test_background_check(
    hass: HomeAssistant, entry: ConfigEntry, git_server: GitServer, call: Call
) -> None:
    """The sensor finds new commits alone, also while another server is down."""
    assert await async_setup_component(hass, "homeassistant", {})
    old = {}
    for name in ("one", "two"):
        repo = git_server.add(f"{name}.git")
        old[name] = commit(repo, files(name, text="1"), "refs/heads/main")
        await ok(call("add", url=git_server.url(f"{name}.git"), ref="main"))
    new = commit(
        git_server.backend.repos["/one.git"], files("one", text="2"), "refs/heads/main"
    )
    down = git_server.backend.repos.pop("/two.git")

    async_fire_time_changed(hass, dt_util.utcnow() + UPDATE_INTERVAL * 1.1)
    await hass.async_block_till_done(wait_background_tasks=True)
    state = sensor(hass)
    assert state.state == "1"
    assert state.attributes["repositories"] == [
        {
            "domain": "one",
            "name": "One",
            "branch": "main",
            "installed": old["one"],
            "latest": new,
        }
    ]
    assert state.attributes["failed"] == ["two"]
    assert installed(hass, "one") == "1"

    git_server.backend.repos["/two.git"] = down
    await hass.services.async_call(
        "homeassistant", "update_entity", {"entity_id": SENSOR}, blocking=True
    )
    await hass.async_block_till_done()
    assert sensor(hass).attributes["failed"] == []


async def test_update_all(
    hass: HomeAssistant,
    entry: ConfigEntry,
    git_server: GitServer,
    call: Call,
    hass_ws_client: WebSocketGenerator,
) -> None:
    """One update installs all repositories, also if one of them fails."""
    client = await hass_ws_client(hass)

    async def notes() -> str | None:
        await client.send_json_auto_id(
            {"type": "update/release_notes", "entity_id": UPDATE}
        )
        return (await client.receive_json())["result"]

    async def update() -> None:
        await hass.services.async_call(
            "update", "install", {"entity_id": UPDATE}, blocking=True
        )

    def versions() -> tuple[str, Any, Any]:
        state = hass.states.get(UPDATE)
        assert state is not None
        return (
            state.state,
            state.attributes["installed_version"],
            state.attributes["latest_version"],
        )

    assert versions() == ("unknown", None, None)
    old, new = {}, {}
    names = ("one", "three", "two")
    repos = {name: git_server.add(f"{name}.git") for name in names}
    for name, repo in repos.items():
        old[name] = commit(repo, files(name, text="1"), "refs/heads/main")
        await ok(call("add", url=git_server.url(f"{name}.git"), ref="main"))
    current = ", ".join(f"{n.title()} {old[n][:7]}" for n in names)
    assert versions() == ("off", current, current)
    assert await notes() is None

    # "three" has no news, and the new commit of "one" cannot be installed.
    new["one"] = commit(
        repos["one"], {"README.md": "x"}, "refs/heads/main", parent=old["one"]
    )
    new["two"] = commit(
        repos["two"],
        files("two", text="2"),
        "refs/heads/main",
        parent=old["two"],
        message="Fix <b> in a_b",
    )
    await entry.runtime_data.async_refresh()
    assert versions() == (
        "on",
        f"One {old['one'][:7]}, Two {old['two'][:7]}",
        f"One {new['one'][:7]}, Two {new['two'][:7]}",
    )
    assert await notes() == (
        f"### One\n\n- `{new['one'][:7]}` Test\n\n"
        f"### Two\n\n- `{new['two'][:7]}` Fix \\<b\\> in a\\_b"
    )

    with pytest.raises(HomeAssistantError, match="One: No manifest.json found"):
        await update()
    assert installed(hass, "one") == "1"
    assert installed(hass, "two") == "2"
    assert versions() == ("on", f"One {old['one'][:7]}", f"One {new['one'][:7]}")

    commit(repos["one"], files("one", text="3"), "refs/heads/main")
    await update()
    assert installed(hass, "one") == "3"
    assert versions()[0] == "off"


async def test_only_administrators(
    hass: HomeAssistant,
    entry: ConfigEntry,
    hass_ws_client: WebSocketGenerator,
    hass_read_only_access_token: str,
) -> None:
    """Other users can neither read the list nor install code."""
    client = await hass_ws_client(hass, hass_read_only_access_token)
    remote = {"url": "http://127.0.0.1:1/x"}
    for command, data in (
        ("list", {}),
        ("refs", remote),
        ("add", {**remote, "ref": "main"}),
        ("check", {"domain": "demo"}),
        ("install", {"domain": "demo", "ref": "main"}),
        ("remove", {"domain": "demo"}),
    ):
        await client.send_json_auto_id({"type": f"{DOMAIN}/{command}", **data})
        response = await client.receive_json()
        assert response["error"]["code"] == "unauthorized"


async def test_old_entries(hass: HomeAssistant, git_server: GitServer) -> None:
    """The entries per repository become one, without their entities."""
    entries = []
    for domain in ("one", "two"):
        data = {
            CONF_URL: git_server.url(f"{domain}.git"),
            CONF_TOKEN: TOKEN,
            CONF_REF: "refs/heads/main",
            CONF_PATH: f"custom_components/{domain}",
            CONF_INSTALLED_SHA: "1" * 40,
        }
        old = MockConfigEntry(
            domain=DOMAIN,
            title=domain.title(),
            unique_id=domain,
            data={**data, "domain": domain},
        )
        old.add_to_hass(hass)
        device = dr.async_get(hass).async_get_or_create(
            config_entry_id=old.entry_id, identifiers={(DOMAIN, domain)}
        )
        er.async_get(hass).async_get_or_create(
            "select", DOMAIN, f"{domain}_state", config_entry=old, device_id=device.id
        )
        entries.append((old, domain, {CONF_NAME: domain.title(), **data}))

    assert await async_setup_component(hass, DOMAIN, {})
    await hass.async_block_till_done(wait_background_tasks=True)
    (entry,) = hass.config_entries.async_entries(DOMAIN)
    assert entry.state is ConfigEntryState.LOADED
    assert (entry.version, entry.title, entry.unique_id) == (2, NAME, None)
    assert entry.data == {CONF_REPOSITORIES: {d: data for _, d, data in entries}}
    assert set(er.async_get(hass).entities) == {SENSOR, UPDATE}
    assert [d.name for d in dr.async_get(hass).devices] == [NAME]
