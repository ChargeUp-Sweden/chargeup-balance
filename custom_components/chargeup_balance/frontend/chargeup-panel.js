// ChargeUp Balance – sidopanelen som visar laddkortet.
// Kortet byggs av integrationen och skickas in som panel.config.card.

const STATIC = "/chargeup_balance_static";
const PANEL_PATH = "chargeup-balance";
const RELOADED_KEY = "chargeup-balance-reloaded";

// Den version av panelen som körs just nu (adressen slutar på ?v=0.1.9 osv).
const MY_VERSION = new URL(import.meta.url).searchParams.get("v");

// Efter en uppdatering startar HA om, men appen laddar inte om sidan. Den gamla
// panelkoden ligger då kvar tills appen stängs. Panelen jämför därför sin egen
// version med den HA anger och laddar om sidan en gång när de skiljer sig.
function reloadIfOutdated(moduleUrl) {
  if (!moduleUrl || !MY_VERSION) return;
  const wanted = new URL(moduleUrl, location.origin).searchParams.get("v");
  if (!wanted || wanted === MY_VERSION) return;
  if (sessionStorage.getItem(RELOADED_KEY) === wanted) return; // bara en gång per version
  sessionStorage.setItem(RELOADED_KEY, wanted);
  location.reload();
}

function moduleUrlOf(panel) {
  return panel && panel.config && panel.config._panel_custom && panel.config._panel_custom.module_url;
}

class ChargeUpBalancePanel extends HTMLElement {
  constructor() {
    super();
    this._loaded = false;
    this._loading = false;
    this._onNavigate = this._onNavigate.bind(this);
  }

  set hass(hass) {
    this._hass = hass;
    reloadIfOutdated(moduleUrlOf(hass.panels && hass.panels[PANEL_PATH]));
    if (this._card) this._card.hass = hass;
    this._updateLogo();
    this._start();
  }

  set panel(panel) {
    reloadIfOutdated(moduleUrlOf(panel));
    const changed = this._panel && JSON.stringify(this._panel.config) !== JSON.stringify(panel.config);
    this._panel = panel;
    if (changed && this._card) this._card.config = panel.config.card;
    this._start();
  }

  set narrow(narrow) {
    this._narrow = narrow;
    if (this._menu) this._menu.narrow = narrow;
  }

  connectedCallback() {
    this.addEventListener("hass-navigate", this._onNavigate);
    if (!this._root) this._build();
  }

  disconnectedCallback() {
    this.removeEventListener("hass-navigate", this._onNavigate);
  }

  // Popupknapparna navigerar till "#installningar" osv. Utanför en dashboard
  // byter vi bara adressens #-del själva, så att Bubble Card öppnar popupen.
  _onNavigate(ev) {
    const path = ev.detail && ev.detail.path;
    if (typeof path !== "string" || !path.startsWith("#")) return;
    ev.preventDefault();
    ev.stopPropagation();
    history.pushState(null, "", location.pathname + location.search + path);
    window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
  }

  _build() {
    this._root = this.attachShadow({ mode: "open" });
    this._root.innerHTML = `
      <style>
        :host { display: block; min-height: 100vh; background: var(--primary-background-color); }
        .top { display: flex; align-items: center; gap: 8px; height: var(--header-height, 56px);
               padding: 0 8px; background: var(--app-header-background-color, var(--primary-background-color));
               color: var(--app-header-text-color, var(--primary-text-color)); }
        .top .menu { flex: none; }
        .logo { height: 28px; width: auto; display: block; margin: 0 auto; flex: 0 1 auto; min-width: 0; max-width: 100%; object-fit: contain; }
        .spacer { width: 48px; flex: none; }
        .wrap { max-width: 560px; margin: 0 auto; padding: 12px 12px 32px; }
        .msg { padding: 16px; border-radius: 12px; background: var(--card-background-color);
               color: var(--primary-text-color); line-height: 1.5; }
        .msg b { display: block; margin-bottom: 4px; }
      </style>
      <div class="top">
        <ha-menu-button class="menu"></ha-menu-button>
        <img class="logo" alt="ChargeUp Sweden">
        <div class="spacer"></div>
      </div>
      <div class="wrap"><div class="msg">Laddar …</div></div>`;
    this._menu = this._root.querySelector("ha-menu-button");
    this._logo = this._root.querySelector(".logo");
    this._wrap = this._root.querySelector(".wrap");
    if (this._hass) this._menu.hass = this._hass;
    this._menu.narrow = this._narrow;
    this._updateLogo();
  }

  _updateLogo() {
    if (!this._logo || !this._hass) return;
    if (this._menu) this._menu.hass = this._hass;
    const dark = !!(this._hass.themes && this._hass.themes.darkMode);
    const src = `${STATIC}/${dark ? "chargeup-logo-white.png" : "chargeup-logo.png"}`;
    if (this._logo.getAttribute("src") !== src) this._logo.setAttribute("src", src);
  }

  async _start() {
    if (!this._hass || !this._panel || !this._root || this._loaded || this._loading) return;
    this._loading = true;
    try {
      await this._loadCardFiles();
      const missing = Object.entries(this._panel.config.needed || {})
        .filter(([tag]) => !customElements.get(tag))
        .map(([, name]) => name);
      if (missing.length) {
        this._message("Några kort behöver installeras",
          `Laddningspanelen visar sina diagram och knappar med kort från Marknadsplatsen. ` +
          `Det här saknas: ${missing.join(", ")}. Sök fram dem i Marknadsplatsen, installera dem ` +
          `och ladda sedan om den här sidan.`);
        return;
      }
      if (!customElements.get("hui-card")) await this._loadLovelace();
      const card = document.createElement("hui-card");
      card.hass = this._hass;
      card.config = this._panel.config.card;
      this._card = card;
      this._wrap.replaceChildren(card);
      this._loaded = true;
    } catch (err) {
      this._message("Panelen kunde inte visas", String(err && err.message ? err.message : err));
    } finally {
      this._loading = false;
    }
  }

  // Kortfilerna (Mushroom, Bubble Card m.fl.) läses annars bara in på dashboards.
  async _loadCardFiles() {
    let resources = [];
    try {
      resources = await this._hass.callWS({ type: "lovelace/resources" });
    } catch (err) {
      resources = [];
    }
    await Promise.all(resources.map(async (r) => {
      try {
        if (r.type === "module") await import(r.url);
        else if (r.type === "js") await this._script(r.url);
        else if (r.type === "css") this._css(r.url);
      } catch (err) {
        console.warn("ChargeUp Balance: kunde inte läsa", r.url, err);
      }
    }));
    // Vänta en stund på att korten registrerar sig.
    const tags = Object.keys(this._panel.config.needed || {});
    await Promise.race([
      Promise.all(tags.map((t) => customElements.whenDefined(t))),
      new Promise((res) => setTimeout(res, 5000)),
    ]);
  }

  // hui-card finns först när en dashboard har öppnats. Annars läser vi in den
  // genom att be HA:s egen kortladdare skapa ett enkelt kort.
  async _loadLovelace() {
    if (window.loadCardHelpers) {
      const helpers = await window.loadCardHelpers();
      helpers.createCardElement({ type: "entities", entities: [] });
    }
    await Promise.race([
      customElements.whenDefined("hui-card"),
      new Promise((res) => setTimeout(res, 5000)),
    ]);
    if (!customElements.get("hui-card")) throw new Error("hui-card saknas");
  }

  _script(url) {
    return new Promise((res, rej) => {
      const s = document.createElement("script");
      s.src = url; s.onload = res; s.onerror = rej;
      document.head.appendChild(s);
    });
  }

  _css(url) {
    const l = document.createElement("link");
    l.rel = "stylesheet"; l.href = url;
    document.head.appendChild(l);
  }

  _message(title, text) {
    const box = document.createElement("div");
    box.className = "msg";
    const b = document.createElement("b");
    b.textContent = title;
    box.append(b, document.createTextNode(text));
    this._wrap.replaceChildren(box);
  }
}

customElements.define("chargeup-balance-panel", ChargeUpBalancePanel);
