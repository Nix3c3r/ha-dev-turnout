"""The panel in the sidebar."""

from __future__ import annotations

import hashlib
from pathlib import Path

from homeassistant.components import frontend, panel_custom
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant, callback
from homeassistant.util.hass_dict import HassKey

from .const import DOMAIN

URL_PATH = "dev-turnout"
SCRIPT_URL = f"/{DOMAIN}/panel.js"
SCRIPT = Path(__file__).parent / "frontend" / "panel.js"

_MODULE_URL: HassKey[str] = HassKey(f"{DOMAIN}_module_url")


async def async_serve(hass: HomeAssistant) -> None:
    """Serve the script of the panel."""
    content = await hass.async_add_executor_job(SCRIPT.read_bytes)
    # Browsers cache the script, so a new one needs a new address.
    digest = hashlib.sha256(content).hexdigest()[:12]
    hass.data[_MODULE_URL] = f"{SCRIPT_URL}?v={digest}"
    await hass.http.async_register_static_paths(
        [StaticPathConfig(SCRIPT_URL, str(SCRIPT), cache_headers=True)]
    )


async def async_show(hass: HomeAssistant) -> None:
    """Add the panel to the sidebar, for administrators only."""
    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=URL_PATH,
        webcomponent_name="dev-turnout-panel",
        sidebar_title="Dev Turnout",
        sidebar_icon="mdi:source-branch",
        module_url=hass.data[_MODULE_URL],
        require_admin=True,
        config_panel_domain=DOMAIN,
    )


@callback
def async_hide(hass: HomeAssistant) -> None:
    """Remove the panel from the sidebar."""
    frontend.async_remove_panel(hass, URL_PATH)
