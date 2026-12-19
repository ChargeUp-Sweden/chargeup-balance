"""Installationen (konfigurationsflödet) för ChargeUp Balance.

Tre rutor: 1) laddare och elmätare (förifyllt), 2) inställningar,
3) elområde (föreslaget från hemmets plats). Nord Pool läggs till automatiskt.
"""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    SOURCE_USER,
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import selector

from .const import (
    CHEAP_SHARE_RANGE,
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
    FUSE_RANGE,
    GUARANTEE_RANGE,
    MARGIN_RANGE,
    MAX_CURRENT_RANGE,
    NAME,
    PRICE_AREAS,
)
from .elomrade import suggest_area
from .hitta import guess_charger, guess_phases

_LOGGER = logging.getLogger(__name__)
NORDPOOL = "nordpool"


def _num(lo: int, hi: int, unit: str, step: float = 1) -> selector.NumberSelector:
    return selector.NumberSelector(
        selector.NumberSelectorConfig(
            min=lo, max=hi, step=step, unit_of_measurement=unit,
            mode=selector.NumberSelectorMode.BOX,
        )
    )


def _entity(domain: str) -> selector.EntitySelector:
    return selector.EntitySelector(selector.EntitySelectorConfig(domain=domain))


def devices_schema(hass: HomeAssistant, current: dict[str, Any]) -> vol.Schema:
    """Ruta 1: laddare och elmätare."""
    guess = {**guess_charger(hass), CONF_PHASES: guess_phases(hass)}
    val = {**guess, **current}

    def key(name: str) -> vol.Required:
        return vol.Required(name, default=val[name]) if val.get(name) else vol.Required(name)

    return vol.Schema(
        {
            key(CONF_CHARGER_STATUS): _entity("sensor"),
            key(CONF_CHARGER_CURRENT): _entity("number"),
            key(CONF_CHARGER_START): _entity("button"),
            key(CONF_CHARGER_STOP): _entity("button"),
            key(CONF_PHASES): selector.EntitySelector(
                selector.EntitySelectorConfig(domain="sensor", multiple=True)
            ),
        }
    )


def settings_schema(current: dict[str, Any]) -> vol.Schema:
    """Ruta 2: inställningar. Huvudsäkringen har inget förval: den måste stämma."""
    val = {**DEFAULTS, **current}
    fuse = (
        vol.Required(CONF_FUSE, default=current[CONF_FUSE])
        if current.get(CONF_FUSE)
        else vol.Required(CONF_FUSE)
    )
    return vol.Schema(
        {
            fuse: _num(*FUSE_RANGE, "A"),
            vol.Required(CONF_MARGIN, default=val[CONF_MARGIN]): _num(*MARGIN_RANGE, "A"),
            vol.Required(CONF_MAX_CURRENT, default=val[CONF_MAX_CURRENT]): _num(
                *MAX_CURRENT_RANGE, "A"
            ),
            vol.Required(CONF_READY_BY, default=val[CONF_READY_BY]): selector.TimeSelector(),
            vol.Required(CONF_CHEAP_SHARE, default=val[CONF_CHEAP_SHARE]): _num(
                *CHEAP_SHARE_RANGE, "%"
            ),
            vol.Required(CONF_GUARANTEE_HOURS, default=val[CONF_GUARANTEE_HOURS]): _num(
                *GUARANTEE_RANGE, "h"
            ),
        }
    )


def clean_settings(data: dict[str, Any]) -> dict[str, Any]:
    """Heltal i stället för 20.0 och klockslag som HH:MM."""
    out = dict(data)
    for k in (CONF_FUSE, CONF_MARGIN, CONF_MAX_CURRENT, CONF_CHEAP_SHARE, CONF_GUARANTEE_HOURS):
        out[k] = int(out[k])
    out[CONF_READY_BY] = str(out[CONF_READY_BY])[:5]
    return out


def check_settings(data: dict[str, Any]) -> dict[str, str]:
    errors: dict[str, str] = {}
    if data[CONF_MAX_CURRENT] > data[CONF_FUSE]:
        errors[CONF_MAX_CURRENT] = "max_over_fuse"
    elif data[CONF_FUSE] - data[CONF_MARGIN] < 6:
        errors[CONF_MARGIN] = "margin_too_big"
    return errors


async def ensure_nordpool(hass: HomeAssistant, area: str) -> tuple[str | None, str | None]:
    """Se till att Nord Pool finns med elområdet. Ger (entry_id, felkod)."""
    entries = hass.config_entries.async_entries(NORDPOOL)
    if entries:
        entry = entries[0]
        if area in entry.data.get("areas", []):
            return entry.entry_id, None
        return None, "nordpool_other_area"
    result = await hass.config_entries.flow.async_init(
        NORDPOOL, context={"source": SOURCE_USER}
    )
    if result.get("type") == "form":
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"areas": [area], "currency": "SEK"}
        )
    if result.get("type") == "create_entry":
        return result["result"].entry_id, None
    _LOGGER.warning("Nord Pool gick inte att lägga till: %s", result)
    errors = result.get("errors") or {}
    if errors.get("base") == "cannot_connect":
        return None, "nordpool_no_internet"
    return None, "nordpool_failed"


class ChargeUpBalanceConfigFlow(ConfigFlow, domain=DOMAIN):
    """Installationen."""

    VERSION = 1

    def __init__(self) -> None:
        self._devices: dict[str, Any] = {}
        self._settings: dict[str, Any] = {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        errors: dict[str, str] = {}
        if user_input is not None:
            if not 1 <= len(user_input[CONF_PHASES]) <= 3:
                errors[CONF_PHASES] = "phases_count"
            else:
                self._devices = user_input
                return await self.async_step_settings()
        return self.async_show_form(
            step_id="user",
            data_schema=devices_schema(self.hass, user_input or {}),
            errors=errors,
        )

    async def async_step_settings(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            data = clean_settings(user_input)
            errors = check_settings(data)
            if not errors:
                self._settings = data
                return await self.async_step_area()
        return self.async_show_form(
            step_id="settings",
            data_schema=settings_schema(user_input or {CONF_MAX_CURRENT: self._default_max()}),
            errors=errors,
        )

    def _default_max(self) -> int:
        """Förval: 2 A under laddarens högsta ström (16 A → 14 A), så den inte går på max."""
        st = self.hass.states.get(self._devices.get(CONF_CHARGER_CURRENT, ""))
        try:
            top = int(float(st.attributes["max"])) if st else DEFAULTS[CONF_MAX_CURRENT]
        except (KeyError, TypeError, ValueError):
            top = DEFAULTS[CONF_MAX_CURRENT]
        low, high = MAX_CURRENT_RANGE
        return max(low, min(top - 2, high))

    async def async_step_area(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        # Kartfilerna läses från disk, så det görs utanför händelseloopen.
        suggested = await self.hass.async_add_executor_job(
            suggest_area, self.hass.config.latitude, self.hass.config.longitude
        )
        if user_input is not None:
            area = user_input[CONF_AREA]
            entry_id, err = await ensure_nordpool(self.hass, area)
            if err:
                errors["base"] = err
            else:
                return self.async_create_entry(
                    title=NAME,
                    data={**self._devices, CONF_AREA: area, CONF_NORDPOOL_ENTRY: entry_id},
                    options={**self._settings, CONF_MODE: DEFAULTS[CONF_MODE]},
                )
        default = (user_input or {}).get(CONF_AREA) or suggested
        field = vol.Required(CONF_AREA, default=default) if default else vol.Required(CONF_AREA)
        return self.async_show_form(
            step_id="area",
            data_schema=vol.Schema(
                {
                    field: selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=PRICE_AREAS, mode=selector.SelectSelectorMode.LIST
                        )
                    )
                }
            ),
            description_placeholders={"suggested": suggested or "–"},
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return ChargeUpBalanceOptionsFlow()


class ChargeUpBalanceOptionsFlow(OptionsFlow):
    """Ändra inställningarna senare (samma ruta som i installationen)."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            data = clean_settings(user_input)
            errors = check_settings(data)
            if not errors:
                return self.async_create_entry(data={**self.config_entry.options, **data})
        return self.async_show_form(
            step_id="init",
            data_schema=settings_schema(user_input or dict(self.config_entry.options)),
            errors=errors,
        )
