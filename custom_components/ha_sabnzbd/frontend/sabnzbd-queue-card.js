/**
 * Dashboard card that shows the queue of SABnzbd with the progress of each job.
 *
 * It reads the queue with the ha_sabnzbd.get_queue action every few seconds
 * while it is visible, and pauses or resumes SABnzbd with the pause and resume
 * buttons of the integration. It has no dependencies and no build step.
 */

const DOMAIN = "ha_sabnzbd";
const CARD_TYPE = "sabnzbd-queue-card";
const POLL_INTERVAL = 5000;
const DEFAULT_MAX_JOBS = 5;
// Most jobs that the expanded list loads, so a huge queue stays fast.
const EXPANDED_MAX_JOBS = 200;
const MIB = 1024 ** 2;
const GIB = 1024 ** 3;

const STRINGS = {
  en: {
    name: "SABnzbd queue",
    description: "The queue of SABnzbd with the progress of each job.",
    status_downloading: "Downloading",
    status_paused: "Paused",
    status_idle: "Idle",
    status_unknown: "Unknown",
    job_downloading: "Downloading",
    job_waiting: "Queued",
    job_paused: "Paused",
    job_grabbing: "Fetching NZB",
    job_fetching: "Fetching repair data",
    job_checking: "Checking",
    job_propagating: "Waiting for propagation",
    job_unknown: "Unknown",
    priority_force: "Force",
    priority_high: "High",
    priority_low: "Low",
    progress: "{done} of {total}",
    time_left: "{time} left",
    empty: "The queue is empty",
    more: "{count} more in the queue",
    show_all: "Show all {count}",
    show_less: "Show less",
    pause: "Pause SABnzbd",
    resume: "Resume SABnzbd",
    not_found: "No SABnzbd found. Add the SABnzbd integration or choose its entry in the card settings.",
    unavailable: "SABnzbd is not available.",
    loading: "Loading…",
    config_entry: "SABnzbd",
    title: "Title",
    max_jobs: "Jobs shown",
  },
  de: {
    name: "SABnzbd-Warteschlange",
    description: "Die Warteschlange von SABnzbd mit dem Fortschritt jedes Jobs.",
    status_downloading: "Lädt herunter",
    status_paused: "Pausiert",
    status_idle: "Bereit",
    status_unknown: "Unbekannt",
    job_downloading: "Lädt herunter",
    job_waiting: "Wartet",
    job_paused: "Pausiert",
    job_grabbing: "Lädt NZB",
    job_fetching: "Lädt Reparaturdaten",
    job_checking: "Prüft",
    job_propagating: "Wartet auf Verbreitung",
    job_unknown: "Unbekannt",
    priority_force: "Erzwingen",
    priority_high: "Hoch",
    priority_low: "Niedrig",
    progress: "{done} von {total}",
    time_left: "noch {time}",
    empty: "Die Warteschlange ist leer",
    more: "{count} weitere in der Warteschlange",
    show_all: "Alle {count} anzeigen",
    show_less: "Weniger anzeigen",
    pause: "SABnzbd pausieren",
    resume: "SABnzbd fortsetzen",
    not_found:
      "Kein SABnzbd gefunden. Füge die SABnzbd-Integration hinzu oder wähle ihren Eintrag in den Einstellungen der Karte.",
    unavailable: "SABnzbd ist nicht erreichbar.",
    loading: "Lädt…",
    config_entry: "SABnzbd",
    title: "Titel",
    max_jobs: "Angezeigte Jobs",
  },
};

const QUEUE_ICONS = {
  downloading: "mdi:download",
  paused: "mdi:pause",
  idle: "mdi:check",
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

const PRIORITIES = ["force", "high", "low"];

function locale(hass) {
  // Before the frontend hands over hass, the page has the user's language.
  return hass?.locale?.language || hass?.language || document.documentElement.lang || "en";
}

function language(hass) {
  const lang = locale(hass).split("-")[0];
  return lang in STRINGS ? lang : "en";
}

function localize(hass, key, values = {}) {
  const text = STRINGS[language(hass)][key] ?? STRINGS.en[key] ?? key;
  return text.replace(/\{(\w+)\}/g, (_, name) => values[name] ?? "");
}

function formatSize(hass, bytes, unit) {
  const value = unit === "GiB" ? bytes / GIB : bytes / MIB;
  const digits = unit === "GiB" || value < 10 ? 1 : 0;
  const number = new Intl.NumberFormat(locale(hass), {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  }).format(value);
  return `${number} ${unit}`;
}

function sizeUnit(bytes) {
  return bytes >= GIB ? "GiB" : "MiB";
}

function formatProgress(hass, done, total) {
  // Both sizes in the unit of the total, so they compare at a glance.
  const unit = sizeUnit(total);
  return localize(hass, "progress", {
    done: formatSize(hass, done, unit).replace(` ${unit}`, ""),
    total: formatSize(hass, total, unit),
  });
}

function formatPercent(hass, value) {
  return new Intl.NumberFormat(locale(hass), { style: "percent" }).format(value / 100);
}

function formatSpeed(hass, bytesPerSecond) {
  const value = bytesPerSecond / MIB;
  const number = new Intl.NumberFormat(locale(hass), {
    maximumFractionDigits: value < 10 ? 1 : 0,
  }).format(value);
  return `${number} MiB/s`;
}

function formatDuration(hass, seconds) {
  const minutes = Math.max(1, Math.round(seconds / 60));
  const days = Math.floor(minutes / 1440);
  const hours = Math.floor((minutes % 1440) / 60);
  const rest = minutes % 60;
  const parts = days ? { days, hours } : hours ? { hours, minutes: rest } : { minutes: rest };
  if (typeof Intl.DurationFormat === "function") {
    return new Intl.DurationFormat(locale(hass), { style: "short" }).format(parts);
  }
  return Object.entries(parts)
    .map(([key, value]) => `${value} ${key[0]}`)
    .join(" ");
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

const STYLE = `
  :host {
    --sab-active-color: var(--primary-color);
    --sab-paused-color: var(--warning-color, #ffa600);
    --sab-idle-color: var(--success-color, #43a047);
    --sab-muted-color: var(--disabled-color, #bdbdbd);
    --sab-track-color: color-mix(in srgb, var(--primary-text-color) 12%, transparent);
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
  .badge.downloading { --color: var(--sab-active-color); }
  .badge.paused { --color: var(--sab-paused-color); }
  .badge.idle { --color: var(--sab-idle-color); }
  .badge ha-icon { --mdc-icon-size: 20px; }
  .heading {
    flex: 1;
    min-width: 0;
  }
  .title {
    font-size: 14px;
    font-weight: 500;
    line-height: 20px;
    color: var(--primary-text-color);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .state {
    font-size: 12px;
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
  .action[hidden] { display: none; }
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
    font-size: 12px;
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
  .job {
    display: flex;
    gap: 12px;
    align-items: flex-start;
  }
  .job-icon {
    flex: none;
    --mdc-icon-size: 20px;
    margin-top: 0;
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
    font-size: 14px;
    line-height: 20px;
    color: var(--primary-text-color);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .job-percent {
    flex: none;
    font-size: 14px;
    line-height: 20px;
    font-variant-numeric: tabular-nums;
    color: var(--secondary-text-color);
  }
  .job.active .job-percent { color: var(--primary-text-color); font-weight: 500; }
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
    font-size: 11px;
    line-height: 16px;
    font-weight: 500;
    padding: 0 6px;
    border-radius: 8px;
    color: var(--secondary-text-color);
    background: var(--sab-track-color);
  }
  .chip.priority { color: var(--sab-active-color); background: color-mix(in srgb, var(--sab-active-color) 15%, transparent); }
  .chip.label { color: var(--sab-paused-color); background: color-mix(in srgb, var(--sab-paused-color) 15%, transparent); }
  .empty {
    display: flex;
    align-items: center;
    gap: 8px;
    font-size: 14px;
    color: var(--secondary-text-color);
    border-top: 1px solid var(--divider-color);
    padding-top: 14px;
  }
  .empty ha-icon { --mdc-icon-size: 20px; }
  .jobs.expanded {
    max-height: 420px;
    overflow-y: auto;
    overscroll-behavior: contain;
    scrollbar-width: thin;
  }
  .footer {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    margin: -4px 0 -8px 32px;
  }
  .more {
    font-size: 12px;
    color: var(--secondary-text-color);
  }
  .toggle {
    flex: none;
    border: none;
    border-radius: 18px;
    padding: 8px 12px;
    margin-right: -12px;
    background: transparent;
    color: var(--primary-color);
    font-family: inherit;
    font-size: 14px;
    font-weight: 500;
    cursor: pointer;
  }
  .toggle:hover { background: color-mix(in srgb, var(--primary-color) 10%, transparent); }
  .toggle:focus-visible { outline: 2px solid var(--primary-color); }
  .notice {
    font-size: 14px;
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
    this._queue = undefined;
    this._error = false;
    this._timer = undefined;
    this._loading = false;
    this._rows = new Map();
    this._expanded = false;
    this._onVisibility = () => this._schedule();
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
          selector: { number: { min: 1, max: 50, mode: "box" } },
        },
      ],
      computeLabel: (schema) => localize(document.querySelector("home-assistant")?.hass, schema.name),
    };
  }

  static getStubConfig() {
    return {};
  }

  setConfig(config) {
    if (config.max_jobs !== undefined && !(Number.isInteger(config.max_jobs) && config.max_jobs >= 1)) {
      throw new Error("max_jobs must be a whole number of at least 1");
    }
    const entryChanged = this._config.config_entry !== config.config_entry;
    this._config = { ...config };
    if (entryChanged) {
      this._queue = undefined;
      this._error = false;
    }
    this._build();
    this._render();
    this._fetch();
  }

  set hass(hass) {
    const first = this._hass === undefined;
    this._hass = hass;
    if (first) {
      this._build();
      this._fetch();
    }
    this._render();
  }

  get hass() {
    return this._hass;
  }

  connectedCallback() {
    document.addEventListener("visibilitychange", this._onVisibility);
    this._schedule();
  }

  disconnectedCallback() {
    document.removeEventListener("visibilitychange", this._onVisibility);
    clearTimeout(this._timer);
    this._timer = undefined;
  }

  getCardSize() {
    const jobs = Math.min(this._queue?.jobs?.length ?? 1, this._maxJobs);
    return 2 + jobs;
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6 };
  }

  get _maxJobs() {
    return this._config.max_jobs ?? DEFAULT_MAX_JOBS;
  }

  /** The config entry of the card, or the first of the integration. */
  _entryId() {
    if (this._config.config_entry) {
      return this._config.config_entry;
    }
    for (const entry of Object.values(this._hass?.entities ?? {})) {
      if (entry.platform === DOMAIN && entry.device_id) {
        const device = this._hass.devices?.[entry.device_id];
        if (device?.config_entries?.length) {
          return device.config_entries[0];
        }
      }
    }
    return undefined;
  }

  /** The pause or resume button entity of the config entry. */
  _button(key) {
    const entryId = this._entryId();
    for (const entry of Object.values(this._hass?.entities ?? {})) {
      if (entry.platform !== DOMAIN || entry.translation_key !== key || !entry.device_id) {
        continue;
      }
      if (this._hass.devices?.[entry.device_id]?.config_entries?.includes(entryId)) {
        return entry.entity_id;
      }
    }
    return undefined;
  }

  _schedule() {
    clearTimeout(this._timer);
    this._timer = undefined;
    if (!this.isConnected || document.visibilityState === "hidden") {
      return;
    }
    this._timer = setTimeout(() => this._fetch(), POLL_INTERVAL);
  }

  async _fetch() {
    const entryId = this._entryId();
    if (!this._hass || !entryId || this._loading) {
      this._schedule();
      return;
    }
    this._loading = true;
    try {
      const result = await this._hass.callWS({
        type: "call_service",
        domain: DOMAIN,
        service: "get_queue",
        service_data: {
          config_entry_id: entryId,
          limit: this._expanded ? EXPANDED_MAX_JOBS : this._maxJobs,
        },
        return_response: true,
      });
      this._queue = result.response;
      this._error = false;
    } catch (err) {
      this._error = true;
    } finally {
      this._loading = false;
    }
    this._render();
    this._schedule();
  }

  async _toggle() {
    const paused = this._queue?.status === "paused";
    const entityId = this._button(paused ? "resume" : "pause");
    if (!entityId) {
      return;
    }
    await this._hass.callService("button", "press", {}, { entity_id: entityId });
    await this._fetch();
  }

  async _toggleExpanded() {
    this._expanded = !this._expanded;
    if (!this._expanded) {
      this._jobs.scrollTop = 0;
    }
    this._render();
    await this._fetch();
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
    this._summaryBar = element("div", "bar");
    this._summaryFill = element("div", "fill");
    this._summaryBar.append(this._summaryFill);
    const summaryMeta = element("div", "meta");
    this._summaryDone = element("span");
    this._summaryTime = element("span");
    summaryMeta.append(this._summaryDone, this._summaryTime);
    this._summary.append(this._summaryBar, summaryMeta);

    this._jobs = element("div", "jobs");
    this._empty = element("div", "empty");
    this._emptyText = element("span");
    this._empty.append(icon("mdi:tray"), this._emptyText);
    this._footer = element("div", "footer");
    this._more = element("span", "more");
    this._toggleButton = element("button", "toggle");
    this._toggleButton.addEventListener("click", () => this._toggleExpanded());
    this._footer.append(this._more, this._toggleButton);
    this._notice = element("div", "notice");

    this._card.append(header, this._summary, this._jobs, this._empty, this._footer, this._notice);
    this.shadowRoot.append(style, this._card);
  }

  _render() {
    if (!this._card || !this._hass) {
      return;
    }
    const hass = this._hass;
    const queue = this._queue;
    const entryId = this._entryId();
    const status = queue ? (QUEUE_ICONS[queue.status] ? queue.status : "unknown") : "unknown";

    this._title.textContent = this._config.title || "SABnzbd";
    this._badge.className = `badge ${this._error ? "" : status}`;
    this._badgeIcon.icon = QUEUE_ICONS[status];

    if (!entryId) {
      this._state.textContent = "";
      this._showNotice(localize(hass, "not_found"), false);
      this._hideQueue();
      return;
    }
    if (this._error) {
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
      stateParts.push(formatSpeed(hass, queue.speed));
    }
    this._state.textContent = stateParts.join(" · ");

    const paused = status === "paused";
    const buttonId = this._button(paused ? "resume" : "pause");
    this._action.hidden = !buttonId;
    this._actionIcon.icon = paused ? "mdi:play" : "mdi:pause";
    const label = localize(hass, paused ? "resume" : "pause");
    this._action.title = label;
    this._action.setAttribute("aria-label", label);

    const hasData = queue.size > 0;
    this._summary.hidden = !hasData;
    this._summary.className = `summary ${paused ? "paused" : ""}`;
    if (hasData) {
      const done = queue.size - queue.size_left;
      this._summaryFill.style.width = `${(done / queue.size) * 100}%`;
      this._summaryDone.textContent = formatProgress(hass, done, queue.size);
      this._summaryTime.textContent =
        status === "downloading" && queue.time_left > 0
          ? localize(hass, "time_left", { time: formatDuration(hass, queue.time_left) })
          : "";
    }

    this._renderJobs(queue.jobs);
    this._empty.hidden = queue.jobs.length > 0;
    this._emptyText.textContent = localize(hass, "empty");
    // The list folds out once the queue has more jobs than the card shows.
    const canExpand = queue.total_jobs > this._maxJobs;
    if (!canExpand) {
      this._expanded = false;
    }
    const more = queue.total_jobs - queue.jobs.length;
    this._jobs.classList.toggle("expanded", this._expanded);
    this._footer.hidden = !canExpand;
    this._more.textContent = more > 0 ? localize(hass, "more", { count: more }) : "";
    this._toggleButton.textContent = this._expanded
      ? localize(hass, "show_less")
      : localize(hass, "show_all", { count: queue.total_jobs });
    this._toggleButton.setAttribute("aria-expanded", String(this._expanded));
  }

  _hideQueue() {
    this._action.hidden = true;
    this._summary.hidden = true;
    this._empty.hidden = true;
    this._footer.hidden = true;
    this._renderJobs([]);
  }

  _showNotice(text, error) {
    this._notice.hidden = false;
    this._notice.className = `notice ${error ? "error" : ""}`;
    this._notice.textContent = text;
  }

  _renderJobs(jobs) {
    const hass = this._hass;
    const seen = new Set();
    // The first job that downloads gets the data; the others wait for it.
    const active = jobs.find((job) => job.status === "downloading");
    jobs.forEach((job, index) => {
      seen.add(job.id);
      let row = this._rows.get(job.id);
      if (!row) {
        row = this._createRow();
        this._rows.set(job.id, row);
      }
      // SABnzbd reports the jobs as queued while it is paused.
      const kind =
        job.status === "downloading"
          ? job === active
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
      row.percent.textContent = formatPercent(hass, job.progress);
      row.fill.style.width = `${job.progress}%`;

      const details = [formatProgress(hass, job.size - job.size_left, job.size)];
      if (job.category) {
        details.push(job.category);
      }
      row.details.textContent = details.join(" · ");
      row.time.textContent =
        (known === "downloading" || known === "waiting") && job.time_left > 0
          ? formatDuration(hass, job.time_left)
          : localize(hass, `job_${known}`);

      row.chips.replaceChildren(
        ...(PRIORITIES.includes(job.priority)
          ? [element("span", "chip priority", localize(hass, `priority_${job.priority}`))]
          : []),
        ...job.labels.map((text) => element("span", "chip label", text)),
      );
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

  _createRow() {
    const node = element("div", "job");
    const jobIcon = icon(JOB_ICONS.unknown, "job-icon");
    const main = element("div", "job-main");
    const top = element("div", "job-top");
    const name = element("span", "job-name");
    const chips = element("span", "chips");
    const percent = element("span", "job-percent");
    top.append(name, chips, percent);
    const bar = element("div", "bar small");
    const fill = element("div", "fill");
    bar.append(fill);
    const meta = element("div", "meta");
    const details = element("span");
    const time = element("span");
    meta.append(details, time);
    main.append(top, bar, meta);
    node.append(jobIcon, main);
    return { node, icon: jobIcon, name, percent, fill, details, time, chips };
  }
}

if (!customElements.get(CARD_TYPE)) {
  customElements.define(CARD_TYPE, SabnzbdQueueCard);
  window.customCards = window.customCards || [];
  const hass = document.querySelector("home-assistant")?.hass;
  window.customCards.push({
    type: CARD_TYPE,
    name: localize(hass, "name"),
    description: localize(hass, "description"),
    preview: true,
    documentationURL: "https://github.com/fvgarrel/ha-sabnzbd#queue-card",
  });
}
