"""Constants for Dev Turnout for Git."""

from __future__ import annotations

DOMAIN = "dev_turnout"
NAME = "Dev Turnout for Git"

# The only key of the config entry data: the repositories by the domain of the
# integration they install.
CONF_REPOSITORIES = "repositories"

# Keys of a repository; the others are CONF_URL, CONF_PATH and CONF_TOKEN from
# Home Assistant.
CONF_NAME = "name"
CONF_REF = "ref"
# SHA of the installed commit. Entries from before the panel can lack it.
CONF_INSTALLED_SHA = "installed_sha"
