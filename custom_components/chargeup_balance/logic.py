"""Hjärnans beslut, som rena funktioner (utan Home Assistant) så att de går att testa.

Logiken är överförd från de beprövade automationerna "Laddning – lastbalansering"
och "Laddning – skydd (watchdog)".
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
import math

from .const import (
    MIN_CURRENT,
    MODE_NOW,
    MODE_OFF,
    MODE_SMART,
    ST_CHARGING,
    ST_IDLE,
    ST_PAUSED,
    ST_PLUGGED,
    ST_SLEEP,
)

# Laddarens lägen när ingen bil är inkopplad (samma regel som passloggningen).
NO_CAR_STATES = (ST_IDLE, ST_SLEEP)


@dataclass(frozen=True)
class PriceSlot:
    start: datetime
    end: datetime
    price: float  # kr/kWh


def ready_by_datetime(now: datetime, ready_by: str) -> datetime:
    """Nästa gång klockan är Klar senast (i dag om den inte passerat, annars i morgon)."""
    hour, minute = (int(x) for x in ready_by.split(":")[:2])
    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    return target if target > now else target + timedelta(days=1)


def hours_left(now: datetime, ready_by: str) -> float:
    return round((ready_by_datetime(now, ready_by) - now).total_seconds() / 3600, 2)


def current_price(now: datetime, slots: list[PriceSlot]) -> float | None:
    """Priset för perioden som pågår nu, eller None om det saknas."""
    for slot in slots:
        if slot.start <= now < slot.end:
            return slot.price
    return None


def price_ok(now: datetime, ready_by: str, slots: list[PriceSlot], cheap_share: float) -> bool:
    """Är det nu bland de billigaste perioderna fram till Klar senast?

    Som automationen: räkna perioderna som börjar från nu till Klar senast och hur
    många av dem som är billigare än nu. Är andelen billigare under gränsen hör nu
    till de billigaste. Priser måste finnas ända fram till Klar senast.
    """
    if not slots:
        return False
    target = ready_by_datetime(now, ready_by)
    if max(s.start for s in slots) < target:
        return False
    now_price = current_price(now, slots)
    if now_price is None:
        return False
    ahead = [s for s in slots if now <= s.start < target]
    if not ahead:
        return False
    cheaper = sum(1 for s in ahead if s.price < now_price)
    return cheaper / len(ahead) < cheap_share / 100


def available_current(
    fuse: float, margin: float, phase_currents: list[float], own_current: float, charging: bool
) -> float:
    """Ström som finns kvar till laddaren på den mest belastade fasen.

    Laddarens egen ström räknas bort från mätningen när den laddar.
    """
    house = max(phase_currents) - (own_current if charging else 0)
    return fuse - margin - house


def target_current(avail: float, max_current: int) -> int:
    return int(max(min(math.floor(avail), max_current), MIN_CURRENT))


@dataclass
class Inputs:
    mode: str
    status: str
    current_cmd: int
    fuse: float
    margin: float
    max_current: int
    phase_currents: list[float] | None  # None = mätaren svarar inte
    now: datetime
    ready_by: str
    cheap_share: float
    guarantee_hours: float
    slots: list[PriceSlot] = field(default_factory=list)


@dataclass
class Decision:
    want_charge: bool
    reason: str  # kort kod som sensorerna visar
    set_current: int | None = None
    press_start: bool = False
    press_stop: bool = False
    available: float | None = None


def decide(i: Inputs) -> Decision:
    charging = i.status == ST_CHARGING
    if i.mode == MODE_OFF:
        return Decision(False, "off", press_stop=charging)

    if i.phase_currents is None:
        # Utan mätare går det inte att balansera säkert: pausa.
        return Decision(False, "meter_lost", press_stop=charging)

    if i.status in NO_CAR_STATES:
        # Ingen bil inkopplad: inget att ladda, oavsett läge och pris.
        return Decision(False, "no_car")

    avail = available_current(i.fuse, i.margin, i.phase_currents, i.current_cmd, charging)
    left = hours_left(i.now, i.ready_by)
    if i.mode == MODE_NOW:
        reason = "now"
        wanted = True
    elif price_ok(i.now, i.ready_by, i.slots, i.cheap_share):
        reason, wanted = "cheap", True
    elif left <= i.guarantee_hours:
        reason, wanted = "guarantee", True
    else:
        reason, wanted = "waiting_price", False

    if wanted and avail < MIN_CURRENT:
        return Decision(False, "no_capacity", press_stop=charging, available=avail)
    if not wanted:
        return Decision(False, reason, press_stop=charging, available=avail)

    new = target_current(avail, i.max_current)
    return Decision(
        True,
        reason,
        set_current=new if new != i.current_cmd else None,
        press_start=i.status in (ST_PLUGGED, ST_PAUSED),
        available=avail,
    )


def planned_start(now: datetime, ready_by: str, slots: list[PriceSlot], cheap_share: float,
                  guarantee_hours: float) -> datetime | None:
    """När Smart-läget börjar ladda nästa gång (första billiga perioden, annars garantin).

    Svaret är alltid en periods början eller garantins början, aldrig "nu" med sekunder,
    så att sensorn inte skrivs om var 20:e sekund.
    """
    target = ready_by_datetime(now, ready_by)
    guarantee_at = target - timedelta(hours=guarantee_hours)
    for slot in sorted(slots, key=lambda s: s.start):
        if slot.end <= now or slot.start >= target:
            continue
        t = max(slot.start, now)
        if t >= guarantee_at:
            break
        if price_ok(t, ready_by, slots, cheap_share):
            return slot.start
    return guarantee_at

