"""Numbers the dashboard shows. Pure functions, no I/O.

Error rate is total errors / total requests, so busy days weigh more.
p95 is the median of daily p95s: a true p95 can't be rebuilt from daily numbers.
"""

from __future__ import annotations

import statistics
from collections.abc import Sequence
from datetime import date, timedelta

from ..models import Row
from .rules import DEFAULT_RULES, Rule

RECENT_DAYS, BASELINE_DAYS = 7, 21  # "getting worse" = last 7 days vs the 21 before

# Rule metric -> label, the `_summary` key to show, and how to print it.
SHOWN = {
    "error_rate": ("Error rate", "error_rate_pct", "{:.2f}%"),
    "p95_ms": ("p95", "p95_ms_median", "{:.0f} ms"),
    "cost": ("Spend", "cost_per_day", "${:.0f}/day"),
}


def filter_rows(
    rows: list[Row],
    service=None,
    start: date | None = None,
    end: date | None = None,
    q: str | None = None,
) -> list[Row]:
    """Rows matching the service, date range and search text."""
    q = (q or "").strip().lower()
    return [
        r
        for r in rows
        if (not service or r.service == service)
        and (not start or r.date >= start.isoformat())
        and (not end or r.date <= end.isoformat())
        and (not q or q in r.service or q in r.region.lower())
    ]


def error_rate(rows: list[Row]) -> float | None:
    """Total errors over total requests, as a percentage."""
    requests = sum(r.requests for r in rows)
    return round(100 * sum(r.errors for r in rows) / requests, 3) if requests else None


def median_p95(rows: list[Row]) -> float | None:
    """Median of the daily p95s, ignoring days without one."""
    values = [r.p95_ms for r in rows if r.p95_ms is not None]
    return round(statistics.median(values), 1) if values else None


def cost_per_day(rows: list[Row]) -> float | None:
    """Average spend per distinct day."""
    days = {r.date for r in rows}
    return round(sum(r.cost_usd for r in rows) / len(days), 2) if days else None


def totals(rows: list[Row]) -> dict:
    """Headline numbers for a set of rows."""
    return {
        "requests": sum(r.requests for r in rows),
        "errors": sum(r.errors for r in rows),
        "error_rate_pct": error_rate(rows),
        "p95_ms_median": median_p95(rows),
        "cost_usd": round(sum(r.cost_usd for r in rows), 2),
        "days": len({r.date for r in rows}),
    }


def _summary(rows):
    return {
        "error_rate_pct": error_rate(rows),
        "p95_ms_median": median_p95(rows),
        "cost_per_day": cost_per_day(rows),
    }


def _describe(signal: dict, recent: dict, baseline: dict) -> dict:
    """Add ratio and message, from the same plain numbers the table shows.
    Rules decide on weekday-adjusted values; those never reach the page."""
    label, key, fmt = SHOWN[signal["metric"]]
    now, before = recent[key], baseline[key]
    ratio = round(now / before, 2)
    message = f"{label} {fmt.format(now)} vs {fmt.format(before)} before ({ratio:.1f}x)"
    return {**signal, "ratio": ratio, "message": message}


def _no_data(last_row_day: str) -> dict:
    since = date.fromisoformat(last_row_day) + timedelta(days=1)
    return {
        "metric": "no_data",
        "severity": "critical",
        "since": since.isoformat(),
        "ratio": None,
        "message": f"No data since {since:%b} {since.day}",
    }


def assess(rows: list[Row], as_of: date, rules: Sequence[Rule] = DEFAULT_RULES) -> dict:
    """Is this service getting worse? `rows` = full history of one service (or a group)."""
    recent_start = as_of - timedelta(days=RECENT_DAYS - 1)
    base_start = recent_start - timedelta(days=BASELINE_DAYS)
    history = [r for r in rows if r.date <= as_of.isoformat()]
    recent = [r for r in history if r.date >= recent_start.isoformat()]
    base = [r for r in history if base_start.isoformat() <= r.date < recent_start.isoformat()]
    result = {"status": "ok", "signals": [], "recent": _summary(recent), "baseline": _summary(base)}

    if not recent and len({r.date for r in history}) >= RECENT_DAYS:
        # Went quiet after a real history: the worst outage, so never "unknown".
        result["status"] = "critical"
        result["signals"] = [_no_data(max(r.date for r in history))]
        return result
    if not recent or len({r.date for r in base}) < RECENT_DAYS:
        result["status"] = "unknown"
        return result

    checks = (
        rule.check(history, base_start.isoformat(), recent_start.isoformat()) for rule in rules
    )
    result["signals"] = [_describe(s, result["recent"], result["baseline"]) for s in checks if s]
    if result["signals"]:
        severities = {s["severity"] for s in result["signals"]}
        result["status"] = "critical" if "critical" in severities else "warning"
    return result


def _daily(rows: list[Row]) -> dict[str, list[dict]]:
    daily: dict[str, list[dict]] = {}
    for r in rows:
        daily.setdefault(r.service, []).append(
            {
                "date": r.date,
                "requests": r.requests,
                "errors": r.errors,
                "error_rate_pct": round(100 * r.errors / r.requests, 3) if r.requests else None,
                "p95_ms": r.p95_ms,
                "cost_usd": r.cost_usd,
            }
        )
    return daily


def dashboard(
    all_rows: list[Row], service, start: date | None, end: date | None, q: str | None
) -> dict:
    """Everything the page renders for one filter selection."""
    rows = filter_rows(all_rows, service, start, end, q)
    as_of = None
    if all_rows:
        last_day = date.fromisoformat(max(r.date for r in all_rows))
        as_of = min(end, last_day) if end else last_day

    per_service = []
    # Dates don't decide who is listed, so a service that went quiet still shows up.
    listed = filter_rows(all_rows, service, q=q)
    for s in sorted({r.service for r in listed}):
        mine = [r for r in rows if r.service == s]
        per_service.append(
            {
                "service": s,
                "region": statistics.mode(r.region for r in listed if r.service == s),
                **totals(mine),
                # Trend uses full history, so a short date range still gets alerts.
                "health": assess([r for r in all_rows if r.service == s], as_of),
            }
        )
    rank = {"critical": 0, "warning": 1, "unknown": 2, "ok": 3}
    per_service.sort(key=lambda p: (rank[p["health"]["status"]], -p["cost_usd"]))

    visible = {p["service"] for p in per_service}
    return {
        "filters": {
            "service": service,
            "start": start and start.isoformat(),
            "end": end and end.isoformat(),
            "q": q or None,
            "as_of": as_of and as_of.isoformat(),
        },
        "totals": totals(rows),
        "trend": assess([r for r in all_rows if r.service in visible], as_of) if visible else None,
        "attention": [
            {
                "service": p["service"],
                "status": p["health"]["status"],
                "signals": p["health"]["signals"],
            }
            for p in per_service
            if p["health"]["status"] in ("critical", "warning")
        ],
        "services": per_service,
        "daily": _daily(rows),
    }
