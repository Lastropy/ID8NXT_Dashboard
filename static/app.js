// Service health dashboard. Vanilla JS, no build step.
// Flow: load /api/meta once, then fetch /api/dashboard whenever a filter changes
// and re-render every section from that one response.
"use strict";

// ---------------------------------------------------------------- shared state

let services = []; // all service names, from /api/meta (fixes colour order)
let meta = null;
const state = { service: "", q: "", start: "", end: "" }; // mirrored in the URL
let requestId = 0; // lets us ignore a slow response that arrives late

const $ = (id) => document.getElementById(id);
const number = new Intl.NumberFormat("en-US");
const compact = new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 });
const dayFormat = new Intl.DateTimeFormat("en-US", {
  month: "short",
  day: "numeric",
  timeZone: "UTC",
});
const fullDayFormat = new Intl.DateTimeFormat("en-US", {
  month: "short",
  day: "numeric",
  year: "numeric",
  timeZone: "UTC",
});

// ---------------------------------------------------------------- small helpers

// Dates are parsed as UTC so "Oct 8" never shifts to "Oct 7" in other time zones.
const parseDay = (iso) => new Date(iso + "T00:00:00Z");
const fmtDay = (iso) => dayFormat.format(parseDay(iso));
const dayNumber = (iso) => Math.round(parseDay(iso).getTime() / 86400000);
const isoFromDayNumber = (n) => new Date(n * 86400000).toISOString().slice(0, 10);

const esc = (s) =>
  String(s)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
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
  renderAsOf(data);
  renderAttention(data);
  renderKpis(data);
  renderCharts(data);
  renderTable(data);
}

const rangeLabel = (filters) =>
  `${fmtDay(filters.start || meta.date_min)} – ${fmtDay(filters.end || meta.date_max)}`;

function renderAsOf(data) {
  const { filters, totals } = data;
  $("asof").textContent =
    `Data through ${fullDayFormat.format(parseDay(filters.as_of))} · showing ${rangeLabel(filters)}` +
    ` (${plural(totals.days, "day", "days")}) · ${plural(data.services.length, "service", "services")}`;
}

function renderAttention(data) {
  const box = $("attention");
  if (data.services.length === 0) {
    box.innerHTML = "";
    return;
  }
  if (data.attention.length === 0) {
    box.innerHTML = `<div class="alert ok"><div class="body">✓ No service is trending worse over the last 7 days.</div></div>`;
    return;
  }
  box.innerHTML = data.attention.map(alertHtml).join("");
  box
    .querySelectorAll("[data-focus]")
    .forEach((btn) =>
      btn.addEventListener("click", () => setState({ service: btn.dataset.focus })),
    );
}

function alertHtml(item) {
  // "Since" is the earliest day any signal reports.
  const sinceDays = item.signals
    .map((s) => s.since)
    .filter(Boolean)
    .sort();
  const since = sinceDays.length
    ? ` getting worse since ${fmtDay(sinceDays[0])}`
    : " getting worse";
  const focusButton =
    state.service === item.service
      ? ""
      : `<button type="button" class="ghost" data-focus="${esc(item.service)}">Focus</button>`;
  return `<div class="alert ${item.status}">
    ${badge(item.status)}
    <div class="body">
      <div class="title">${esc(item.service)}${since}</div>
      <ul>${item.signals.map((s) => `<li>${esc(s.message)}</li>`).join("")}</ul>
    </div>
    ${focusButton}
  </div>`;
}

function renderKpis(data) {
  const { totals, trend } = data;
  const empty = totals.days === 0;
  const recent = trend && trend.recent;
  const before = trend && trend.baseline;
  const delta = (html) => (empty || !trend ? "—" : html);

  const tiles = [
    {
      label: "Error rate · last 7 days",
      value: empty ? "—" : pct(recent?.error_rate_pct),
      delta: delta(`vs ${pct(before?.error_rate_pct)} the 21 days before`),
    },
    {
      label: "Spend · last 7 days",
      value: empty ? "—" : perDay(recent?.cost_per_day),
      delta: delta(
        `vs ${perDay(before?.cost_per_day)} before · ${money(totals.cost_usd)} in selected range`,
      ),
    },
    {
      label: "Requests · selected range",
      value: empty ? "—" : compact.format(totals.requests),
      delta: empty ? "—" : `${number.format(totals.errors)} errors`,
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
  const asOf = data.filters.as_of;
  lineChart($("chart-errors"), data.daily, "error_rate_pct", (v) => pct(v), asOf);
  lineChart(
    $("chart-p95"),
    data.daily,
    "p95_ms",
    (v) => `${number.format(Math.round(v))} ms`,
    asOf,
  );
}

const CHART = { w: 560, h: 240, left: 44, right: 12, top: 18, bottom: 26 };

// Tick values from 0 up to at least `top`, with a round step (1, 2 or 5 x 10^n).
function niceTicks(top, wanted = 4) {
  const rough = top / wanted;
  const magnitude = Math.pow(10, Math.floor(Math.log10(rough)));
  const fraction = rough / magnitude;
  const step = (fraction <= 1 ? 1 : fraction <= 2 ? 2 : fraction <= 5 ? 5 : 10) * magnitude;
  const ticks = [];
  for (let v = 0; v < top + step / 2; v += step) ticks.push(Math.round(v * 1e6) / 1e6);
  return ticks;
}

// Build an SVG path from points where a null means "no value". The line is broken
// at each null, so a missing p95 leaves a gap instead of dropping to zero.
function pathFor(points) {
  const parts = [];
  let run = [];
  const flush = () => {
    if (run.length === 1) run.push(run[0]); // a lone point still draws a dot
    if (run.length)
      parts.push("M" + run.map(([x, y]) => `${x.toFixed(1)} ${y.toFixed(1)}`).join("L"));
    run = [];
  };
  for (const p of points) {
    if (p) run.push(p);
    else flush();
  }
  flush();
  return parts.join("");
}

function lineChart(container, seriesByService, key, formatFn, asOf) {
  const plot = container.querySelector(".plot");
  const legend = container.querySelector(".legend");
  const names = services.filter((s) => seriesByService[s] && seriesByService[s].length);
  const values = names
    .flatMap((s) => seriesByService[s].map((r) => r[key]))
    .filter((v) => v != null);

  if (values.length === 0) {
    legend.innerHTML = "";
    plot.innerHTML = `<div class="empty">No data for this selection</div>`;
    return;
  }

  // Only the swatch is coloured; the label keeps the normal text colour.
  legend.innerHTML = names
    .map((s) => `<span><i style="color:${colorOf(s)}"></i>${esc(s)}</span>`)
    .join("");

  // Scales
  const { w, h, left, right, top, bottom } = CHART;
  const days = [...new Set(names.flatMap((s) => seriesByService[s].map((r) => r.date)))].sort();
  const firstDay = dayNumber(days[0]);
  const lastDay = dayNumber(days[days.length - 1]);
  const ticks = niceTicks(Math.max(...values) * 1.1);
  const yMax = ticks[ticks.length - 1];
  const x = (day) =>
    left +
    (lastDay === firstDay ? 0.5 : (day - firstDay) / (lastDay - firstDay)) * (w - left - right);
  const y = (v) => top + (1 - v / yMax) * (h - top - bottom);

  // Gridlines and y labels (the unit is in the chart title, so labels are plain numbers)
  const grid = ticks
    .map((t) => `<line x1="${left}" x2="${w - right}" y1="${y(t)}" y2="${y(t)}"/>`)
    .join("");
  const yLabels = ticks
    .map(
      (t) => `<text x="${left - 6}" y="${y(t) + 4}" text-anchor="end">${number.format(t)}</text>`,
    )
    .join("");

  // x labels roughly every 7 days
  let xLabels = "";
  for (let d = firstDay; d <= lastDay; d += 7) {
    xLabels += `<text x="${x(d)}" y="${h - 6}" text-anchor="middle">${fmtDay(isoFromDayNumber(d))}</text>`;
  }

  // Shade the last 7 days up to as_of
  const recentFrom = Math.max(dayNumber(asOf) - 6, firstDay);
  const recentTo = Math.min(dayNumber(asOf), lastDay);
  const recent =
    recentTo >= recentFrom
      ? `<rect class="recent" x="${x(recentFrom)}" y="${top}" width="${x(recentTo) - x(recentFrom)}" height="${h - top - bottom}"/>
       <text class="recent-label" x="${x(recentFrom) + 4}" y="${top - 5}">last 7 days</text>`
      : "";

  const lines = names
    .map((s) => {
      const points = seriesByService[s].map((r) =>
        r[key] == null ? null : [x(dayNumber(r.date)), y(r[key])],
      );
      return `<path class="line" data-service="${esc(s)}" style="stroke:${colorOf(s)}" d="${pathFor(points)}"/>`;
    })
    .join("");

  const dots = names
    .map(
      (s) =>
        `<circle class="dot" data-service="${esc(s)}" r="4" style="fill:${colorOf(s)}" visibility="hidden"/>`,
    )
    .join("");

  plot.innerHTML = `<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="${esc(container.querySelector("h2").textContent)}">
    ${recent}
    <g class="grid">${grid}</g>
    <g class="axis">${yLabels}${xLabels}</g>
    ${lines}
    <line class="cross" y1="${top}" y2="${h - bottom}" visibility="hidden"/>
    ${dots}
    <rect class="hover-area" x="${left}" y="${top}" width="${w - left - right}" height="${h - top - bottom}" fill="transparent"/>
  </svg>`;

  attachHover(plot.querySelector("svg"), {
    names,
    seriesByService,
    key,
    formatFn,
    days,
    firstDay,
    lastDay,
    x,
    y,
  });
}

// Hover: snap to the nearest day, draw a vertical line and a dot per series, show the tooltip.
function attachHover(svg, c) {
  const cross = svg.querySelector(".cross");
  const dots = [...svg.querySelectorAll("circle.dot")];
  const area = svg.querySelector(".hover-area");

  area.addEventListener("mousemove", (event) => {
    // The SVG is scaled by CSS, so convert the mouse position back to viewBox units.
    const box = svg.getBoundingClientRect();
    const svgX = ((event.clientX - box.left) / box.width) * CHART.w;
    const span = CHART.w - CHART.left - CHART.right;
    const day = c.firstDay + ((svgX - CHART.left) / span) * (c.lastDay - c.firstDay);
    const date = nearest(c.days, day);
    const px = c.x(dayNumber(date));

    cross.setAttribute("x1", px);
    cross.setAttribute("x2", px);
    cross.setAttribute("visibility", "visible");

    const rows = c.names.map((s) => {
      const row = c.seriesByService[s].find((r) => r.date === date);
      const value = row ? row[c.key] : null;
      const dot = dots.find((d) => d.dataset.service === s);
      if (value == null) {
        dot.setAttribute("visibility", "hidden");
      } else {
        dot.setAttribute("cx", px);
        dot.setAttribute("cy", c.y(value));
        dot.setAttribute("visibility", "visible");
      }
      return { service: s, value };
    });
    // Highest first; services with no value for the day go last.
    rows.sort((a, b) => (b.value ?? -Infinity) - (a.value ?? -Infinity));
    showTooltip(
      event,
      `<div class="t-date">${fmtDay(date)}</div>` +
        rows
          .map(
            (r) =>
              `<div class="t-row"><i style="background:${colorOf(r.service)}"></i><span>${esc(r.service)}</span>` +
              `<span>${r.value == null ? "—" : c.formatFn(r.value)}</span></div>`,
          )
          .join(""),
    );
  });

  area.addEventListener("mouseleave", () => {
    cross.setAttribute("visibility", "hidden");
    dots.forEach((d) => d.setAttribute("visibility", "hidden"));
    $("tooltip").hidden = true;
  });
}

// The date in `days` (sorted ISO strings) closest to `dayNum`.
function nearest(days, dayNum) {
  return days.reduce((best, d) =>
    Math.abs(dayNumber(d) - dayNum) < Math.abs(dayNumber(best) - dayNum) ? d : best,
  );
}

function showTooltip(event, html) {
  const tip = $("tooltip");
  tip.innerHTML = html;
  tip.hidden = false;
  // Open to the right/below the cursor, but flip if that would leave the window.
  let left = event.clientX + 12;
  let top = event.clientY + 12;
  if (left + tip.offsetWidth > window.innerWidth - 8) left = event.clientX - 12 - tip.offsetWidth;
  if (top + tip.offsetHeight > window.innerHeight - 8) top = event.clientY - 12 - tip.offsetHeight;
  tip.style.left = Math.max(8, left) + "px";
  tip.style.top = Math.max(8, top) + "px";
}

// ---------------------------------------------------------------- rendering: table

function renderTable(data) {
  const body = document.querySelector("#services tbody");
  if (data.services.length === 0) {
    body.innerHTML = `<tr><td colspan="8" class="hint">No services match this selection.</td></tr>`;
    return;
  }
  const range = rangeLabel(data.filters);
  body.innerHTML = data.services.map((s) => rowHtml(s, range)).join("");
  body.querySelectorAll("tr").forEach((tr) => {
    const service = tr.dataset.service;
    tr.addEventListener("click", () =>
      setState({ service: state.service === service ? "" : service }),
    );
  });
}

// The last-7-days value is shown; hovering gives the whole-range figure.
function rowHtml(s, range) {
  const now = s.health.recent;
  const title = (value) => `title="${range}: ${value}"`;
  return `<tr data-service="${esc(s.service)}" class="${state.service === s.service ? "selected" : ""}">
    <td>${badge(s.health.status)}</td>
    <td><span class="swatch" style="background:${colorOf(s.service)}"></span>${esc(s.service)}</td>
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

  $("f-reset").addEventListener("click", () =>
    setState({ service: "", q: "", start: "", end: "" }),
  );
}

async function init() {
  try {
    meta = await getJson("/api/meta");
  } catch (err) {
    showError("Could not load the dashboard: " + err.message);
    return;
  }
  services = meta.services;
  initControls();
  renderNotes(meta.data_notes);
  readUrl();
  syncInputs();
  refresh();
}

init();
