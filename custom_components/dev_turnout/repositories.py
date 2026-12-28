"""The managed repositories: add, check, install and remove them."""

from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from collections.abc import Generator
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any

from homeassistant.const import CONF_PATH, CONF_TOKEN, CONF_URL
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import issue_registry as ir
from homeassistant.util.hass_dict import HassKey

from .const import (
    CONF_INSTALLED_SHA,
    CONF_NAME,
    CONF_REF,
    CONF_REPOSITORIES,
    DOMAIN,
)
from .git import (
    BRANCH_PREFIX,
    MAX_CHANGES,
    TAG_PREFIX,
    GitError,
    GitRemote,
    RemoteRefs,
    normalize_path,
    normalize_url,
    resolve_ref,
    sort_refs,
)
from .installer import (
    Installed,
    OwnIntegration,
    clone_path,
    delete_clone,
    install,
    is_installed,
    tidy,
    uninstall,
)

if TYPE_CHECKING:
    from .coordinator import DevTurnoutConfigEntry

_LOGGER = logging.getLogger(__name__)

# The clone and the staging folder of a domain allow one writer only.
_LOCKS: HassKey[defaultdict[str, asyncio.Lock]] = HassKey(f"{DOMAIN}_locks")


async def async_list(hass: HomeAssistant) -> list[dict[str, Any]]:
    """Return all repositories without asking their servers."""
    repositories = _entry(hass).data[CONF_REPOSITORIES]
    config_dir = hass.config.config_dir
    present = await hass.async_add_executor_job(
        lambda: {domain for domain in repositories if is_installed(config_dir, domain)}
    )
    return [
        {
            "domain": domain,
            "name": data[CONF_NAME],
            "url": data[CONF_URL],
            "path": data[CONF_PATH],
            "ref": data[CONF_REF],
            # Never the token itself.
            "has_token": CONF_TOKEN in data,
            # None if the files are missing.
            "installed_sha": (
                data.get(CONF_INSTALLED_SHA) if domain in present else None
            ),
            # Whether removing the files breaks something that is set up.
            "in_use": bool(hass.config_entries.async_entries(domain)),
        }
        for domain, data in sorted(
            repositories.items(), key=lambda item: item[1][CONF_NAME].casefold()
        )
    ]


async def async_read_refs(
    hass: HomeAssistant, url: str, token: str | None
) -> dict[str, Any]:
    """Return the branches and tags of a repository that is not added yet."""
    with _translated_errors():
        remote = GitRemote(normalize_url(url), token)
        refs = await hass.async_add_executor_job(remote.list_refs)
    return {"refs": sort_refs(refs), "default": refs.default}


async def async_add(
    hass: HomeAssistant, url: str, token: str | None, ref: str, path: str
) -> list[dict[str, str]]:
    """Install the integration at a path and manage it from now on.

    An empty path searches for it. If there are several, nothing is installed
    and they are returned, so that the user can choose the path of one.
    """
    with _translated_errors():
        remote = GitRemote(normalize_url(url), token)
        wanted = normalize_path(path)
        refs = await hass.async_add_executor_job(remote.list_refs)
        ref, sha = resolve_ref(ref, refs)
        found = await hass.async_add_executor_job(remote.find_integrations, sha, wanted)
        # Dev Turnout for Git must never overwrite itself.
        found = [i for i in found if i.domain != DOMAIN]
        if not found:
            raise OwnIntegration
    if len(found) > 1:
        return [{"path": i.path, "name": i.name, "domain": i.domain} for i in found]

    (integration,) = found
    domain = integration.domain
    async with _lock(hass, domain):
        # Two repositories must not manage the same folder.
        if domain in _entry(hass).data[CONF_REPOSITORIES]:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="already_configured"
            )
        installed = await _async_install(hass, remote, ref, integration.path, domain)
        data = {
            CONF_NAME: integration.name,
            CONF_URL: remote.url,
            CONF_REF: ref,
            CONF_PATH: integration.path,
            CONF_INSTALLED_SHA: installed.sha,
        }
        if token:
            data[CONF_TOKEN] = token
        _async_store(hass, domain, data)
    return []


async def async_check(hass: HomeAssistant, domain: str) -> dict[str, Any]:
    """Ask the server for the branches and tags and for new commits.

    Only a branch gets updates; a tag or a commit stays as it was chosen.
    """
    async with _lock(hass, domain):
        data = _get(hass, domain)
        remote = _remote(data)
        installed = data.get(CONF_INSTALLED_SHA)
        changes: list[tuple[str, str]] = []
        with _translated_errors():
            refs = await hass.async_add_executor_job(remote.list_refs)
            latest = _async_learn(hass, domain, data, refs)
            if installed and latest and latest != installed:
                changes = await hass.async_add_executor_job(
                    remote.list_changes,
                    clone_path(hass.config.config_dir, domain),
                    installed,
                    latest,
                )
    return {
        "refs": sort_refs(refs),
        # None if the branch is gone. After a reset of the branch it differs
        # from the installed commit although there are no changes to list.
        "latest_sha": latest,
        "changes": [
            {"sha": sha, "subject": subject} for sha, subject in changes[:MAX_CHANGES]
        ],
        "more_changes": len(changes) > MAX_CHANGES,
    }


async def async_read_latest(hass: HomeAssistant, domain: str) -> None:
    """Ask the server for the newest commit only, without a download."""
    async with _lock(hass, domain):
        data = _get(hass, domain)
        with _translated_errors():
            refs = await hass.async_add_executor_job(_remote(data).list_refs)
        _async_learn(hass, domain, data, refs)


async def async_switch(hass: HomeAssistant, domain: str, ref: str) -> None:
    """Install the current state of a ref and choose it.

    After an error, both the installed files and the chosen ref are the old ones.
    """
    async with _lock(hass, domain):
        data = _get(hass, domain)
        remote = _remote(data)
        with _translated_errors():
            refs = await hass.async_add_executor_job(remote.list_refs)
            ref, _ = resolve_ref(ref, refs)
        installed = await _async_install(
            hass,
            remote,
            ref,
            data[CONF_PATH],
            domain,
            data.get(CONF_INSTALLED_SHA),
        )
        _async_store(
            hass, domain, {**data, CONF_REF: ref, CONF_INSTALLED_SHA: installed.sha}
        )


async def async_update(hass: HomeAssistant, domain: str) -> None:
    """Install the current state of the chosen ref."""
    await async_switch(hass, domain, _get(hass, domain)[CONF_REF])


async def async_remove(
    hass: HomeAssistant, domain: str, *, clone: bool, integration: bool
) -> None:
    """Stop managing a repository, and delete its files if asked to.

    The integration becomes the backup. After an error the repository is still
    in the list, so that the user can try again.
    """
    config_dir = hass.config.config_dir
    async with _lock(hass, domain):
        name = _get(hass, domain)[CONF_NAME]
        with _translated_errors():
            if integration and await hass.async_add_executor_job(
                uninstall, config_dir, domain
            ):
                _LOGGER.info("Removed %s", domain)
                _async_ask_restart_after_removal(hass, domain, name)
            if clone:
                await hass.async_add_executor_job(delete_clone, config_dir, domain)
        _async_store(hass, domain, None)


@callback
def _async_ask_restart_after_removal(
    hass: HomeAssistant, domain: str, name: str
) -> None:
    """Ask for a restart if Home Assistant still runs the removed code."""
    issue_id = f"restart_required_{domain}"
    if domain not in hass.config.components:
        # Installed, but never started.
        ir.async_delete_issue(hass, DOMAIN, issue_id)
        return
    ir.async_create_issue(
        hass,
        DOMAIN,
        issue_id,
        is_fixable=True,
        is_persistent=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key="restart_required_uninstall",
        translation_placeholders={"name": name},
    )


async def _async_install(
    hass: HomeAssistant,
    remote: GitRemote,
    ref: str,
    path: str,
    domain: str,
    previous: str | None = None,
) -> Installed:
    """Install a ref and ask for a restart; needs the lock."""
    with _translated_errors():
        installed = await hass.async_add_executor_job(
            install, hass.config.config_dir, remote, ref, path, domain, previous
        )
    _LOGGER.info("Installed %s from %s at %s", domain, ref, installed.sha)
    # The user does not wait for it. Not bound to the entry: unloading it would
    # release the lock while the job still runs.
    hass.async_create_background_task(
        _async_tidy(hass, domain), f"{DOMAIN} tidy {domain}"
    )
    # Not persistent, so the restart itself clears it.
    ir.async_create_issue(
        hass,
        DOMAIN,
        f"restart_required_{domain}",
        is_fixable=True,
        is_persistent=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key="restart_required_update" if previous else "restart_required",
        translation_placeholders={
            "name": installed.integration.name,
            "version": installed.integration.version,
            "state": _describe(ref, installed.sha),
        },
    )
    return installed


async def _async_tidy(hass: HomeAssistant, domain: str) -> None:
    """Drop useless commits from the clone. A failure harms nothing."""
    async with _lock(hass, domain):
        try:
            tidied = await hass.async_add_executor_job(
                tidy, hass.config.config_dir, domain
            )
        except Exception:
            _LOGGER.exception("Cannot tidy the clone of %s", domain)
            return
    if tidied:
        _LOGGER.debug("Removed useless commits from the clone of %s", domain)


def _entry(hass: HomeAssistant) -> DevTurnoutConfigEntry:
    """Return the config entry."""
    if entries := hass.config_entries.async_loaded_entries(DOMAIN):
        return entries[0]
    raise HomeAssistantError(translation_domain=DOMAIN, translation_key="not_loaded")


def _get(hass: HomeAssistant, domain: str) -> dict[str, Any]:
    """Return the data of a repository."""
    try:
        return _entry(hass).data[CONF_REPOSITORIES][domain]
    except KeyError as err:
        raise HomeAssistantError(
            translation_domain=DOMAIN, translation_key="not_managed"
        ) from err


@callback
def _async_store(hass: HomeAssistant, domain: str, data: dict[str, Any] | None) -> None:
    """Save the data of a repository, or forget it."""
    entry = _entry(hass)
    repositories = dict(entry.data[CONF_REPOSITORIES])
    if data is None:
        del repositories[domain]
    else:
        repositories[domain] = data
    hass.config_entries.async_update_entry(
        entry, data={CONF_REPOSITORIES: repositories}
    )
    if data is None:
        entry.runtime_data.async_forget(domain)
    else:
        # Just installed, so nothing newer is known.
        entry.runtime_data.async_set_latest(domain, data[CONF_INSTALLED_SHA])


@callback
def _async_learn(
    hass: HomeAssistant, domain: str, data: dict[str, Any], refs: RemoteRefs
) -> str | None:
    """Return the newest commit of the chosen ref and tell the sensor.

    None if the branch is gone. A tag or a commit has no newer one.
    """
    ref = data[CONF_REF]
    if ref.startswith(BRANCH_PREFIX):
        latest = refs.refs.get(ref)
    else:
        latest = data.get(CONF_INSTALLED_SHA)
    _entry(hass).runtime_data.async_set_latest(domain, latest)
    return latest


def _remote(data: dict[str, Any]) -> GitRemote:
    return GitRemote(data[CONF_URL], data.get(CONF_TOKEN))


def _lock(hass: HomeAssistant, domain: str) -> asyncio.Lock:
    return hass.data.setdefault(_LOCKS, defaultdict(asyncio.Lock))[domain]


@contextmanager
def _translated_errors() -> Generator[None]:
    """Raise expected errors with their message from the translations."""
    try:
        yield
    except GitError as err:
        raise HomeAssistantError(
            translation_domain=DOMAIN, translation_key=err.key
        ) from err
    except OSError as err:
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="install_failed",
            translation_placeholders={"error": str(err)},
        ) from err


def _describe(ref: str, sha: str) -> str:
    """Return a short text such as `main (a1b2c3d)`."""
    if ref == sha:
        return sha[:7]
    return f"{ref.removeprefix(BRANCH_PREFIX).removeprefix(TAG_PREFIX)} ({sha[:7]})"
