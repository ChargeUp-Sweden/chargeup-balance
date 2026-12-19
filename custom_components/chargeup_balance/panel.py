"""Sidopanelen "Laddning" som visar laddkortet.

Panelen läggs in i menyn av sig själv när integrationen startar och tas bort
när den avinstalleras. Kortet byggs om vid varje start, så det följer med när
integrationen uppdateras.
"""

from __future__ import annotations

import logging
from pathlib import Path

from homeassistant.components import frontend, panel_custom
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .const import CONF_AREA, DOMAIN
from .kort import NEEDED_CARDS, build_card

_LOGGER = logging.getLogger(__name__)

PANEL_URL = "chargeup-balance"
PANEL_TITLE = "Laddning"
PANEL_ICON = "mdi:ev-station"
STATIC_URL = "/chargeup_balance_static"
FRONTEND_DIR = Path(__file__).parent / "frontend"
ELEMENT = "chargeup-balance-panel"
_STATIC_DONE = f"{DOMAIN}_static_registered"


async def _register_static(hass: HomeAssistant) -> str:
    """Gör panelens filer nåbara. Görs en gång per HA-start."""
    version = "0"
    try:
        from homeassistant.loader import async_get_integration

        version = str((await async_get_integration(hass, DOMAIN)).version or "0")
    except Exception:  # noqa: BLE001
        pass
    if hass.data.get(_STATIC_DONE) or hass.http is None:
        return version
    from homeassistant.components.http import StaticPathConfig

    await hass.http.async_register_static_paths(
        [StaticPathConfig(STATIC_URL, str(FRONTEND_DIR), False)]
    )
    hass.data[_STATIC_DONE] = True
    return version


async def async_setup_panel(hass: HomeAssistant, entry: ConfigEntry) -> None:
    version = await _register_static(hass)
    # Nord Pools sensor för aktuellt pris i kundens elområde (unique_id "SE3-current_price").
    price = er.async_get(hass).async_get_entity_id(
        "sensor", "nordpool", f"{entry.data.get(CONF_AREA)}-current_price"
    )
    config = {
        "card": build_card(dict(entry.data), price),
        "needed": NEEDED_CARDS,
    }
    panels = hass.data.get(frontend.DATA_PANELS, {})
    if PANEL_URL in panels:
        frontend.async_remove_panel(hass, PANEL_URL, warn_if_unknown=False)
    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=PANEL_URL,
        webcomponent_name=ELEMENT,
        sidebar_title=PANEL_TITLE,
        sidebar_icon=PANEL_ICON,
        module_url=f"{STATIC_URL}/chargeup-panel.js?v={version}",
        embed_iframe=False,
        require_admin=False,
        config=config,
    )


def async_remove_panel(hass: HomeAssistant) -> None:
    frontend.async_remove_panel(hass, PANEL_URL, warn_if_unknown=False)
