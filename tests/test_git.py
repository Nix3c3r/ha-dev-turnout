"""Tests for reading remote repositories, against a real server on localhost."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from custom_components.git_dev_hub import git
from custom_components.git_dev_hub.git import GitRemote, RemoteRefs

from .conftest import TOKEN, GitServer, annotated_tag, commit, manifest

DEMO = "custom_components/demo_one/manifest.json"


def test_requirement_matches_the_tested_version() -> None:
    """The manifest installs the dulwich version the tests run with."""
    root = Path(__file__).parent.parent
    text = (root / "custom_components/git_dev_hub/manifest.json").read_text()
    requirement = json.loads(text)["requirements"][0]
    assert f'dependencies = ["{requirement}"]' in (root / "pyproject.toml").read_text()


def test_list_refs(git_server: GitServer) -> None:
    """Branches and tags are listed, other refs are not."""
    repo = git_server.add("demo.git")
    sha = commit(
        repo,
        {"README.md": "x"},
        "refs/heads/main",
        "refs/heads/feature/a",
        "refs/pull/1/head",
    )
    annotated_tag(repo, "v1", sha)

    remote = GitRemote(git_server.url("demo.git")).list_refs()
    assert remote.default == "refs/heads/main"
    assert set(remote.refs) == {
        "refs/heads/main",
        "refs/heads/feature/a",
        "refs/tags/v1",
    }
    assert remote.refs["refs/heads/main"] == sha


def test_list_refs_errors(git_server: GitServer) -> None:
    """Each kind of failure has its own error."""
    git_server.add("empty.git")
    commit(git_server.add("private-demo.git"), {"a": "b"}, "refs/heads/main")

    with pytest.raises(git.EmptyRepository):
        GitRemote(git_server.url("empty.git")).list_refs()
    with pytest.raises(git.RepositoryNotFound):
        GitRemote(git_server.url("missing.git")).list_refs()
    with pytest.raises(git.InvalidAuth):
        GitRemote(git_server.url("forbidden.git")).list_refs()
    with pytest.raises(git.InvalidAuth):
        GitRemote(git_server.url("private-demo.git")).list_refs()
    with pytest.raises(git.InvalidAuth):
        GitRemote(git_server.url("private-demo.git"), "wrong").list_refs()
    assert GitRemote(git_server.url("private-demo.git"), TOKEN).list_refs().refs


def test_cannot_connect(socket_enabled: None) -> None:
    """A closed port is a connection error."""
    with pytest.raises(git.CannotConnect):
        GitRemote("http://127.0.0.1:1/demo.git").list_refs()


def test_find_integrations(git_server: GitServer) -> None:
    """Integrations are found by commit, by annotated tag and by path."""
    repo = git_server.add("demo.git")
    old = commit(repo, {DEMO: manifest("demo_one", version="0.1.0")})
    new = commit(
        repo,
        {
            DEMO: manifest("demo_one"),
            "custom_components/demo_two/manifest.json": manifest("demo_two"),
            "custom_components/broken/manifest.json": "{",
            "custom_components/no_manifest/a.py": "",
            "src/other/manifest.json": manifest("other"),
            "manifest.json": manifest("at_root"),
        },
        "refs/heads/main",
        "refs/heads/old",
    )
    repo.refs[b"refs/heads/old"] = old.encode()
    annotated_tag(repo, "v1", new)
    remote = GitRemote(git_server.url("demo.git"))
    tag = remote.list_refs().refs["refs/tags/v1"]
    assert tag != new

    for sha in (new, tag):
        found = remote.find_integrations(sha)
        assert [i.domain for i in found] == ["demo_one", "demo_two"]
    assert remote.find_integrations(old)[0].version == "0.1.0"
    assert remote.find_integrations(new, "src/other")[0].domain == "other"
    assert remote.find_integrations(new, ".")[0].domain == "at_root"
    with pytest.raises(git.IntegrationNotFound):
        remote.find_integrations(new, "src/missing")
    with pytest.raises(git.CommitNotFound):
        remote.find_integrations("1" * 40)


@pytest.mark.parametrize(
    "content",
    [
        "{",
        "[]",
        manifest("demo_one", version=None),
        manifest("demo_one", name=None),
        manifest("demo_one", version=1),
        manifest("other"),
        manifest("../demo_one"),
    ],
)
def test_invalid_manifest(git_server: GitServer, content: str) -> None:
    """A manifest Home Assistant would not load is rejected."""
    sha = commit(git_server.add("demo.git"), {DEMO: content}, "refs/heads/main")
    with pytest.raises(git.InvalidManifest):
        GitRemote(git_server.url("demo.git")).find_integrations(sha)


def test_no_integration(git_server: GitServer) -> None:
    """A repository without custom_components has no integration to detect."""
    sha = commit(git_server.add("demo.git"), {"README.md": "x"}, "refs/heads/main")
    with pytest.raises(git.IntegrationNotFound):
        GitRemote(git_server.url("demo.git")).find_integrations(sha)


def test_normalize_url() -> None:
    """Only HTTP(S) URLs without credentials are accepted."""
    url = "https://git.example.com:8443/me/demo.git"
    assert git.normalize_url(f" {url}/ ") == url
    for bad in (
        "",
        "demo",
        "ssh://git@git.example.com/me/demo.git",
        "git@git.example.com:me/demo.git",
        "file:///config",
        "https://git.example.com",
        "https://git.example.com:x/demo.git",
        "https://git.example.com/demo.git?token=x",
    ):
        with pytest.raises(git.InvalidUrl):
            git.normalize_url(bad)
    for bad in ("https://me:pw@git.example.com/a.git", "https://t@git.example.com/a"):
        with pytest.raises(git.CredentialsInUrl):
            git.normalize_url(bad)


def test_normalize_path() -> None:
    """Paths stay inside the repository."""
    assert git.normalize_path("  ") is None
    assert git.normalize_path(".") == "."
    assert git.normalize_path("./src/demo/") == "src/demo"
    for bad in ("../demo", "src/../../demo", "src//demo", "src\\demo"):
        with pytest.raises(git.InvalidPath):
            git.normalize_path(bad)


def test_resolve_ref() -> None:
    """Short names work, and a branch wins over a tag."""
    remote = RemoteRefs(
        {"refs/heads/a": "1" * 40, "refs/tags/a": "2" * 40, "refs/tags/v1": "3" * 40},
        None,
    )
    assert git.resolve_ref("a", remote) == ("refs/heads/a", "1" * 40)
    assert git.resolve_ref("refs/tags/a", remote) == ("refs/tags/a", "2" * 40)
    assert git.resolve_ref(" v1 ", remote) == ("refs/tags/v1", "3" * 40)
    assert git.resolve_ref("AB" * 20, remote) == ("ab" * 20, "ab" * 20)
    for bad in ("", "missing", "abc1234"):
        with pytest.raises(git.InvalidRef):
            git.resolve_ref(bad, remote)


def test_token_is_not_in_repr() -> None:
    """Logging a remote does not reveal the token."""
    assert TOKEN not in repr(GitRemote("https://git.example.com/a.git", TOKEN))
