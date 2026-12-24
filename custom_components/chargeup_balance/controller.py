"""Hjärnan i drift: lastbalansering, Smart-läge, vakt, larm och prisschema."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import datetime, timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.helpers.event import (
    async_call_later,
    async_track_state_change_event,
    async_track_time_change,
    async_track_time_interval,
)
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    CONF_AREA,
    CONF_CHARGER_CURRENT,
    CONF_CHARGER_START,
    CONF_CHARGER_STATUS,
    CONF_CHARGER_STOP,
    CONF_CHEAP_SHARE,
    CONF_FUSE,
    CONF_GUARANTEE_HOURS,
    CONF_MARGIN,
    CONF_MAX_CURRENT,
    CONF_MODE,
    CONF_NORDPOOL_ENTRY,
    CONF_PHASES,
    CONF_READY_BY,
    DEFAULTS,
    DOMAIN,
    METER_LOST_STOP_SECONDS,
    MIN_CURRENT,
    OFFLINE_ALARM_MINUTES,
    OVERCURRENT_SECONDS,
    RECALC_SECONDS,
    ST_CHARGING,
    ST_FAULT,
    ST_IDLE,
    ST_PAUSED,
    ST_PLUGGED,
    ST_SLEEP,
    START_RETRY_SECONDS,
    STARTUP_CHECK_MINUTES,
    UNAVAILABLE_STATES,
)
from .ip_heal import IpHealer
from .logic import Decision, Inputs, PriceSlot, current_price, decide, planned_start
from .sessions import SessionTracker
from .texter import text

_LOGGER = logging.getLogger(__name__)

NOTE_OVERCURRENT = "chargeup_balance_overcurrent"
NOTE_METER_STOP = "chargeup_balance_meter_stop"
NOTE_FAULT = "chargeup_balance_fault"
NOTE_METER_OFFLINE = "chargeup_balance_meter_offline"
NOTE_CHARGER_OFFLINE = "chargeup_balance_charger_offline"


def _float(state: Any) -> float | None:
    if state is None or state.state in UNAVAILABLE_STATES:
        return None
    try:
        return float(state.state)
    except (TypeError, ValueError):
        return None


class Controller:
    """En instans per installation."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.slots: list[PriceSlot] = []
        self.decision: Decision | None = None
        self.last_trip: str | None = None
        self._start_pressed_at: datetime | None = None
        self._listeners: list[Callable[[], None]] = []
        self._unsubs: list[CALLBACK_TYPE] = []
        self._timers: dict[str, CALLBACK_TYPE] = {}
        self._alarms: set[str] = set()
        self._lock = asyncio.Lock()
        self._price_store: Store = Store(hass, 1, f"{DOMAIN}.prices")
        self.sessions = SessionTracker(hass, self.status_entity, self._notify_listeners)
        self.ip_healer = IpHealer(hass, self.status_entity)

    # ---------- inställningar ----------
    @property
    def options(self) -> dict[str, Any]:
        return {**DEFAULTS, **self.entry.options}

    @property
    def status_entity(self) -> str:
        return self.entry.data[CONF_CHARGER_STATUS]

    @property
    def phase_entities(self) -> list[str]:
        return list(self.entry.data[CONF_PHASES])

    async def async_set_option(self, key: str, value: Any) -> None:
        """Ändra en inställning (från korten eller entiteterna). Sparas i installationen."""
        self.hass.config_entries.async_update_entry(
            self.entry, options={**self.entry.options, key: value}
        )
        # Uppdateringslyssnaren räknar om.

    # ---------- lyssnare för entiteter ----------
    @callback
    def async_add_listener(self, cb: Callable[[], None]) -> Callable[[], None]:
        self._listeners.append(cb)
        return lambda: self._listeners.remove(cb)

    @callback
    def _notify_listeners(self) -> None:
        for cb in list(self._listeners):
            cb()

    # ---------- start/stopp ----------
    async def async_start(self) -> None:
        stored = await self._price_store.async_load() or {}
        self.slots = [
            PriceSlot(dt_util.parse_datetime(s["start"]), dt_util.parse_datetime(s["end"]), s["price"])
            for s in stored.get("slots", [])
        ]
        await self.sessions.async_load()
        self.ip_healer.start()

        hass = self.hass
        self._unsubs += [
            async_track_time_interval(
                hass, self._recalc_cb, timedelta(seconds=RECALC_SECONDS)
            ),
            async_track_state_change_event(hass, [self.status_entity], self._status_changed),
            async_track_state_change_event(hass, self.phase_entities, self._phase_changed),
            async_track_time_change(hass, self._prices_cb, minute=0, second=30),
            async_track_time_change(hass, self._prices_cb, hour=13, minute=5, second=0),
            self.entry.add_update_listener(self._options_updated),
        ]
        self._timers["startup"] = async_call_later(
            hass, STARTUP_CHECK_MINUTES * 60, self._startup_check
        )
        hass.async_create_task(self.async_update_prices())
        await self.async_recalc()

    async def async_stop(self) -> None:
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        for unsub in self._timers.values():
            unsub()
        self._timers.clear()
        self.sessions.stop()
        self.ip_healer.stop()

    # ---------- styrning ----------
    def _phase_currents(self) -> list[float] | None:
        values = [_float(self.hass.states.get(e)) for e in self.phase_entities]
        return None if any(v is None for v in values) else values  # type: ignore[return-value]

    def _inputs(self) -> Inputs:
        o = self.options
        st = self.hass.states.get(self.status_entity)
        cmd = _float(self.hass.states.get(self.entry.data[CONF_CHARGER_CURRENT]))
        return Inputs(
            mode=o[CONF_MODE],
            status=st.state if st else "unavailable",
            current_cmd=int(cmd or 0),
            fuse=float(o[CONF_FUSE]),
            margin=float(o[CONF_MARGIN]),
            max_current=int(o[CONF_MAX_CURRENT]),
            phase_currents=self._phase_currents(),
            now=dt_util.now(),
            ready_by=o[CONF_READY_BY],
            cheap_share=float(o[CONF_CHEAP_SHARE]),
            guarantee_hours=float(o[CONF_GUARANTEE_HOURS]),
            slots=self.slots,
        )

    async def async_recalc(self) -> None:
        async with self._lock:
            inputs = self._inputs()
            d = decide(inputs)
            self.decision = d
            try:
                if d.press_stop:
                    await self._press(CONF_CHARGER_STOP)
                if d.set_current is not None:
                    await self._set_current(d.set_current)
                if d.press_start and self._may_press_start(inputs.status):
                    self._start_pressed_at = dt_util.utcnow()
                    await self._press(CONF_CHARGER_START)
            except Exception:  # noqa: BLE001 - laddaren kan vara borta en stund
                _LOGGER.warning("Kunde inte styra laddaren", exc_info=True)
        self._notify_listeners()

    def _may_press_start(self, status: str) -> bool:
        """Ladda trycks en gång. Bara en pausad laddare behöver ett nytt försök.

        I läget inkopplad står laddaren redan redo och bilen bestämmer: är den full
        händer inget, och vill den ha mer ström börjar laddningen av sig själv.
        """
        last = self._start_pressed_at
        if last is None:
            return True
        if status == ST_PLUGGED:
            return False
        return dt_util.utcnow() - last >= timedelta(seconds=START_RETRY_SECONDS)

    async def _press(self, key: str) -> None:
        await self.hass.services.async_call(
            "button", "press", {"entity_id": self.entry.data[key]}, blocking=True
        )

    async def _set_current(self, value: int) -> None:
        await self.hass.services.async_call(
            "number", "set_value",
            {"entity_id": self.entry.data[CONF_CHARGER_CURRENT], "value": value},
            blocking=True,
        )

    @callback
    def _recalc_cb(self, _now: datetime | None = None) -> None:
        self.hass.async_create_task(self.async_recalc())

    async def _options_updated(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self._start_pressed_at = None  # ett nytt val, till exempel Laddar, provar direkt
        await self.async_recalc()

    # ---------- planering ----------
    def planned_start(self) -> datetime | None:
        o = self.options
        return planned_start(
            dt_util.now(), o[CONF_READY_BY], self.slots,
            float(o[CONF_CHEAP_SHARE]), float(o[CONF_GUARANTEE_HOURS]),
        )

    def price_now(self) -> float | None:
        return current_price(dt_util.now(), self.slots)

    # ---------- händelser ----------
    @callback
    def _status_changed(self, event: Event) -> None:
        new = event.data.get("new_state")
        state = new.state if new else "unavailable"
        old = event.data.get("old_state")
        if state == ST_PLUGGED and old and old.state == ST_CHARGING:
            # Bilen avslutade själv, laddaren står redo: inget nytt tryck behövs.
            self._start_pressed_at = dt_util.utcnow()
        elif state in (ST_CHARGING, ST_PAUSED, ST_IDLE, ST_SLEEP) and not (old and old.state == state):
            # Laddar, pausad eller urkopplad: nästa start får tryckas direkt.
            self._start_pressed_at = None
        if state == ST_FAULT:
            self.hass.async_create_task(self._trip("fault"))
        self._offline_watch("charger", state in UNAVAILABLE_STATES)
        self.sessions.handle_status(event)
        self._recalc_cb()

    @callback
    def _phase_changed(self, event: Event) -> None:
        values = [_float(self.hass.states.get(e)) for e in self.phase_entities]
        fuse = float(self.options[CONF_FUSE])
        # Överström: någon fas över huvudsäkringen i 2 s
        if any(v is not None and v > fuse for v in values):
            if "overcurrent" not in self._timers:
                self._timers["overcurrent"] = async_call_later(
                    self.hass, OVERCURRENT_SECONDS, self._overcurrent_check
                )
        else:
            self._cancel("overcurrent")
        # Mätaren borta: stoppa efter 10 s
        lost = any(v is None for v in values)
        if lost:
            if "meter_lost" not in self._timers:
                self._timers["meter_lost"] = async_call_later(
                    self.hass, METER_LOST_STOP_SECONDS, self._meter_lost_check
                )
        else:
            self._cancel("meter_lost")
            self._dismiss(NOTE_METER_STOP)
        self._offline_watch("meter", _float(self.hass.states.get(self.phase_entities[0])) is None)
        self._notify_listeners()

    def _cancel(self, name: str) -> None:
        if (unsub := self._timers.pop(name, None)) is not None:
            unsub()

    async def _overcurrent_check(self, _now: datetime) -> None:
        self._timers.pop("overcurrent", None)
        fuse = float(self.options[CONF_FUSE])
        values = [_float(self.hass.states.get(e)) for e in self.phase_entities]
        if any(v is not None and v > fuse for v in values):
            await self._trip("overcurrent")

    async def _meter_lost_check(self, _now: datetime) -> None:
        self._timers.pop("meter_lost", None)
        if self._phase_currents() is None:
            await self._trip("meter_lost")

    async def _trip(self, why: str) -> None:
        """Vakten: stoppa direkt, oavsett läge."""
        self.last_trip = why
        try:
            await self._press(CONF_CHARGER_STOP)
            if why == "overcurrent":
                await self._set_current(MIN_CURRENT)
        except Exception:  # noqa: BLE001
            _LOGGER.warning("Vakten kunde inte stoppa laddaren", exc_info=True)
        if why == "overcurrent":
            phases = "/".join(
                (s.state if (s := self.hass.states.get(e)) else "?") for e in self.phase_entities
            )
            self._persistent(NOTE_OVERCURRENT, "overcurrent", fuse=self.options[CONF_FUSE], phases=phases)
        elif why == "meter_lost":
            self._persistent(NOTE_METER_STOP, "meter_stop")
        elif why == "fault":
            self._persistent(NOTE_FAULT, "fault")
        self._notify_listeners()

    # ---------- larm (2 min) ----------
    def _offline_watch(self, what: str, offline: bool) -> None:
        timer = f"offline_{what}"
        if offline:
            if timer not in self._timers and what not in self._alarms:
                async def _fire(_now: datetime, what: str = what) -> None:
                    self._timers.pop(f"offline_{what}", None)
                    await self._raise_alarm(what)

                self._timers[timer] = async_call_later(
                    self.hass, OFFLINE_ALARM_MINUTES * 60, _fire
                )
        else:
            self._cancel(timer)
            if what in self._alarms:
                self.hass.async_create_task(self._clear_alarm(what))

    async def _startup_check(self, _now: datetime) -> None:
        self._timers.pop("startup", None)
        st = self.hass.states.get(self.status_entity)
        for what, offline in (
            ("meter", _float(self.hass.states.get(self.phase_entities[0])) is None),
            ("charger", st is None or st.state in UNAVAILABLE_STATES),
        ):
            if offline:
                await self._raise_alarm(what)
            else:
                await self._clear_alarm(what, force=True)

    def _phones(self) -> list[str]:
        return sorted(
            s for s in self.hass.services.async_services().get("notify", {})
            if s.startswith("mobile_app_")
        )

    async def _raise_alarm(self, what: str) -> None:
        self._alarms.add(what)
        note = NOTE_METER_OFFLINE if what == "meter" else NOTE_CHARGER_OFFLINE
        title = text(self.hass, f"{what}_offline_title")
        msg = text(self.hass, f"{what}_offline_msg")
        self._persistent(note, f"{what}_offline")
        for phone in self._phones():
            await self._safe_call("notify", phone, {
                "title": title, "message": msg,
                "data": {"tag": note, "priority": "high", "ttl": 0, "channel": "Larm",
                         "importance": "high", "color": "#d32f2f"},
            })
        self._notify_listeners()

    async def _clear_alarm(self, what: str, force: bool = False) -> None:
        if what not in self._alarms and not force:
            return
        self._alarms.discard(what)
        note = NOTE_METER_OFFLINE if what == "meter" else NOTE_CHARGER_OFFLINE
        self._dismiss(note)
        for phone in self._phones():
            await self._safe_call("notify", phone, {"message": "clear_notification", "data": {"tag": note}})
        self._notify_listeners()

    @property
    def alarms(self) -> set[str]:
        return set(self._alarms)

    def _persistent(self, note_id: str, key: str, **kw: Any) -> None:
        self.hass.async_create_task(self._safe_call("persistent_notification", "create", {
            "notification_id": note_id,
            "title": text(self.hass, f"{key}_title"),
            "message": text(self.hass, f"{key}_msg", **kw),
        }))

    def _dismiss(self, note_id: str) -> None:
        self.hass.async_create_task(
            self._safe_call("persistent_notification", "dismiss", {"notification_id": note_id})
        )

    async def _safe_call(self, domain: str, service: str, data: dict[str, Any]) -> None:
        try:
            await self.hass.services.async_call(domain, service, data, blocking=True)
        except Exception:  # noqa: BLE001
            _LOGGER.warning("Anropet %s.%s misslyckades", domain, service, exc_info=True)

    # ---------- elpriser ----------
    @callback
    def _prices_cb(self, _now: datetime) -> None:
        self.hass.async_create_task(self.async_update_prices())

    async def async_update_prices(self) -> None:
        area = self.entry.data[CONF_AREA]
        today = dt_util.now().date()
        fresh: list[PriceSlot] = []
        for day in (today, today + timedelta(days=1)):
            try:
                resp = await self.hass.services.async_call(
                    "nordpool", "get_prices_for_date",
                    {"config_entry": self.entry.data[CONF_NORDPOOL_ENTRY],
                     "date": day.isoformat(), "areas": area},
                    blocking=True, return_response=True,
                )
            except Exception:  # noqa: BLE001 - morgondagens priser finns först efter 13
                _LOGGER.debug("Inga priser för %s", day, exc_info=True)
                continue
            for row in (resp or {}).get(area, []):
                fresh.append(PriceSlot(
                    dt_util.parse_datetime(row["start"]),
                    dt_util.parse_datetime(row["end"]),
                    round(float(row["price"]) / 1000, 4),
                ))
        if not fresh:
            return  # behåll det sparade schemat (klarar omstart och avbrott)
        cutoff = dt_util.now() - timedelta(days=1)
        merged = {s.start: s for s in self.slots if s.end > cutoff}
        merged.update({s.start: s for s in fresh})
        self.slots = sorted(merged.values(), key=lambda s: s.start)
        await self._price_store.async_save({"slots": [
            {"start": s.start.isoformat(), "end": s.end.isoformat(), "price": s.price}
            for s in self.slots
        ]})
        await self.async_recalc()
