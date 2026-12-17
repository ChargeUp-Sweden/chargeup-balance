"""Reglagen i Inställningar: läge, säkring, marginal, ström, Klar senast, andel, garanti.

Allt sparas i integrationens egen installation, så det följer med vid uppdateringar.
"""

from __future__ import annotations

from datetime import time

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.components.select import SelectEntity
from homeassistant.components.switch import SwitchEntity
from homeassistant.components.time import TimeEntity
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfElectricCurrent, UnitOfTime

from .const import (
    CHEAP_SHARE_RANGE,
    CONF_CHEAP_SHARE,
    CONF_FUSE,
    CONF_GUARANTEE_HOURS,
    CONF_MARGIN,
    CONF_MAX_CURRENT,
    CONF_MODE,
    CONF_READY_BY,
    FUSE_RANGE,
    GUARANTEE_RANGE,
    MARGIN_RANGE,
    MAX_CURRENT_RANGE,
    MODES,
)
from .entity import ChargeUpEntity

STAT_PERIODS = ["week", "30d", "1y"]
CONF_STAT_PERIOD = "stat_period"
CONF_SHOW_THREE_PHASES = "show_three_phases"
CONF_SHOW_PHASE_CURRENT = "show_phase_current"


class ModeSelect(ChargeUpEntity, SelectEntity):
    _attr_options = MODES

    def __init__(self, controller) -> None:
        super().__init__(controller, "select", CONF_MODE)

    @property
    def current_option(self) -> str:
        return self.controller.options[CONF_MODE]

    async def async_select_option(self, option: str) -> None:
        await self.controller.async_set_option(CONF_MODE, option)


class StatPeriodSelect(ChargeUpEntity, SelectEntity):
    """Vilken period statistiken i kortet visar (bara visning)."""

    _attr_options = STAT_PERIODS
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, controller) -> None:
        super().__init__(controller, "select", CONF_STAT_PERIOD)

    @property
    def current_option(self) -> str:
        return self.controller.entry.options.get(CONF_STAT_PERIOD, "week")

    async def async_select_option(self, option: str) -> None:
        await self.controller.async_set_option(CONF_STAT_PERIOD, option)


NUMBERS = [
    (CONF_FUSE, FUSE_RANGE, UnitOfElectricCurrent.AMPERE),
    (CONF_MARGIN, MARGIN_RANGE, UnitOfElectricCurrent.AMPERE),
    (CONF_MAX_CURRENT, MAX_CURRENT_RANGE, UnitOfElectricCurrent.AMPERE),
    (CONF_CHEAP_SHARE, CHEAP_SHARE_RANGE, PERCENTAGE),
    (CONF_GUARANTEE_HOURS, GUARANTEE_RANGE, UnitOfTime.HOURS),
]


class SettingNumber(ChargeUpEntity, NumberEntity):
    _attr_mode = NumberMode.BOX
    _attr_native_step = 1
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, controller, key: str, rng: tuple[int, int], unit: str) -> None:
        super().__init__(controller, "number", key)
        self._attr_native_min_value, self._attr_native_max_value = rng
        self._attr_native_unit_of_measurement = unit

    @property
    def native_value(self) -> float:
        return self.controller.options[self._key]

    async def async_set_native_value(self, value: float) -> None:
        o = self.controller.options
        value = int(value)
        # Samma skydd som i installationen
        if self._key == CONF_MAX_CURRENT:
            value = min(value, int(o[CONF_FUSE]))
        if self._key == CONF_MARGIN:
            value = min(value, int(o[CONF_FUSE]) - 6)
        await self.controller.async_set_option(self._key, value)


class ReadyByTime(ChargeUpEntity, TimeEntity):
    def __init__(self, controller) -> None:
        super().__init__(controller, "time", CONF_READY_BY)

    @property
    def native_value(self) -> time:
        h, m = (int(x) for x in self.controller.options[CONF_READY_BY].split(":")[:2])
        return time(h, m)

    async def async_set_value(self, value: time) -> None:
        await self.controller.async_set_option(CONF_READY_BY, value.strftime("%H:%M"))


class ViewSwitch(ChargeUpEntity, SwitchEntity):
    """Visningsval i kortet (tre faser / ström per fas)."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, controller, key: str) -> None:
        super().__init__(controller, "switch", key)

    @property
    def is_on(self) -> bool:
        return bool(self.controller.entry.options.get(self._key, False))

    async def async_turn_on(self, **kwargs) -> None:
        await self.controller.async_set_option(self._key, True)

    async def async_turn_off(self, **kwargs) -> None:
        await self.controller.async_set_option(self._key, False)
