"""Visningsval i kortet."""

from .installningar import CONF_SHOW_PHASE_CURRENT, CONF_SHOW_THREE_PHASES, ViewSwitch


async def async_setup_entry(hass, entry, async_add_entities):
    c = entry.runtime_data
    async_add_entities([ViewSwitch(c, CONF_SHOW_THREE_PHASES), ViewSwitch(c, CONF_SHOW_PHASE_CURRENT)])
