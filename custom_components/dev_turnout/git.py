"""Read remote Git repositories with dulwich, over the plain Git protocol.

Everything here blocks: call it from an executor job. No host API is used, so
every Git server works the same way.
"""

from __future__ import annotations

import errno
import json
import os
import re
import shutil
import stat
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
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

# Refs of the clone that the remote does not have. The first keep the installed
# commit, which a branch may lose on the server. The others mark commits that
# may be useless by now, until the clone is tidied.
_KEEP_PREFIX = b"refs/dev_turnout/keep/"
_STALE_PREFIX = b"refs/dev_turnout/stale/"

# How many commits an update lists at most.
MAX_CHANGES = 20

_FULL_SHA = re.compile(r"[0-9a-f]{40}")
# A full or read-only disk is no connection problem.
_DISK_ERRORS = {errno.ENOSPC, errno.EDQUOT, errno.EROFS, errno.EACCES, errno.EPERM}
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


class UnsupportedFile(GitError):
    """The integration contains a symlink, a submodule or an unsafe name."""

    key = "unsupported_file"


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
        with (
            tempfile.TemporaryDirectory(prefix="dev_turnout_") as directory,
            Repo.init_bare(directory) as repo,
        ):
            self._fetch(repo, [sha.encode()], depth=1)
            _, tree = _open_commit(repo, sha)
            if path is not None:
                return [tree.read_integration(path)]
            return tree.detect_integrations()

    def export(
        self,
        clone: Path,
        ref: str,
        path: str,
        target: Path,
        installed: str | None = None,
    ) -> tuple[str, Integration, RemoteRefs]:
        """Update the clone and write the integration at `path` to `target`.

        Returns the SHA of the commit, the integration and the refs of the
        remote. The target must not exist; after an error it may be incomplete.
        The clone also keeps the commit that is installed so far.
        """
        remote = self.list_refs()
        _, sha = resolve_ref(ref, remote)
        with _open_clone(clone) as repo:
            missing = {s.encode() for s in remote.refs.values()}
            missing = {s for s in missing if s not in repo.object_store}
            if missing:
                self._fetch(repo, sorted(missing))
            # A commit that no branch or tag contains has to be asked for.
            if sha.encode() not in repo.object_store:
                self._fetch(repo, [sha.encode()])
            _mirror_refs(repo, remote, {sha, installed} - {None})

            commit, tree = _open_commit(repo, sha)
            integration = tree.read_integration(path)
            tree.export(path, target)
            return commit, integration, remote

    def list_changes(self, clone: Path, old: str, new: str) -> list[tuple[str, str]]:
        """Return SHA and subject of the commits in `new` but not in `old`.

        Newest first, and one more than MAX_CHANGES if there are more.
        """
        with _open_clone(clone) as repo:
            if new.encode() not in repo.object_store:
                self._fetch(repo, [new.encode()])
                # No branch of the clone has it until it is installed.
                repo.refs[_STALE_PREFIX + new.encode()] = new.encode()
            # A clone that was made anew may lack a commit no branch contains.
            known = [old.encode()] if old.encode() in repo.object_store else []
            return [
                (
                    entry.commit.id.decode(),
                    entry.commit.message.decode(errors="replace")
                    .strip()
                    .partition("\n")[0],
                )
                for entry in repo.get_walker(
                    include=[new.encode()], exclude=known, max_entries=MAX_CHANGES + 1
                )
            ]

    def _fetch(
        self, repo: Repo, wants: Sequence[bytes], depth: int | None = None
    ) -> None:
        """Fetch objects. Nothing about the remote is written to the config."""
        try:
            self._client().fetch(
                self._path,
                repo,
                determine_wants=lambda refs, depth=None: list(wants),
                depth=depth,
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


def _open_clone(path: Path) -> Repo:
    """Open the bare clone; create it if it is missing or was left unfinished."""
    try:
        return Repo(str(path))
    except NotGitRepository:
        if path.exists():
            shutil.rmtree(path)
    path.mkdir(parents=True)
    return Repo.init_bare(str(path))


def _mirror_refs(repo: Repo, remote: RemoteRefs, keep: set[str]) -> None:
    """Make the branches and tags of the clone equal to those of the remote.

    Commits they no longer point to are marked for `tidy_clone`.
    """
    wanted = {name.encode(): sha.encode() for name, sha in remote.refs.items()}
    for sha in keep:
        if sha.encode() in repo.object_store:
            wanted[_KEEP_PREFIX + sha.encode()] = sha.encode()
    old = {sha for name, sha in repo.get_refs().items() if name.startswith(b"refs/")}
    for sha in old - set(wanted.values()):
        wanted[_STALE_PREFIX + sha] = sha
    # Delete first: a removed branch `a` would block a new branch `a/b`.
    for name in repo.refs.allkeys():
        if name.startswith(b"refs/") and name not in wanted:
            repo.refs.remove_if_equals(name, None)
    for name, sha in wanted.items():
        repo.refs.set_if_equals(name, None, sha)


def tidy_clone(clone: Path) -> bool:
    """Drop the commits that no branch or tag and no installation needs.

    Returns whether there were any. The clone is then written anew next to the
    old one and takes its place. An interruption at worst leaves no clone, and
    the next installation makes one.
    """
    if not clone.is_dir():
        return False
    work = clone.parent / ".tidy" / clone.name
    if work.exists():
        shutil.rmtree(work)
    with Repo(str(clone)) as repo:
        refs = {n: sha for n, sha in repo.get_refs().items() if n.startswith(b"refs/")}
        stale = {name for name in refs if name.startswith(_STALE_PREFIX)}
        if not stale:
            return False
        needed = {name: sha for name, sha in refs.items() if name not in stale}
        # Most branches only moved on, so their old commits are still needed.
        lost = repo.get_walker(
            include=[peel_sha(repo.object_store, refs[name])[1].id for name in stale],
            # The walker would exclude only an annotated tag, not its commit.
            exclude=[peel_sha(repo.object_store, s)[1].id for s in needed.values()],
            max_entries=1,
        )
        if next(iter(lost), None) is None:
            for name in stale:
                repo.refs.remove_if_equals(name, None)
            return False

        try:
            fresh = work / "new"
            fresh.mkdir(parents=True)
            with Repo.init_bare(str(fresh)) as target:
                # Copies object by object; a repack would load all into memory.
                repo.fetch(target, lambda refs, depth=None: list(set(needed.values())))
                for name, sha in needed.items():
                    target.refs[name] = sha
            clone.rename(work / "old")
            fresh.rename(clone)
        finally:
            shutil.rmtree(work, ignore_errors=True)
    return True


def _open_commit(repo: Repo, sha: str) -> tuple[str, _RepoTree]:
    """Return the SHA and the files of a commit, also for an annotated tag."""
    if sha.encode() not in repo.object_store:
        raise CommitNotFound
    _, commit = peel_sha(repo.object_store, sha.encode())
    if not isinstance(commit, Commit):
        raise CommitNotFound
    return commit.id.decode(), _RepoTree(repo, commit.tree)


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

    def export(self, path: str, target: Path) -> None:
        """Write the files below a directory to a new directory."""
        tree = self._lookup(path)
        if not isinstance(tree, Tree):
            raise IntegrationNotFound
        self._write(tree, target)

    def _write(self, tree: Tree, target: Path) -> None:
        target.mkdir()
        for entry in tree.items():
            name = os.fsdecode(entry.path)
            # Git does not create such names, but a server could send them.
            if name in ("", ".", "..") or "/" in name or "\0" in name:
                raise UnsupportedFile
            if stat.S_ISDIR(entry.mode):
                self._write(self._store[entry.sha], target / name)
            elif stat.S_ISREG(entry.mode):
                # Mode x never follows or overwrites anything that exists.
                with (target / name).open("xb") as file:
                    file.write(self._store[entry.sha].data)
                if entry.mode & stat.S_IXUSR:
                    (target / name).chmod(0o755)
            else:
                raise UnsupportedFile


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


def ref_label(ref: str) -> str:
    """Return the text to show for a ref, such as `branch: main`."""
    if ref.startswith(BRANCH_PREFIX):
        return f"branch: {ref.removeprefix(BRANCH_PREFIX)}"
    if ref.startswith(TAG_PREFIX):
        return f"tag: {ref.removeprefix(TAG_PREFIX)}"
    return f"commit: {ref[:7]}"


def sort_refs(remote: RemoteRefs) -> list[str]:
    """List the default branch, the other branches, then the tags.

    Git does not send dates with the refs, so tags are sorted by the numbers in
    their names, highest first.
    """
    branches = [ref for ref in remote.refs if ref.startswith(BRANCH_PREFIX)]
    tags = [ref for ref in remote.refs if ref.startswith(TAG_PREFIX)]
    return sorted(branches, key=lambda ref: (ref != remote.default, ref)) + sorted(
        tags, key=_natural_key, reverse=True
    )


def _natural_key(ref: str) -> list[tuple[int, int, str]]:
    """Sort key that puts v0.10.0 after v0.9.0."""
    return [
        (1, int(part), "") if part.isdecimal() else (0, 0, part)
        for part in re.split(r"(\d+)", ref)
    ]


def _translate(err: Exception) -> Exception:
    """Turn an error of dulwich or urllib3 into one of this module."""
    if isinstance(err, HTTPUnauthorized) or _AUTH_STATUS.search(str(err)):
        return InvalidAuth()
    if isinstance(err, NotGitRepository):
        return RepositoryNotFound()
    if isinstance(err, OSError) and err.errno in _DISK_ERRORS:
        return err
    if isinstance(err, GitProtocolError | HTTPError | OSError):
        return CannotConnect()
    return err
