# Dev Turnout for Git

Developer tool for Home Assistant: install and quickly switch between any branch, tag or commit of your own custom integrations, straight from any Git repository. No terminal needed.

It speaks only the Git protocol and uses no host API, so Gogs, Gitea, Forgejo, GitLab, GitHub and plain Git servers are all treated the same.

> **Status: early release.** Installing, switching, updating and removing work. Private repositories with an access token are covered by automated tests only, not yet tried against a real server.

## Installation

Requires Home Assistant 2026.10 or newer. Dev Turnout for Git is not in the catalog of the Marketplace, so add it as a custom repository:

- **Home Assistant 2026.11 or newer:** open **Settings > Marketplace** and choose **Add from link**.
- **Home Assistant 2026.10 with HACS:** open the menu with the three dots in HACS, choose **Custom repositories** and select the type **Integration**.

Enter `https://github.com/Nix3c3r/ha-dev-turnout`, install it and restart Home Assistant if it asks for it.

## Setup

Add the integration “Dev Turnout for Git” once. It asks for nothing. Everything else happens in the panel **Dev Turnout** in the sidebar, which only administrators can open.

## Adding a repository

1. **Repository:** the HTTP or HTTPS address, and an access token if the repository is private. SSH is planned.
2. **State:** a branch, a tag or the full SHA of a commit. The path is optional: when it is empty, Dev Turnout for Git searches `custom_components`.
3. **Integration:** only asked when the repository contains several.

Each integration can come from one repository only, and Dev Turnout for Git never manages itself. The token is stored in the Home Assistant config entry only, and the panel never gets it back.

## Installing

Adding a repository installs the chosen state:

1. The repository is cloned to `/config/.git_repos/<domain>`, with all branches and tags. The clone never contains the token.
2. The `manifest.json` is checked, and the files are written to a staging folder.
3. The new folder takes the place of `/config/custom_components/<domain>`. **An existing folder or symlink is replaced**; it is moved to `/config/custom_components/.backup/<domain>`, which holds one backup per integration.
4. A repair issue asks for the restart that Home Assistant needs to load the new files, and can start it.

Commits of branches that were deleted or force-pushed on the server are dropped from the clone after the next installation, in the background. The installed commit and the one before it are kept, even if no branch or tag contains them any more.

If any step fails, the installed integration stays as it was. Nothing is ever installed on its own, also not after a restart.

Integrations that contain symlinks or submodules are not supported. Files in Git LFS are installed as pointers.

## Switching and updating

The panel lists all repositories. Choose another branch or tag, or enter the SHA of a commit, and confirm with “Install”. “Cancel” returns to the installed state. For a branch, the panel shows the new commits and offers to install them. A tag or a single commit gets no updates, even if the tag is moved.

The panel asks the servers when it is opened. In the background they are asked every 15 minutes, for the only device of the integration. It has two entities for all repositories together.

**Repository updates** appears with the other updates in the settings when a branch has new commits, and lists them. Installing it updates all of these repositories, one after the other. If one fails, the others are updated anyway and the error names it. To update a single repository, use the panel.

The sensor counts the **repositories with new commits**, for notifications and automations. Its attribute `repositories` lists them with `domain`, `name`, `branch`, `installed` and `latest`; `failed` lists those whose server did not answer. The action `homeassistant.update_entity` asks right away, for example after a push.

## Removing

“Remove…” takes the repository off the list. The files stay in place unless you choose to delete them as well:

- **The clone** in `/config/.git_repos/<domain>`. The server is never changed.
- **The installed integration.** Its folder moves to `/config/custom_components/.backup/<domain>` and replaces the previous backup there. A repair issue asks for a restart if Home Assistant has loaded it. If the integration is still set up, delete it under **Devices & services** first; the panel warns about that.

When Dev Turnout for Git itself is removed, all clones and installed integrations stay.

## Planned

- Recent commits in the list of states, and a button to go back to the previous state

## Development

Requires [uv](https://docs.astral.sh/uv/).

```bash
uv sync
scripts/check.sh
```

`scripts/check.sh` runs ruff and the tests. `scripts/check.sh --fix` also fixes lint findings and formatting.

## License

[MIT](LICENSE)
