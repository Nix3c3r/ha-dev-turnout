# Dev Turnout for Git

Developer tool for Home Assistant: install and quickly switch between any branch, tag or commit of your own custom integrations, straight from any Git repository. No terminal needed.

It speaks only the Git protocol and uses no host API, so Gogs, Gitea, Forgejo, GitLab, GitHub and plain Git servers are all treated the same.

> **Status: early development.** Adding a repository and installing the chosen state work. Switching, updating and removing are not implemented yet.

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

Removing an entry currently leaves the clone and the installed integration in place.

## Planned

- A `select` entity for the state and an `update` entity for new commits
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
