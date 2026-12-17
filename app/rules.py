"""Alert rules. Each looks at one signal and returns a signal dict, or None when all is well.

To watch a new signal, add a rule here; `assess` doesn't change.

The built-in rules compare each service with its own normal, one value per day:
- Weekday adjustment: a weekday's factor is its median in the baseline divided by the median
  of all baseline days. Dividing a day by its factor removes the weekend dip.
- Noise: on the adjusted baseline, take the median m and sigma = 1.4826 x MAD, floored at a
  fraction of m so a flat series doesn't flag tiny changes.
- Flag: the adjusted recent median is at least z sigma above m and at least min_ratio x m.
"""

from __future__ import annotations

import statistics
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date
from typing import ClassVar, Protocol

from .data import Row

MAD_TO_SIGMA = 1.4826
MIN_SIGMA = 0.05  # as a share of the median


class Rule(Protocol):  # pylint: disable=too-few-public-methods  # one method is the whole contract
    """Anything with a `check` can be an alert rule."""

    def check(self, rows: list[Row], base_start: str, recent_start: str) -> dict | None:
        """`rows` = history up to the last day. Recent days start at `recent_start`;
        the baseline runs from `base_start` up to it."""


@dataclass(frozen=True)
class ZScoreRule(ABC):
    """Flags a daily metric that sits well above its own normal."""

    metric: ClassVar[str]
    z: float = 3.0
    min_ratio: float = 1.25
    critical_ratio: float | None = None

    @abstractmethod
    def value(self, day: list[Row]) -> float | None:
        """This metric for one day's rows, or None if the day has no value."""

    @abstractmethod
    def message(self, now: float, before: float, ratio: float) -> str:
        """The alert text."""

    def _daily_values(self, rows: list[Row]) -> dict[str, float]:
        by_day: dict[str, list[Row]] = {}
        for r in rows:
            by_day.setdefault(r.date, []).append(r)
        values = {d: self.value(day) for d, day in by_day.items()}
        return {d: v for d, v in values.items() if v is not None}

    def check(self, rows, base_start, recent_start):
        """The signal dict if the recent days are well above normal, else None."""
        values = self._daily_values(rows)
        factors = _weekday_factors(
            {d: v for d, v in values.items() if base_start <= d < recent_start}
        )
        adjusted = {
            d: v / (factors.get(date.fromisoformat(d).weekday()) or 1) for d, v in values.items()
        }
        typical = [v for d, v in adjusted.items() if base_start <= d < recent_start]
        recent = [v for d, v in adjusted.items() if d >= recent_start]
        if not typical or not recent:
            return None

        m = statistics.median(typical)
        sigma = max(MAD_TO_SIGMA * statistics.median(abs(v - m) for v in typical), MIN_SIGMA * m)
        now = statistics.median(recent)
        line = max(m + self.z * sigma, m * self.min_ratio)
        if not m or now < line:
            return None

        ratio = round(now / m, 2)
        severity = "critical" if self.critical_ratio and ratio >= self.critical_ratio else "warning"
        return {
            "metric": self.metric,
            "ratio": ratio,
            "severity": severity,
            "since": _run_start(adjusted, line),
            "message": self.message(now, m, ratio),
        }


def _run_start(adjusted: dict[str, float], line: float) -> str | None:
    """First day of the unbroken run over `line` that ends on the last day."""
    since = None
    for d in sorted(adjusted, reverse=True):
        if adjusted[d] < line:
            break
        since = d
    return since


def _weekday_factors(values: dict[str, float]) -> dict[int, float]:
    overall = statistics.median(values.values()) if values else 0
    if not overall:
        return {}
    by_weekday: dict[int, list[float]] = {}
    for d, v in values.items():
        by_weekday.setdefault(date.fromisoformat(d).weekday(), []).append(v)
    return {w: statistics.median(vs) / overall for w, vs in by_weekday.items()}


@dataclass(frozen=True)
class ErrorRate(ZScoreRule):
    """Errors as a share of requests."""

    metric: ClassVar[str] = "error_rate"
    min_ratio: float = 1.5
    critical_ratio: float | None = 3.0
    min_requests_per_day: int = 1000  # below this, a few errors swing the rate

    def value(self, day):
        requests = sum(r.requests for r in day)
        return 100 * sum(r.errors for r in day) / requests if requests else None

    def message(self, now, before, ratio):
        return f"Error rate {now:.2f}% vs {before:.2f}% before ({ratio:.1f}x)"

    def check(self, rows, base_start, recent_start):
        recent = [r for r in rows if r.date >= recent_start]
        if sum(r.requests for r in recent) < self.min_requests_per_day * len(
            {r.date for r in recent}
        ):
            return None
        return super().check(rows, base_start, recent_start)


@dataclass(frozen=True)
class Latency(ZScoreRule):
    """The daily p95 latency."""

    metric: ClassVar[str] = "p95_ms"
    critical_ratio: float | None = 2.0

    def value(self, day):
        # The median of the day's p95s: a true p95 can't be rebuilt from them.
        values = [r.p95_ms for r in day if r.p95_ms is not None]
        return statistics.median(values) if values else None

    def message(self, now, before, ratio):
        return f"p95 {now:.0f} ms vs {before:.0f} ms before ({ratio:.1f}x)"


@dataclass(frozen=True)
class Spend(ZScoreRule):
    """Total cost per day."""

    metric: ClassVar[str] = "cost"

    def value(self, day):
        return sum(r.cost_usd for r in day)

    def message(self, now, before, ratio):
        return f"Spend ${now:.0f}/day vs ${before:.0f}/day before ({ratio:.1f}x)"


DEFAULT_RULES: tuple[Rule, ...] = (ErrorRate(), Latency(), Spend())
