"""Tests for cloning and installing, against a real Git server on localhost."""

from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import patch

import pytest
from dulwich.objects import Blob, Commit, Tree
from dulwich.repo import Repo
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_PATH, CONF_TOKEN, CONF_URL
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_mock_service,
)

from custom_components.dev_turnout import git, installer
from custom_components.dev_turnout.const import (
    CONF_DOMAIN,
    CONF_INSTALLED_SHA,
    CONF_REF,
    DOMAIN,
)
from custom_components.dev_turnout.git import GitRemote
from custom_components.dev_turnout.repairs import async_create_fix_flow

from .conftest import TOKEN, GitServer, annotated_tag, commit, manifest

PATH = "custom_components/demo"


def files(version: str = "1.0.0", **more: str) -> dict[str, str]:
    """Return a repository content with one integration."""
    return {
        "README.md": "not installed",
        f"{PATH}/manifest.json": manifest("demo", version=version),
        f"{PATH}/translations/en.json": "{}",
    } | {f"{PATH}/{name}.py": text for name, text in more.items()}


@pytest.fixture
def config(tmp_path: Path) -> Path:
    """Return a configuration directory."""
    path = tmp_path / "config"
    path.mkdir(exist_ok=True)
    return path


def content(folder: Path) -> dict[str, str]:
    """Return all files below a folder."""
    return {
        str(p.relative_to(folder)): p.read_text()
        for p in folder.rglob("*")
        if p.is_file()
    }


def run(config: Path, url: str, ref: str = "refs/heads/main", **kw: str) -> str:
    """Install and return the SHA."""
    remote = GitRemote(url, kw.get("token"))
    path = kw.get("path", PATH)
    return installer.install(
        str(config), remote, ref, path, kw.get("domain", "demo")
    ).sha


def test_install_and_replace(git_server: GitServer, config: Path) -> None:
    """Exactly the new files are installed, and the old ones are the backup."""
    repo = git_server.add("demo.git")
    url = git_server.url("demo.git")
    first = commit(repo, files(old="1"), "refs/heads/main")
    assert run(config, url) == first
    target = config / PATH
    assert set(content(target)) == {"manifest.json", "translations/en.json", "old.py"}
    backup = config / "custom_components/.backup/demo"
    assert not backup.exists()

    for number in (2, 3):
        before = content(target)
        sha = commit(repo, files(new=str(number)), "refs/heads/main")
        assert run(config, url) == sha
        assert content(target)["new.py"] == str(number)
        assert "old.py" not in content(target)
        assert content(backup) == before
    assert [p.name for p in backup.parent.iterdir()] == ["demo"]
    assert not list((config / "custom_components/.staging").iterdir())


def test_clone_mirrors_the_remote(git_server: GitServer, config: Path) -> None:
    """The clone has history, follows renamed refs and never has the token."""
    repo = git_server.add("private-demo.git")
    url = git_server.url("private-demo.git")
    sha = commit(repo, files(), "refs/heads/main", "refs/heads/a")
    annotated_tag(repo, "v1", sha)
    assert run(config, url, "refs/tags/v1", token=TOKEN) == sha

    del repo.refs[b"refs/heads/a"]
    new = commit(repo, files(a="1"), "refs/heads/a/b")
    assert run(config, url, "refs/heads/a/b", token=TOKEN) == new
    # A commit that was force-pushed away is still in the clone.
    commit(repo, files(a="2"), "refs/heads/a/b")
    assert run(config, url, new, token=TOKEN) == new

    clone = config / ".git_repos/demo"
    with Repo(str(clone)) as cloned:
        assert set(cloned.refs.allkeys()) - {b"HEAD"} == {
            b"refs/heads/main",
            b"refs/heads/a/b",
            b"refs/tags/v1",
        }
    for file in clone.rglob("*"):
        if file.is_file():
            assert TOKEN.encode() not in file.read_bytes()
            assert file.suffix in (".pack", ".idx") or b"127.0.0.1" not in (
                file.read_bytes()
            )


def test_history_is_cloned(git_server: GitServer, config: Path) -> None:
    """Older commits are in the clone, so switching needs no download."""
    repo = git_server.add("demo.git")
    old = commit(repo, files())
    tip = Commit()
    tip.tree = repo[old.encode()].tree
    tip.parents = [old.encode()]
    tip.author = tip.committer = b"Test <test@example.com>"
    tip.author_time = tip.commit_time = 1_700_000_001
    tip.author_timezone = tip.commit_timezone = 0
    tip.message = b"Test"
    repo.object_store.add_object(tip)
    repo.refs[b"refs/heads/main"] = tip.id
    run(config, git_server.url("demo.git"))
    with Repo(str(config / ".git_repos/demo")) as cloned:
        assert old.encode() in cloned.object_store


def test_unfinished_clone_is_replaced(git_server: GitServer, config: Path) -> None:
    """A clone that was interrupted while it was created does not block."""
    commit(git_server.add("demo.git"), files(), "refs/heads/main")
    clone = config / ".git_repos/demo"
    clone.mkdir(parents=True)
    (clone / "junk").write_text("x")
    run(config, git_server.url("demo.git"))
    assert not (clone / "junk").exists()


@pytest.mark.parametrize("relative", [True, False])
def test_symlink_is_replaced(
    git_server: GitServer, config: Path, relative: bool
) -> None:
    """The working copy behind a symlink is not changed; the backup links to it."""
    repo = git_server.add("demo.git")
    commit(repo, files(new="1"), "refs/heads/main")
    working_copy = config / "work/demo"
    working_copy.mkdir(parents=True)
    (working_copy / "mine.py").write_text("mine")
    target = config / PATH
    target.parent.mkdir()
    target.symlink_to("../work/demo" if relative else working_copy)

    run(config, git_server.url("demo.git"))
    assert not target.is_symlink()
    assert "new.py" in content(target)
    assert content(working_copy) == {"mine.py": "mine"}
    backup = config / "custom_components/.backup/demo"
    assert backup.is_symlink()
    assert backup.resolve() == working_copy.resolve()

    # The next backup removes the link, not the working copy.
    commit(repo, files(new="2"), "refs/heads/main")
    run(config, git_server.url("demo.git"))
    assert not backup.is_symlink()
    assert content(working_copy) == {"mine.py": "mine"}


def add_entry(repo: Repo, name: bytes, mode: int, ref: str) -> None:
    """Commit an integration with one more entry of a special kind."""
    base = repo[commit(repo, files()).encode()]
    root = repo[base.tree]
    components = repo[root[b"custom_components"][1]]
    demo = repo[components[b"demo"][1]]
    blob = Blob.from_string(b"/etc/passwd")
    demo.add(name, mode, blob.id)
    components.add(b"demo", 0o40000, demo.id)
    root.add(b"custom_components", 0o40000, components.id)
    new = Commit()
    for key in ("author", "committer", "message", "author_time", "commit_time"):
        setattr(new, key, getattr(base, key))
    new.author_timezone = new.commit_timezone = 0
    new.tree = root.id
    for obj in (blob, demo, components, root, new):
        repo.object_store.add_object(obj)
    repo.refs[ref.encode()] = new.id


def test_errors_change_nothing(git_server: GitServer, config: Path) -> None:
    """The installed integration survives every kind of failure."""
    repo = git_server.add("demo.git")
    url = git_server.url("demo.git")
    commit(repo, files(a="1"), "refs/heads/main")
    run(config, url)
    before = content(config / "custom_components")

    commit(repo, {f"{PATH}/manifest.json": "{"}, "refs/heads/broken")
    commit(repo, {"README.md": "x"}, "refs/heads/empty")
    commit(repo, {"manifest.json": manifest("other")}, "refs/heads/other")
    add_entry(repo, b"link", 0o120000, "refs/heads/symlink")
    add_entry(repo, b"module", 0o160000, "refs/heads/submodule")
    add_entry(repo, b"..", 0o100644, "refs/heads/dots")
    for ref, path, error in (
        ("refs/heads/broken", PATH, git.InvalidManifest),
        ("refs/heads/empty", PATH, git.IntegrationNotFound),
        ("refs/heads/other", ".", installer.DomainChanged),
        ("refs/heads/gone", PATH, git.InvalidRef),
        ("1" * 40, PATH, git.CommitNotFound),
        ("refs/heads/symlink", PATH, git.UnsupportedFile),
        ("refs/heads/submodule", PATH, git.UnsupportedFile),
        ("refs/heads/dots", PATH, git.UnsupportedFile),
    ):
        with pytest.raises(error):
            run(config, url, ref, path=path)
        assert content(config / "custom_components") == before


@pytest.mark.parametrize("failing", [1, 2, 3])
def test_failed_swap_is_undone(
    git_server: GitServer, config: Path, failing: int
) -> None:
    """The folder and its backup are restored when a rename fails."""
    repo = git_server.add("demo.git")
    url = git_server.url("demo.git")
    for number in (1, 2):
        commit(repo, files(a=str(number)), "refs/heads/main")
        run(config, url)
    before = content(config / "custom_components")
    commit(repo, files(a="3"), "refs/heads/main")

    rename = Path.rename
    calls = 0

    def fail_once(self: Path, target: Path) -> Path:
        nonlocal calls
        calls += 1
        if calls == failing:
            raise OSError("boom")
        return rename(self, target)

    with patch.object(Path, "rename", fail_once), pytest.raises(OSError, match="boom"):
        run(config, url)
    assert content(config / "custom_components") == before


def test_never_installs_itself(git_server: GitServer, config: Path) -> None:
    """Dev Turnout for Git is refused before anything is written."""
    commit(
        git_server.add("demo.git"),
        {f"custom_components/{DOMAIN}/manifest.json": manifest(DOMAIN)},
        "refs/heads/main",
    )
    with pytest.raises(installer.OwnIntegration):
        run(config, git_server.url("demo.git"), domain=DOMAIN)
    assert not list(config.iterdir())


def test_executable_files(git_server: GitServer, config: Path) -> None:
    """The executable bit is kept."""
    repo = git_server.add("demo.git")
    tree = Tree()
    for name, mode, text in (
        (b"manifest.json", 0o100644, manifest("demo")),
        (b"tool.sh", 0o100755, "#!/bin/sh"),
    ):
        blob = Blob.from_string(text.encode())
        repo.object_store.add_object(blob)
        tree.add(name, mode, blob.id)
    repo.object_store.add_object(tree)
    new = Commit()
    new.tree = tree.id
    new.author = new.committer = b"Test <test@example.com>"
    new.author_time = new.commit_time = 1_700_000_000
    new.author_timezone = new.commit_timezone = 0
    new.message = b"Test"
    repo.object_store.add_object(new)
    repo.refs[b"refs/heads/main"] = new.id
    run(config, git_server.url("demo.git"), path=".")
    assert os.access(config / PATH / "tool.sh", os.X_OK)
    assert not os.access(config / PATH / "manifest.json", os.X_OK)


def entry_for(url: str, **changes: str) -> MockConfigEntry:
    """Return a config entry as the config flow creates it."""
    data = {
        CONF_URL: url,
        CONF_REF: "refs/heads/main",
        CONF_PATH: PATH,
        CONF_DOMAIN: "demo",
    }
    return MockConfigEntry(domain=DOMAIN, unique_id="demo", data=data | changes)


async def test_setup_installs_once(
    hass: HomeAssistant, git_server: GitServer, config: Path
) -> None:
    """The first setup installs and asks for a restart; later ones do neither."""
    repo = git_server.add("private-demo.git")
    sha = commit(repo, files(a="1"), "refs/heads/main")
    entry = entry_for(git_server.url("private-demo.git"), **{CONF_TOKEN: TOKEN})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    assert entry.data[CONF_INSTALLED_SHA] == sha
    assert content(config / PATH)["a.py"] == "1"

    issues = ir.async_get(hass)
    issue = issues.async_get_issue(DOMAIN, "restart_required_demo")
    assert issue is not None
    assert issue.is_fixable and not issue.is_persistent
    assert issue.translation_placeholders == {
        "name": "Demo",
        "version": "1.0.0",
        "state": f"main ({sha[:7]})",
    }

    ir.async_delete_issue(hass, DOMAIN, "restart_required_demo")
    commit(repo, files(a="2"), "refs/heads/main")
    assert await hass.config_entries.async_reload(entry.entry_id)
    assert content(config / PATH)["a.py"] == "1"
    assert issues.async_get_issue(DOMAIN, "restart_required_demo") is None


async def test_setup_errors(
    hass: HomeAssistant, git_server: GitServer, caplog: pytest.LogCaptureFixture
) -> None:
    """Only a connection error is retried, and every message is translated."""
    commit(git_server.add("demo.git"), files(), "refs/heads/main")
    url = git_server.url("demo.git")
    for entry, state, text in (
        (
            entry_for("http://127.0.0.1:1/demo.git"),
            ConfigEntryState.SETUP_RETRY,
            "cannot be reached",
        ),
        (
            entry_for(url, **{CONF_REF: "refs/heads/gone"}),
            ConfigEntryState.SETUP_ERROR,
            "no such branch",
        ),
    ):
        entry.add_to_hass(hass)
        await hass.config_entries.async_setup(entry.entry_id)
        assert entry.state is state
        assert text in entry.reason
        assert CONF_INSTALLED_SHA not in entry.data
        await hass.config_entries.async_remove(entry.entry_id)

    entry = entry_for(url)
    entry.add_to_hass(hass)
    with patch.object(installer, "_swap", side_effect=OSError("disk full")):
        await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_ERROR
    assert "disk full" in entry.reason
    assert not ir.async_get(hass).issues


async def test_repair_restarts(hass: HomeAssistant) -> None:
    """Confirming the repair restarts Home Assistant."""
    assert await async_setup_component(hass, "repairs", {})
    calls = async_mock_service(hass, "homeassistant", "restart")
    flow = await async_create_fix_flow(hass, "restart_required_demo", None)
    flow.hass = hass
    flow.handler = DOMAIN
    flow.issue_id = "restart_required_demo"
    flow.flow_id = "test"
    result = await flow.async_step_init()
    assert result["step_id"] == "confirm"
    assert not calls
    await flow.async_step_confirm({})
    assert len(calls) == 1
