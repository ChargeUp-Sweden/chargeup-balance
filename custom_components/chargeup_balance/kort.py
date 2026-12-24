"""Bygger laddkortet som panelen visar.

Kortet pekar på integrationens egna
entiteter (chargeup_balance_*) och på kundens laddare och elmätare. Det byggs
per installation, eftersom laddarens och mätarens entiteter heter olika hos
olika kunder och antalet faser varierar.
"""

from __future__ import annotations

import json
from typing import Any

from .const import CONF_AREA, CONF_CHARGER_CURRENT, CONF_CHARGER_STATUS, CONF_PHASES

P = "chargeup_balance_"
MODE = f"select.{P}mode"
REASON = f"sensor.{P}status"
FUSE = f"number.{P}fuse"
MARGIN = f"number.{P}margin"
MAXCUR = f"number.{P}max_current"
READY = f"time.{P}ready_by"
SHARE = f"number.{P}cheap_share"
GUARANTEE = f"number.{P}guarantee_hours"
THREE = f"switch.{P}show_three_phases"
PERPHASE = f"switch.{P}show_phase_current"
STATP = f"select.{P}stat_period"
PRICE = f"sensor.{P}price_now"
PMIN = f"sensor.{P}price_min_today"
PMAX = f"sensor.{P}price_max_today"
SCHEDULE = f"sensor.{P}price_schedule"
PLANNED = f"sensor.{P}planned_start"
LOG = f"sensor.{P}session_log"
S_MONTH = f"sensor.{P}sessions_month"
S_TOTAL = f"sensor.{P}sessions_total"
E_MONTH = f"sensor.{P}energy_month"
E_TOTAL = f"sensor.{P}energy_total"
HOUSE_MAX = f"sensor.{P}house_max_phase"
METER_MAX = f"sensor.{P}meter_max_phase"

PHASE_COLORS = ["#ff6b6b", "#2ec4b6", "#4ea8de"]
BAD = "['unavailable','unknown','none']"
POPUP_STYLE = (
    ".bubble-pop-up, .bubble-pop-up-background { border-radius: 42px !important; } "
    ".bubble-pop-up { bottom: 16px !important; max-height: calc(100dvh - 80px) !important; } "
    ".bubble-pop-up-container { overflow-y: auto !important; max-height: 100%; }"
)
DAY_LINES = {
    "entity": "", "name": "Dygn", "yaxis": "y9", "showlegend": False, "hoverinfo": "skip",
    "line": {"width": 1, "dash": "dot", "color": "#9aa0a6"},
    "x": "$fn ({}) => { let d=new Date(); d.setHours(0,0,0,0); let out=[]; "
         "for(let i=-7;i<=1;i++){ let m=new Date(d); m.setDate(d.getDate()+i); out.push(m,m,null);} return out; }",
    "y": "$fn ({}) => { let out=[]; for(let i=-7;i<=1;i++){ out.push(0,1,null);} return out; }",
}
LAYOUT = {
    # Skalan går från 0 till kundens huvudsäkring + 3 A och följer säkringsinställningen.
    "yaxis": {"title": {"text": ""}, "fixedrange": True,
              "range": f"$ex [0, parseFloat(hass.states['{FUSE}'].state) + 3]"},
    "xaxis": {"tickangle": 0, "nticks": 6, "tickformat": "%H:%M"},
    "yaxis2": {"title": {"text": ""}, "overlaying": "y", "side": "right", "showgrid": False,
               "fixedrange": True, "rangemode": "tozero"},
    "legend": {"orientation": "h", "x": 0.5, "xanchor": "center", "y": -0.23, "yanchor": "top",
               "font": {"size": 8}, "traceorder": "normal", "entrywidthmode": "fraction",
               "entrywidth": 0.33},
    "margin": {"t": 22, "b": 62, "l": 48, "r": 52},
    "height": 257,
    "yaxis9": {"overlaying": "y", "visible": False, "fixedrange": True, "range": [0, 1]},
    "annotations": [
        {"text": "A", "xref": "paper", "yref": "paper", "x": -0.05, "y": 1, "xanchor": "center",
         "yanchor": "bottom", "showarrow": False, "font": {"size": 12}},
        {"text": "kr/kWh", "xref": "paper", "yref": "paper", "x": 1, "y": 1, "xanchor": "left",
         "yanchor": "bottom", "showarrow": False, "font": {"size": 12}},
    ],
}


def _mean(entity: str, name: str, **extra: Any) -> dict[str, Any]:
    return {"entity": entity, "name": name, "statistic": "mean", "period": "5minute", **extra}


# Säkring och arbetstak ritas som raka linjer över hela diagrammet, från inställningens
# värde just nu. De hänger alltså inte på någon historik.
SPAN = ("$fn ({}) => { const n=Date.now(); "
        "return [new Date(n-8*86400e3), new Date(n+2*86400e3)]; }")


def _level(name: str, expr: str, line: dict[str, Any]) -> dict[str, Any]:
    # yaxis "y": linjerna saknar enhet och skulle annars få en egen, dold skala.
    return {"entity": "", "name": name, "x": SPAN, "hoverinfo": "skip", "yaxis": "y",
            "y": f"$fn ({{hass}}) => {{ const v={expr}; return [v,v]; }}", "line": line}


def _limit_lines(price: str) -> list[dict[str, Any]]:
    """Pris, säkring och arbetstak, gemensamt för alla grafer."""
    fuse = f"parseFloat(hass.states['{FUSE}'].state)"
    margin = f"parseFloat(hass.states['{MARGIN}'].state)"
    return [
        _mean(price, "Pris", yaxis="y2", line={"color": "#8c52ff", "width": 2, "shape": "hv"}),
        _level("Säkring", fuse, {"color": "#e5342a", "width": 2}),
        _level("Arbetstak", f"{fuse}-{margin}", {"color": "#ff9f1c", "width": 2, "dash": "dash"}),
        DAY_LINES,
    ]


# Husets last räknas i diagrammet direkt ur elmätarens och laddarens egen historik.
# Då syns timmarna före installationen också, och inget börjar om från noll.
JS_AT = ("function at(v,t){ if(!v||!v.xs||!v.xs.length) return null; let lo=0,hi=v.xs.length-1,r=null; "
         "while(lo<=hi){const m=(lo+hi)>>1; if(+v.xs[m]<=+t){r=m;lo=m+1;}else hi=m-1;} "
         "return r===null?null:v.ys[r]; } "
         # Laddarens uppmätta ström på fas i i rad k av historiken. Laddaren rapporterar en gång
         # i minuten, så direkt efter start lånas nästa mätning. Saknas mätning: inställd ström.
         "function amp(vars,i,k){ const s=vars.st, st=s.states[k]; if(!st||st.state!=='charging') return 0; "
         "const read=r=>{ const m=r&&r.attributes&&r.attributes.metrics, p=m&&m['L'+(i+1)]; return p?p[1]/10:null; }; "
         "const a=read(st); if(a===null) return parseFloat(at(vars.cur,s.xs[k]))||0; if(a>0) return a; "
         "for(let j=k+1;j<s.xs.length&&+s.xs[j]-+s.xs[k]<=120000;j++){ "
         "if(!['charging','plugged_in'].includes(s.states[j].state)) break; const b=read(s.states[j]); if(b>0) return b; } "
         "return 0; } "
         # Medelvärdet över samma 5 minuter som elmätarens medelvärde, så att start och stopp
         # mitt i en period inte hamnar på huset.
         "function own(vars,i,t){ const s=vars.st; if(!s||!s.xs||!s.xs.length) return 0; "
         "const a=+t, b=Math.min(a+300000,Date.now()); if(b<=a) return 0; "
         "let lo=0,hi=s.xs.length-1,k=0; while(lo<=hi){const m=(lo+hi)>>1; if(+s.xs[m]<=a){k=m;lo=m+1;}else hi=m-1;} "
         "let sum=0; for(;k<s.xs.length&&+s.xs[k]<b;k++){ const from=Math.max(a,+s.xs[k]), "
         "to=k+1<s.xs.length?Math.min(b,+s.xs[k+1]):b; if(to>from) sum+=amp(vars,i,k)*(to-from); } "
         "return sum/(b-a); } ")


def _sources(phases: list[str], status: str, current: str) -> list[dict[str, Any]]:
    """Mätarens faser, laddarens status med uppmätt ström och inställd ström, gömda men lästa av kurvorna."""
    return [
        *[_mean(e, f"l{i}", internal=True, filters=[{"store_var": f"l{i}"}])
          for i, e in enumerate(phases)],
        {"entity": status, "attribute": "metrics", "internal": True, "filters": [{"store_var": "st"}]},
        {"entity": current, "internal": True, "filters": [{"store_var": "cur"}]},
    ]


def _derived(name: str, value_js: str, **extra: Any) -> dict[str, Any]:
    """En kurva vars värde vid varje tidpunkt t räknas fram av value_js."""
    return {"entity": "", "name": name, "x": "$fn ({vars}) => vars.l0.xs", "yaxis": "y",
            "y": f"$fn ({{vars}}) => {{ {JS_AT}return vars.l0.xs.map(t => {value_js}); }}", **extra}


def _meter_js(i: int) -> str:
    return f"(parseFloat(at(vars.l{i},t))||0)"


def _house_js(i: int) -> str:
    return f"Math.max({_meter_js(i)}-own(vars,{i},t),0)"


def _plotly(entities: list[dict[str, Any]], price: str) -> dict[str, Any]:
    return {"type": "custom:plotly-graph", "hours_to_show": "12h", "refresh_interval": 60,
            "entities": [*entities, *_limit_lines(price)], "layout": LAYOUT,
            "config": {"scrollZoom": True, "displayModeBar": False}}


def _tile(primary: str, secondary: str, icon: str, color: str, **extra: Any) -> dict[str, Any]:
    return {"type": "custom:mushroom-template-card", "primary": primary, "secondary": secondary,
            "icon": icon, "icon_color": color, **extra}


def _action(entity: str, option: str) -> dict[str, Any]:
    return {"action": "perform-action", "perform_action": "select.select_option",
            "target": {"entity_id": entity}, "data": {"option": option}}


def build_card(data: dict[str, Any], price_entity: str | None = None) -> dict[str, Any]:
    """Hela laddkortet för en installation.

    price_entity är Nord Pools egen sensor för aktuellt pris. Den har historik, så
    priskurvan fyller hela diagrammet. Saknas den används integrationens egen.
    """
    price = price_entity or PRICE
    st = data[CONF_CHARGER_STATUS]
    cur = data[CONF_CHARGER_CURRENT]
    phases: list[str] = list(data[CONF_PHASES])
    p1 = phases[0]
    metrics = f"(state_attr('{st}','metrics') or {{}})"
    kw = f"(({metrics}.get('p',0)|float(0))/10)"
    amps = (f"{{% set m = {metrics} %}}{{% set a = [" +
            ",".join(f"(m.get('L{i}',[0,0,0])[1])|float(0)" for i in (1, 2, 3)) +
            "]|max / 10 %}")
    is_off = f"is_state('{MODE}','off')"

    online = {"type": "grid", "columns": 2, "square": False, "cards": [
        _tile("Laddare",
              f"{{% set s = states('{st}') %}}{{{{ 'Ingen kontakt' if s in {BAD} else ('Fel' if s=='fault' else 'Online') }}}}",
              "mdi:ev-station",
              f"{{% set s = states('{st}') %}}{{{{ 'red' if s in {BAD} or s=='fault' else 'green' }}}}",
              entity=st, tap_action={"action": "more-info"}),
        _tile("P1-sensor",
              f"{{{{ 'Ingen kontakt' if states('{p1}') in {BAD} else 'Online' }}}}",
              "mdi:meter-electric",
              f"{{{{ 'red' if states('{p1}') in {BAD} else 'green' }}}}",
              entity=p1, tap_action={"action": "more-info"}),
    ]}

    def banner(title: str, text: str, entity: str) -> dict[str, Any]:
        return _tile(title, text, "mdi:alert", "red", multiline_secondary=True,
                     grid_options={"columns": 12},
                     visibility=[{"condition": "state", "entity": entity,
                                  "state": ["unavailable", "unknown"]}])

    status = _tile(
        f"{{% if {is_off} %}}Av{{% else %}}{{% set s = states('{st}') %}}"
        "{{ {'charging':'Laddar','paused':'Pausad','waiting':'Väntar på bil','plugged_in':'Inkopplad',"
        "'charged':'Fulladdad','idle':'Vilar','sleep':'Vilar','fault':'Fel'}.get(s, s) }}{% endif %}",
        f"{{% set s = states('{st}') %}}{{% set r = states('{REASON}') %}}"
        f"{{% set ps = states('{PLANNED}') %}}"
        f"{{% if {is_off} %}}Laddning avstängd"
        f"{{% elif s == 'charging' %}}{{{{ {kw}|round(1) }}}} kW · {{{{ states('{cur}') }}}} A/fas"
        "{% elif r == 'meter_lost' %}Pausad – elmätaren svarar inte"
        "{% elif r == 'no_capacity' %}Pausad – för hög last"
        "{% elif r == 'waiting_price' %}Väntar på billig el"
        "{% if ps not in ['unknown','unavailable','none',''] %} · start ca "
        "{{ as_timestamp(ps)|timestamp_custom('%H:%M') }}{% endif %}"
        "{% elif s == 'charged' %}Fulladdad – klar"
        "{% elif s == 'waiting' %}Redo, väntar på bilen"
        "{% elif s in ['idle','sleep'] %}Ingen bil inkopplad"
        "{% elif s == 'plugged_in' %}Bilen är inkopplad"
        "{% else %}{{ s }}{% endif %}",
        "mdi:ev-station",
        f"{{% if {is_off} %}}grey{{% else %}}{{% set s = states('{st}') %}}"
        "{% if s in ['charging','charged'] %}green{% elif s == 'paused' %}orange"
        "{% elif s == 'fault' %}red{% else %}blue{% endif %}{% endif %}",
        multiline_secondary=True, grid_options={"columns": 12},
    )

    modes = {"type": "horizontal-stack", "cards": [
        _tile(label, "", icon,
              f"{{{{ '{color}' if is_state('{MODE}','{opt}') else 'grey' }}}}",
              tap_action=_action(MODE, opt), grid_options={"columns": 4}, vertical=True,
              card_mod={"style": "ha-card { --ha-tile-info-primary-font-size: 12px; }"})
        for label, opt, icon, color in (("Av", "off", "mdi:power", "red"),
                                         ("Smart", "smart", "mdi:brain", "green"),
                                         ("Laddar", "now", "mdi:flash", "blue"))
    ]}

    figure_cards = [
        _tile(f"{{{{ {kw}|round(1) }}}} kW", "Effekt nu", "mdi:lightning-bolt",
              f"{{{{ 'green' if {kw} > 0.1 else 'grey' }}}}", grid_options={"columns": 6}),
        _tile(f"{amps}{{{{ a|round(1) }}}} A", "Laddström nu", "mdi:current-ac",
              f"{amps}{{{{ 'green' if a > 0.1 else 'grey' }}}}", grid_options={"columns": 6}),
        _tile(f"{{{{ states('{METER_MAX}')|float(0)|round(1) }}}} A",
              f"Högsta fas (av {{{{ states('{FUSE}')|int(0) }}}} A säkring)", "mdi:fuse",
              f"{{% set m = states('{METER_MAX}')|float(0) %}}{{% set f = states('{FUSE}')|float(0) %}}"
              "{% if m > f-1 %}red{% elif m > f-4 %}orange{% else %}green{% endif %}",
              grid_options={"columns": 6}),
        _tile(f"{{{{ states('{PRICE}')|float(0)|round(2) }}}} kr", "Elpris nu", "mdi:cash",
              f"{{% set p = states('{PRICE}')|float(0) %}}{{% set lo = states('{PMIN}')|float(0) %}}"
              f"{{% set hi = states('{PMAX}')|float(0) %}}{{% set d = hi-lo %}}"
              "{% set r = ((p-lo)/d) if d>0 else 0 %}"
              "{% if r<0.34 %}green{% elif r<0.67 %}orange{% else %}red{% endif %}",
              grid_options={"columns": 6}),
    ]
    # De fyra mätrutorna står i en gemensam ruta, utan egna kanter.
    for c in figure_cards:
        c["card_mod"] = {"style": "ha-card { border: none !important; background: none !important; "
                                  "box-shadow: none !important; }"}
    figures = {"type": "vertical-stack",
               "cards": [{"type": "grid", "columns": 2, "square": False, "cards": figure_cards}],
               "card_mod": {"style": ":host { display: block; --row-height: 44px; --grid-card-gap: 4px; "
                                     "border: 1px solid var(--ha-card-border-color, var(--divider-color)); "
                                     "border-radius: var(--ha-card-border-radius, 12px); "
                                     "background: var(--ha-card-background, var(--card-background-color)); }"}}

    meter_phases = [
        _mean(e, f"L{i + 1}", line={"color": PHASE_COLORS[i], "width": 2}, fill="tozeroy",
              fillcolor="rgba(130,195,245,0.12)")
        for i, e in enumerate(phases)
    ]
    per_phase = {"type": "vertical-stack",
                 "visibility": [{"condition": "state", "entity": PERPHASE, "state": "on"}],
                 "cards": [{"type": "heading", "heading": "Ström per fas – hus (elmätaren)",
                            "icon": "mdi:sine-wave"}, _plotly(meter_phases, price)]}

    def view_badge(name: str, selected_when: str, other: str, service: str | None,
                   grey: bool) -> dict[str, Any]:
        """Ett av valen "Total" / "3 faser" i rubriken, som en radioknapp."""
        selected = selected_when == other
        badge: dict[str, Any] = {
            "type": "entity", "entity": THREE, "name": name, "state_content": "name",
            "show_icon": True, "show_state": True,
            "icon": "mdi:radiobox-marked" if selected else "mdi:radiobox-blank",
            "tap_action": ({"action": "none"} if service is None else
                           {"action": "perform-action", "perform_action": service,
                            "target": {"entity_id": THREE}}),
            "visibility": [{"condition": "state", "entity": THREE, "state": other}],
        }
        if grey:
            badge["color"] = "var(--secondary-text-color)"
        return badge

    view_toggle = {
        "type": "heading", "heading": "Hus + laddning", "heading_style": "title", "badges": [
            view_badge("Total", "off", "off", None, False),
            view_badge("Total", "off", "on", "switch.turn_off", True),
            view_badge("3 faser", "on", "on", None, True),
            view_badge("3 faser", "on", "off", "switch.turn_on", False),
        ]}
    n = len(phases)
    sources = _sources(phases, st, cur)
    house_max = "Math.max(" + ",".join(_house_js(i) for i in range(n)) + ")"
    meter_max = "Math.max(" + ",".join(_meter_js(i) for i in range(n)) + ")"
    charge_fill = _derived("Laddning", meter_max, line={"color": "rgba(0,0,0,0)", "width": 0},
                           fill="tonexty", fillcolor="rgba(76,201,140,0.55)")
    one_line = _plotly([
        *sources,
        _derived("Hus", house_max, line={"color": "#4ea8de", "width": 2}, fill="tozeroy",
                 fillcolor="rgba(120,190,240,0.55)"),
        charge_fill,
    ], price)
    three_lines = _plotly([
        *sources,
        *[_derived(f"L{i + 1}", _house_js(i), line={"color": PHASE_COLORS[i], "width": 2})
          for i in range(n)],
        _derived("baslinje", house_max, line={"color": "rgba(0,0,0,0)", "width": 0},
                 showlegend=False),
        charge_fill,
    ], price)
    graphs = [
        view_toggle,
        {"type": "conditional", "conditions": [{"condition": "state", "entity": THREE, "state": "off"}],
         "card": one_line},
        {"type": "conditional", "conditions": [{"condition": "state", "entity": THREE, "state": "on"}],
         "card": three_lines},
    ]

    buttons = {"type": "horizontal-stack", "cards": [
        _tile(name, "", icon, color, tap_action={"action": "navigate", "navigation_path": f"#{h}"})
        for name, icon, color, h in (("Inställningar", "mdi:cog", "blue", "installningar"),
                                     ("Statistik", "mdi:chart-bar", "green", "statistik"),
                                     ("Elpris", "mdi:chart-line", "orange", "elpris"))
    ]}

    settings = {"type": "custom:bubble-card", "card_type": "pop-up", "hash": "#installningar",
                "name": "Inställningar", "icon": "mdi:cog", "styles": POPUP_STYLE, "cards": [
                    {"type": "entities", "entities": [
                        {"entity": READY, "name": "Klar senast"},
                        {"entity": MAXCUR, "name": "Max laddström (A)"},
                        {"entity": FUSE, "name": "Huvudsäkring (A)"},
                        {"entity": MARGIN, "name": "Marginal (A)"},
                        {"entity": SHARE, "name": "Billigaste andel av timmarna (%)"},
                        {"entity": GUARANTEE, "name": "Garantitid före Klar senast (h)"},
                        {"entity": THREE, "name": "Vy: tre faser"},
                        {"entity": PERPHASE, "name": "Visa ström per fas"},
                    ]}]}

    def stat(value: str, label: str, icon: str, color: str) -> dict[str, Any]:
        return _tile(value, label, icon, color, layout="vertical")

    def chip(label: str, opt: str, icon: str) -> dict[str, Any]:
        return {"type": "template", "content": label, "icon": icon,
                "icon_color": f"{{{{ 'blue' if is_state('{STATP}','{opt}') else 'disabled' }}}}",
                "tap_action": _action(STATP, opt)}

    def period(opt: str, card: dict[str, Any]) -> dict[str, Any]:
        return {"type": "conditional",
                "conditions": [{"condition": "state", "entity": STATP, "state": opt}], "card": card}

    def apex_energy(span: str, title: str, offset: str, per: str, width: str, fmt: str) -> dict[str, Any]:
        return {"type": "custom:apexcharts-card", "graph_span": span,
                "header": {"show": True, "title": title, "show_states": False},
                "series": [{"entity": E_TOTAL, "name": "Energi", "type": "column", "color": "#17b0c4",
                            "offset": offset, "statistics": {"type": "change", "period": per}}],
                "apex_config": {"chart": {"height": 210},
                                "plotOptions": {"bar": {"borderRadius": 3, "columnWidth": width}},
                                "dataLabels": {"enabled": False}, "legend": {"show": False}, "noData": {"text": "Inga laddpass ännu"},
                                "xaxis": {"labels": {"format": fmt}}, "grid": {"show": False}}}

    week = {"type": "custom:apexcharts-card", "graph_span": "167h", "span": {"start": "isoWeek"},
            "header": {"show": True, "title": "Denna vecka (kWh)", "show_states": False},
            "series": [{"entity": LOG, "name": "Pass", "type": "column", "color": "#17b0c4",
                        "data_generator":
                            "var L=entity.attributes.log||[]; var y=new Date().getFullYear(); var m={}; "
                            "L.forEach(function(e){var d=String(e.date||'').split('-'); if(d.length<2){return;} "
                            "var k=new Date(y,parseInt(d[0],10)-1,parseInt(d[1],10)).getTime(); "
                            "m[k]=(m[k]||0)+(parseFloat(e.kwh)||0);}); "
                            "return Object.keys(m).map(function(k){return [parseInt(k,10), m[k]];});"}],
            "apex_config": {"chart": {"height": 210},
                            "plotOptions": {"bar": {"borderRadius": 3, "columnWidth": "22.5%"}},
                            "dataLabels": {"enabled": False}, "legend": {"show": False}, "noData": {"text": "Inga laddpass ännu"},
                            "xaxis": {"type": "datetime", "labels": {"format": "ddd"}},
                            "yaxis": {"min": 0}, "grid": {"show": False}}}

    log_md = (
        "### Laddpass &emsp;&emsp;&emsp; <small>🔌 inkopplad &nbsp;&nbsp; 🔋 laddning</small>\n"
        "{% set mon = ['jan','feb','mar','apr','maj','jun','jul','aug','sep','okt','nov','dec'] %}\n"
        f"{{% set log = state_attr('{LOG}','log') or [] %}}\n"
        "{% if log | length == 0 %}\n"
        "_Inga loggade pass ännu – varje avslutat pass loggas automatiskt här._\n"
        "{% else %}\n"
        "{% for e in log %}{% set dp = e.date.split('-') %}{% set iks = e.plugged %}"
        "{% set ikmin = e.plugged_min|int(0) %}"
        "{% set iksm = (iks.split(':')[0]|int(0))*60 + (iks.split(':')[-1]|int(0)) %}"
        "{% set ikslutm = (iksm + ikmin) % 1440 %}"
        "**{{ dp[1]|int }} {{ mon[dp[0]|int - 1] }}** · ⚡ **{{ (e.kwh|string)|replace('.',',') }} kWh**<br>"
        "🔌 {{ iks }} → {{ '%02d:%02d'|format(ikslutm//60, ikslutm%60) }} · "
        "{{ ikmin//60 }} h {{ '%02d'|format(ikmin%60) }} m &nbsp; "
        "{% if e.charge_start != '--' %}🔋 {{ e.charge_start }} → {{ e.charge_end }} · "
        "{{ e.charge_min|int(0)//60 }} h {{ '%02d'|format(e.charge_min|int(0)%60) }} m"
        "{% else %}🔋 ingen laddning{% endif %}<br><br>\n"
        "{% endfor %}{% endif %}"
    )

    statistics = {"type": "custom:bubble-card", "card_type": "pop-up", "hash": "#statistik",
                  "name": "Statistik", "icon": "mdi:chart-bar", "styles": POPUP_STYLE, "cards": [
                      {"type": "grid", "columns": 2, "square": False, "cards": [
                          stat(f"{{{{ states('{S_MONTH}')|int(0) }}}}", "Pass denna månad",
                               "mdi:ev-station", "#17b0c4"),
                          stat(f"{{{{ states('{E_MONTH}')|float(0)|round(1) }}}} kWh", "Energi denna månad",
                               "mdi:lightning-bolt", "#17b0c4"),
                          stat(f"{{{{ states('{S_TOTAL}')|int(0) }}}}", "Pass totalt", "mdi:counter", "#9aa0a6"),
                          stat(f"{{{{ states('{E_TOTAL}')|float(0)|round(1) }}}} kWh", "Energi totalt",
                               "mdi:lightning-bolt", "#9aa0a6"),
                      ]},
                      {"type": "vertical-stack", "cards": [
                          {"type": "custom:mushroom-chips-card", "alignment": "center", "chips": [
                              chip("Vecka", "week", "mdi:calendar-week"),
                              chip("30D", "30d", "mdi:calendar-month"),
                              chip("1Y", "1y", "mdi:calendar"),
                          ]},
                          period("week", week),
                          period("30d", apex_energy("30d", "30 dagar", "+24h", "day", "45%", "d/M")),
                          period("1y", apex_energy("1y", "1 år", "+384h", "month", "38%", "MMM")),
                      ]},
                      {"type": "markdown", "content": log_md},
                  ]}

    price_gen = (
        "var s=entity.attributes.prices; if(!s||!s.length) return [];var now=Date.now();var lo=null,hi=null;"
        "s.forEach(function(x){var t=new Date(x.t).getTime();if(t>=now){if(lo===null||x.p<lo)lo=x.p;"
        "if(hi===null||x.p>hi)hi=x.p;}});if(lo===null){lo=s[0].p;hi=s[0].p;s.forEach(function(x){"
        "if(x.p<lo)lo=x.p;if(x.p>hi)hi=x.p;});}var r=hi-lo;return s.map(function(x){var c=(r<=0)?'#e8a33d':"
        "(x.p<lo+r/3?'#1D9E75':(x.p<lo+2*r/3?'#e8a33d':'#e5645f'));"
        "return {x:new Date(x.t).getTime(),y:x.p,fillColor:c};});"
    )
    prices = {"type": "custom:bubble-card", "card_type": "pop-up", "hash": "#elpris",
              "name": "Elpris", "icon": "mdi:cash-clock", "styles": POPUP_STYLE, "cards": [
                  {"type": "custom:apexcharts-card", "graph_span": "2d", "span": {"start": "day"},
                   "now": {"show": True, "color": "#1565ff"},
                   "header": {"show": True, "title": f"Elpris {data.get(CONF_AREA, '')} (kr/kWh)".replace("  ", " "), "show_states": True,
                              "colorize_states": True},
                   "series": [
                       {"entity": SCHEDULE, "name": "Pris", "type": "column", "data_generator": price_gen,
                        "show": {"in_header": False}},
                       {"entity": PRICE, "name": "Nu", "show": {"in_chart": False, "in_header": True}},
                   ],
                   "apex_config": {"chart": {"height": 240}, "plotOptions": {"bar": {"columnWidth": "92%"}},
                                   "dataLabels": {"enabled": False}, "legend": {"show": False}, "noData": {"text": "Inga elpriser ännu"},
                                   "xaxis": {"labels": {"format": "HH", "datetimeUTC": False}},
                                   "yaxis": {"decimalsInFloat": 2}, "grid": {"show": False},
                                   "tooltip": {"x": {"format": "ddd HH:mm"}}},
                   "card_mod": {"style": ".apexcharts-xaxis-annotations line { stroke-width: 2px !important; "
                                         "stroke-dasharray: 0 !important; }\n"},
                   "update_interval": "10min"},
              ]}

    return {
        "type": "vertical-stack",
        "cards": [
            online,
            banner("Elmätaren svarar inte",
                   "Laddning pausad – kontrollera elmätarens ström och wifi", p1),
            banner("Laddaren svarar inte",
                   "Ingen kontakt med laddaren – kontrollera dess ström och wifi", st),
            modes, status, figures, per_phase, *graphs, buttons, settings, statistics, prices,
        ],
        "card_mod": {"style": ":host {\n  display: block;\n  border: 1px solid var(--divider-color);\n"
                              "  border-radius: 20px;\n  padding: 12px 12px 6px 12px;\n"
                              "  background: var(--card-background-color);\n"
                              "  box-shadow: 0 2px 10px rgba(0,0,0,0.08);\n}\n"},
    }


# Kortfiler som kortet behöver, med den korttyp som visar att filen är inläst.
NEEDED_CARDS = {
    "mushroom-template-card": "Mushroom",
    "bubble-card": "Bubble Card",
    "plotly-graph": "Plotly Graph Card",
    "apexcharts-card": "ApexCharts Card",
    "card-mod": "card-mod",
}


def card_json(data: dict[str, Any]) -> str:
    return json.dumps(build_card(data), ensure_ascii=False)
