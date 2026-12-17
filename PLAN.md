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
