"""Numbers the dashboard shows. Pure functions, no I/O.

Error rate is total errors / total requests, so busy days weigh more.
p95 is the median of daily p95s: a true p95 can't be rebuilt from daily numbers.
"""

from __future__ import annotations

import statistics
from datetime import date, timedelta

from .data import Row

RECENT_DAYS, BASELINE_DAYS = 7, 21

# "Getting worse" = last 7 days vs the 21 before, by at least:
ERROR_RATIO, ERROR_MIN_PP, ERROR_CRITICAL = 1.5, 0.10, 3.0
P95_RATIO, P95_CRITICAL = 1.3, 2.0
COST_RATIO = 1.25


def filter_rows(rows: list[Row], service=None, start: date | None = None, end: date | None = None,
                q: str | None = None) -> list[Row]:
    q = (q or "").strip().lower()
    return [r for r in rows
            if (not service or r.service == service)
            and (not start or r.date >= start.isoformat())
            and (not end or r.date <= end.isoformat())
            and (not q or q in r.service or q in r.region.lower())]


def error_rate(rows: list[Row]) -> float | None:
    requests = sum(r.requests for r in rows)
    return round(100 * sum(r.errors for r in rows) / requests, 3) if requests else None


def median_p95(rows: list[Row]) -> float | None:
    values = [r.p95_ms for r in rows if r.p95_ms is not None]
    return round(statistics.median(values), 1) if values else None


def cost_per_day(rows: list[Row]) -> float | None:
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


def _summary(rows):
    return {"error_rate_pct": error_rate(rows), "p95_ms_median": median_p95(rows), "cost_per_day": cost_per_day(rows)}


def _ratio(new, old):
    return round(new / old, 2) if new is not None and old else None


def assess(rows: list[Row], as_of: date) -> dict:
    """Is this service getting worse? `rows` = full history of one service (or a group)."""
    recent_start = as_of - timedelta(days=RECENT_DAYS - 1)
    base_start = recent_start - timedelta(days=BASELINE_DAYS)
    recent = [r for r in rows if recent_start.isoformat() <= r.date <= as_of.isoformat()]
    base = [r for r in rows if base_start.isoformat() <= r.date < recent_start.isoformat()]
    now, before = _summary(recent), _summary(base)
    result = {"status": "ok", "signals": [], "recent": now, "baseline": before}

    if not recent or len({r.date for r in base}) < RECENT_DAYS:
        result["status"] = "unknown"
        return result

    def signal(metric, ratio, critical_at, message, since=None):
        severity = "critical" if critical_at and ratio >= critical_at else "warning"
        result["signals"].append({"metric": metric, "ratio": ratio, "severity": severity,
                                  "since": since, "message": message})

    r = _ratio(now["error_rate_pct"], before["error_rate_pct"])
    if r and r >= ERROR_RATIO and now["error_rate_pct"] - before["error_rate_pct"] >= ERROR_MIN_PP:
        since = _worse_since(rows, as_of, lambda x: 100 * x.errors / x.requests if x.requests else None,
                             before["error_rate_pct"] * ERROR_RATIO)
        signal("error_rate", r, ERROR_CRITICAL,
               f"Error rate {now['error_rate_pct']:.2f}% vs {before['error_rate_pct']:.2f}% before ({r:.1f}x)", since)

    r = _ratio(now["p95_ms_median"], before["p95_ms_median"])
    if r and r >= P95_RATIO:
        since = _worse_since(rows, as_of, lambda x: x.p95_ms, before["p95_ms_median"] * P95_RATIO)
        signal("p95_ms", r, P95_CRITICAL,
               f"p95 {now['p95_ms_median']:.0f} ms vs {before['p95_ms_median']:.0f} ms before ({r:.1f}x)", since)

    r = _ratio(now["cost_per_day"], before["cost_per_day"])
    if r and r >= COST_RATIO:
        signal("cost", r, None, f"Spend ${now['cost_per_day']:.0f}/day vs ${before['cost_per_day']:.0f}/day before ({r:.1f}x)")

    if result["signals"]:
        severities = {s["severity"] for s in result["signals"]}
        result["status"] = "critical" if "critical" in severities else "warning"
    return result


def _worse_since(rows, as_of, value, threshold) -> str | None:
    """Earliest day from which every day up to as_of is over the threshold (missing days skipped)."""
    since = None
    for r in sorted((r for r in rows if r.date <= as_of.isoformat()), key=lambda r: r.date, reverse=True):
        v = value(r)
        if v is None:
            continue
        if v <= threshold:
            break
        since = r.date
    return since


def dashboard(all_rows: list[Row], service, start: date | None, end: date | None, q: str | None) -> dict:
    """Everything the page renders for one filter selection."""
    rows = filter_rows(all_rows, service, start, end, q)
    last_day = date.fromisoformat(max(r.date for r in all_rows))
    as_of = min(end, last_day) if end else last_day

    per_service = []
    for s in sorted({r.service for r in rows}):
        mine = [r for r in rows if r.service == s]
        per_service.append({
            "service": s,
            "region": statistics.mode(r.region for r in mine),
            **totals(mine),
            # Trend uses full history, so a short date range still gets alerts.
            "health": assess([r for r in all_rows if r.service == s], as_of),
        })
    rank = {"critical": 0, "warning": 1, "unknown": 2, "ok": 3}
    per_service.sort(key=lambda p: (rank[p["health"]["status"]], -p["cost_usd"]))

    visible = {p["service"] for p in per_service}
    daily: dict[str, list[dict]] = {}
    for r in rows:
        daily.setdefault(r.service, []).append({
            "date": r.date, "requests": r.requests, "errors": r.errors,
            "error_rate_pct": round(100 * r.errors / r.requests, 3) if r.requests else None,
            "p95_ms": r.p95_ms, "cost_usd": r.cost_usd,
        })

    return {
        "filters": {"service": service, "start": start and start.isoformat(), "end": end and end.isoformat(),
                    "q": q or None, "as_of": as_of.isoformat()},
        "totals": totals(rows),
        "trend": assess([r for r in all_rows if r.service in visible], as_of) if visible else None,
        "attention": [{"service": p["service"], "status": p["health"]["status"], "signals": p["health"]["signals"]}
                      for p in per_service if p["health"]["status"] in ("critical", "warning")],
        "services": per_service,
        "daily": daily,
    }
