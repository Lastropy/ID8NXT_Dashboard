"""The shared vocabulary: one usage row, one data fix, and a cleaning result."""

from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass
class Row:
    """One day of usage for one service."""

    date: str
    service: str
    region: str
    requests: int
    errors: int
    p95_ms: float | None
    cost_usd: float

    def to_dict(self) -> dict:
        """This row as a plain dict."""
        return asdict(self)


@dataclass
class Note:
    """One fix made to the raw data, shown on the page."""

    # duplicate | renamed | reassigned | dropped | negative_cost
    # | missing_value | missing_day | invalid
    kind: str
    date: str | None
    service: str | None
    detail: str

    def to_dict(self) -> dict:
        """This note as a plain dict."""
        return asdict(self)


@dataclass
class CleanResult:
    """The cleaned rows and the notes explaining every fix."""

    rows: list[Row]
    notes: list[Note]
