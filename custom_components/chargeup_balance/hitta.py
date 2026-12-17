"""Hitta laddarens och elmätarens entiteter, så att installationen är förifylld.

Kunden ser förslagen och bekräftar dem med ett klick.
"""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

CHARGER_PLATFORMS = ("tuya_local",)
METER_PLATFORMS = ("homewizard",)


def _entries(hass: HomeAssistant, platforms: tuple[str, ...]) -> list[er.RegistryEntry]:
    reg = er.async_get(hass)
    return sorted(
        (e for e in reg.entities.values() if e.platform in platforms and not e.disabled_by),
        key=lambda e: e.entity_id,
    )


def _unit(hass: HomeAssistant, entry: er.RegistryEntry) -> str | None:
    state = hass.states.get(entry.entity_id)
    if state is not None and state.attributes.get("unit_of_measurement"):
        return state.attributes["unit_of_measurement"]
    return entry.unit_of_measurement


def _first(items: list[er.RegistryEntry], *words: str) -> str | None:
    for item in items:
        if any(w in item.entity_id for w in words):
            return item.entity_id
    return None


def guess_charger(hass: HomeAssistant) -> dict[str, str]:
    """Gissa laddarens status-, ström-, start- och stoppentitet."""
    items = _entries(hass, CHARGER_PLATFORMS)
    sensors = [e for e in items if e.domain == "sensor"]
    numbers = [e for e in items if e.domain == "number" and _unit(hass, e) == "A"]
    buttons = [e for e in items if e.domain == "button"]
    found: dict[str, str] = {}
    if (v := _first(sensors, "status")) is not None:
        found["charger_status"] = v
    if (v := _first(numbers, "current", "strom", "ström")) or numbers:
        found["charger_current"] = v or numbers[0].entity_id
    if (v := _first(buttons, "stop")) is not None:
        found["charger_stop"] = v
    starts = [b for b in buttons if "stop" not in b.entity_id]
    if (v := _first(starts, "charge", "start", "ladda")) is not None:
        found["charger_start"] = v
    return found


def guess_phases(hass: HomeAssistant) -> list[str]:
    """Gissa elmätarens ström per fas (A), högst tre."""
    items = [
        e
        for e in _entries(hass, METER_PLATFORMS)
        if e.domain == "sensor" and _unit(hass, e) == "A"
    ]
    return [e.entity_id for e in items][:3]
