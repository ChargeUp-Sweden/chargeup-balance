"""Självläkande IP för laddaren (Tuya Local).

Hittar laddaren igen på hemnätet via dess fasta Tuya-id när den har fått en ny
IP-adress (strömavbrott, ny adress från routern) och skriver in den nya adressen
i laddarens integration. Ingen routerinställning, inget moln, ingen omstart.

Överfört från pyscript-versionen som provkördes i en riktig installation 2026-12-11:
  tinytuya lyssnar på Tuyas UDP-utsändning -> id + aktuell IP
  -> async_update_entry(options={..., host: ny IP}) -> async_reload

tinytuya följer med Tuya Local. Därför listas det inte i manifestet, så att det
inte krockar med den version Tuya Local kräver. Saknas det görs ingenting.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import logging
import socket

from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import (
    async_call_later,
    async_track_state_change_event,
    async_track_time_interval,
)

from .const import UNAVAILABLE_STATES

_LOGGER = logging.getLogger(__name__)
TUYA_DOMAIN = "tuya_local"
TUYA_PORT = 6668
SCAN_RETRIES = 10
REACH_TIMEOUT = 2.0
UNAVAIL_GRACE = 60
PERIODIC = timedelta(minutes=15)


def _host(entry) -> str | None:
    return (entry.options or {}).get("host") or (entry.data or {}).get("host")


def _device_id(entry) -> str | None:
    d = entry.data or {}
    return d.get("device_id") or d.get("deviceid") or d.get("id")


def _reachable(ip: str | None) -> bool:
    if not ip:
        return False
    try:
        socket.create_connection((ip, TUYA_PORT), REACH_TIMEOUT).close()
        return True
    except OSError:
        return False


def _scan() -> dict[str, str]:
    """Lyssna efter Tuya-enheter på nätet. Ger {device-id: ip}."""
    import tinytuya  # noqa: PLC0415 - finns bara när Tuya Local är installerat

    found = tinytuya.deviceScan(False, SCAN_RETRIES) or {}
    out: dict[str, str] = {}
    for ip, info in found.items():
        if did := (info.get("gwId") or info.get("id")):
            out[did] = ip
    return out


class IpHealer:
    def __init__(self, hass: HomeAssistant, status_entity: str) -> None:
        self.hass = hass
        self.status_entity = status_entity
        self._busy = False
        self._unsubs: list[CALLBACK_TYPE] = []
        self._grace: CALLBACK_TYPE | None = None
        self.last_result: str | None = None

    def start(self) -> None:
        self._unsubs += [
            async_track_state_change_event(self.hass, [self.status_entity], self._status),
            async_track_time_interval(self.hass, self._periodic, PERIODIC),
        ]

    def stop(self) -> None:
        for u in self._unsubs:
            u()
        self._unsubs.clear()
        if self._grace:
            self._grace()

    def _charger_entry(self):
        """Laddarens egen Tuya Local-installation (via statusentiteten)."""
        ent = er.async_get(self.hass).async_get(self.status_entity)
        if ent is None or ent.platform != TUYA_DOMAIN or not ent.config_entry_id:
            return None
        return self.hass.config_entries.async_get_entry(ent.config_entry_id)

    @callback
    def _status(self, event: Event) -> None:
        new = event.data.get("new_state")
        if new is not None and new.state not in UNAVAILABLE_STATES:
            if self._grace:
                self._grace()
                self._grace = None
            return
        if self._grace is None:
            self._grace = async_call_later(self.hass, UNAVAIL_GRACE, self._after_grace)

    async def _after_grace(self, _now: datetime) -> None:
        self._grace = None
        st = self.hass.states.get(self.status_entity)
        if st is None or st.state in UNAVAILABLE_STATES:
            await self.async_heal()

    async def _periodic(self, _now: datetime) -> None:
        await self.async_heal()

    async def async_heal(self, force: bool = False) -> str:
        """Peka om laddaren till sin aktuella IP om den inte svarar. Ger utfallet."""
        if self._busy:
            return "busy"
        self._busy = True
        try:
            result = await self._heal(force)
        finally:
            self._busy = False
        self.last_result = result
        return result

    async def _heal(self, force: bool) -> str:
        entry = self._charger_entry()
        if entry is None:
            return "no_tuya_entry"
        if not force and await self.hass.async_add_executor_job(_reachable, _host(entry)):
            return "reachable"
        did = _device_id(entry)
        if not did:
            return "no_device_id"
        try:
            found = await self.hass.async_add_executor_job(_scan)
        except ImportError:
            return "no_tinytuya"
        new_ip = found.get(did)
        if not new_ip:
            _LOGGER.warning("Laddaren syntes inte på nätet. Den är troligen helt avstängd eller utan WiFi")
            return "not_found"
        if new_ip != _host(entry):
            _LOGGER.warning("Laddaren har fått ny IP-adress, pekar om till %s", new_ip)
        self.hass.config_entries.async_update_entry(
            entry, options={**(entry.options or {}), "host": new_ip}
        )
        await self.hass.config_entries.async_reload(entry.entry_id)
        return "healed"
