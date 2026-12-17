"""Load the raw usage file and fix its rough edges.

Every fix is recorded as a Note, so the page can show what changed and why.
"""

from __future__ import annotations

import json
import statistics
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path

DATA_FILE = Path(__file__).resolve().parent.parent / "data" / "service-usage.json"

# A row looks like a service if its requests are within this factor of the service's median.
FITS_OWN_SERVICE = 3.0
FITS_OTHER_SERVICE = 1.5


@dataclass
class Row:
    date: str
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
    kind: str  # duplicate | renamed | reassigned | dropped | negative_cost | missing_value | missing_day | invalid
    date: str | None
    service: str | None
    detail: str

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class CleanResult:
    rows: list[Row]
    notes: list[Note]


def load_clean(path: Path = DATA_FILE) -> CleanResult:
    with open(path, encoding="utf-8") as f:
        return clean(json.load(f))


def clean(raw: list[dict]) -> CleanResult:
    notes: list[Note] = []
    rows, labels = _parse(raw, notes)
    rows, labels = _drop_duplicates(rows, labels, notes)
    rows, labels = _resolve_collisions(rows, labels, notes)

    for row, label in zip(rows, labels):
        if label != row.service and label.lower() == row.service:
            notes.append(Note("renamed", row.date, row.service, f'"{label}" renamed to "{row.service}".'))
        if row.cost_usd < 0:
            notes.append(Note("negative_cost", row.date, row.service,
                              f"Cost was {row.cost_usd:.2f}; treated as a sign error."))
            row.cost_usd = -row.cost_usd
        if row.p95_ms is None:
            notes.append(Note("missing_value", row.date, row.service, "p95 missing; left out of latency stats."))

    notes += _gaps(rows)
    order = sorted(range(len(rows)), key=lambda i: (rows[i].date, rows[i].service))
    notes.sort(key=lambda n: (n.date or "", n.service or "", n.kind))
    return CleanResult([rows[i] for i in order], notes)


def _number(value) -> float | None:
    return None if isinstance(value, bool) or not isinstance(value, (int, float)) else float(value)


def _parse(raw, notes):
    """Return rows plus each row's original service label. Unusable records are dropped."""
    rows, labels = [], []
    for i, rec in enumerate(raw):
        label = str(rec.get("service", "")).strip()
        day = str(rec.get("date", ""))
        requests, errors, cost = (_number(rec.get(k)) for k in ("requests", "errors", "cost_usd"))
        try:
            date.fromisoformat(day)
        except ValueError:
            day = None
        if not (day and label and requests is not None and errors is not None and cost is not None):
            notes.append(Note("invalid", day, label.lower() or None, f"Record #{i} is missing a required field; dropped."))
            continue
        rows.append(Row(day, label.lower(), str(rec.get("region", "")), int(requests), int(errors),
                        _number(rec.get("p95_ms")), cost))
        labels.append(label)
    return rows, labels


def _drop_duplicates(rows, labels, notes):
    seen, kept_rows, kept_labels = set(), [], []
    for row, label in zip(rows, labels):
        key = tuple(row.to_dict().values())
        if key in seen:
            notes.append(Note("duplicate", row.date, row.service, "Exact duplicate; dropped the copy."))
            continue
        seen.add(key)
        kept_rows.append(row)
        kept_labels.append(label)
    return kept_rows, kept_labels


def _resolve_collisions(rows, labels, notes):
    """When two different rows claim the same (date, service), keep the one that fits the
    service. Move the other to the one service it fits that has no row that day, else drop it."""
    by_service: dict[str, list[Row]] = {}
    for r in rows:
        by_service.setdefault(r.service, []).append(r)
    median = {s: statistics.median(r.requests for r in rs) for s, rs in by_service.items()}
    region = {s: statistics.mode(r.region for r in rs) for s, rs in by_service.items()}

    slots: dict[tuple[str, str], list[int]] = {}
    for i, r in enumerate(rows):
        slots.setdefault((r.date, r.service), []).append(i)
    taken = set(slots)

    dropped = set()
    for (day, service), idx in slots.items():
        idx.sort(key=lambda i: abs(rows[i].requests - median[service]))  # best fit first
        for i in idx[1:]:
            row, label = rows[i], labels[i]
            owner = _owner(row, day, median, region, taken)
            if owner:
                notes.append(Note("reassigned", day, owner,
                                  f'Row labelled "{label}" has {owner}\'s numbers ({row.requests:,} requests; '
                                  f"{service} usually ~{median[service]:,.0f}, {owner} ~{median[owner]:,.0f}) "
                                  f"and {owner} had no row that day."))
                row.service = owner
                labels[i] = owner
                taken.add((day, owner))
            else:
                notes.append(Note("dropped", day, service, f'Conflicting row labelled "{label}"; dropped.'))
                dropped.add(i)
    keep = [i for i in range(len(rows)) if i not in dropped]
    return [rows[i] for i in keep], [labels[i] for i in keep]


def _owner(row, day, median, region, taken) -> str | None:
    def fits(service, factor):
        return median[service] / factor <= row.requests <= median[service] * factor

    if fits(row.service, FITS_OWN_SERVICE):
        return None  # plausibly its own service: a real conflict, not a mislabel
    candidates = [s for s in median
                  if (day, s) not in taken and region[s] == row.region and fits(s, FITS_OTHER_SERVICE)]
    return candidates[0] if len(candidates) == 1 else None


def _gaps(rows) -> list[Note]:
    have = {(r.date, r.service) for r in rows}
    days, services = sorted({r.date for r in rows}), sorted({r.service for r in rows})
    return [Note("missing_day", d, s, "No data for this day.")
            for s in services for d in days if (d, s) not in have]
