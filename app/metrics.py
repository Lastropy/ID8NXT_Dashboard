"""Turn clean rows into the numbers the dashboard shows.

Pure functions only (no I/O), so they are easy to test.

Notes on the maths:
  * Error rate is always sum(errors) / sum(requests), never an average of daily
    percentages, so busy days weigh more than quiet ones.
  * p95 cannot be combined exactly from daily p95 values. We report the median of
    the daily p95s. It is a fair "typical day" figure, not a true 30-day p95.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass
from datetime import date, timedelta

from .data import Row

RECENT_DAYS = 7
BASELINE_DAYS = 21

# Thresholds for "getting worse". A service is flagged when the last 7 days are
# worse than the 21 days before them by at least this much.
ERROR_RATE_RATIO = 1.5      # and at least ERROR_RATE_MIN_PP percentage points
ERROR_RATE_MIN_PP = 0.10
P95_RATIO = 1.3
COST_RATIO = 1.25
CRITICAL_ERROR_RATIO = 3.0
CRITICAL_P95_RATIO = 2.0


# --- filtering -------------------------------------------------------------------

def filter_rows(rows: list[Row], service: str | None = None, start: date | None = None,
                end: date | None = None, q: str | None = None) -> list[Row]:
    q = (q or "").strip().lower()
    out = []
    for r in rows:
        if service and r.service != service:
            continue
        if start and r.date < start.isoformat():
            continue
        if end and r.date > end.isoformat():
            continue
        if q and q not in r.service and q not in r.region.lower():
            continue
        out.append(r)
    return out


# --- aggregates --------------------------------------------------------------------

def error_rate(rows: list[Row]) -> float | None:
    """Errors as a percentage of requests, or None if there were no requests."""
    req = sum(r.requests for r in rows)
    return round(100 * sum(r.errors for r in rows) / req, 3) if req else None


def median_p95(rows: list[Row]) -> float | None:
    vals = [r.p95_ms for r in rows if r.p95_ms is not None]
    return round(statistics.median(vals), 1) if vals else None


def daily_cost(rows: list[Row]) -> float | None:
    days = {r.date for r in rows}
    return round(sum(r.cost_usd for r in rows) / len(days), 2) if days else None


def totals(rows: list[Row]) -> dict:
    return {
        "requests": sum(r.requests for r in rows),
        "errors": sum(r.errors for r in rows),
        "error_rate_pct": error_rate(rows),
        "p95_ms_median": median_p95(rows),
        "cost_usd": round(sum(r.cost_usd for r in rows), 2),
        "days": len({r.date for r in rows}),
    }


def _ratio(new, old):
    return round(new / old, 2) if new is not None and old else None


# --- degradation detection ----------------------------------------------------------

def assess(rows: list[Row], as_of: date) -> dict:
    """Compare one service's last 7 days (ending `as_of`) with the 21 days before.

    `rows` must be all rows for ONE service (unfiltered by date), so the baseline
    is still available when the user picks a short date range.
    """
    recent_start = as_of - timedelta(days=RECENT_DAYS - 1)
    base_start = recent_start - timedelta(days=BASELINE_DAYS)
    recent = [r for r in rows if recent_start.isoformat() <= r.date <= as_of.isoformat()]
    base = [r for r in rows if base_start.isoformat() <= r.date < recent_start.isoformat()]

    result = {
        "window": {"recent": [recent_start.isoformat(), as_of.isoformat()],
                   "baseline": [base_start.isoformat(), (recent_start - timedelta(days=1)).isoformat()]},
        "status": "ok",
        "signals": [],
        "recent": {"error_rate_pct": error_rate(recent), "p95_ms_median": median_p95(recent),
                   "cost_per_day": daily_cost(recent)},
        "baseline": {"error_rate_pct": error_rate(base), "p95_ms_median": median_p95(base),
                     "cost_per_day": daily_cost(base)},
    }
    if len({r.date for r in base}) < RECENT_DAYS or not recent:
        result["status"] = "unknown"
        result["signals"].append({"metric": "history", "severity": "info",
                                  "message": "Not enough history before this date to judge a trend."})
        return result

    signals = result["signals"]
    rb, rr = result["baseline"], result["recent"]

    er_ratio = _ratio(rr["error_rate_pct"], rb["error_rate_pct"])
    if er_ratio and er_ratio >= ERROR_RATE_RATIO and rr["error_rate_pct"] - rb["error_rate_pct"] >= ERROR_RATE_MIN_PP:
        since = _worse_since(rows, as_of, lambda r: r.requests and 100 * r.errors / r.requests,
                             rb["error_rate_pct"] * ERROR_RATE_RATIO)
        signals.append({
            "metric": "error_rate", "ratio": er_ratio, "since": since,
            "severity": "critical" if er_ratio >= CRITICAL_ERROR_RATIO else "warning",
            "message": f"Error rate {rr['error_rate_pct']:.2f}% vs {rb['error_rate_pct']:.2f}% baseline ({er_ratio:.1f}x)",
        })

    p95_ratio = _ratio(rr["p95_ms_median"], rb["p95_ms_median"])
    if p95_ratio and p95_ratio >= P95_RATIO:
        since = _worse_since(rows, as_of, lambda r: r.p95_ms, rb["p95_ms_median"] * P95_RATIO)
        signals.append({
            "metric": "p95_ms", "ratio": p95_ratio, "since": since,
            "severity": "critical" if p95_ratio >= CRITICAL_P95_RATIO else "warning",
            "message": f"p95 latency {rr['p95_ms_median']:.0f} ms vs {rb['p95_ms_median']:.0f} ms baseline ({p95_ratio:.1f}x)",
        })

    cost_ratio = _ratio(rr["cost_per_day"], rb["cost_per_day"])
    if cost_ratio and cost_ratio >= COST_RATIO:
        signals.append({
            "metric": "cost", "ratio": cost_ratio, "since": None, "severity": "warning",
            "message": f"Spend ${rr['cost_per_day']:.0f}/day vs ${rb['cost_per_day']:.0f}/day baseline ({cost_ratio:.1f}x)",
        })

    if signals:
        result["status"] = "critical" if any(s["severity"] == "critical" for s in signals) else "warning"
    return result


def _worse_since(rows: list[Row], as_of: date, value, threshold: float) -> str | None:
    """Earliest date from which every day up to `as_of` is above `threshold`.

    Days with no value (e.g. missing p95) are skipped rather than breaking the run.
    """
    since = None
    for r in sorted((r for r in rows if r.date <= as_of.isoformat()), key=lambda r: r.date, reverse=True):
        v = value(r)
        if v is None:
            continue
        if v > threshold:
            since = r.date
        else:
            break
    return since


# --- dashboard payload ----------------------------------------------------------------

def dashboard(all_rows: list[Row], service: str | None, start: date | None, end: date | None,
              q: str | None) -> dict:
    """Everything the page needs for one filter selection."""
    rows = filter_rows(all_rows, service, start, end, q)
    dates = sorted({r.date for r in all_rows})
    as_of = end or (date.fromisoformat(dates[-1]) if dates else date.today())
    as_of = min(as_of, date.fromisoformat(dates[-1])) if dates else as_of

    services = sorted({r.service for r in rows})
    per_service = []
    for s in services:
        s_rows = [r for r in rows if r.service == s]
        health = assess([r for r in all_rows if r.service == s], as_of)
        per_service.append({
            "service": s,
            "region": statistics.mode(r.region for r in s_rows),
            **totals(s_rows),
            "health": health,
        })
    order = {"critical": 0, "warning": 1, "unknown": 2, "ok": 3}
    per_service.sort(key=lambda x: (order[x["health"]["status"]], -x["cost_usd"]))

    # Headline numbers: the selected range as a whole, plus last-7-days vs baseline.
    visible = set(services)
    scoped = [r for r in all_rows if r.service in visible]
    overall_health = assess(scoped, as_of) if scoped else None

    daily: dict[str, list[dict]] = {}
    for r in rows:
        daily.setdefault(r.service, []).append({
            "date": r.date, "requests": r.requests, "errors": r.errors,
            "error_rate_pct": round(100 * r.errors / r.requests, 3) if r.requests else None,
            "p95_ms": r.p95_ms, "cost_usd": r.cost_usd,
        })

    attention = [p for p in per_service if p["health"]["status"] in ("critical", "warning")]
    return {
        "filters": {"service": service, "start": start.isoformat() if start else None,
                    "end": end.isoformat() if end else None, "q": q or None, "as_of": as_of.isoformat()},
        "totals": totals(rows),
        "trend": overall_health,
        "attention": [{"service": p["service"], "status": p["health"]["status"],
                       "signals": p["health"]["signals"]} for p in attention],
        "services": per_service,
        "daily": daily,
    }
