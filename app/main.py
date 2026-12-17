"""FastAPI app: a small JSON API over the cleaned data, plus the static page."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import metrics
from .store import JsonFileStore, UsageStore

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


def get_store(request: Request) -> UsageStore:
    return request.app.state.store


def check_filters(rows, service, start, end):
    services = {r.service for r in rows}
    if service and service not in services:
        raise HTTPException(404, f"Unknown service {service!r}. Known: {', '.join(sorted(services))}")
    if start and end and start > end:
        raise HTTPException(400, "start must be on or before end")


def create_app(store: UsageStore | None = None) -> FastAPI:
    app = FastAPI(title="Service usage dashboard")
    app.state.store = store or JsonFileStore()

    @app.get("/api/meta")
    def meta(store: UsageStore = Depends(get_store)):
        """What the filters can offer, and every fix applied to the raw data."""
        rows = store.rows()
        dates = sorted({r.date for r in rows})
        return {
            "services": sorted({r.service for r in rows}),
            "date_min": dates[0] if dates else None,
            "date_max": dates[-1] if dates else None,
            "row_count": len(rows),
            "data_notes": [n.to_dict() for n in store.notes()],
        }

    @app.get("/api/usage")
    def usage(service: str | None = None, start: date | None = None, end: date | None = None,
              q: str | None = Query(None, description="Matches service or region, case-insensitive"),
              store: UsageStore = Depends(get_store)):
        """The cleaned daily rows, filtered."""
        rows = store.rows()
        check_filters(rows, service, start, end)
        return [r.to_dict() for r in metrics.filter_rows(rows, service, start, end, q)]

    @app.get("/api/dashboard")
    def dashboard(service: str | None = None, start: date | None = None, end: date | None = None,
                  q: str | None = None, store: UsageStore = Depends(get_store)):
        """Headline numbers, per-service health and daily series for one filter selection."""
        rows = store.rows()
        check_filters(rows, service, start, end)
        return metrics.dashboard(rows, service, start, end, q)

    @app.get("/")
    def index():
        return FileResponse(STATIC_DIR / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    return app


app = create_app()
