"""Metrics and alert rules on small made-up series."""

from datetime import date, timedelta

from app.ingest.cleaning import load_clean
from app.models import Row
from app.health.metrics import SHOWN, assess, dashboard, error_rate, filter_rows, median_p95

# pylint: disable=missing-function-docstring  # test names say what they check


# A builder with one argument per row field.
def row(
    day, service="a", requests=1000, errors=10, p95=100.0, cost=10.0
):  # pylint: disable=too-many-arguments,too-many-positional-arguments
    return Row(day, service, "r1", requests, errors, p95, cost)


def series(days, service="a", **kw):
    start = date(2026, 10, 1)
    return [row((start + timedelta(days=i)).isoformat(), service, **kw) for i in range(days)]


def test_error_rate_is_weighted_by_traffic():
    # 1% of 100 requests and 0% of 9,900 requests is 0.01% overall, not the 0.5% average.
    rows = [row("2026-10-01", requests=100, errors=1), row("2026-10-02", requests=9_900, errors=0)]
    assert error_rate(rows) == 0.01


def test_error_rate_with_no_requests_is_none_not_a_crash():
    assert error_rate([]) is None


def test_median_p95_ignores_missing_days():
    rows = [row("2026-10-01", p95=100), row("2026-10-02", p95=None), row("2026-10-03", p95=300)]
    assert median_p95(rows) == 200


def test_filter_by_service_dates_and_search():
    rows = series(10, "auth") + series(10, "search")
    assert {r.service for r in filter_rows(rows, service="auth")} == {"auth"}
    assert len(filter_rows(rows, start=date(2026, 10, 9))) == 4
    assert {r.service for r in filter_rows(rows, q="SEA")} == {"search"}
    assert len(filter_rows(rows, q="r1")) == 20  # region match


def test_steady_service_is_ok():
    assert assess(series(28), date(2026, 10, 28))["status"] == "ok"


def test_rising_errors_are_flagged_with_start_date():
    rows = series(28)
    for r in rows[-4:]:  # last 4 days: 5x the errors
        r.errors = 50
    health = assess(rows, date(2026, 10, 28))
    assert health["status"] in ("warning", "critical")
    signal = next(s for s in health["signals"] if s["metric"] == "error_rate")
    assert signal["since"] == "2026-10-25"


def test_weekend_dip_is_not_a_spend_increase():
    rows = series(28)
    for r in rows:
        if date.fromisoformat(r.date).weekday() >= 5:  # Sat/Sun: half the traffic and spend
            r.requests, r.errors, r.cost_usd = 500, 5, 5.0
    assert assess(rows, date(2026, 10, 28))["status"] == "ok"


def test_weekend_dip_does_not_hide_when_a_rise_started():
    rows = series(28)
    for r in rows:
        weekend = date.fromisoformat(r.date).weekday() >= 5
        r.cost_usd = 5.0 if weekend else 10.0
        if r.date >= "2026-10-23":  # Friday: spend doubles, weekend dip included
            r.cost_usd *= 2
    signal = next(s for s in assess(rows, date(2026, 10, 28))["signals"] if s["metric"] == "cost")
    assert signal["since"] == "2026-10-23"


def test_custom_rule_is_used():
    class AlwaysFlag:  # pylint: disable=too-few-public-methods  # a rule is just `check`
        """Flags every service."""

        def check(self, _rows, _base_start, _recent_start):
            return {
                "metric": "error_rate",
                "severity": "warning",
                "since": None,
            }

    health = assess(series(28), date(2026, 10, 28), rules=[AlwaysFlag()])
    assert health["status"] == "warning"
    assert [s["metric"] for s in health["signals"]] == ["error_rate"]


def test_short_history_is_unknown_not_ok():
    assert assess(series(10), date(2026, 10, 10))["status"] == "unknown"


def test_real_data_flags_search_and_only_search():
    rows = load_clean().rows
    result = dashboard(rows, None, None, None, None)
    flagged = {a["service"]: a for a in result["attention"]}
    assert set(flagged) == {"search"}
    metrics = {s["metric"]: s for s in flagged["search"]["signals"]}
    assert metrics["error_rate"]["severity"] == "critical"
    assert metrics["p95_ms"]["since"] == "2026-10-21"
    # The service list puts the problem first.
    assert result["services"][0]["service"] == "search"


def test_service_that_stops_sending_data_is_critical():
    rows = [r for r in load_clean().rows if not (r.service == "ledger" and r.date >= "2026-10-24")]
    result = dashboard(rows, None, None, None, None)
    ledger = next(a for a in result["attention"] if a["service"] == "ledger")
    assert ledger["status"] == "critical"
    assert [s["metric"] for s in ledger["signals"]] == ["no_data"]
    assert ledger["signals"][0]["since"] == "2026-10-24"
    assert ledger["signals"][0]["message"] == "No data since Oct 24"
    assert "ledger" in {p["service"] for p in result["services"]}


def test_quiet_service_is_listed_with_zero_totals_in_a_range_with_no_rows():
    rows = [r for r in load_clean().rows if not (r.service == "ledger" and r.date >= "2026-10-24")]
    result = dashboard(rows, "ledger", date(2026, 10, 24), None, None)
    quiet = result["services"][0]
    assert quiet["service"] == "ledger" and quiet["requests"] == 0 and quiet["days"] == 0
    assert quiet["health"]["status"] == "critical"


def test_alert_numbers_match_the_table():
    result = dashboard(load_clean().rows, None, None, None, None)
    for item in result["attention"]:
        health = next(p["health"] for p in result["services"] if p["service"] == item["service"])
        for signal in item["signals"]:
            key = SHOWN[signal["metric"]][1]
            assert signal["ratio"] == round(health["recent"][key] / health["baseline"][key], 2)


def test_alert_uses_history_before_a_short_date_range():
    rows = load_clean().rows
    result = dashboard(rows, None, date(2026, 10, 28), date(2026, 10, 30), None)
    assert result["totals"]["days"] == 3
    assert {a["service"] for a in result["attention"]} == {"search"}
