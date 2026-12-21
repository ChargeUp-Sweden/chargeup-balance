"""Konstanter för ChargeUp Balance."""

DOMAIN = "chargeup_balance"
NAME = "ChargeUp Balance"

# --- Data (val i installationen: vilka enheter som används) ---
CONF_CHARGER_STATUS = "charger_status"
CONF_CHARGER_CURRENT = "charger_current"
CONF_CHARGER_START = "charger_start"
CONF_CHARGER_STOP = "charger_stop"
CONF_PHASES = "phases"  # lista med 1–3 strömsensorer (A) från elmätaren
CONF_AREA = "price_area"  # SE1–SE4
CONF_NORDPOOL_ENTRY = "nordpool_entry_id"

# --- Inställningar (kunden kan ändra dem senare under Inställningar) ---
CONF_FUSE = "fuse"
CONF_MARGIN = "margin"
CONF_MAX_CURRENT = "max_current"
CONF_READY_BY = "ready_by"  # "HH:MM"
CONF_CHEAP_SHARE = "cheap_share"  # procent av timmarna fram till Klar senast
CONF_GUARANTEE_HOURS = "guarantee_hours"
CONF_MODE = "mode"

DEFAULTS = {
    CONF_FUSE: 20,
    CONF_MARGIN: 3,
    CONF_MAX_CURRENT: 14,  # laddare på 16 A minus 2 A
    CONF_READY_BY: "07:00",
    CONF_CHEAP_SHARE: 35,
    CONF_GUARANTEE_HOURS: 3,
    CONF_MODE: "smart",
}

# Gränser (laddstandarden: lägst 6 A)
MIN_CURRENT = 6
FUSE_RANGE = (10, 63)
MARGIN_RANGE = (0, 10)
MAX_CURRENT_RANGE = (6, 32)
CHEAP_SHARE_RANGE = (5, 100)
GUARANTEE_RANGE = (0, 12)

# Lägen: Av / Smart / Laddar (ladda nu)
MODE_OFF = "off"
MODE_SMART = "smart"
MODE_NOW = "now"
MODES = [MODE_OFF, MODE_SMART, MODE_NOW]

PRICE_AREAS = ["SE1", "SE2", "SE3", "SE4"]

# Laddarens statusvärden (Tuya Local-profil för dé och liknande laddare)
ST_CHARGING = "charging"
ST_PLUGGED = "plugged_in"
ST_PAUSED = "paused"
ST_FAULT = "fault"
ST_IDLE = "idle"
ST_CHARGED = "charged"
ST_SLEEP = "sleep"
UNAVAILABLE_STATES = ("unavailable", "unknown")

# Tidsregler (samma som de beprövade automationerna)
RECALC_SECONDS = 20
# Startar inte laddaren efter ett tryck på Ladda (bilen är full eller tar inte emot),
# trycker vi igen först efter så här lång tid.
START_RETRY_SECONDS = 15 * 60
OVERCURRENT_SECONDS = 2
METER_LOST_STOP_SECONDS = 10
OFFLINE_ALARM_MINUTES = 2
STARTUP_CHECK_MINUTES = 3
GHOST_CHARGE_SECONDS = 30
SESSION_LOG_LENGTH = 6
