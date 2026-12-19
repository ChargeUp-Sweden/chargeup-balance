"""ChargeUp Balance: lokal smartladdning och lastvakt."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall
import voluptuous as vol

from .const import DOMAIN

from .controller import Controller
from .panel import async_remove_panel, async_setup_panel

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.TIME,
]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    controller = Controller(hass, entry)
    entry.runtime_data = controller
    await controller.async_start()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await async_setup_panel(hass, entry)
    _register_import(hass)
    return True


IMPORT_SCHEMA = vol.Schema({
    vol.Optional("log", default=[]): [dict],
    vol.Optional("sessions_total"): vol.Coerce(int),
    vol.Optional("sessions_month"): vol.Coerce(int),
    vol.Optional("energy_total"): vol.Coerce(float),
    vol.Optional("energy_month"): vol.Coerce(float),
})


def _register_import(hass: HomeAssistant) -> None:
    """Åtgärd för att föra över laddpass och räknare från en tidigare lösning."""
    if hass.services.has_service(DOMAIN, "import_sessions"):
        return

    async def handle(call: ServiceCall) -> None:
        for entry in hass.config_entries.async_loaded_entries(DOMAIN):
            entry.runtime_data.sessions.import_history(
                call.data["log"], call.data.get("sessions_total"), call.data.get("sessions_month"),
                call.data.get("energy_total"), call.data.get("energy_month"))

    hass.services.async_register(DOMAIN, "import_sessions", handle, schema=IMPORT_SCHEMA)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        async_remove_panel(hass)
        await entry.runtime_data.async_stop()
    return ok
