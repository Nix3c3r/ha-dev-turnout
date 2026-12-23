"""Shared fixtures: a real Git server on localhost with a few repositories."""

from __future__ import annotations

import base64
import json
import threading
from collections.abc import Callable, Generator
from dataclasses import dataclass
from pathlib import Path
from wsgiref.simple_server import make_server

import pytest
from dulwich.objects import Blob, Commit, Tag, Tree
from dulwich.repo import Repo
from dulwich.server import DictBackend
from dulwich.web import (
    HTTPGitApplication,
    WSGIRequestHandlerLogger,
    WSGIServerLogger,
)
from homeassistant.core import HomeAssistant

TOKEN = "secret-token"
AUTHOR = b"Test <test@example.com>"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Let Home Assistant load the integration from custom_components."""


@pytest.fixture(autouse=True)
def without_frontend(hass: HomeAssistant) -> None:
    """Do not set up the frontend; its package is large and not needed."""
    hass.config.components |= {"frontend", "panel_custom"}


@pytest.fixture
def hass_config_dir(tmp_path: Path) -> str:
    """Give each test its own configuration directory to install to."""
    path = tmp_path / "config"
    path.mkdir()
    return str(path)


def manifest(domain: str, **changes: object) -> str:
    """Return a manifest.json; a change to None removes the key."""
    data = {"domain": domain, "name": domain.title(), "version": "1.0.0"} | changes
    return json.dumps({k: v for k, v in data.items() if v is not None})


@dataclass
class GitServer:
    """Repositories below `base`; those named private-* need the token."""

    base: str
    root: Path
    backend: DictBackend

    def add(self, name: str) -> Repo:
        """Create an empty repository."""
        path = self.root / name
        path.mkdir()
        repo = Repo.init_bare(str(path))
        repo.refs.set_symbolic_ref(b"HEAD", b"refs/heads/main")
        self.backend.repos[f"/{name}"] = repo
        return repo

    def url(self, name: str) -> str:
        """Return the URL of a repository."""
        return f"{self.base}/{name}"


def commit(
    repo: Repo,
    files: dict[str, str],
    *refs: str,
    parent: str | None = None,
    message: str = "Test",
) -> str:
    """Commit exactly these files, point the refs to it and return the SHA."""

    def write(entries: dict[str, str]) -> bytes:
        tree = Tree()
        folders: dict[str, dict[str, str]] = {}
        for path, content in entries.items():
            folder, _, rest = path.partition("/")
            if rest:
                folders.setdefault(folder, {})[rest] = content
                continue
            blob = Blob.from_string(content.encode())
            repo.object_store.add_object(blob)
            tree.add(path.encode(), 0o100644, blob.id)
        for folder, content in folders.items():
            tree.add(folder.encode(), 0o40000, write(content))
        repo.object_store.add_object(tree)
        return tree.id

    obj = Commit()
    obj.tree = write(files)
    obj.author = obj.committer = AUTHOR
    obj.author_time = obj.commit_time = 1_700_000_000
    obj.author_timezone = obj.commit_timezone = 0
    obj.message = message.encode()
    obj.parents = [parent.encode()] if parent else []
    repo.object_store.add_object(obj)
    for ref in refs:
        repo.refs[ref.encode()] = obj.id
    return obj.id.decode()


def annotated_tag(repo: Repo, name: str, sha: str) -> None:
    """Create an annotated tag, which is an object of its own."""
    tag = Tag()
    tag.name = name.encode()
    tag.object = (Commit, sha.encode())
    tag.tagger = AUTHOR
    tag.tag_time = 1_700_000_000
    tag.tag_timezone = 0
    tag.message = b"Test"
    repo.object_store.add_object(tag)
    repo.refs[f"refs/tags/{name}".encode()] = tag.id


@pytest.fixture
def git_server(tmp_path: Path, socket_enabled: None) -> Generator[GitServer]:
    """Serve Git repositories over HTTP."""
    backend = DictBackend({})
    git_app = HTTPGitApplication(backend)
    expected = "Basic " + base64.b64encode(f"git:{TOKEN}".encode()).decode()

    def app(environ: dict, start_response: Callable) -> object:
        if (
            environ["PATH_INFO"].startswith("/private-")
            and environ.get("HTTP_AUTHORIZATION") != expected
        ):
            start_response(
                "401 Unauthorized", [("WWW-Authenticate", 'Basic realm="."')]
            )
            return [b""]
        if environ["PATH_INFO"].startswith("/forbidden"):
            start_response("403 Forbidden", [])
            return [b""]
        return git_app(environ, start_response)

    server = make_server(
        "127.0.0.1",
        0,
        app,
        handler_class=WSGIRequestHandlerLogger,
        server_class=WSGIServerLogger,
    )
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    yield GitServer(f"http://127.0.0.1:{server.server_port}", tmp_path, backend)
    server.shutdown()
    thread.join()
    server.server_close()
    for repo in backend.repos.values():
        repo.close()
