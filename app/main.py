"""FastAPI app: a small JSON API over the cleaned data, plus the static page."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import metrics
from .data import CleanResult, load_clean

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


def create_app(data: CleanResult | None = None) -> FastAPI:
    data = data or load_clean()  # cleaned once at startup; the file is small and static
    rows, notes = data.rows, data.notes
    services = sorted({r.service for r in rows})
    dates = sorted({r.date for r in rows})

    app = FastAPI(title="Service usage dashboard")

    def check_filters(service, start, end):
        if service and service not in services:
            raise HTTPException(404, f"Unknown service {service!r}. Known: {', '.join(services)}")
        if start and end and start > end:
            raise HTTPException(400, "start must be on or before end")

    @app.get("/api/meta")
    def meta():
        """What the filters can offer, and every fix applied to the raw data."""
        return {
            "services": services,
            "date_min": dates[0] if dates else None,
            "date_max": dates[-1] if dates else None,
            "row_count": len(rows),
            "data_notes": [n.to_dict() for n in notes],
        }

    @app.get("/api/usage")
    def usage(service: str | None = None, start: date | None = None, end: date | None = None,
              q: str | None = Query(None, description="Matches service or region, case-insensitive")):
        """The cleaned daily rows, filtered."""
        check_filters(service, start, end)
        return [r.to_dict() for r in metrics.filter_rows(rows, service, start, end, q)]

    @app.get("/api/dashboard")
    def dashboard(service: str | None = None, start: date | None = None, end: date | None = None,
                  q: str | None = None):
        """Headline numbers, per-service health and daily series for one filter selection."""
        check_filters(service, start, end)
        return metrics.dashboard(rows, service, start, end, q)

    @app.get("/")
    def index():
        return FileResponse(STATIC_DIR / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    return app


app = create_app()
