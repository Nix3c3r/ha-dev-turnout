# Dev Turnout for Git

Developer tool for Home Assistant: install and quickly switch between any branch, tag or commit of your own custom integrations, straight from any Git repository. No terminal needed.

It speaks only the Git protocol and uses no host API, so Gogs, Gitea, Forgejo, GitLab, GitHub and plain Git servers are all treated the same.

> **Status: early development.** Installing, switching and updating work. Removing is not implemented yet.

## Setup dialog

1. **Repository:** the HTTP or HTTPS address, and an access token if the repository is private. SSH is planned.
2. **State:** a branch, a tag or the full SHA of a commit. The path is optional: when it is empty, Dev Turnout for Git searches `custom_components`.
3. **Integration:** only asked when the repository contains several.

Each integration can be managed by one entry only, and Dev Turnout for Git never manages itself. The token is stored in the Home Assistant config entry only.

## Installing

Adding a repository installs the chosen state:

1. The repository is cloned to `/config/.git_repos/<domain>`, with all branches and tags. The clone never contains the token.
2. The `manifest.json` is checked, and the files are written to a staging folder.
3. The new folder takes the place of `/config/custom_components/<domain>`. **An existing folder or symlink is replaced**; it is moved to `/config/custom_components/.backup/<domain>`, which holds one backup per integration.
4. A repair issue asks for the restart that Home Assistant needs to load the new files, and can start it.

If any step fails, the installed integration stays as it was. Restarting Home Assistant does not install newer commits of a branch.

Integrations that contain symlinks or submodules are not supported. Files in Git LFS are installed as pointers.

## Switching and updating

Each managed integration is a device with two entities:

- **State** (`select`) lists all branches and tags. Selecting one installs it at once, in the same way as above.
- **Commit** (`update`) compares the installed commit with the newest one of the chosen branch and lists the new commits. A tag or a single commit gets no updates, even if the tag is moved.

The server is asked every 15 minutes. To look for new commits right away, for example after a push, call the action `homeassistant.update_entity` for one of the two entities.

The files are replaced at once, but Home Assistant runs the new code only after a restart.

## Removing

Removing an entry currently leaves the clone and the installed integration in place.

## Planned

- Single commits in the list of states, and a button to go back to the previous state
- Remove the clone, or the clone and the installed integration

## Development

Requires [uv](https://docs.astral.sh/uv/).

```bash
uv sync
scripts/check.sh
```

`scripts/check.sh` runs ruff and the tests. `scripts/check.sh --fix` also fixes lint findings and formatting.

## License

[MIT](LICENSE)
