# Design

## Design in brief

| Principle | Where it shows up |
|---|---|
| Dependency inversion and injection | `UsageStore` Protocol in `app/ingest/store.py`. Endpoints get it through FastAPI `Depends`. Tests inject a fake store. |
| Open/closed | `Rule` Protocol in `app/health/rules.py`. Add a rule and `assess()` doesn't change. A test passes a custom rule. |
| Single responsibility | Folders by responsibility, not by kind of code: `models.py` is the shared vocabulary, `ingest/` gets data in (cleaning, store), `health/` judges it (rules, metrics), `main.py` serves HTTP. On the page, `js/app.js` handles state and rendering, `js/chart.js` draws. |
| Pure core, I/O at the edges | Cleaning, rules and metrics are plain functions over rows. File reading is in `JsonFileStore`. HTTP is in `main.py`. |
| Checked automatically | pre-commit runs black, prettier and pylint (10/10) on every commit; 33 unit/API and 7 browser tests. |

**Not abstracted on purpose:** the cleaning steps are plain functions, not a plugin chain, and the front end is vanilla JS with no framework. This is an hour-sized task, and plain code is easier to read. The seams are where a second implementation is likely: the data source and the alert rules.

## How to extend

- **New data source:** write a class with `rows()` and `notes()` (see `UsageStore`) and pass it to `create_app()`. Touch `app/ingest/store.py`.
- **New alert:** add a `ZScoreRule` subclass (or any `Rule`) to `DEFAULT_RULES` in `app/health/rules.py`. For a new metric, add how to show it to `SHOWN` in `app/health/metrics.py`.
- **New endpoint:** add a route that takes `store: UsageStore = Depends(get_store)`. Touch `app/main.py`, and `app/health/metrics.py` if it needs a new calculation.

## At scale (tons of logs, tons of services)

```mermaid
flowchart LR
    A["Logs"] --> B["Ingest + validate<br/>quarantine bad rows"]
    B --> C["Rollups in a<br/>time-series DB"]
    C --> D["Scheduled health job<br/>rules"]
    D --> E["Health table"]
    C --> F["DB-backed UsageStore<br/>paginated, cached"]
    E --> F
    F --> G["API"]
    G --> H["Page<br/>worst-N, grouping,<br/>server-side search"]
```

The time-series DB could be ClickHouse or Timescale. The rules stay the same, but they run on a schedule and write results, instead of running on every request.

| What breaks | Fix |
|---|---|
| All data is loaded in memory at startup, and new data needs a restart | Query a DB through a `UsageStore` implementation; ingest continuously |
| Each request scans every row (services x rows) | Pre-aggregated rollups, plus a scheduled job that stores health per service |
| Cleaning heuristics at read time (like row reassignment) get ambiguous | Validate at ingest, quarantine bad rows with a reason, fix at the source |
| Payloads are unpaginated | Paginate and cap every list endpoint |
| The page can't show 1,000 services, and chart colours repeat after 8 | Worst-N view, grouping by team or tier, server-side search, drill-down |
| Global thresholds cause alert fatigue | Rank by impact, require a minimum volume, alert on SLO burn rate |
| Median of daily p95s is not a real p95 | Store mergeable sketches (such as t-digest) per rollup |
| One process, no cache, no auth | Several stateless workers, a cache in front, authentication |

## Deployment

Live at https://service-health-jq6q.onrender.com. `render.yaml` is a Render Blueprint for the free tier: it installs from `pyproject.toml` and starts the same FastAPI app. The first request after idle can take 30–60 s. The repo is linked by public URL (Render needs no GitHub access), so redeploys are manual.
