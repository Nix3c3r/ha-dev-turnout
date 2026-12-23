"""Read remote Git repositories with dulwich, over the plain Git protocol.

Everything here blocks: call it from an executor job. No host API is used, so
every Git server works the same way.
"""

from __future__ import annotations

import json
import re
import stat
import tempfile
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from dulwich.client import HttpGitClient, HTTPUnauthorized
from dulwich.errors import GitProtocolError, NotGitRepository
from dulwich.object_store import peel_sha, tree_lookup_path
from dulwich.objects import Blob, Commit, Tree
from dulwich.repo import Repo
from homeassistant.core import valid_domain
from urllib3.exceptions import HTTPError

TIMEOUT = 30

# Git servers that accept a token as the password ignore the user name, but it
# must not be empty. The token is not sent as the user name, because proxies
# write user names to their access logs.
TOKEN_USERNAME = "git"

BRANCH_PREFIX = "refs/heads/"
TAG_PREFIX = "refs/tags/"
ROOT_PATH = "."

_FULL_SHA = re.compile(r"[0-9a-f]{40}")
_AUTH_STATUS = re.compile(r"unexpected http resp 40[13]\b")


class GitError(Exception):
    """Base error; `key` is the matching error in the translations."""

    key = "unknown"


class InvalidUrl(GitError):
    """The URL is not an HTTP(S) URL of a repository."""

    key = "invalid_url"


class CredentialsInUrl(GitError):
    """The URL contains a user name or a password."""

    key = "credentials_in_url"


class CannotConnect(GitError):
    """The server cannot be reached or does not answer as a Git server."""

    key = "cannot_connect"


class InvalidAuth(GitError):
    """The server asks for a token or rejects the given one."""

    key = "invalid_auth"


class RepositoryNotFound(GitError):
    """There is no Git repository at the URL."""

    key = "repository_not_found"


class EmptyRepository(GitError):
    """The repository has no branches and no tags."""

    key = "empty_repository"


class InvalidRef(GitError):
    """The ref is no branch, tag or full commit SHA."""

    key = "invalid_ref"


class CommitNotFound(GitError):
    """The server does not hand out the commit."""

    key = "commit_not_found"


class InvalidPath(GitError):
    """The path leaves the repository or is malformed."""

    key = "invalid_path"


class IntegrationNotFound(GitError):
    """There is no manifest.json at the path or in custom_components."""

    key = "integration_not_found"


class InvalidManifest(GitError):
    """The manifest.json is not one of a loadable custom integration."""

    key = "invalid_manifest"


@dataclass(frozen=True, slots=True)
class RemoteRefs:
    """Branches and tags of a remote repository, full ref names to SHAs."""

    refs: dict[str, str]
    default: str | None


@dataclass(frozen=True, slots=True)
class Integration:
    """A custom integration found in a repository."""

    domain: str
    name: str
    version: str
    path: str


@dataclass(frozen=True, slots=True)
class GitRemote:
    """A remote repository."""

    url: str
    token: str | None = field(default=None, repr=False)

    def list_refs(self) -> RemoteRefs:
        """Return the branches and tags, like `git ls-remote`."""
        try:
            result = self._client().get_refs(self._path)
        except Exception as err:
            raise _translate(err) from err

        refs = {
            name.decode(errors="replace"): sha.decode()
            for name, sha in result.refs.items()
            # An empty repository reports a HEAD without a SHA.
            if sha is not None
            and name.startswith((BRANCH_PREFIX.encode(), TAG_PREFIX.encode()))
            and not name.endswith(b"^{}")
        }
        if not refs:
            raise EmptyRepository
        default = result.symrefs.get(b"HEAD", b"").decode(errors="replace")
        return RemoteRefs(refs=refs, default=default if default in refs else None)

    def find_integrations(self, sha: str, path: str | None = None) -> list[Integration]:
        """Return the integrations in a commit, or only the one at `path`.

        Fetches the single commit into a temporary directory, without history.
        """
        want = sha.encode()
        with (
            tempfile.TemporaryDirectory(prefix="git_dev_hub_") as directory,
            Repo.init_bare(directory) as repo,
        ):
            try:
                self._client().fetch(
                    self._path,
                    repo,
                    determine_wants=lambda refs, depth=None: [want],
                    depth=1,
                )
            except Exception as err:
                translated = _translate(err)
                # Servers refuse an unknown commit in different ways: with an
                # error message, a status 500 or by closing the connection.
                # Network failures come from urllib3 and stay what they are.
                if (
                    isinstance(translated, CannotConnect)
                    and isinstance(err, GitProtocolError)
                    and not isinstance(err.__cause__, HTTPError)
                ):
                    translated = CommitNotFound()
                raise translated from err

            if want not in repo.object_store:
                raise CommitNotFound
            _, commit = peel_sha(repo.object_store, want)
            if not isinstance(commit, Commit):
                raise CommitNotFound
            tree = _RepoTree(repo, commit.tree)
            if path is not None:
                return [tree.read_integration(path)]
            return tree.detect_integrations()

    @property
    def _path(self) -> str:
        return urlsplit(self.url).path

    def _client(self) -> HttpGitClient:
        return HttpGitClient(
            self.url,
            username=TOKEN_USERNAME if self.token else None,
            password=self.token,
            timeout=TIMEOUT,
            quiet=True,
        )


class _RepoTree:
    """The files of one commit."""

    def __init__(self, repo: Repo, tree_sha: bytes) -> None:
        self._store = repo.object_store
        self._root = tree_sha

    def _lookup(self, path: str) -> Blob | Tree | None:
        """Return the file or directory at a path, None if there is none."""
        if path == ROOT_PATH:
            return self._store[self._root]
        try:
            mode, sha = tree_lookup_path(
                self._store.__getitem__, self._root, path.encode()
            )
        except KeyError, NotADirectoryError, ValueError:
            return None
        # Skips symlinks and submodules.
        if not (stat.S_ISDIR(mode) or stat.S_ISREG(mode)):
            return None
        return self._store[sha]

    def detect_integrations(self) -> list[Integration]:
        """Return all valid integrations in custom_components."""
        parent = self._lookup("custom_components")
        if not isinstance(parent, Tree):
            raise IntegrationNotFound

        found: list[Integration] = []
        invalid: InvalidManifest | None = None
        for entry in parent.items():
            if not stat.S_ISDIR(entry.mode):
                continue
            folder = entry.path.decode(errors="replace")
            try:
                found.append(self.read_integration(f"custom_components/{folder}"))
            except IntegrationNotFound:
                continue
            except InvalidManifest as err:
                invalid = err
        if not found:
            raise invalid or IntegrationNotFound
        return found

    def read_integration(self, path: str) -> Integration:
        """Read and check the manifest.json in a directory."""
        blob = self._lookup(
            "manifest.json" if path == ROOT_PATH else f"{path}/manifest.json"
        )
        if not isinstance(blob, Blob):
            raise IntegrationNotFound
        try:
            manifest = json.loads(blob.data)
        except ValueError as err:
            raise InvalidManifest from err
        if not isinstance(manifest, dict):
            raise InvalidManifest

        domain, name, version = (
            manifest.get(key) for key in ("domain", "name", "version")
        )
        # Home Assistant does not load a custom integration without a version.
        if not all(isinstance(v, str) and v for v in (domain, name, version)):
            raise InvalidManifest
        # The domain becomes a directory name, so it must be a plain identifier.
        if not valid_domain(domain):
            raise InvalidManifest
        if path != ROOT_PATH and path.rsplit("/", 1)[-1] != domain:
            raise InvalidManifest
        return Integration(domain=domain, name=name, version=version, path=path)


def normalize_url(url: str) -> str:
    """Return the URL without surrounding spaces and slashes, or raise."""
    url = url.strip().rstrip("/")
    try:
        parts = urlsplit(url)
        _ = parts.port  # raises ValueError for an invalid port
    except ValueError as err:
        raise InvalidUrl from err
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise InvalidUrl
    if parts.username is not None or parts.password is not None:
        raise CredentialsInUrl
    if not parts.path.strip("/") or parts.query or parts.fragment:
        raise InvalidUrl
    return url


def normalize_path(path: str) -> str | None:
    """Return the path relative to the repository root, None if it is empty."""
    path = path.strip()
    if not path:
        return None
    if path in (ROOT_PATH, "./", "/"):
        return ROOT_PATH
    parts = path.removeprefix("./").strip("/").split("/")
    if "\\" in path or any(part in ("", ".", "..") for part in parts):
        raise InvalidPath
    return "/".join(parts)


def resolve_ref(ref: str, remote: RemoteRefs) -> tuple[str, str]:
    """Return the stored form of a ref and the SHA it points to.

    Accepts full ref names, short branch and tag names, and full commit SHAs.
    A branch wins over a tag of the same name.
    """
    ref = ref.strip()
    for name in (ref, f"{BRANCH_PREFIX}{ref}", f"{TAG_PREFIX}{ref}"):
        if name in remote.refs:
            return name, remote.refs[name]
    if _FULL_SHA.fullmatch(sha := ref.lower()):
        return sha, sha
    raise InvalidRef


def _translate(err: Exception) -> Exception:
    """Turn an error of dulwich or urllib3 into one of this module."""
    if isinstance(err, HTTPUnauthorized) or _AUTH_STATUS.search(str(err)):
        return InvalidAuth()
    if isinstance(err, NotGitRepository):
        return RepositoryNotFound()
    if isinstance(err, GitProtocolError | HTTPError | OSError):
        return CannotConnect()
    return err
