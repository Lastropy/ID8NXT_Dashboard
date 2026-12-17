// Service health dashboard. Vanilla JS, no build step.
// Flow: load /api/meta once, then fetch /api/dashboard whenever a filter changes
// and re-render every section from that one response.
import { lineChart } from "./chart.js";
import { dayNumber, esc, fmtDay, isoFromDayNumber, number, parseDay } from "./format.js";

// ---------------------------------------------------------------- shared state

let services = []; // all service names, from /api/meta (fixes colour order)
let meta = null;
const state = { service: "", q: "", start: "", end: "" }; // mirrored in the URL
let requestId = 0; // lets us ignore a slow response that arrives late

const $ = (id) => document.getElementById(id);
const compact = new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 });
const fullDayFormat = new Intl.DateTimeFormat("en-US", {
  month: "short",
  day: "numeric",
  year: "numeric",
  timeZone: "UTC",
});

// ---------------------------------------------------------------- small helpers

const span = (from, to) => `${fmtDay(from)} – ${fmtDay(to)}`;
const pct = (v) => (v == null ? "—" : v.toFixed(2) + "%");
const money = (v) => "$" + number.format(Math.round(v));
const perDay = (v) => (v == null ? "—" : money(v) + "/day");
const ms = (v) => (v == null ? "—" : number.format(Math.round(v)) + " ms");
const plural = (n, one, many) => `${number.format(n)} ${n === 1 ? one : many}`;

// A service keeps the same colour everywhere: it depends only on its place in meta.services.
function colorOf(service) {
  return `var(--s${(services.indexOf(service) % 8) + 1})`;
}

const STATUS = {
  critical: { icon: "!", label: "Critical" },
  warning: { icon: "▲", label: "Warning" },
  ok: { icon: "✓", label: "OK" },
  unknown: { icon: "?", label: "Unknown" },
};

// Status is always shown as icon + label, never colour alone.
function badge(status) {
  const s = STATUS[status];
  return `<span class="badge ${status}"><span class="dot" aria-hidden="true">${s.icon}</span>${s.label}</span>`;
}

function showError(message) {
  $("error").textContent = message;
  $("error").hidden = false;
}
function clearError() {
  $("error").hidden = true;
}

// ---------------------------------------------------------------- state <-> URL <-> inputs

function readUrl() {
  const p = new URLSearchParams(location.search);
  for (const key of Object.keys(state)) state[key] = p.get(key) || "";
  if (state.service && !services.includes(state.service)) state.service = ""; // would only 404
}

function writeUrl() {
  const p = new URLSearchParams();
  for (const [key, value] of Object.entries(state)) if (value) p.set(key, value);
  const query = p.toString();
  history.replaceState(null, "", location.pathname + (query ? "?" + query : ""));
}

function syncInputs() {
  $("f-service").value = state.service;
  $("f-q").value = state.q;
  $("f-start").value = state.start;
  $("f-end").value = state.end;
}

function setState(changes) {
  Object.assign(state, changes);
  syncInputs();
  refresh();
}

const resetFilters = () => setState({ service: "", q: "", start: "", end: "" });

// ---------------------------------------------------------------- data fetching

async function getJson(url) {
  const res = await fetch(url);
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      // FastAPI sends a string for errors we raise, and a list for validation errors.
      detail = Array.isArray(body.detail) ? body.detail.map((d) => d.msg).join("; ") : body.detail;
    } catch (_) {
      /* keep statusText */
    }
    throw new Error(detail);
  }
  return res.json();
}

async function refresh() {
  writeUrl();
  const id = ++requestId; // also invalidates any request still in flight
  if (state.start && state.end && state.start > state.end) {
    showError("“From” must be on or before “To”.");
    return;
  }
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(state)) if (value) params.set(key, value);
  try {
    const data = await getJson("/api/dashboard?" + params);
    if (id !== requestId) return; // a newer request has already been sent
    clearError();
    render(data);
  } catch (err) {
    if (id === requestId) showError(err.message);
  }
}

// ---------------------------------------------------------------- rendering: top of page

function render(data) {
  // Re-rendering replaces the buttons, so give focus back to the one the user was on.
  const focusKey = document.activeElement.dataset?.key;
  renderAsOf(data);
  renderAttention(data);
  renderKpis(data);
  renderCharts(data);
  renderTable(data);
  if (focusKey) {
    [...document.querySelectorAll("[data-key]")].find((el) => el.dataset.key === focusKey)?.focus();
  }
}

const rangeLabel = (filters) => span(filters.start || meta.date_min, filters.end || meta.date_max);

// The 7-day window that KPIs, the table and the alerts look at: it ends on as_of.
const recentLabel = (asOf) => span(isoFromDayNumber(dayNumber(asOf) - 6), asOf);

function renderAsOf(data) {
  const { filters, totals } = data;
  const through = `Data through ${fullDayFormat.format(parseDay(filters.as_of))}`;
  $("asof").textContent =
    data.services.length === 0
      ? `${through} · no services match the filters`
      : `${through} · showing ${rangeLabel(filters)} (${plural(totals.days, "day", "days")})` +
        ` · ${plural(data.services.length, "service", "services")}`;
}

function renderAttention(data) {
  const box = $("attention");
  if (data.services.length === 0) {
    box.innerHTML = `<div class="alert empty-state"><div class="body">No services match the filters.</div>
      <button type="button" class="ghost" id="alert-reset">Reset</button></div>`;
    $("alert-reset").addEventListener("click", resetFilters);
    return;
  }
  if (data.attention.length === 0) {
    box.innerHTML = `<div class="alert ok"><div class="body">✓ No service is trending worse over the last 7 days.</div></div>`;
    return;
  }
  box.innerHTML = data.attention.map(alertHtml).join("");
}

// Picks a service, or clears the pick when it is already the only one shown.
const pickLabel = (service) =>
  state.service === service ? "Show all services" : `Show only ${service}`;

function alertHtml(item) {
  // "Since" is the earliest day any signal reports.
  const sinceDays = item.signals
    .map((s) => s.since)
    .filter(Boolean)
    .sort();
  const since = sinceDays.length
    ? ` getting worse since ${fmtDay(sinceDays[0])}`
    : " getting worse";
  return `<div class="alert ${item.status}">
    ${badge(item.status)}
    <div class="body">
      <div class="title">${esc(item.service)}${since}</div>
      <ul>${item.signals.map((s) => `<li>${esc(s.message)}</li>`).join("")}</ul>
    </div>
    <button type="button" class="ghost" data-service="${esc(item.service)}" data-key="alert-${esc(item.service)}">${esc(pickLabel(item.service))}</button>
  </div>`;
}

function renderKpis(data) {
  const { totals, trend } = data;
  if (!trend) {
    $("kpis").innerHTML = ""; // no services match: the alert area says so
    return;
  }
  const { recent, baseline } = trend;
  const last7 = `last 7 days (${recentLabel(data.filters.as_of)})`;

  const tiles = [
    {
      label: `Error rate · ${last7}`,
      value: pct(recent.error_rate_pct),
      delta: `vs ${pct(baseline.error_rate_pct)} the 21 days before`,
    },
    {
      label: `Spend · ${last7}`,
      value: perDay(recent.cost_per_day),
      delta: `vs ${perDay(baseline.cost_per_day)} before · ${money(totals.cost_usd)} in selected range`,
    },
    {
      label: "Requests · selected range",
      value: compact.format(totals.requests),
      delta: `${number.format(totals.errors)} errors`,
    },
  ];
  $("kpis").innerHTML = tiles
    .map(
      (t) =>
        `<div class="card kpi"><div class="label">${t.label}</div><div class="value">${t.value}</div><div class="delta">${t.delta}</div></div>`,
    )
    .join("");
}

// ---------------------------------------------------------------- rendering: charts

function renderCharts(data) {
  const shared = { services, colorOf, asOf: data.filters.as_of };
  lineChart($("chart-errors"), data.daily, { ...shared, key: "error_rate_pct", format: pct });
  lineChart($("chart-p95"), data.daily, { ...shared, key: "p95_ms", format: ms });
}

// ---------------------------------------------------------------- rendering: table

function renderTable(data) {
  const body = document.querySelector("#services tbody");
  const range = rangeLabel(data.filters);
  $("window-note").textContent =
    `7d columns cover ${recentLabel(data.filters.as_of)}. Hover a value for ${range}.`;
  if (data.services.length === 0) {
    body.innerHTML = `<tr><td colspan="8" class="hint">No services match this selection.</td></tr>`;
    return;
  }
  body.innerHTML = data.services.map((s) => rowHtml(s, range)).join("");
}

// The last-7-days value is shown; hovering gives the whole-range figure.
function rowHtml(s, range) {
  const now = s.health.recent;
  const title = (value) => `title="${range}: ${value}"`;
  return `<tr data-service="${esc(s.service)}" class="${state.service === s.service ? "selected" : ""}">
    <td>${badge(s.health.status)}</td>
    <td><span class="swatch" style="background:${colorOf(s.service)}"></span><button type="button" class="link" aria-label="${esc(pickLabel(s.service))}" data-key="row-${esc(s.service)}">${esc(s.service)}</button></td>
    <td>${esc(s.region)}</td>
    <td class="num" ${title(pct(s.error_rate_pct))}>${pct(now.error_rate_pct)}</td>
    <td class="num" ${title(ms(s.p95_ms_median))}>${ms(now.p95_ms_median)}</td>
    <td class="num" ${title(perDay(s.cost_usd / s.days))}>${perDay(now.cost_per_day)}</td>
    <td class="change">${changeText(s.health)}</td>
    <td class="num">${number.format(s.requests)}</td>
  </tr>`;
}

const ratio = (recent, before) => (recent != null && before ? recent / before : null);

// "errors 4.7× · p95 4.1×" from last-7-days vs the 21 days before, or "steady".
function changeText(health) {
  if (health.status === "unknown") return "not enough history";
  const ratios = [
    ["errors", ratio(health.recent.error_rate_pct, health.baseline.error_rate_pct)],
    ["p95", ratio(health.recent.p95_ms_median, health.baseline.p95_ms_median)],
  ].filter(([, r]) => r != null);
  if (ratios.length === 0) return "—";
  if (ratios.every(([, r]) => r >= 0.85 && r <= 1.15)) return "steady";
  return ratios.map(([name, r]) => `${name} <b>${r.toFixed(1)}×</b>`).join(" · ");
}

// ---------------------------------------------------------------- rendering: data notes

const NOTE_KINDS = {
  renamed: "renamed",
  duplicate: "duplicate removed",
  reassigned: "reassigned",
  dropped: "dropped",
  negative_cost: "cost sign fixed",
  missing_value: "missing value",
  missing_day: "missing day",
  invalid: "invalid row",
};

function renderNotes(notes) {
  $("notes-count").textContent = plural(notes.length, "fix applied", "fixes applied");
  document.querySelector("#notes ul").innerHTML = notes
    .map((n) => {
      const where = [n.date ? fmtDay(n.date) : "", n.service || ""].filter(Boolean).join(" · ");
      return `<li><span class="kind">${esc(NOTE_KINDS[n.kind] || n.kind)}</span><span>${esc(where)}</span><span>${esc(n.detail)}</span></li>`;
    })
    .join("");
}

// ---------------------------------------------------------------- startup

function initControls() {
  $("f-service").innerHTML =
    `<option value="">All services</option>` +
    services.map((s) => `<option value="${esc(s)}">${esc(s)}</option>`).join("");
  for (const id of ["f-start", "f-end"]) {
    $(id).min = meta.date_min;
    $(id).max = meta.date_max;
  }

  $("f-service").addEventListener("change", (e) => setState({ service: e.target.value }));
  $("f-start").addEventListener("change", (e) => setState({ start: e.target.value }));
  $("f-end").addEventListener("change", (e) => setState({ end: e.target.value }));

  // Debounce typing so we don't fetch on every keystroke.
  let timer;
  $("f-q").addEventListener("input", (e) => {
    clearTimeout(timer);
    timer = setTimeout(() => setState({ q: e.target.value.trim() }), 250);
  });

  $("f-reset").addEventListener("click", resetFilters);

  // An alert button or a table row (button or click anywhere on the row) picks its service.
  document.addEventListener("click", (e) => {
    const pick = e.target.closest("#attention [data-service], #services [data-service]");
    if (pick)
      setState({ service: state.service === pick.dataset.service ? "" : pick.dataset.service });
  });
}

async function init() {
  // The free host sleeps when idle, so the first request can take a while.
  const wakeTimer = setTimeout(() => ($("wake").hidden = false), 3000);
  try {
    meta = await getJson("/api/meta");
  } catch (err) {
    showError("Could not load the dashboard: " + err.message);
    return;
  } finally {
    clearTimeout(wakeTimer);
    $("wake").hidden = true;
  }
  services = meta.services;
  initControls();
  renderNotes(meta.data_notes);
  readUrl();
  syncInputs();
  refresh();
}

init();
