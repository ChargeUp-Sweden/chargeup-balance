"""Siffror i Inställningar."""

from .installningar import NUMBERS, SettingNumber


async def async_setup_entry(hass, entry, async_add_entities):
    c = entry.runtime_data
    async_add_entities([SettingNumber(c, k, rng, unit) for k, rng, unit in NUMBERS])
