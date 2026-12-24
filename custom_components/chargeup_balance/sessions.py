"""Laddpass: spåra tider och laddtid, logga avslutade pass och räkna månad och totalt.

Överfört från automationerna "Laddning – spåra pass", "Laddning – logga laddpass"
och "Laddning – nollställ månadsräknare". Allt sparas i en egen fil i HA, så det
överlever omstarter och uppdateringar. Månadsbytet kollas vid varje pass och vid
midnatt, så det fungerar även om HA var avstängt den 1:a.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
import json
import logging
from typing import Any

from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers.event import async_call_later, async_track_time_change
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    DOMAIN,
    GHOST_CHARGE_SECONDS,
    ST_CHARGED,
    ST_CHARGING,
    ST_IDLE,
    ST_PAUSED,
    ST_PLUGGED,
    ST_SLEEP,
    UNAVAILABLE_STATES,
)

_LOGGER = logging.getLogger(__name__)
LOG_KEEP = 200  # sparade pass (kortet visar de senaste)
PLUG_FROM = (ST_IDLE, ST_SLEEP, *UNAVAILABLE_STATES)
END_FROM = (ST_PLUGGED, ST_PAUSED, ST_CHARGING, ST_CHARGED)


def _hm(ts: float | None) -> str:
    return dt_util.as_local(dt_util.utc_from_timestamp(ts)).strftime("%H:%M") if ts else "--"


class SessionTracker:
    def __init__(self, hass: HomeAssistant, status_entity: str, changed: Callable[[], None]) -> None:
        self.hass = hass
        self.status_entity = status_entity
        self._changed = changed
        self._store: Store = Store(hass, 1, f"{DOMAIN}.sessions")
        self.data: dict[str, Any] = self._empty()
        self._unsub_midnight: Callable[[], None] | None = None

    @staticmethod
    def _empty() -> dict[str, Any]:
        return {
            "track": {"plugged_at": None, "charge_start": None, "charge_end": None,
                      "burst_start": None, "charged_sec": 0},
            "log": [],
            "sessions_total": 0, "sessions_month": 0,
            "energy_total": 0.0, "energy_month": 0.0,
            "month": dt_util.now().strftime("%Y-%m"),
            "last_charger_log": None,  # starttiden på laddarens senast räknade pass
        }

    async def async_load(self) -> None:
        stored = await self._store.async_load()
        if stored:
            self.data = {**self._empty(), **stored}
        self._check_month()
        self._unsub_midnight = async_track_time_change(
            self.hass, self._midnight, hour=0, minute=0, second=10
        )

    def stop(self) -> None:
        if self._unsub_midnight:
            self._unsub_midnight()

    def import_history(self, log: list[dict[str, Any]], sessions_total: int | None,
                       sessions_month: int | None, energy_total: float | None,
                       energy_month: float | None) -> None:
        """För över pass och räknare från en tidigare lösning. Nyast först i log."""
        keys = ("date", "plugged", "plugged_min", "charge_start", "charge_end", "charge_min", "kwh")
        clean = [{k: e.get(k, "--") for k in keys} for e in log]
        for e in clean:
            e["plugged_min"] = int(e["plugged_min"] or 0)
            e["charge_min"] = int(e["charge_min"] or 0)
            e["kwh"] = round(float(e["kwh"] or 0), 2)
        seen = {(e["date"], e["plugged"]) for e in clean}
        rest = [e for e in self.data["log"] if (e["date"], e["plugged"]) not in seen]
        # Det som förs över är äldre än passen integrationen själv har loggat.
        self.data["log"] = [*rest, *clean][:LOG_KEEP]
        if sessions_total is not None:
            self.data["sessions_total"] = int(sessions_total)
        if sessions_month is not None:
            self.data["sessions_month"] = int(sessions_month)
        if energy_total is not None:
            self.data["energy_total"] = round(float(energy_total), 2)
        if energy_month is not None:
            self.data["energy_month"] = round(float(energy_month), 2)
        self._save()
        self._changed()

    def _save(self) -> None:
        self._store.async_delay_save(lambda: self.data, 1)

    @callback
    def _midnight(self, _now: datetime) -> None:
        if self._check_month():
            self._save()
            self._changed()

    def _check_month(self) -> bool:
        month = dt_util.now().strftime("%Y-%m")
        if self.data.get("month") != month:
            self.data.update(month=month, sessions_month=0, energy_month=0.0)
            return True
        return False

    # ---------- spåra ----------
    @callback
    def handle_status(self, event: Event) -> None:
        old = event.data.get("old_state")
        new = event.data.get("new_state")
        frm = old.state if old else "unknown"
        to = new.state if new else "unavailable"
        if frm == to:
            return
        now = dt_util.utcnow().timestamp()
        t = self.data["track"]
        if self.data["last_charger_log"] is None and to != ST_IDLE:
            # Första gången: det laddaren redan har i sin logg är ett gammalt pass.
            self.data["last_charger_log"] = (self._history() or {}).get("t")
        if to == ST_PLUGGED and frm in PLUG_FROM:
            self.data["track"] = {"plugged_at": now, "charge_start": None, "charge_end": None,
                                  "burst_start": None, "charged_sec": 0}
        if to == ST_CHARGING:
            t["burst_start"] = now
        if frm == ST_CHARGING and t.get("burst_start"):
            d = now - t["burst_start"]
            if GHOST_CHARGE_SECONDS <= d <= 86400:
                t["charged_sec"] = round(t.get("charged_sec", 0) + d)
                t["charge_end"] = now
                t["charge_start"] = t.get("charge_start") or t["burst_start"]
        if to == ST_IDLE and frm in END_FROM:
            async_call_later(self.hass, 3, self._log_session)
        self._save()
        self._changed()

    def _history(self) -> dict[str, Any] | None:
        st = self.hass.states.get(self.status_entity)
        raw = st.attributes.get("history") if st else None
        if raw in (None, "", "unknown", "unavailable"):
            return None
        try:
            return json.loads(raw) if isinstance(raw, str) else dict(raw)
        except (ValueError, TypeError):
            return None

    async def _log_session(self, _now: datetime) -> None:
        t = self.data["track"]
        hist = self._history()
        plugged = t.get("plugged_at")
        if not plugged and not hist:
            return
        if hist and hist.get("t"):
            if hist["t"] == self.data["last_charger_log"]:
                # Laddades inget ligger förra passets kWh kvar i laddaren. Räkna dem inte igen.
                hist = None
                if not plugged:
                    return
            else:
                self.data["last_charger_log"] = hist["t"]
        hist = hist or {"t": "", "s": "--", "e": "--", "d": 0, "c": 0}
        kwh = round(float(hist.get("c", 0)) / 10, 2)
        if plugged:
            local = dt_util.as_local(dt_util.utc_from_timestamp(plugged))
            date, start = local.strftime("%m-%d"), local.strftime("%H:%M")
            plugged_min = round((dt_util.utcnow().timestamp() - plugged) / 60)
        else:
            date, start = str(hist.get("t", ""))[5:10], str(hist.get("s", "--"))
            plugged_min = int(hist.get("d", 0)) // 60
        entry = {
            "date": date, "plugged": start, "plugged_min": plugged_min,
            "charge_start": _hm(t.get("charge_start")), "charge_end": _hm(t.get("charge_end")),
            "charge_min": round(t.get("charged_sec", 0) / 60), "kwh": kwh,
        }
        log = self.data["log"]
        if log and (log[0]["date"], log[0]["plugged"], log[0]["kwh"]) == (date, start, kwh):
            return  # samma pass redan loggat
        self._check_month()
        self.data["log"] = [entry, *log][:LOG_KEEP]
        self.data["sessions_total"] += 1
        self.data["sessions_month"] += 1
        self.data["energy_total"] = round(self.data["energy_total"] + kwh, 2)
        self.data["energy_month"] = round(self.data["energy_month"] + kwh, 2)
        self._save()
        self._changed()
