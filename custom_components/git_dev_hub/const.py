"""Constants for Git Dev Hub."""

from __future__ import annotations

DOMAIN = "git_dev_hub"

# Keys of the config entry data; the token uses CONF_TOKEN from Home Assistant.
CONF_REF = "ref"
CONF_DOMAIN = "domain"
# SHA of the installed commit; missing until the first installation succeeded.
CONF_INSTALLED_SHA = "installed_sha"
