# Plan

The plan written before coding. README has the result.

## Who it's for
An ops lead with ten minutes. The page answers, top to bottom:
1. Is anything getting worse? (alerts)
2. How bad overall? (error rate, spend, requests)
3. Where? (charts, services worst-first)
4. Can I trust it? (data notes)

## Steps
1. Profile the raw file; list its rough edges.
2. Clean it in code, noting every fix.
3. Metrics + "getting worse" detection (last 7 days vs 21 before).
4. FastAPI: `/api/meta`, `/api/usage`, `/api/dashboard`.
5. Tests for each cleaning rule, the metrics and the API.
6. One page, no build step: vanilla JS + SVG charts.
7. `python run.py` to run; `python run.py test` to test.
8. Check it in a browser.

## Decisions
- Stack: FastAPI + pytest; plain JS keeps the front end easy to read.
- Mislabelled `Payments-API` row → web-gateway, and shown to the user.
- Negative cost → sign flipped, and shown to the user.
- Missing p95 → left out of latency stats, never treated as 0.
- Alerts use full history, so short date ranges still get them.

## Round 2 (after review)
- **Last-7-day view:** KPIs and table show the last 7 days (whole range on hover). That is what an ops lead acts on.
- **Browser test:** it caught a real race bug, where a late response hid the From/To error. Fixed.
- **`UsageStore` seam:** the API reads data through an interface, so a database can replace the file. Tests use a fake store.
- **Pluggable, weekday-aware rules:** fixed thresholds missed quiet weekends and noisy services. Each rule now compares a service with its own normal, and adding a rule doesn't touch `assess()`.
- **pyproject + Render:** one place for dependencies, and a `render.yaml` for a live demo.

## Round 3 (audit)
- **Numbers agree:** the alert showed adjusted values, the table plain ones. Rules still decide on adjusted values; everything shown is plain.
- **Front-end audit:** keyboard-friendly service buttons, a wake-up note for the free server, a clear empty state, dated 7-day labels, chart code in its own module, a phone-width test.
- **Quality gates:** black, prettier and pylint run before every commit.
- **Tidy root:** docs moved to `docs/`; the app is live on Render.

## Round 4 (code and design review)
- **Review fixes:** impossible values are rejected, a silent service is critical, an empty store no longer errors, a half-built `.venv` repairs itself, and three front-end bugs are fixed.
- **Folders by responsibility:** `models.py`, `ingest/`, `health/`; `static/css`, `static/js`.
- **Triage-sheet design:** the page opens with a one-sentence verdict and that service's evidence. No card grid, colour only for status, one legible typeface, phone-friendly table.
