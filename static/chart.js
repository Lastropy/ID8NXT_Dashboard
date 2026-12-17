// Line chart: SVG drawing, hover and tooltip. Knows nothing about the page around it.
import { dayNumber, esc, fmtDay, isoFromDayNumber, number } from "./format.js";

// The width follows the container, so text stays the same size on a phone.
const CHART = { h: 240, left: 44, right: 12, top: 18, bottom: 26 };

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

// `services` fixes the series order; `colorOf` maps a service to its colour.
export function lineChart(container, seriesByService, { services, colorOf, key, format, asOf }) {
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
  const { h, left, right, top, bottom } = CHART;
  const w = plot.clientWidth;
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
    format,
    colorOf,
    w,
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
    const svgX = ((event.clientX - box.left) / box.width) * c.w;
    const span = c.w - CHART.left - CHART.right;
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
              `<div class="t-row"><i style="background:${c.colorOf(r.service)}"></i><span>${esc(r.service)}</span>` +
              `<span>${r.value == null ? "—" : c.format(r.value)}</span></div>`,
          )
          .join(""),
    );
  });

  area.addEventListener("mouseleave", () => {
    cross.setAttribute("visibility", "hidden");
    dots.forEach((d) => d.setAttribute("visibility", "hidden"));
    document.getElementById("tooltip").hidden = true;
  });
}

// The date in `days` (sorted ISO strings) closest to `dayNum`.
function nearest(days, dayNum) {
  return days.reduce((best, d) =>
    Math.abs(dayNumber(d) - dayNum) < Math.abs(dayNumber(best) - dayNum) ? d : best,
  );
}

function showTooltip(event, html) {
  const tip = document.getElementById("tooltip");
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
