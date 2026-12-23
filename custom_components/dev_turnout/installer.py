"""Install an integration from its clone into custom_components.

Everything here blocks: call it from an executor job.
"""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path

from .const import DOMAIN
from .git import GitError, GitRemote, Integration, RemoteRefs, tidy_clone

CLONES = ".git_repos"
CUSTOM_COMPONENTS = "custom_components"
# Below custom_components, so that a rename never crosses a file system. Home
# Assistant ignores both, because they have no manifest.json of their own.
BACKUPS = ".backup"
STAGING = ".staging"


class OwnIntegration(GitError):
    """Dev Turnout for Git must never overwrite itself."""

    key = "own_integration"


class DomainChanged(GitError):
    """The commit has another integration at the path than the entry manages."""

    key = "domain_changed"


@dataclass(frozen=True, slots=True)
class Installed:
    """The result of an installation."""

    sha: str
    integration: Integration
    refs: RemoteRefs


def clone_path(config_dir: str, domain: str) -> Path:
    """Return the place of the clone."""
    return Path(config_dir, CLONES, domain)


def is_installed(config_dir: str, domain: str) -> bool:
    """Return whether custom_components has a folder for the domain."""
    return Path(config_dir, CUSTOM_COMPONENTS, domain).is_dir()


def install(
    config_dir: str,
    remote: GitRemote,
    ref: str,
    path: str,
    domain: str,
    installed: str | None = None,
) -> Installed:
    """Install the current state of a ref and keep the replaced folder.

    The folder in custom_components is only touched after everything was
    fetched, checked and written. `installed` is the commit it has so far.
    """
    if domain == DOMAIN:
        raise OwnIntegration

    components = Path(config_dir, CUSTOM_COMPONENTS)
    staged = components / STAGING / domain
    staged.parent.mkdir(parents=True, exist_ok=True)
    _remove(staged)
    try:
        sha, integration, refs = remote.export(
            clone_path(config_dir, domain), ref, path, staged, installed
        )
        if integration.domain != domain:
            raise DomainChanged
        _swap(staged, components / domain, components / BACKUPS / domain)
    finally:
        _remove(staged)
    return Installed(sha, integration, refs)


def uninstall(config_dir: str, domain: str) -> bool:
    """Move the integration to the backup; return whether there was one."""
    if domain == DOMAIN:
        raise OwnIntegration
    components = Path(config_dir, CUSTOM_COMPONENTS)
    if not os.path.lexists(components / domain):
        return False
    _swap(None, components / domain, components / BACKUPS / domain)
    return True


def delete_clone(config_dir: str, domain: str) -> None:
    """Delete the clone."""
    _remove(clone_path(config_dir, domain))


def tidy(config_dir: str, domain: str) -> bool:
    """Drop useless commits from the clone; return whether there were any."""
    return tidy_clone(clone_path(config_dir, domain))


def _swap(staged: Path | None, target: Path, backup: Path) -> None:
    """Move target to backup and staged, if any, to target, or change nothing.

    A folder cannot replace another one in a single step, so the target is
    missing between two renames.
    """
    if not os.path.lexists(target):
        if staged:
            staged.rename(target)
        return

    backup.parent.mkdir(exist_ok=True)
    previous = backup.with_name(f"{backup.name}.old")
    _remove(previous)
    if os.path.lexists(backup):
        backup.rename(previous)
    try:
        target.rename(backup)
        try:
            if staged:
                staged.rename(target)
        except OSError:
            backup.rename(target)
            raise
    except OSError:
        if os.path.lexists(previous):
            previous.rename(backup)
        raise

    # The target may be a symlink to a working copy. Only the link was moved;
    # a relative one has to be adjusted to its new place.
    if backup.is_symlink() and not (link := backup.readlink()).is_absolute():
        backup.unlink()
        backup.symlink_to(os.path.normpath(target.parent.resolve() / link))
    _remove(previous)


def _remove(path: Path) -> None:
    """Delete a folder, or only the link if it is a symlink."""
    if path.is_symlink():
        path.unlink()
    elif path.exists():
        shutil.rmtree(path)
