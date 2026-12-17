# Service health dashboard

A page for an operations lead with ten minutes: what is getting worse, how bad, where, and whether to trust the numbers.

**Live demo:** https://service-health-jq6q.onrender.com (free tier: the first load after idle can take ~30–60 s)

## Run it

```
python run.py          # http://127.0.0.1:8000
python run.py test     # 33 unit and API tests (browser tests show as skipped)
python run.py e2e      # 7 browser tests (installs Playwright and Chromium)
```

Python 3.10+. The first run creates `.venv` and installs the dependencies from `pyproject.toml`.

Contributors: `pip install -e ".[dev]" && pre-commit install`. Every commit is then formatted (black, prettier) and linted (pylint).

```
app/
  main.py      the HTTP API (entry point)
  models.py    Row, Note, CleanResult
  ingest/      cleaning.py (fix the raw file), store.py (where data comes from)
  health/      rules.py (is it getting worse?), metrics.py (the numbers shown)
static/        index.html, css/style.css, js/ (app.js, chart.js, format.js)
tests/         unit and API tests; e2e/ has the browser tests
data/          the raw dataset
docs/          the brief, the plan, the design
```

## What the page answers

1. **Is anything getting worse?** The page opens with the answer as a sentence ("Search needs you."), then that service's evidence charts.
2. **How bad overall?** Error rate, spend and requests for the last 7 days, against the 21 days before.
3. **Where?** A table of services, worst first, and daily trends with the flagged services highlighted.
4. **Can I trust it?** "About the data" lists every fix made to the raw file.

Colour only ever means status (always with an icon and a word). The 7-day window shows its dates. Hover a table value for the whole range. Filters (service, search, dates) are kept in the URL, so a view can be shared.

## How it works

```mermaid
flowchart LR
    A["service-usage.json"] --> B["ingest/cleaning.py<br/>clean + notes"]
    B --> C["ingest/store.py<br/>UsageStore"]
    C --> D["health/<br/>rules + metrics"]
    D --> E["FastAPI<br/>/api/*"]
    E --> F["page<br/>static/js"]
```

## Data issues and fixes

| Issue | Fix |
|---|---|
| Exact duplicate row (payments-api, Oct 12) | Dropped the copy |
| `Payments-API` row on Oct 19 carries web-gateway's numbers (588k requests, p95 46 ms) | Reassigned to web-gateway |
| `p95_ms` is null (media-resize Oct 5, auth-api Oct 15) | Kept the row; left out of latency stats; gap in the chart |
| Negative cost (search, Oct 9: -130.28; typical day about $121) | Treated as a sign error and flipped |
| Cost mixes ints and floats | Converted to float |

A conflicting row moves only if its traffic and region fit exactly one service that has no row that day. Lower-casing the name alone would give payments-api a fake 6x spike on Oct 19 and leave a hole for web-gateway.

## How "getting worse" is decided

Each service is compared with its own normal: the last 7 days against the 21 days before. Rules live in `app/health/rules.py`.

- **Weekday adjustment.** Each day is divided by its weekday's typical level, so quiet weekends don't look like drops or spikes.
- **Per-service noise.** Normal is the baseline median. Noise is the median absolute deviation (MAD), scaled to a standard deviation.
- **Two tests.** Flag only if the recent median is at least `z` sigma above normal and at least `min_ratio` times normal.
- **Low traffic.** The error-rate rule skips services under 1,000 requests a day, where a few errors swing the rate.
- **Silence.** A service with history but no data in the last 7 days is critical ("No data since …"), not hidden.

| Rule | z | Flag at ratio | Critical at ratio |
|---|---|---|---|
| Error rate | 3 | 1.5x | 3x |
| p95 | 3 | 1.25x | 2x |
| Spend per day | 3 | 1.25x | never |

Rules decide on the adjusted values; the page shows the plain 7-day vs 21-day numbers, so the alert and the table agree. "Since" is the first day of the unbroken run over the line. Alerts always use the full history, so short date ranges still get them.

**Result on this data:** only **search** is flagged, critical.

- p95 worse since Oct 21: about 253 to 1,102 ms (4.4x).
- Error rate worse since Oct 23: about 0.68% to 2.69% (4.0x).

## API

| Endpoint | Example |
|---|---|
| `GET /api/meta` | services, date range, data notes |
| `GET /api/usage` | `?service=search&start=2026-10-20` (cleaned daily rows) |
| `GET /api/dashboard` | `?service=search&q=&start=&end=` (totals, alerts, per-service, daily series) |

Errors: unknown service gives 404, start after end gives 400, a bad date gives 422.

## Tests

- **33 unit and API tests** (`python run.py test`): each cleaning rule (including impossible values), the exact fix list for the real file, weighted error rate, the rules (only search is flagged, a silent service is critical, alert numbers match the table, a custom rule), API errors, and the API on a fake or empty store.
- **7 browser tests** (`python run.py e2e`): the verdict, alert and table agree, the service filter and its button, the From/To error, no matches, search keeps spaces while typing, and no sideways scroll on a phone. One of them caught a real race bug (a late response hid the error).

## Decisions and caveats

- p95 is the median of the daily p95s. A true p95 can't be rebuilt from daily numbers.
- Error rate is total errors over total requests, not an average of daily rates.
- Data is cleaned once at startup and held in memory. No auth, no caching. Fine for 8 services; [docs/DESIGN.md](docs/DESIGN.md) covers scale.

## One thing I'd change

Validate and roll up the data at ingest, instead of cleaning it at read time. Bad rows would be quarantined with a reason, and the API would read already-clean daily rollups. Today the cleaning heuristics (like the row reassignment) run on every start and get shaky if the data grows or changes shape.

More in [docs/DESIGN.md](docs/DESIGN.md): design principles, how to extend, and what changes at scale.

## Where I stopped

- Few browser tests; no visual regression tests.
- No auth.
- Render redeploys are manual (the repo is linked by public URL, so Render needs no GitHub access).

## How it was built

With Claude Code, not Codex as the brief asked. A plan first ([docs/PLAN.md](docs/PLAN.md)), then parallel implementation agents. Each step was reviewed, tested and committed. The commit history tells the story.
