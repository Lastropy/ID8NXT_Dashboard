"""Data-cleaning rules, each tested on a tiny hand-made input, then on the real file."""

from app.ingest.cleaning import clean, load_clean

# pylint: disable=missing-function-docstring  # test names say what they check


# A builder with one argument per record field.
def rec(
    day, service, requests=1000, errors=10, p95=100, cost=10.0, region="r1"
):  # pylint: disable=too-many-arguments,too-many-positional-arguments
    return {
        "date": day,
        "service": service,
        "region": region,
        "requests": requests,
        "errors": errors,
        "p95_ms": p95,
        "cost_usd": cost,
    }


def kinds(result):
    return [n.kind for n in result.notes]


def test_exact_duplicates_are_dropped_once():
    result = clean([rec("2026-10-01", "a"), rec("2026-10-01", "a")])
    assert len(result.rows) == 1
    assert kinds(result) == ["duplicate"]


def test_service_names_are_normalised():
    result = clean([rec("2026-10-01", "a"), rec("2026-10-02", " A ")])
    assert {r.service for r in result.rows} == {"a"}
    assert "renamed" in kinds(result)


def test_negative_cost_is_flipped_and_noted():
    result = clean([rec("2026-10-01", "a", cost=-12.5)])
    assert result.rows[0].cost_usd == 12.5
    assert kinds(result) == ["negative_cost"]


def test_missing_p95_is_kept_as_none_not_zero():
    result = clean([rec("2026-10-01", "a", p95=None)])
    assert result.rows[0].p95_ms is None
    assert result.rows[0].requests == 1000  # the row still counts for traffic
    assert kinds(result) == ["missing_value"]


def test_mislabelled_row_moves_to_the_service_it_matches():
    # "big" normally has ~100k requests and is missing day 3. A row labelled "SMALL"
    # on day 3 has big's numbers, while "small" already has its own day-3 row.
    raw = []
    for d in ("01", "02", "03"):
        raw.append(rec(f"2026-10-{d}", "small", requests=1_000))
    for d in ("01", "02"):
        raw.append(rec(f"2026-10-{d}", "big", requests=100_000))
    raw.append(rec("2026-10-03", "SMALL", requests=98_000))

    result = clean(raw)
    day3 = {r.service: r.requests for r in result.rows if r.date == "2026-10-03"}
    assert day3 == {"small": 1_000, "big": 98_000}
    assert "reassigned" in kinds(result)
    assert "missing_day" not in kinds(result)


def test_conflicting_row_with_no_plausible_owner_is_dropped():
    raw = [
        rec("2026-10-01", "a", requests=1_000),
        rec("2026-10-02", "a", requests=1_000),
        rec("2026-10-02", "A", requests=900_000),
    ]
    result = clean(raw)
    assert [r.requests for r in result.rows] == [1_000, 1_000]
    assert "dropped" in kinds(result)


def test_unreadable_records_are_dropped_with_a_note():
    result = clean([rec("not-a-date", "a"), {"date": "2026-10-01", "service": "a"}])
    assert not result.rows
    assert kinds(result) == ["invalid", "invalid"]


def test_impossible_numbers_are_dropped_with_a_note():
    bad = [
        rec("2026-10-01", "a", requests=10, errors=11),
        rec("2026-10-02", "a", requests=-5, errors=0),
        rec("2026-10-03", "a", requests=float("nan")),
        rec("2026-10-04", "a", requests=10.5, errors=1),
    ]
    result = clean(bad)
    assert not result.rows
    assert kinds(result) == ["invalid"] * 4
    assert "more errors than requests" in result.notes[0].detail


def test_gaps_are_reported():
    result = clean([rec("2026-10-01", "a"), rec("2026-10-02", "a"), rec("2026-10-01", "b")])
    gaps = [(n.date, n.service) for n in result.notes if n.kind == "missing_day"]
    assert gaps == [("2026-10-02", "b")]


# --- the real file -------------------------------------------------------------------


def test_real_file_is_one_row_per_service_per_day():
    result = load_clean()
    services = {r.service for r in result.rows}
    dates = {r.date for r in result.rows}
    assert len(services) == 8 and len(dates) == 30
    assert len(result.rows) == 8 * 30
    assert len({(r.date, r.service) for r in result.rows}) == len(result.rows)
    assert all(r.cost_usd >= 0 for r in result.rows)


def test_real_file_fixes_are_the_ones_we_expect():
    result = load_clean()
    found = sorted((n.kind, n.date, n.service) for n in result.notes)
    assert found == [
        ("duplicate", "2026-10-12", "payments-api"),
        ("missing_value", "2026-10-05", "media-resize"),
        ("missing_value", "2026-10-15", "auth-api"),
        ("negative_cost", "2026-10-09", "search"),
        ("reassigned", "2026-10-19", "web-gateway"),
    ]
