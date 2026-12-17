"""Val: läge och statistikperiod."""

from .installningar import ModeSelect, StatPeriodSelect


async def async_setup_entry(hass, entry, async_add_entities):
    c = entry.runtime_data
    async_add_entities([ModeSelect(c), StatPeriodSelect(c)])
