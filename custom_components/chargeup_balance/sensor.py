"""Sensorer som kortet och kunden ser."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import UnitOfElectricCurrent, UnitOfEnergy
from homeassistant.util import dt as dt_util

from .const import CONF_CHARGER_CURRENT, ST_CHARGING
from .controller import Controller, _float
from .entity import ChargeUpEntity

PRICE_UNIT = "SEK/kWh"
REASONS = ["off", "meter_lost", "no_car", "now", "cheap", "guarantee", "waiting_price", "no_capacity"]


def _own_current(c: Controller) -> float:
    st = c.hass.states.get(c.status_entity)
    if st is None or st.state != ST_CHARGING:
        return 0.0
    return _float(c.hass.states.get(c.entry.data[CONF_CHARGER_CURRENT])) or 0.0


def _house_phase(c: Controller, idx: int) -> float | None:
    """Husets egen last på en fas, utan laddaren."""
    if idx >= len(c.phase_entities):
        return None
    v = _float(c.hass.states.get(c.phase_entities[idx]))
    return None if v is None else round(max(v - _own_current(c), 0.0), 2)


def _meter_max(c: Controller) -> float | None:
    vals = [_float(c.hass.states.get(e)) for e in c.phase_entities]
    return None if any(v is None for v in vals) else round(max(vals), 2)  # type: ignore[type-var]


def _house_max(c: Controller) -> float | None:
    vals = [_house_phase(c, i) for i in range(len(c.phase_entities))]
    return None if any(v is None for v in vals) else max(vals)  # type: ignore[type-var]


def _today(c: Controller) -> list[float]:
    today = dt_util.now().date()
    return [s.price for s in c.slots if dt_util.as_local(s.start).date() == today]


@dataclass(frozen=True)
class Desc:
    key: str
    value: Callable[[Controller], Any]
    unit: str | None = None
    device_class: SensorDeviceClass | None = None
    state_class: SensorStateClass | None = None
    attrs: Callable[[Controller], dict[str, Any]] | None = None
    options: list[str] | None = None
    precision: int | None = None


A = UnitOfElectricCurrent.AMPERE
KWH = UnitOfEnergy.KILO_WATT_HOUR
MEAS = SensorStateClass.MEASUREMENT

SENSORS = [
    Desc("status", lambda c: c.decision.reason if c.decision else None,
         device_class=SensorDeviceClass.ENUM, options=REASONS,
         attrs=lambda c: {"alarms": sorted(c.alarms), "last_trip": c.last_trip,
                          "ip_heal": c.ip_healer.last_result}),
    Desc("available_current", lambda c: round(c.decision.available, 1)
         if c.decision and c.decision.available is not None else None,
         A, SensorDeviceClass.CURRENT, MEAS),
    *[Desc(f"house_phase_{i + 1}", (lambda i: lambda c: _house_phase(c, i))(i),
           A, SensorDeviceClass.CURRENT, MEAS) for i in range(3)],
    Desc("house_max_phase", _house_max, A, SensorDeviceClass.CURRENT, MEAS),
    Desc("meter_max_phase", _meter_max, A, SensorDeviceClass.CURRENT, MEAS),
    Desc("price_now", lambda c: c.price_now(), PRICE_UNIT, None, MEAS, precision=2),
    Desc("price_min_today", lambda c: min(_today(c), default=None), PRICE_UNIT, precision=2),
    Desc("price_max_today", lambda c: max(_today(c), default=None), PRICE_UNIT, precision=2),
    Desc("price_schedule", lambda c: len(c.slots),
         attrs=lambda c: {"prices": [{"t": s.start.isoformat(), "p": round(s.price, 3)}
                                     for s in c.slots]}),
    Desc("planned_start", lambda c: c.planned_start(), device_class=SensorDeviceClass.TIMESTAMP),
    Desc("session_log", lambda c: len(c.sessions.data["log"]),
         attrs=lambda c: {"log": c.sessions.data["log"][:50]}),
    Desc("sessions_month", lambda c: c.sessions.data["sessions_month"]),
    Desc("sessions_total", lambda c: c.sessions.data["sessions_total"],
         state_class=SensorStateClass.TOTAL_INCREASING),
    Desc("energy_month", lambda c: c.sessions.data["energy_month"], KWH, SensorDeviceClass.ENERGY,
         SensorStateClass.TOTAL),
    Desc("energy_total", lambda c: c.sessions.data["energy_total"], KWH, SensorDeviceClass.ENERGY,
         SensorStateClass.TOTAL_INCREASING),
]


class ChargeUpSensor(ChargeUpEntity, SensorEntity):
    _unrecorded_attributes = frozenset({"prices", "log"})

    def __init__(self, controller: Controller, desc: Desc) -> None:
        super().__init__(controller, "sensor", desc.key)
        self.desc = desc
        self._attr_native_unit_of_measurement = desc.unit
        self._attr_device_class = desc.device_class
        self._attr_state_class = desc.state_class
        self._attr_options = desc.options
        self._attr_suggested_display_precision = desc.precision

    @property
    def native_value(self) -> Any:
        return self.desc.value(self.controller)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        return self.desc.attrs(self.controller) if self.desc.attrs else None


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    c: Controller = entry.runtime_data
    async_add_entities(
        ChargeUpSensor(c, d) for d in SENSORS
        if not (d.key.startswith("house_phase_") and int(d.key[-1]) > len(c.phase_entities))
    )
