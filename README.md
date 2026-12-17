# Service health dashboard

A page for an operations lead with ten minutes: what is getting worse, how bad, where, and whether to trust the numbers.

## Run it

```
python run.py          # http://127.0.0.1:8000
python run.py test     # pytest
python run.py e2e      # browser test (installs Playwright and Chromium)
```

Needs Python 3.10+. The first run creates `.venv` and installs `requirements.txt`.

## What the page answers

1. **Is anything getting worse?** Alert banner at the top.
2. **How bad overall?** Three numbers: error rate and spend for the last 7 days (against the 21 days before), and requests for the selected range.
3. **Where?** Error and p95 charts, plus a table of services, worst first. The table shows last-7-day values; hover a cell for the whole-range figure.
4. **Can I trust it?** "Data notes" lists every fix made to the raw file.

Filters: service, search (service or region), date range. They are kept in the URL, so a view can be shared.

## Data issues and fixes

| Issue | Fix |
|---|---|
| Exact duplicate row (payments-api, Oct 12) | Dropped the copy |
| `Payments-API` row on Oct 19 carries web-gateway's numbers (588k requests, p95 46 ms) | Reassigned to web-gateway |
| `p95_ms` is null (media-resize Oct 5, auth-api Oct 15) | Kept the row; left out of latency stats; gap in the chart |
| Negative cost (search, Oct 9: -130.28; typical day about $121) | Treated as a sign error and flipped |
| Cost mixes ints and floats | Converted to float |

Reassignment rule: a conflicting row moves only if its traffic and region fit exactly one service that has no row that day. Lower-casing the name alone would give payments-api a fake 6x spike on Oct 19 and leave a hole for web-gateway.

## How "getting worse" is decided

Last 7 days vs the 21 days before, ending at the selected end date. It always uses the full history, so short date ranges still get alerts.

| Signal | Flag when | Critical when |
|---|---|---|
| Error rate | >= 1.5x and +0.1 pp | >= 3x |
| p95 | >= 1.3x | >= 2x |
| Spend per day | >= 1.25x | never |

"Since" is the earliest day from which every day is over the threshold.

On this data only **search** is flagged: errors 0.7% to 2.7%, p95 253 to 1102 ms, since Oct 21.

## API

| Endpoint | Example |
|---|---|
| `GET /api/meta` | services, date range, data notes |
| `GET /api/usage` | `?service=search&start=2026-10-20` (cleaned daily rows) |
| `GET /api/dashboard` | `?service=search&q=&start=&end=` (totals, trend, alerts, per-service, daily series) |

Errors: unknown service gives 404, start after end gives 400, a bad date gives 422.

## Tests

`pytest`, 24 tests:

- each cleaning rule on a tiny input
- the exact fix list for the real file
- traffic-weighted error rate
- alert detection, including "only search is flagged"
- API errors 404 / 400 / 422

One Playwright smoke test (`python run.py e2e`) loads the page, checks the search alert and table order, the service filter, and the From/To error. It is skipped by `python run.py test`.

## Decisions and caveats

- p95 is the median of the daily p95s. A true p95 can't be rebuilt from daily numbers.
- Error rate is traffic-weighted: total errors / total requests.
- Data is cleaned once at startup and held in memory.

## One thing I'd change

The thresholds are hand-picked for this dataset. With more history I'd learn a per-service baseline (a weekday-aware median and MAD), so quiet weekends don't hide or trigger alerts. I'd also store the cleaning notes so they can be acknowledged.

## Where I stopped

- Not done: layout not checked on phones, only one browser smoke test, no auth.

## How it was built

With an AI coding assistant (Claude Code), not Codex. I wrote the plan first, then the code, then checked it with tests and in a browser.
