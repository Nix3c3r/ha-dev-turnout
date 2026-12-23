# Git Dev Hub

Developer tool for Home Assistant: install and quickly switch between any branch, tag or commit of your own custom integrations, straight from any Git repository. No terminal needed.

It speaks only the Git protocol and uses no host API, so Gogs, Gitea, Forgejo, GitLab, GitHub and plain Git servers are all treated the same.

> **Status: early development.** The setup dialog works. Installing, switching and removing are not implemented yet.

## Setup dialog

1. **Repository:** the HTTP or HTTPS address, and an access token if the repository is private. SSH is planned.
2. **State:** a branch, a tag or the full SHA of a commit. The path is optional: when it is empty, Git Dev Hub searches `custom_components`.
3. **Integration:** only asked when the repository contains several.

Each integration can be managed by one entry only, and Git Dev Hub never manages itself. The token is stored in the Home Assistant config entry only.

## Planned

- Keep a clone in `/config/.git_repos` and install to `custom_components`, with a backup and an atomic swap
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
