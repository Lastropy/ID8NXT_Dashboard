"""Load the raw usage file and turn it into rows the dashboard can trust.

Every change made to the data is recorded as a `Note`, so the page can show the
operations lead exactly what was fixed and why. Nothing is changed silently.

Rules, in the order they run:
  1. Service names are trimmed and lower-cased ("Payments-API" -> "payments-api").
  2. Exact duplicate rows are dropped.
  3. If two different rows claim the same (date, service), the one that does not
     look like that service is investigated. If its traffic and region match a
     service that has *no* row that day, it is reassigned there; otherwise it is
     dropped.
  4. Negative costs are treated as a sign error and flipped.
  5. Missing / invalid p95 latency stays missing (None). It is excluded from
     latency stats but the row still counts for requests, errors and cost.
  6. Any (date, service) still missing after cleaning is reported as a gap.
"""

from __future__ import annotations

import json
import statistics
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path

DATA_FILE = Path(__file__).resolve().parent.parent / "data" / "service-usage.json"

# A row "fits" a service if its request volume is within this factor of the
# service's median daily requests.
OUTLIER_FACTOR = 3.0
REASSIGN_FIT_FACTOR = 1.5


@dataclass
class Row:
    date: str  # ISO yyyy-mm-dd
    service: str
    region: str
    requests: int
    errors: int
    p95_ms: float | None
    cost_usd: float

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Note:
    kind: str  # renamed | duplicate | reassigned | dropped | negative_cost | missing_value | missing_day | invalid
    date: str | None
    service: str | None
    detail: str

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class CleanResult:
    rows: list[Row]
    notes: list[Note]


def load_raw(path: Path = DATA_FILE) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _num(value) -> float | None:
    """Return value as a float if it is a real number, else None (bools are not numbers)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _fits(requests: float, median: float, factor: float) -> bool:
    return median > 0 and median / factor <= requests <= median * factor


def clean(raw: list[dict]) -> CleanResult:
    notes: list[Note] = []
    parsed: list[tuple[Row, str]] = []  # (row, original service label)

    # --- parse + validate each record ---------------------------------------
    for i, rec in enumerate(raw):
        label = str(rec.get("service", "")).strip()
        service = label.lower()
        day = str(rec.get("date", "")).strip()
        requests, errors = _num(rec.get("requests")), _num(rec.get("errors"))
        try:
            date.fromisoformat(day)
        except ValueError:
            notes.append(Note("invalid", None, service or None, f"Record #{i} has an unreadable date {day!r}; dropped."))
            continue
        if not service or requests is None or errors is None or requests < 0 or errors < 0:
            notes.append(Note("invalid", day, service or None, f"Record #{i} is missing service, requests or errors; dropped."))
            continue

        p95 = _num(rec.get("p95_ms"))
        if p95 is not None and p95 < 0:
            p95 = None

        cost = _num(rec.get("cost_usd"))
        if cost is None:
            notes.append(Note("missing_value", day, service, "Cost missing; counted as $0."))
            cost = 0.0

        row = Row(day, service, str(rec.get("region", "")).strip(), int(requests), int(errors), p95, round(cost, 2))
        parsed.append((row, label))

    # --- drop exact duplicates ----------------------------------------------
    seen: set[tuple] = set()
    unique: list[tuple[Row, str]] = []
    for row, label in parsed:
        key = tuple(row.to_dict().values())
        if key in seen:
            notes.append(Note("duplicate", row.date, row.service, "Exact duplicate row; dropped the copy."))
            continue
        seen.add(key)
        unique.append((row, label))

    # --- per-service profile, used to judge which rows look wrong -----------
    by_service: dict[str, list[Row]] = {}
    for row, _ in unique:
        by_service.setdefault(row.service, []).append(row)
    median_requests = {s: statistics.median(r.requests for r in rows) for s, rows in by_service.items()}
    usual_region = {s: statistics.mode(r.region for r in rows) for s, rows in by_service.items()}
    all_dates = sorted({row.date for row, _ in unique})
    services = sorted(by_service)

    # --- resolve (date, service) collisions ----------------------------------
    slots: dict[tuple[str, str], list[tuple[Row, str]]] = {}
    for row, label in unique:
        slots.setdefault((row.date, row.service), []).append((row, label))
    occupied = {k for k in slots}

    kept: list[Row] = []
    for (day, service), entries in slots.items():
        if len(entries) == 1:
            kept.append(entries[0][0])
            continue
        # Keep the entry that best fits this service; investigate the others.
        med = median_requests[service]
        entries.sort(key=lambda e: abs(e[0].requests - med))
        kept.append(entries[0][0])
        for row, label in entries[1:]:
            target = _find_owner(row, day, services, occupied, median_requests, usual_region)
            if target:
                notes.append(Note(
                    "reassigned", day, target,
                    f'Row labelled "{label}" has {target}\'s traffic profile '
                    f"({row.requests:,} requests vs {service} median {med:,.0f}; {target} median "
                    f"{median_requests[target]:,.0f}) and {target} had no row that day. Counted as {target}.",
                ))
                row.service = target
                occupied.add((day, target))
                kept.append(row)
            else:
                notes.append(Note("dropped", day, service,
                                  f'Second, conflicting row labelled "{label}" ({row.requests:,} requests); dropped.'))

    # --- note case-only renames for rows that kept their name ----------------
    for row, label in unique:
        if label != row.service and label.lower() == row.service:
            notes.append(Note("renamed", row.date, row.service, f'Service name "{label}" normalised to "{row.service}".'))

    # --- value fixes -----------------------------------------------------------
    for row in kept:
        if row.cost_usd < 0:
            notes.append(Note("negative_cost", row.date, row.service,
                              f"Cost was {row.cost_usd:.2f}; treated as a sign error and used {abs(row.cost_usd):.2f}."))
            row.cost_usd = abs(row.cost_usd)
        if row.p95_ms is None:
            notes.append(Note("missing_value", row.date, row.service,
                              "p95 latency missing; day excluded from latency stats only."))
        if row.errors > row.requests:
            notes.append(Note("invalid", row.date, row.service,
                              f"More errors ({row.errors}) than requests ({row.requests}); errors capped at requests."))
            row.errors = row.requests

    # --- report gaps that remain -------------------------------------------------
    final_slots = {(r.date, r.service) for r in kept}
    for s in services:
        for d in all_dates:
            if (d, s) not in final_slots:
                notes.append(Note("missing_day", d, s, "No data for this day."))

    kept.sort(key=lambda r: (r.date, r.service))
    notes.sort(key=lambda n: (n.date or "", n.service or "", n.kind))
    return CleanResult(kept, notes)


def _find_owner(row, day, services, occupied, median_requests, usual_region) -> str | None:
    """Find the one service that is missing this day and whose profile this row matches."""
    if _fits(row.requests, median_requests[row.service], OUTLIER_FACTOR):
        return None  # looks like its own service; it's a true conflict, not a mislabel
    candidates = [
        s for s in services
        if (day, s) not in occupied
        and usual_region[s] == row.region
        and _fits(row.requests, median_requests[s], REASSIGN_FIT_FACTOR)
    ]
    return candidates[0] if len(candidates) == 1 else None


def load_clean(path: Path = DATA_FILE) -> CleanResult:
    return clean(load_raw(path))
