// Small helpers shared by app.js and chart.js.

export const number = new Intl.NumberFormat("en-US");

const dayFormat = new Intl.DateTimeFormat("en-US", {
  month: "short",
  day: "numeric",
  timeZone: "UTC",
});

// Dates are parsed as UTC so "Oct 8" never shifts to "Oct 7" in other time zones.
export const parseDay = (iso) => new Date(iso + "T00:00:00Z");
export const fmtDay = (iso) => dayFormat.format(parseDay(iso));
export const dayNumber = (iso) => Math.round(parseDay(iso).getTime() / 86400000);
export const isoFromDayNumber = (n) => new Date(n * 86400000).toISOString().slice(0, 10);

export const esc = (s) =>
  String(s)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
