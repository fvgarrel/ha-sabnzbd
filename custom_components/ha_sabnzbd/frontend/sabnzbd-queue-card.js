/**
 * Dashboard card that shows the queue of SABnzbd with the progress of each job,
 * and the downloaded jobs that are in post-processing.
 *
 * While it is visible, it subscribes to the queue with the websocket command
 * ha_sabnzbd/queue/subscribe, which sends the queue every few seconds. It
 * pauses or resumes SABnzbd with the pause and resume buttons of the
 * integration. It has no dependencies and no build step.
 */

const DOMAIN = "ha_sabnzbd";
const CARD_TYPE = "sabnzbd-queue-card";
const DEFAULT_MAX_JOBS = 5;
// Most jobs that the card shows folded in, as the editor offers.
const MAX_JOBS = 50;
// Most jobs that the folded-out list loads, so a huge queue stays fast.
const EXPANDED_MAX_JOBS = 200;
const MIB = 1024 ** 2;
const GIB = 1024 ** 3;

// The texts of the card. tests/test_card.py reads this object as JSON, so
// keep the keys quoted and leave out trailing commas.
const STRINGS = {
  "en": {
    "name": "SABnzbd queue",
    "description": "The queue of SABnzbd with the progress of each job and the post-processing.",
    "status_downloading": "Downloading",
    "status_paused": "Paused",
    "status_idle": "Idle",
    "status_processing": "Post-processing",
    "status_unknown": "Unknown",
    "job_downloading": "Downloading",
    "job_waiting": "Queued",
    "job_paused": "Paused",
    "job_grabbing": "Fetching NZB",
    "job_fetching": "Fetching repair data",
    "job_checking": "Checking",
    "job_propagating": "Waiting for propagation",
    "job_unknown": "Unknown",
    "step_queued": "Waiting for post-processing",
    "step_quickcheck": "Quick check",
    "step_verifying": "Verifying",
    "step_repairing": "Repairing",
    "step_fetching": "Fetching repair data",
    "step_extracting": "Unpacking",
    "step_moving": "Moving",
    "step_running": "Running script",
    "step_unknown": "Post-processing",
    "priority_force": "Force",
    "priority_repair": "Repair",
    "priority_high": "High",
    "priority_low": "Low",
    "progress": "{done} of {total}",
    "time_left": "{time} left",
    "queue_progress": "Progress of the queue",
    "jobs": "Jobs",
    "empty": "The queue is empty",
    "show_more": "Show {count} more",
    "show_less": "Show less",
    "pause": "Pause SABnzbd",
    "resume": "Resume SABnzbd",
    "not_found": "No SABnzbd found. Add the SABnzbd integration or choose its server in the card settings.",
    "unavailable": "SABnzbd is not available.",
    "loading": "Loading…",
    "config_entry": "SABnzbd server",
    "config_entry_helper": "Without a choice, the card shows the first SABnzbd server.",
    "title": "Title",
    "max_jobs": "Jobs shown"
  },
  "de": {
    "name": "SABnzbd-Warteschlange",
    "description": "Die Warteschlange von SABnzbd mit dem Fortschritt jedes Auftrags und der Nachbearbeitung.",
    "status_downloading": "Lädt herunter",
    "status_paused": "Pausiert",
    "status_idle": "Untätig",
    "status_processing": "Nachbearbeitung",
    "status_unknown": "Unbekannt",
    "job_downloading": "Lädt herunter",
    "job_waiting": "Wartet",
    "job_paused": "Pausiert",
    "job_grabbing": "Lädt NZB",
    "job_fetching": "Lädt Reparaturdaten",
    "job_checking": "Prüft",
    "job_propagating": "Wartet auf Verbreitung",
    "job_unknown": "Unbekannt",
    "step_queued": "Wartet auf Nachbearbeitung",
    "step_quickcheck": "Schnelle Überprüfung",
    "step_verifying": "Wird überprüft",
    "step_repairing": "Wird repariert",
    "step_fetching": "Lädt Reparaturdaten",
    "step_extracting": "Wird entpackt",
    "step_moving": "Wird verschoben",
    "step_running": "Skript läuft",
    "step_unknown": "Nachbearbeitung",
    "priority_force": "Erzwingen",
    "priority_repair": "Reparatur",
    "priority_high": "Hoch",
    "priority_low": "Niedrig",
    "progress": "{done} von {total}",
    "time_left": "noch {time}",
    "queue_progress": "Fortschritt der Warteschlange",
    "jobs": "Aufträge",
    "empty": "Die Warteschlange ist leer",
    "show_more": "{count} weitere anzeigen",
    "show_less": "Weniger anzeigen",
    "pause": "SABnzbd pausieren",
    "resume": "SABnzbd fortsetzen",
    "not_found": "Kein SABnzbd gefunden. Füge die SABnzbd-Integration hinzu oder wähle ihren Server in den Einstellungen der Karte.",
    "unavailable": "SABnzbd ist nicht verfügbar.",
    "loading": "Lädt…",
    "config_entry": "SABnzbd-Server",
    "config_entry_helper": "Ohne Auswahl zeigt die Karte den ersten SABnzbd-Server.",
    "title": "Titel",
    "max_jobs": "Angezeigte Aufträge"
  }
};

const QUEUE_ICONS = {
  downloading: "mdi:download",
  paused: "mdi:pause",
  idle: "mdi:check",
  processing: "mdi:package-variant",
  unknown: "mdi:help",
};

const JOB_ICONS = {
  downloading: "mdi:download",
  waiting: "mdi:clock-outline",
  paused: "mdi:pause",
  grabbing: "mdi:cloud-download-outline",
  fetching: "mdi:wrench-outline",
  checking: "mdi:magnify",
  propagating: "mdi:timer-sand",
  unknown: "mdi:help",
};

// The steps of the post-processing.
const STEP_ICONS = {
  queued: "mdi:clock-outline",
  quickcheck: "mdi:magnify",
  verifying: "mdi:magnify",
  repairing: "mdi:wrench-outline",
  fetching: "mdi:wrench-clock-outline",
  extracting: "mdi:package-variant",
  moving: "mdi:folder-move-outline",
  running: "mdi:script-text-play-outline",
  unknown: "mdi:cog-outline",
};

// The priorities that get a chip; normal has none.
const PRIORITIES = ["force", "repair", "high", "low"];

/** The hass object of the frontend, for code that does not get one. */
function frontendHass() {
  return document.querySelector("home-assistant")?.hass;
}

function language(hass) {
  // Before the frontend hands over hass, the page has the user's language.
  return hass?.locale?.language || hass?.language || document.documentElement.lang || "en";
}

function localize(hass, key, values = {}) {
  const texts = STRINGS[language(hass).split("-")[0]] ?? STRINGS.en;
  const text = texts[key] ?? STRINGS.en[key] ?? key;
  return text.replace(/\{(\w+)\}/g, (_, name) => values[name] ?? "");
}

/** The locales for numbers in the number format that the user chose, as the frontend picks them. */
function numberLocales(hass) {
  switch (hass?.locale?.number_format) {
    case "comma_decimal":
      return ["en-US", "en"];
    case "decimal_comma":
      return ["de", "es", "it"];
    case "space_comma":
      return ["fr", "sv", "cs"];
    case "quote_decimal":
      return ["de-CH"];
    case "none":
      return ["en-US"];
    case "system":
      return undefined;
    default:
      return language(hass);
  }
}

/** Formats numbers, sizes, speeds and durations for the user. */
class Formatter {
  constructor(hass) {
    this._hass = hass;
    this._locales = numberLocales(hass);
    this._options = hass?.locale?.number_format === "none" ? { useGrouping: false } : {};
    this._numbers = new Map();
    this._percent = new Intl.NumberFormat(this._locales, { ...this._options, style: "percent" });
    this._duration =
      typeof Intl.DurationFormat === "function"
        ? new Intl.DurationFormat(language(hass), { style: "short" })
        : undefined;
  }

  number(value, minDigits, maxDigits) {
    const key = `${minDigits}-${maxDigits}`;
    let format = this._numbers.get(key);
    if (!format) {
      format = new Intl.NumberFormat(this._locales, {
        ...this._options,
        minimumFractionDigits: minDigits,
        maximumFractionDigits: maxDigits,
      });
      this._numbers.set(key, format);
    }
    return format.format(value);
  }

  /** A size in the unit, without the unit. */
  sizeValue(bytes, unit) {
    const value = unit === "GiB" ? bytes / GIB : bytes / MIB;
    const digits = unit === "GiB" || value < 10 ? 1 : 0;
    return this.number(value, digits, digits);
  }

  /** Done and total size, both in the unit of the total so they compare at a glance. */
  progress(done, total) {
    const unit = total >= GIB ? "GiB" : "MiB";
    return localize(this._hass, "progress", {
      done: this.sizeValue(done, unit),
      total: this.size(total),
    });
  }

  size(bytes) {
    const unit = bytes >= GIB ? "GiB" : "MiB";
    return `${this.sizeValue(bytes, unit)} ${unit}`;
  }

  percent(value) {
    return this._percent.format(value / 100);
  }

  speed(bytesPerSecond) {
    const value = bytesPerSecond / MIB;
    return `${this.number(value, 0, value < 10 ? 1 : 0)} MiB/s`;
  }

  duration(seconds) {
    const minutes = Math.max(1, Math.round(seconds / 60));
    const days = Math.floor(minutes / 1440);
    const hours = Math.floor((minutes % 1440) / 60);
    const rest = minutes % 60;
    const parts = days ? { days, hours } : hours ? { hours, minutes: rest } : { minutes: rest };
    // Without the parts that are 0, such as "2 h" instead of "2 h 0 min".
    const shown = Object.fromEntries(Object.entries(parts).filter(([, value]) => value > 0));
    if (this._duration) {
      return this._duration.format(shown);
    }
    return Object.entries(shown)
      .map(([key, value]) => `${value} ${key[0]}`)
      .join(" ");
  }
}

/** The config entry of the first entity of the integration. */
function firstEntryId(hass) {
  for (const entity of Object.values(hass?.entities ?? {})) {
    if (entity.platform === DOMAIN && entity.device_id) {
      const entryId = hass.devices?.[entity.device_id]?.config_entries?.[0];
      if (entryId) {
        return entryId;
      }
    }
  }
  return undefined;
}

/** The pause and resume buttons of a config entry, by their translation key. */
function entryButtons(hass, entryId) {
  const buttons = {};
  if (!entryId) {
    return buttons;
  }
  for (const entity of Object.values(hass?.entities ?? {})) {
    if (
      entity.platform === DOMAIN &&
      (entity.translation_key === "pause" || entity.translation_key === "resume") &&
      hass.devices?.[entity.device_id]?.config_entries?.includes(entryId)
    ) {
      buttons[entity.translation_key] = entity.entity_id;
    }
  }
  return buttons;
}

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) {
    node.className = className;
  }
  if (text !== undefined) {
    node.textContent = text;
  }
  return node;
}

function icon(name, className) {
  const node = document.createElement("ha-icon");
  node.icon = name;
  if (className) {
    node.className = className;
  }
  return node;
}

function progressBar(className) {
  const bar = element("div", className);
  bar.setAttribute("role", "progressbar");
  bar.setAttribute("aria-valuemin", "0");
  bar.setAttribute("aria-valuemax", "100");
  const fill = element("div", "fill");
  bar.append(fill);
  return { bar, fill };
}

function setProgress(progress, percent, label) {
  progress.fill.style.width = `${percent}%`;
  progress.bar.setAttribute("aria-valuenow", String(Math.round(percent)));
  progress.bar.setAttribute("aria-label", label);
}

const STYLE = `
  :host {
    --sab-active-color: var(--primary-color);
    --sab-paused-color: var(--warning-color, #ffa600);
    --sab-idle-color: var(--success-color, #43a047);
    --sab-muted-color: var(--disabled-color, #bdbdbd);
    --sab-track-color: color-mix(in srgb, var(--primary-text-color) 12%, transparent);
    --sab-font-m: var(--ha-font-size-m, 14px);
    --sab-font-s: var(--ha-font-size-s, 12px);
    --sab-font-medium: var(--ha-font-weight-medium, 500);
  }
  ha-card {
    padding: 12px 16px 16px;
    display: flex;
    flex-direction: column;
    gap: 12px;
  }
  .header {
    display: flex;
    align-items: center;
    gap: 12px;
    min-height: 40px;
  }
  .badge {
    --color: var(--sab-muted-color);
    flex: none;
    width: 36px;
    height: 36px;
    border-radius: 50%;
    display: flex;
    align-items: center;
    justify-content: center;
    color: var(--color);
    background: color-mix(in srgb, var(--color) 20%, transparent);
    transition: color 0.3s, background-color 0.3s;
  }
  .badge.downloading, .badge.processing { --color: var(--sab-active-color); }
  .badge.paused { --color: var(--sab-paused-color); }
  .badge.idle { --color: var(--sab-idle-color); }
  .badge ha-icon { --mdc-icon-size: 20px; }
  .heading {
    flex: 1;
    min-width: 0;
  }
  .title {
    font-size: var(--sab-font-m);
    font-weight: var(--sab-font-medium);
    line-height: 20px;
    color: var(--primary-text-color);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .state {
    font-size: var(--sab-font-s);
    line-height: 16px;
    color: var(--secondary-text-color);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .action {
    flex: none;
    width: 40px;
    height: 40px;
    border: none;
    border-radius: 50%;
    padding: 0;
    display: flex;
    align-items: center;
    justify-content: center;
    background: transparent;
    color: var(--secondary-text-color);
    cursor: pointer;
  }
  .action:hover { background: color-mix(in srgb, var(--primary-text-color) 8%, transparent); }
  .action:focus-visible { outline: 2px solid var(--primary-color); }
  .action:disabled { cursor: default; opacity: 0.5; }
  .bar {
    height: 8px;
    border-radius: 4px;
    background: var(--sab-track-color);
    overflow: hidden;
  }
  .bar.small { height: 4px; border-radius: 2px; }
  .fill {
    height: 100%;
    width: 0;
    border-radius: inherit;
    background: var(--sab-active-color);
    transition: width 1s ease-out;
  }
  .summary.paused .fill { background: var(--sab-paused-color); }
  .meta {
    display: flex;
    justify-content: space-between;
    gap: 8px;
    margin-top: 6px;
    font-size: var(--sab-font-s);
    line-height: 16px;
    color: var(--secondary-text-color);
  }
  .meta span:first-child {
    min-width: 0;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .meta span:last-child { flex: none; }
  .jobs {
    display: flex;
    flex-direction: column;
    gap: 14px;
    border-top: 1px solid var(--divider-color);
    padding-top: 14px;
  }
  .jobs:empty { display: none; }
  .jobs.expanded {
    max-height: 420px;
    overflow-y: auto;
    overscroll-behavior: contain;
    scrollbar-width: thin;
  }
  .jobs:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
  .job {
    display: flex;
    gap: 12px;
    align-items: flex-start;
  }
  .job-icon {
    flex: none;
    --mdc-icon-size: 20px;
    color: var(--secondary-text-color);
  }
  .job.active .job-icon { color: var(--sab-active-color); }
  .job-main {
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
    gap: 6px;
  }
  .job-top {
    display: flex;
    align-items: center;
    gap: 8px;
  }
  .job-name {
    flex: 1;
    min-width: 0;
    font-size: var(--sab-font-m);
    line-height: 20px;
    color: var(--primary-text-color);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .job-percent {
    flex: none;
    font-size: var(--sab-font-m);
    line-height: 20px;
    font-variant-numeric: tabular-nums;
    color: var(--secondary-text-color);
  }
  .job.active .job-percent { color: var(--primary-text-color); font-weight: var(--sab-font-medium); }
  .job .meta { margin-top: 0; }
  .job .fill { background: var(--sab-active-color); }
  .job:not(.active) .fill { background: color-mix(in srgb, var(--sab-active-color) 45%, transparent); }
  .job.paused .fill { background: var(--sab-muted-color); }
  .job.paused .job-name { color: var(--secondary-text-color); }
  .chips {
    flex: none;
    display: flex;
    gap: 4px;
    max-width: 50%;
    overflow: hidden;
  }
  .chips:empty { display: none; }
  .chip {
    --color: var(--secondary-text-color);
    font-size: var(--sab-font-s);
    line-height: 18px;
    font-weight: var(--sab-font-medium);
    padding: 0 8px;
    border-radius: 9px;
    white-space: nowrap;
    color: var(--primary-text-color);
    background: color-mix(in srgb, var(--color) 22%, transparent);
  }
  .chip.priority { --color: var(--sab-active-color); }
  .chip.label { --color: var(--sab-paused-color); }
  .empty {
    display: flex;
    align-items: center;
    gap: 8px;
    font-size: var(--sab-font-m);
    color: var(--secondary-text-color);
    border-top: 1px solid var(--divider-color);
    padding-top: 14px;
  }
  .empty ha-icon { --mdc-icon-size: 20px; }
  .footer {
    display: flex;
    justify-content: center;
    margin: -4px 0 -8px;
  }
  .toggle {
    border: none;
    border-radius: 18px;
    padding: 8px 12px;
    background: transparent;
    color: var(--primary-color);
    font-family: inherit;
    font-size: var(--sab-font-m);
    font-weight: var(--sab-font-medium);
    cursor: pointer;
  }
  .toggle:hover { background: color-mix(in srgb, var(--primary-color) 10%, transparent); }
  .toggle:focus-visible { outline: 2px solid var(--primary-color); }
  .notice {
    font-size: var(--sab-font-m);
    color: var(--secondary-text-color);
  }
  .notice.error { color: var(--error-color); }
  [hidden] { display: none !important; }
`;

class SabnzbdQueueCard extends HTMLElement {
  constructor() {
    super();
    this._config = {};
    this._hass = undefined;
    this._format = undefined;
    this._entryId = undefined;
    this._buttons = {};
    // The last queue that SABnzbd sent.
    this._queue = undefined;
    // SABnzbd does not answer, or its entry is not loaded.
    this._unavailable = false;
    // The entry of the card does not exist.
    this._missing = false;
    this._subscription = undefined;
    this._expanded = false;
    this._pressing = false;
    this._rows = new Map();
    this._onVisibility = () => this._subscribe();
    this.attachShadow({ mode: "open" });
  }

  static getConfigForm() {
    return {
      schema: [
        { name: "config_entry", selector: { config_entry: { integration: DOMAIN } } },
        { name: "title", selector: { text: {} } },
        {
          name: "max_jobs",
          default: DEFAULT_MAX_JOBS,
          selector: { number: { min: 1, max: MAX_JOBS, mode: "box" } },
        },
      ],
      computeLabel: (schema) => localize(frontendHass(), schema.name),
      computeHelper: (schema) =>
        schema.name === "config_entry" ? localize(frontendHass(), "config_entry_helper") : undefined,
    };
  }

  static getStubConfig(hass) {
    const entryId = firstEntryId(hass);
    return entryId ? { config_entry: entryId } : {};
  }

  setConfig(config) {
    const maxJobs = config.max_jobs ?? DEFAULT_MAX_JOBS;
    if (!Number.isInteger(maxJobs) || maxJobs < 1 || maxJobs > MAX_JOBS) {
      throw new Error(`max_jobs must be a whole number from 1 to ${MAX_JOBS}`);
    }
    this._config = { ...config };
    this._resolveEntry();
    this._build();
    this._render();
    this._subscribe();
  }

  set hass(hass) {
    const old = this._hass;
    this._hass = hass;
    // The frontend sets hass on every change of a state, so the card only
    // renders again when something that it shows changed.
    let changed = !old;
    if (!old || old.locale !== hass.locale || old.language !== hass.language) {
      this._format = new Formatter(hass);
      changed = true;
    }
    if (!old || old.entities !== hass.entities || old.devices !== hass.devices) {
      this._resolveEntry();
      changed = true;
    }
    if (changed) {
      this._build();
      this._render();
    }
    this._subscribe();
  }

  get hass() {
    return this._hass;
  }

  connectedCallback() {
    document.addEventListener("visibilitychange", this._onVisibility);
    this._subscribe();
  }

  disconnectedCallback() {
    document.removeEventListener("visibilitychange", this._onVisibility);
    this._unsubscribe();
  }

  getCardSize() {
    // The header and the summary take about two rows, each job a bit more than one.
    const total = this._queue ? this._queue.total_jobs + this._queue.total_post_processing : 1;
    const jobs = Math.min(total, this._maxJobs);
    const footer = total > this._maxJobs ? 1 : 0;
    return 2 + Math.ceil(jobs * 1.3) + footer;
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6 };
  }

  get _maxJobs() {
    return this._config.max_jobs ?? DEFAULT_MAX_JOBS;
  }

  /** Find the config entry of the card, or the first of the integration, and its buttons. */
  _resolveEntry() {
    const entryId = this._config.config_entry || firstEntryId(this._hass);
    if (entryId !== this._entryId) {
      this._entryId = entryId;
      this._queue = undefined;
      this._unavailable = false;
      this._missing = false;
    }
    this._buttons = entryButtons(this._hass, entryId);
  }

  /**
   * Subscribe to the queue while the card is visible, with as many jobs as it shows.
   *
   * With force, the card subscribes again, which sends the queue at once.
   */
  _subscribe(force = false) {
    const connection = this._hass?.connection;
    if (!this.isConnected || document.visibilityState === "hidden" || !connection || !this._entryId) {
      this._unsubscribe();
      return;
    }
    const limit = this._expanded ? EXPANDED_MAX_JOBS : this._maxJobs;
    const key = `${this._entryId}/${limit}`;
    if (!force && this._subscription?.key === key) {
      return;
    }
    this._unsubscribe();
    const subscription = { key };
    subscription.unsubscribe = connection.subscribeMessage(
      (message) => this._onQueue(subscription, message.queue),
      { type: `${DOMAIN}/queue/subscribe`, config_entry_id: this._entryId, limit },
    );
    subscription.unsubscribe.catch((err) => this._onSubscribeError(subscription, err));
    this._subscription = subscription;
  }

  _unsubscribe() {
    const subscription = this._subscription;
    this._subscription = undefined;
    subscription?.unsubscribe.then((unsubscribe) => unsubscribe()).catch(() => {});
  }

  _onQueue(subscription, queue) {
    // A message can still arrive for a subscription that the card left.
    if (subscription !== this._subscription) {
      return;
    }
    this._queue = queue ?? undefined;
    this._unavailable = !queue;
    this._missing = false;
    this._render();
  }

  _onSubscribeError(subscription, err) {
    if (subscription !== this._subscription) {
      return;
    }
    // The card subscribes again once its entry, the jobs it shows or its visibility change.
    this._queue = undefined;
    this._missing = err?.code === "not_found";
    this._unavailable = !this._missing;
    this._render();
  }

  async _toggle() {
    const paused = this._queue?.status === "paused";
    const entityId = this._buttons[paused ? "resume" : "pause"];
    if (!entityId || this._pressing) {
      return;
    }
    this._pressing = true;
    this._action.disabled = true;
    try {
      await this._hass.callService("button", "press", {}, { entity_id: entityId });
      // Show the new state of SABnzbd at once.
      this._subscribe(true);
    } catch {
      // The frontend already shows the error.
    } finally {
      this._pressing = false;
      this._action.disabled = false;
    }
  }

  _toggleExpanded() {
    this._expanded = !this._expanded;
    if (!this._expanded) {
      this._jobs.scrollTop = 0;
    }
    this._render();
    this._subscribe();
  }

  /** Create the parts of the card that do not change. */
  _build() {
    if (this._card) {
      return;
    }
    const style = element("style");
    style.textContent = STYLE;
    this._card = element("ha-card");

    const header = element("div", "header");
    this._badge = element("div", "badge");
    this._badgeIcon = icon(QUEUE_ICONS.unknown);
    this._badge.append(this._badgeIcon);
    const heading = element("div", "heading");
    this._title = element("div", "title");
    this._state = element("div", "state");
    heading.append(this._title, this._state);
    this._action = element("button", "action");
    this._actionIcon = icon("mdi:pause");
    this._action.append(this._actionIcon);
    this._action.addEventListener("click", () => this._toggle());
    header.append(this._badge, heading, this._action);

    this._summary = element("div", "summary");
    this._summaryProgress = progressBar("bar");
    const summaryMeta = element("div", "meta");
    this._summaryDone = element("span");
    this._summaryTime = element("span");
    summaryMeta.append(this._summaryDone, this._summaryTime);
    this._summary.append(this._summaryProgress.bar, summaryMeta);

    this._jobs = element("div", "jobs");
    this._jobs.id = "jobs";
    this._jobs.setAttribute("role", "list");
    this._empty = element("div", "empty");
    this._emptyText = element("span");
    this._empty.append(icon("mdi:tray"), this._emptyText);
    this._footer = element("div", "footer");
    this._toggleButton = element("button", "toggle");
    this._toggleButton.setAttribute("aria-controls", "jobs");
    this._toggleButton.addEventListener("click", () => this._toggleExpanded());
    this._footer.append(this._toggleButton);
    this._notice = element("div", "notice");

    this._card.append(header, this._summary, this._jobs, this._empty, this._footer, this._notice);
    this.shadowRoot.append(style, this._card);
  }

  _render() {
    if (!this._card || !this._hass) {
      return;
    }
    const hass = this._hass;
    const format = this._format;
    const queue = this._queue;
    let status = queue && QUEUE_ICONS[queue.status] ? queue.status : "unknown";
    // SABnzbd is idle once everything is downloaded, also during the post-processing.
    if (status === "idle" && queue.total_post_processing > 0) {
      status = "processing";
    }

    this._title.textContent = this._config.title || "SABnzbd";
    this._badge.className = `badge ${this._unavailable ? "" : status}`;
    this._badgeIcon.icon = QUEUE_ICONS[status];

    if (!this._entryId || this._missing) {
      this._state.textContent = "";
      this._showNotice(localize(hass, "not_found"), false);
      this._hideQueue();
      return;
    }
    if (this._unavailable) {
      this._state.textContent = localize(hass, "status_unknown");
      this._showNotice(localize(hass, "unavailable"), true);
      this._hideQueue();
      return;
    }
    if (!queue) {
      this._state.textContent = localize(hass, "loading");
      this._notice.hidden = true;
      this._hideQueue();
      return;
    }
    this._notice.hidden = true;

    const stateParts = [localize(hass, `status_${status}`)];
    if (status === "downloading") {
      stateParts.push(format.speed(queue.speed));
    }
    this._state.textContent = stateParts.join(" · ");

    const paused = status === "paused";
    this._action.hidden = !this._buttons[paused ? "resume" : "pause"];
    this._actionIcon.icon = paused ? "mdi:play" : "mdi:pause";
    const label = localize(hass, paused ? "resume" : "pause");
    this._action.title = label;
    this._action.setAttribute("aria-label", label);

    const hasData = queue.size > 0;
    this._summary.hidden = !hasData;
    this._summary.className = `summary ${paused ? "paused" : ""}`;
    if (hasData) {
      const done = queue.size - queue.size_left;
      setProgress(this._summaryProgress, (done / queue.size) * 100, localize(hass, "queue_progress"));
      this._summaryDone.textContent = format.progress(done, queue.size);
      this._summaryTime.textContent =
        status === "downloading" && queue.time_left > 0
          ? localize(hass, "time_left", { time: format.duration(queue.time_left) })
          : "";
    }

    // The list folds out once there are more jobs than the card shows.
    const total = queue.total_post_processing + queue.total_jobs;
    const canExpand = total > this._maxJobs;
    if (!canExpand && this._expanded) {
      this._expanded = false;
      this._subscribe();
    }
    // Folded in, the card shows its jobs at once, before the smaller queue arrives.
    const limit = this._expanded ? EXPANDED_MAX_JOBS : this._maxJobs;
    const processing = queue.post_processing.slice(0, limit);
    const jobs = queue.jobs.slice(0, limit - processing.length);
    const shown = processing.length + jobs.length;
    this._renderJobs(processing, jobs);
    this._jobs.setAttribute("aria-label", localize(hass, "jobs"));
    this._jobs.classList.toggle("expanded", this._expanded);
    // The folded-out list scrolls, so it takes the focus for the keyboard.
    if (this._expanded) {
      this._jobs.tabIndex = 0;
    } else {
      this._jobs.removeAttribute("tabindex");
    }
    this._empty.hidden = shown > 0;
    this._emptyText.textContent = localize(hass, "empty");
    this._footer.hidden = !canExpand;
    this._toggleButton.textContent = this._expanded
      ? localize(hass, "show_less")
      : localize(hass, "show_more", { count: total - shown });
    this._toggleButton.setAttribute("aria-expanded", String(this._expanded));
  }

  _hideQueue() {
    this._action.hidden = true;
    this._summary.hidden = true;
    this._empty.hidden = true;
    this._footer.hidden = true;
    this._renderJobs([], []);
  }

  _showNotice(text, error) {
    this._notice.hidden = false;
    this._notice.className = `notice ${error ? "error" : ""}`;
    this._notice.textContent = text;
  }

  /** Show the jobs in post-processing and below them those in the queue. */
  _renderJobs(processing, jobs) {
    const seen = new Set();
    // The first job that downloads gets the data; the others wait for it.
    const active = jobs.find((job) => job.status === "downloading");
    [...processing, ...jobs].forEach((job, index) => {
      seen.add(job.id);
      let row = this._rows.get(job.id);
      if (!row) {
        row = this._createRow();
        this._rows.set(job.id, row);
      }
      if (index < processing.length) {
        this._renderProcessingJob(row, job);
      } else {
        this._renderQueueJob(row, job, job === active);
      }
      if (this._jobs.children[index] !== row.node) {
        this._jobs.insertBefore(row.node, this._jobs.children[index] ?? null);
      }
    });
    for (const [id, row] of this._rows) {
      if (!seen.has(id)) {
        row.node.remove();
        this._rows.delete(id);
      }
    }
  }

  _renderQueueJob(row, job, active) {
    const hass = this._hass;
    const format = this._format;
    // SABnzbd reports the jobs as queued while it is paused.
    const kind =
      job.status === "downloading"
        ? active
          ? "downloading"
          : "waiting"
        : job.status === "queued"
          ? "waiting"
          : job.status;
    const known = JOB_ICONS[kind] ? kind : "unknown";
    row.node.className = `job ${known} ${known === "downloading" ? "active" : ""}`;
    row.icon.icon = JOB_ICONS[known];
    row.icon.title = localize(hass, `job_${known}`);
    row.name.textContent = job.name;
    row.name.title = job.name;
    row.percent.textContent = format.percent(job.progress);
    row.percent.hidden = false;
    row.progress.bar.hidden = false;
    setProgress(row.progress, job.progress, job.name);

    // While SABnzbd fetches the NZB, the job has no size yet.
    const details = job.size > 0 ? [format.progress(job.size - job.size_left, job.size)] : [];
    if (job.category) {
      details.push(job.category);
    }
    row.details.textContent = details.join(" · ");
    row.time.textContent =
      (known === "downloading" || known === "waiting") && job.time_left > 0
        ? format.duration(job.time_left)
        : localize(hass, `job_${known}`);

    row.chips.replaceChildren(
      ...(PRIORITIES.includes(job.priority)
        ? [element("span", "chip priority", localize(hass, `priority_${job.priority}`))]
        : []),
      ...job.labels.map((text) => element("span", "chip label", text)),
    );
  }

  /** Show a job in post-processing, whose progress SABnzbd does not send as a number. */
  _renderProcessingJob(row, job) {
    const step = STEP_ICONS[job.status] ? job.status : "unknown";
    const label = localize(this._hass, `step_${step}`);
    row.node.className = `job ${step === "queued" ? "" : "active"}`;
    row.icon.icon = STEP_ICONS[step];
    row.icon.title = label;
    row.name.textContent = job.name;
    row.name.title = job.name;
    row.percent.hidden = true;
    row.progress.bar.hidden = true;
    row.details.textContent = [
      ...(job.size > 0 ? [this._format.size(job.size)] : []),
      ...(job.category ? [job.category] : []),
    ].join(" · ");
    row.time.textContent = label;
    row.chips.replaceChildren();
  }

  _createRow() {
    const node = element("div", "job");
    node.setAttribute("role", "listitem");
    const jobIcon = icon(JOB_ICONS.unknown, "job-icon");
    const main = element("div", "job-main");
    const top = element("div", "job-top");
    const name = element("span", "job-name");
    const chips = element("span", "chips");
    const percent = element("span", "job-percent");
    top.append(name, chips, percent);
    const progress = progressBar("bar small");
    const meta = element("div", "meta");
    const details = element("span");
    const time = element("span");
    meta.append(details, time);
    main.append(top, progress.bar, meta);
    node.append(jobIcon, main);
    return { node, icon: jobIcon, name, percent, progress, details, time, chips };
  }
}

if (!customElements.get(CARD_TYPE)) {
  customElements.define(CARD_TYPE, SabnzbdQueueCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: CARD_TYPE,
    // Getters, since the language of the user is not known yet when the card loads.
    get name() {
      return localize(frontendHass(), "name");
    },
    get description() {
      return localize(frontendHass(), "description");
    },
    preview: true,
    documentationURL: "https://github.com/fvgarrel/ha-sabnzbd#queue-card",
  });
}
