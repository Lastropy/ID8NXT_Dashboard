"""API responses, errors and a fake store."""

from fastapi.testclient import TestClient

from app.models import Note, Row
from app.main import app, create_app

# pylint: disable=missing-function-docstring  # test names say what they check

client = TestClient(app)


class FakeStore:
    """Three tiny days for one service."""

    def rows(self):
        return [Row(f"2026-10-0{d}", "tiny", "eu", 100, 1, 50.0, 2.0) for d in (1, 2, 3)]

    def notes(self):
        return [Note("missing_day", "2026-10-04", "tiny", "No data for this day.")]


class EmptyStore:
    """No data at all."""

    def rows(self):
        return []

    def notes(self):
        return []


def test_empty_store_gives_an_empty_dashboard_not_an_error():
    resp = TestClient(create_app(EmptyStore())).get("/api/dashboard")
    assert resp.status_code == 200
    body = resp.json()
    assert body["totals"]["requests"] == 0 and body["totals"]["days"] == 0
    assert body["trend"] is None and body["attention"] == [] and body["services"] == []
    assert body["daily"] == {} and body["filters"]["as_of"] is None


def test_api_reads_from_whatever_store_it_is_given():
    fake = TestClient(create_app(FakeStore()))
    meta = fake.get("/api/meta").json()
    assert meta["services"] == ["tiny"] and meta["row_count"] == 3
    assert meta["date_min"] == "2026-10-01" and meta["date_max"] == "2026-10-03"
    assert [n["kind"] for n in meta["data_notes"]] == ["missing_day"]
    assert list(fake.get("/api/dashboard").json()["daily"]) == ["tiny"]


def test_meta_lists_services_and_data_notes():
    body = client.get("/api/meta").json()
    assert len(body["services"]) == 8
    assert "Payments-API" not in body["services"]
    assert body["date_min"] == "2026-10-01" and body["date_max"] == "2026-10-30"
    assert any(n["kind"] == "reassigned" for n in body["data_notes"])


def test_usage_filters_by_service_and_date():
    rows = client.get(
        "/api/usage", params={"service": "ledger", "start": "2026-10-10", "end": "2026-10-12"}
    ).json()
    assert [r["date"] for r in rows] == ["2026-10-10", "2026-10-11", "2026-10-12"]
    assert {r["service"] for r in rows} == {"ledger"}


def test_dashboard_for_one_service():
    body = client.get("/api/dashboard", params={"service": "search"}).json()
    assert [s["service"] for s in body["services"]] == ["search"]
    assert list(body["daily"]) == ["search"]
    assert body["trend"]["status"] == "critical"


def test_bad_inputs_get_clear_errors():
    assert client.get("/api/dashboard", params={"service": "nope"}).status_code == 404
    assert (
        client.get(
            "/api/dashboard", params={"start": "2026-10-20", "end": "2026-10-01"}
        ).status_code
        == 400
    )
    assert client.get("/api/dashboard", params={"start": "yesterday"}).status_code == 422


def test_page_is_served():
    resp = client.get("/")
    assert resp.status_code == 200 and "<html" in resp.text.lower()
