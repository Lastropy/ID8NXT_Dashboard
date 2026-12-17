// Service health dashboard. Vanilla JS, no build step.
// Flow: load /api/meta once, then fetch /api/dashboard whenever a filter changes
// and re-render every section from that one response.
import { lineChart } from "./chart.js";
import { dayNumber, esc, fmtDay, isoFromDayNumber, number, parseDay } from "./format.js";

// ---------------------------------------------------------------- shared state

let services = []; // all service names, from /api/meta
let meta = null;
const state = { service: "", q: "", start: "", end: "" }; // mirrored in the URL
let requestId = 0; // lets us ignore a slow response that arrives late
const MAX_EVIDENCE = 3; // evidence panels shown under the verdict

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
const money = (v) => (v == null ? "—" : "$" + number.format(Math.round(v)));
const aDay = (v) => (v == null ? "—" : money(v) + " a day");
const ms = (v) => (v == null ? "—" : number.format(Math.round(v)) + " ms");
const plural = (n, one, many) => `${number.format(n)} ${n === 1 ? one : many}`;
const cap = (text) => text[0].toUpperCase() + text.slice(1);

// Each status has its own shape, so it never relies on colour alone.
const STATUS = {
  critical: {
    label: "Critical",
    shape: `<circle cx="8" cy="8" r="8"/>`,
    glyph: "M8 4.5v4.5M8 11.6v.1",
  },
  warning: {
    label: "Warning",
    shape: `<path d="M8 .8 15.6 14.5H.4z"/>`,
    glyph: "M8 5.8v4M8 12.2v.1",
  },
  ok: { label: "OK", shape: `<circle cx="8" cy="8" r="8"/>`, glyph: "M4.6 8.2l2.3 2.3 4.5-4.8" },
  unknown: {
    label: "Unknown",
    shape: `<circle cx="8" cy="8" r="8"/>`,
    glyph: "M6.3 6.3a1.8 1.8 0 1 1 2.6 1.6c-.6.4-.9.7-.9 1.4M8 11.8v.1",
  },
};

const icon = (status) =>
  `<svg class="icon" viewBox="0 0 16 16" aria-hidden="true">${STATUS[status].shape}<path class="glyph" d="${STATUS[status].glyph}"/></svg>`;
const badge = (status) =>
  `<span class="badge ${status}">${icon(status)}${STATUS[status].label}</span>`;

function showError(message) {
  $("error").innerHTML = icon("critical") + esc(message);
  $("error").hidden = false;
}
function clearError() {
  $("error").hidden = true;
}

// ---------------------------------------------------------------- state <-> URL <-> inputs

const INPUTS = { service: "f-service", q: "f-q", start: "f-start", end: "f-end" };

// Only the trimmed value leaves the page; the box itself keeps what was typed.
const activeFilters = () =>
  Object.entries(state)
    .map(([key, value]) => [key, value.trim()])
    .filter(([, value]) => value);

function readUrl() {
  const p = new URLSearchParams(location.search);
  for (const key of Object.keys(state)) state[key] = p.get(key) || "";
  if (state.service && !services.includes(state.service)) state.service = ""; // would only 404
}

function writeUrl() {
  const query = new URLSearchParams(activeFilters()).toString();
  history.replaceState(null, "", location.pathname + (query ? "?" + query : ""));
}

function syncInputs() {
  for (const [key, id] of Object.entries(INPUTS)) {
    if ($(id) !== document.activeElement) $(id).value = state[key]; // never rewrite what is being typed
  }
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
    showError("“From” must be on or before “To”. Change one of the dates.");
    return;
  }
  try {
    const data = await getJson("/api/dashboard?" + new URLSearchParams(activeFilters()));
    if (id !== requestId) return; // a newer request has already been sent
    clearError();
    render(data);
  } catch (err) {
    if (id === requestId) showError(err.message);
  }
}

// ---------------------------------------------------------------- rendering

function render(data) {
  // Re-rendering replaces the buttons, so give focus back to the one the user was on.
  const focusKey = document.activeElement.dataset?.key;
  const hasServices = data.services.length > 0;
  $("asof").textContent = data.filters.as_of
    ? `Data through ${fullDayFormat.format(parseDay(data.filters.as_of))}`
    : "No data yet";
  $("results").hidden = !hasServices;
  renderVerdict(data);
  renderEvidence(data);
  if (hasServices) {
    renderFacts(data);
    renderTable(data);
    renderTrends(data);
  }
  if (focusKey) {
    [...document.querySelectorAll("[data-key]")].find((el) => el.dataset.key === focusKey)?.focus();
  }
}

// ---- the verdict: one sentence on whether anything needs the reader today

const PERFORMANCE = { error_rate: ["errors", "have"], p95_ms: ["latency", "has"] };

// "Errors and latency have been climbing since Oct 21. Spend has risen since Oct 25."
function troubleText(signals) {
  const since = (list) => {
    const first = list
      .map((s) => s.since)
      .filter(Boolean)
      .sort()[0];
    return first ? ` since ${fmtDay(first)}` : "";
  };
  const pick = (...metrics) => signals.filter((s) => metrics.includes(s.metric));
  const clauses = [];
  const slow = pick("error_rate", "p95_ms");
  if (slow.length) {
    const verb = slow.length > 1 ? "have" : PERFORMANCE[slow[0].metric][1];
    const nouns = slow.map((s) => PERFORMANCE[s.metric][0]).join(" and ");
    clauses.push(`${nouns} ${verb} been climbing${since(slow)}`);
  }
  const spend = pick("cost");
  if (spend.length) clauses.push(`spend has risen${since(spend)}`);
  const silent = pick("no_data");
  if (silent.length) clauses.push(`no data${since(silent)}`);
  return clauses.map((c) => cap(c) + ".").join(" ");
}

// "The other 7 services are steady." plus a note for services too new to judge.
function restText(rest, flaggedCount) {
  const steady = rest.filter((s) => s.health.status === "ok").length;
  const unclear = rest.length - steady;
  const lead = flaggedCount ? "The other " : "";
  return [
    steady && `${lead}${plural(steady, "service is", "services are")} steady.`,
    unclear && `${plural(unclear, "service has", "services have")} too little history to judge.`,
  ]
    .filter(Boolean)
    .join(" ");
}

function verdictOf({ services: list, attention, filters }) {
  if (filters.as_of == null) {
    return {
      status: null,
      headline: "There is no data to show yet.",
      detail: "Check that the data has been loaded, then reload this page.",
    };
  }
  if (list.length === 0) {
    return {
      status: null,
      headline: "No services match the filters.",
      detail: "Change the search or the dates, or reset the filters.",
      reset: true,
    };
  }
  const names = attention.map((a) => a.service);
  const rest = list.filter((s) => !names.includes(s.service));
  const restSentence = restText(rest, names.length);
  if (names.length === 0) {
    const allSteady = rest.every((s) => s.health.status === "ok");
    return {
      status: allSteady ? "ok" : "unknown",
      headline: !allSteady
        ? "No service needs you."
        : list.length === 1
          ? `${cap(list[0].service)} is steady.`
          : `All ${list.length} services are steady.`,
      detail: allSteady ? "Last 7 days compared with the 21 days before." : restSentence,
    };
  }
  if (names.length === 1) {
    return {
      status: attention[0].status,
      headline: `${cap(names[0])} needs you.`,
      detail: `${troubleText(attention[0].signals)} ${restSentence}`.trim(),
    };
  }
  const listed = `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
  const capped =
    names.length > MAX_EVIDENCE ? `Evidence for the worst ${MAX_EVIDENCE} is below. ` : "";
  return {
    status: attention[0].status,
    headline: `${names.length} services need you: ${listed}.`,
    detail: `${capped}${restSentence}`.trim(),
  };
}

function renderVerdict(data) {
  const v = verdictOf(data);
  $("verdict").innerHTML =
    (v.status ? badge(v.status) : "") +
    `<h2 class="headline">${esc(v.headline)}</h2><p class="detail">${esc(v.detail)}</p>` +
    (v.reset ? `<button type="button" id="verdict-reset">Reset</button>` : "");
  $("verdict-reset")?.addEventListener("click", resetFilters);
}

// ---- evidence: for each flagged service, its recent days against the level before

const CHARTS = [
  { key: "error_rate_pct", baseKey: "error_rate_pct", title: "Error rate by day, %", format: pct },
  { key: "p95_ms", baseKey: "p95_ms_median", title: "p95 latency by day, ms", format: ms },
];

const figureHtml = (chart, index) =>
  `<figure><figcaption>${chart.title}</figcaption><div class="plot" data-chart="${index}"></div></figure>`;

// Picks a service, or clears the pick when it is already the only one shown.
const pickLabel = (service) =>
  state.service === service ? "Show all services" : `Show only ${service}`;

// The visible text can be shorter than the name a screen reader hears.
const pickButton = (service, key, text, cls = "") =>
  `<button type="button" class="${cls}" aria-label="${esc(pickLabel(service))}" data-service="${esc(service)}" data-key="${key}-${esc(service)}">${esc(text)}</button>`;

const METRICS = {
  error_rate: ["Error rate", "error_rate_pct", pct],
  p95_ms: ["p95", "p95_ms_median", ms],
  cost: ["Spend", "cost_per_day", aDay],
};

// "Error rate 2.69%, was 0.68% (4.0×)": the same numbers the table shows.
function numberText(signal, health) {
  const metric = METRICS[signal.metric];
  if (!metric || signal.ratio == null) return esc(signal.message);
  const [label, key, fmt] = metric;
  return `${label} <b>${fmt(health.recent[key])}</b>, was ${fmt(health.baseline[key])} (${signal.ratio.toFixed(1)}×)`;
}

function renderEvidence(data) {
  const shown = data.attention.slice(0, MAX_EVIDENCE);
  const byName = Object.fromEntries(data.services.map((s) => [s.service, s]));
  const box = $("evidence");
  box.innerHTML = shown
    .map((item) => {
      const s = byName[item.service];
      return `<article class="evidence ${item.status}">
        <header><h3>${esc(item.service)}</h3>${badge(item.status)}</header>
        <div class="charts">${CHARTS.map(figureHtml).join("")}</div>
        <p class="note">Dashed line: the level in the 21 days before.</p>
        <ul class="numbers">${item.signals.map((sig) => `<li>${numberText(sig, s.health)}</li>`).join("")}</ul>
        ${pickButton(item.service, "evidence", pickLabel(item.service))}
      </article>`;
    })
    .join("");
  box.querySelectorAll(".evidence").forEach((panel, i) => {
    const { service, status } = shown[i];
    const { baseline } = byName[service].health;
    panel.querySelectorAll(".plot").forEach((plot) => {
      const chart = CHARTS[plot.dataset.chart];
      lineChart(plot, [{ name: service, rows: data.daily[service] ?? [], tone: status }], {
        ...chart,
        asOf: data.filters.as_of,
        label: `${chart.title} for ${service}`,
        height: 150,
        baseline: baseline[chart.baseKey],
      });
    });
  });
}

// ---- the 7-day numbers, then the table, then the trends

const rangeLabel = (filters) => span(filters.start || meta.date_min, filters.end || meta.date_max);

// The 7-day window that the facts, the table and the alerts look at: it ends on as_of.
const recentLabel = (asOf) => span(isoFromDayNumber(dayNumber(asOf) - 6), asOf);

function renderFacts({ totals, trend, filters }) {
  const { recent, baseline } = trend;
  $("facts-title").textContent =
    `Last 7 days, ${recentLabel(filters.as_of)}, for the services in view`;
  $("facts").innerHTML = [
    `<p><b>${pct(recent.error_rate_pct)}</b> error rate</p><p class="was">was ${pct(baseline.error_rate_pct)} before</p>`,
    `<p><b>${money(recent.cost_per_day)}</b> a day spend</p><p class="was">was ${money(baseline.cost_per_day)} before</p>`,
    `<p><b>${compact.format(totals.requests)}</b> requests (${rangeLabel(filters)})</p>`,
  ]
    .map((html) => `<div>${html}</div>`)
    .join("");
}

function renderTable(data) {
  const range = rangeLabel(data.filters);
  $("window-note").textContent =
    `Error rate, p95 and spend are for the last 7 days (${recentLabel(data.filters.as_of)}). ` +
    `Hover a value to see ${range}. Requests cover ${range}.`;
  $("services").querySelector("tbody").innerHTML = data.services
    .map((s) => rowHtml(s, range))
    .join("");
}

// The last-7-days value is shown; hovering gives the whole-range figure.
function rowHtml(s, range) {
  const now = s.health.recent;
  const title = (value) => `title="${range}: ${value}"`;
  return `<tr data-service="${esc(s.service)}">
    <td>${badge(s.health.status)}</td>
    <td>${pickButton(s.service, "row", s.service, "link")}</td>
    <td data-label="Region">${esc(s.region)}</td>
    <td class="num" data-label="Error rate" ${title(pct(s.error_rate_pct))}>${pct(now.error_rate_pct)}</td>
    <td class="num" data-label="p95" ${title(ms(s.p95_ms_median))}>${ms(now.p95_ms_median)}</td>
    <td class="num" data-label="Spend a day" ${title(aDay(s.days ? s.cost_usd / s.days : null))}>${money(now.cost_per_day)}</td>
    <td data-label="Change">${changeText(s.health)}</td>
    <td class="num" data-label="Requests">${number.format(s.requests)}</td>
  </tr>`;
}

const ratio = (recent, before) => (recent != null && before ? recent / before : null);
const CHANGES = [
  ["errors", "error_rate_pct"],
  ["p95", "p95_ms_median"],
  ["spend", "cost_per_day"],
];

// "errors 4.7×, p95 4.1×" from last-7-days vs the 21 days before, or "steady".
function changeText({ status, signals, recent, baseline }) {
  const silent = signals.find((s) => s.metric === "no_data");
  if (silent) return `no data since ${fmtDay(silent.since)}`;
  if (status === "unknown") return "not enough history";
  const ratios = CHANGES.map(([name, key]) => [name, ratio(recent[key], baseline[key])]).filter(
    ([, r]) => r != null,
  );
  if (ratios.length === 0) return "—";
  const moved = ratios.filter(([, r]) => r < 0.85 || r > 1.15);
  if (moved.length === 0 && signals.length === 0) return "steady";
  return (moved.length ? moved : ratios)
    .map(([name, r]) => `${name} <b>${r.toFixed(1)}×</b>`)
    .join(", ");
}

// Flagged services are coloured and named at the line end; the rest stay grey.
function renderTrends(data) {
  const tones = Object.fromEntries(data.attention.map((a) => [a.service, a.status]));
  const series = services
    .filter((name) => data.daily[name])
    .map((name) => ({
      name,
      rows: data.daily[name],
      tone: tones[name] ?? "muted",
      labelled: name in tones,
    }))
    .sort((a, b) => a.labelled - b.labelled); // flagged lines are drawn last, on top
  $("trends").innerHTML = CHARTS.map(figureHtml).join("");
  $("trends")
    .querySelectorAll(".plot")
    .forEach((plot) => {
      const chart = CHARTS[plot.dataset.chart];
      lineChart(plot, series, { ...chart, asOf: data.filters.as_of, label: chart.title });
    });
}

// ---------------------------------------------------------------- rendering: data notes

const NOTE_KINDS = {
  renamed: "Renamed",
  duplicate: "Duplicate removed",
  reassigned: "Reassigned",
  dropped: "Dropped",
  negative_cost: "Cost sign fixed",
  missing_value: "Missing value",
  missing_day: "Missing day",
  invalid: "Invalid row",
};

function renderNotes(notes) {
  $("notes-count").textContent = plural(notes.length, "fix", "fixes");
  $("notes").innerHTML = notes
    .map((n) => {
      const where = [n.date ? fmtDay(n.date) : "", n.service || ""].filter(Boolean).join(", ");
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
    $(id).min = meta.date_min ?? "";
    $(id).max = meta.date_max ?? "";
  }

  $("f-service").addEventListener("change", (e) => setState({ service: e.target.value }));
  $("f-start").addEventListener("change", (e) => setState({ start: e.target.value }));
  $("f-end").addEventListener("change", (e) => setState({ end: e.target.value }));

  // Debounce typing so we don't fetch on every keystroke.
  let timer;
  $("f-q").addEventListener("input", (e) => {
    clearTimeout(timer);
    timer = setTimeout(() => setState({ q: e.target.value }), 250);
  });

  $("f-reset").addEventListener("click", resetFilters);

  // Any "Show only X" / "Show all services" button picks its service, or clears the pick.
  document.addEventListener("click", (e) => {
    const pick = e.target.closest("button[data-service]");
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
