"""Texter i notiser och push, på svenska och engelska (efter HA:s språk)."""

from __future__ import annotations

from homeassistant.core import HomeAssistant

TEXTS = {
    "sv": {
        "overcurrent_title": "⚠️ Laddningen nödstoppad",
        "overcurrent_msg": "En fas gick över huvudsäkringen ({fuse} A). Laddaren stoppades direkt och startar igen av sig själv när det finns plats, med lägre ström. Faserna: {phases} A.",
        "meter_stop_title": "⚠️ Elmätaren svarar inte",
        "meter_stop_msg": "Husets strömmätning svarar inte, så laddningen är pausad. Utan mätningen går det inte att skydda huvudsäkringen. Laddningen fortsätter när mätaren är tillbaka.",
        "fault_title": "⚠️ Laddaren rapporterar fel",
        "fault_msg": "Laddaren rapporterar ett fel och laddningen är stoppad. Titta till laddaren.",
        "meter_offline_title": "⚠️ Elmätaren svarar inte",
        "meter_offline_msg": "Elmätaren har tappat kontakten med Home Assistant, så laddningen pausas av säkerhetsskäl. Kontrollera att mätaren har ström och WiFi. Laddningen fortsätter av sig själv när mätaren är tillbaka.",
        "charger_offline_title": "⚠️ Laddaren svarar inte",
        "charger_offline_msg": "Home Assistant har tappat kontakten med laddaren. Det går inte att styra eller se laddningen just nu. Kontrollera att laddaren har ström och WiFi.",
    },
    "en": {
        "overcurrent_title": "⚠️ Charging emergency stop",
        "overcurrent_msg": "A phase went above the main fuse ({fuse} A). The charger was stopped at once and starts again by itself when there is room, at a lower current. Phases: {phases} A.",
        "meter_stop_title": "⚠️ The electricity meter is not responding",
        "meter_stop_msg": "The house current measurement is not responding, so charging is paused. Without it the main fuse cannot be protected. Charging resumes when the meter is back.",
        "fault_title": "⚠️ The charger reports a fault",
        "fault_msg": "The charger reports a fault and charging is stopped. Please check the charger.",
        "meter_offline_title": "⚠️ The electricity meter is not responding",
        "meter_offline_msg": "The electricity meter lost contact with Home Assistant, so charging is paused for safety. Check that the meter has power and WiFi. Charging resumes by itself when the meter is back.",
        "charger_offline_title": "⚠️ The charger is not responding",
        "charger_offline_msg": "Home Assistant lost contact with the charger. Charging cannot be controlled or shown right now. Check that the charger has power and WiFi.",
    },
}


def text(hass: HomeAssistant, key: str, **kw: object) -> str:
    lang = "sv" if (hass.config.language or "").startswith("sv") else "en"
    return TEXTS[lang][key].format(**kw)
