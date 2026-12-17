# Plan: service-usage dashboard

The brief is in `assignment.md`. The reader is an operations lead with ten minutes each
morning, so the page has to answer, in this order:
1. **Is anything getting worse?** An alert banner at the top.
2. **How bad is it overall?** 3 headline numbers.
3. **Where exactly?** Charts plus a per-service table, worst first.
4. **Can I trust these numbers?** "Data notes" listing every fix made to the raw file.

Stack: Python FastAPI + pytest, a vanilla HTML/CSS/JS page (no build step) and hand-drawn SVG charts.
One command: `python run.py` (creates `.venv`, installs deps, serves on :8000); `python run.py test` runs the tests.

## Data rough edges found (and decisions made)

| Issue | Fix | Visible to user? |
|---|---|---|
| Exact duplicate row: payments-api 2026-10-12 | drop the copy | Data notes |
| `Payments-API` row on 2026-10-19 has web-gateway's numbers (588k req, p95 46 ms); web-gateway has no row that day; payments-api already has its own row that day | reassign to web-gateway (rule: conflicting row whose traffic & region fit exactly one service missing that day) | Data notes |
| `p95_ms: null` (media-resize 10-05, auth-api 10-15) | keep the row, exclude from latency stats only | Data notes, gap in p95 chart |
| Negative cost -130.28 (search 10-09; median ≈ $121) | treat as sign error, flip | Data notes |
| Mixed int/float cost | normalise to float | no |

Real signal: **search** degrades from about Oct 21 (error rate ~0.6% → 3.6%, p95 ~250 → 1389 ms). It is the only service that should be flagged.

## Status

DONE (by the planner, do not rewrite; fix only if a test proves a bug):
- `app/data.py` cleaning, with a `Note` per change
- `app/metrics.py` filters, totals, `assess()` degradation detection (last 7 days vs the 21 before, using full history so short date ranges still get alerts), `dashboard()` payload
- `app/main.py` endpoints: `/api/meta`, `/api/usage`, `/api/dashboard`, `/` (+ `/static`)
- `run.py`, `requirements.txt`, `pytest.ini`
- `tests/test_data.py`, `tests/test_metrics.py`, `tests/test_api.py`
- `static/index.html`, `static/style.css`

TODO (implementer):
1. Run `python run.py test`. Fix any failures. If a test's expectation is wrong (not the code), say which and why in your report rather than silently loosening it.
2. Write `static/app.js` (spec below).
3. `.gitignore` (`.venv/`, `__pycache__/`, `.pytest_cache/`, `*.pyc`).
4. `README.md` (spec below).
5. Verify (spec below).

## `static/app.js` spec

Vanilla JS, no libraries. The element IDs and classes are already in `index.html` and `style.css`. Read both first and use their class names.

**Startup:** `GET /api/meta` →
- fill `#f-service` options;
- set `min`/`max` on both date inputs to date_min/date_max;
- give each service a fixed colour `var(--s{i+1})` by its index in `meta.services`. **Colour follows the service, never its rank or filter state.**
- render Data notes into `#notes ul` (one `<li>` per note: `<span class="kind">` with the kind made readable, e.g. "reassigned", then the date and service, then the detail), and set `#notes-count`, e.g. "5 fixes applied". Leave out `missing_day` notes if none remain (there are none in the real data after the fix).

**State and URL:** filter state = {service, q, start, end}. Keep it in the URL query string (`history.replaceState`) so a view can be shared or bookmarked, and read it on load.
- Changing select/date → refetch.
- Search input → refetch, debounced ~250 ms.
- Reset → clear all.
- If start > end, show the message in `#error` and don't fetch.

**Fetch:** `GET /api/dashboard?service=&q=&start=&end=` (omit empty params). On a non-2xx response show the `detail` in `#error`.

**Render from the response:**
- `#asof`: "Data through Oct 30, 2026 · showing Oct 1 – Oct 30 · N services". Use `filters.as_of` and `totals.days`.
- `#attention`: for each item in `attention`, one `.alert` with class `critical|warning`:
  - a `.badge` (`.dot` icon `!` for critical, `▲` for warning, plus the label "Critical"/"Warning"; never colour alone);
  - a `.title` with the service name and "getting worse since Oct 21" (the earliest `since` among its signals, if any);
  - a `<ul>` of signal messages;
  - a "Focus" button that sets the service filter.
  - If `attention` is empty, show one `.alert.ok` with "✓ No service is trending worse over the last 7 days."
- `#kpis`: 3 `.card.kpi` tiles. Values come from `totals` for the selected range; the delta line comes from `trend` (`trend.recent` vs `trend.baseline`):
  1. **Error rate**: `totals.error_rate_pct` as "0.52%"; delta "Last 7 days **X%** vs Y% before".
  2. **Spend**: `totals.cost_usd` as "$12,345"; delta "Last 7 days **$X/day** vs $Y/day before".
  3. **Requests**: compact, e.g. "18.4M"; delta "N errors". If `trend` is null (nothing matches), show "—".
- **Charts** `#chart-errors` (`error_rate_pct`) and `#chart-p95` (`p95_ms`): one function `lineChart(container, seriesByService, key, formatFn)`. SVG with viewBox about 560×240 and margins for the axes.
  - x = date, y = linear from 0 to max·1.1, 4–5 "nice" y ticks with gridlines (`.grid`), and x labels every ~7 days ("Oct 8").
  - One `<path class="line">` per service, `stroke` = its colour. **Break the line at null values** (missing p95) rather than drawing to 0.
  - Shade the last 7 days up to `as_of` with `<rect class="recent">` and a small "last 7 days" label (`.recent-label`).
  - Legend in the sibling `.legend` div: `<span style="color:var(--sN)"><i></i>name</span>`. Text in the legend uses the text colour; only the `<i>` swatch is coloured (CSS already does this via currentColor on i, so set the colour on `i` only and keep the text `var(--text-2)`).
  - Hover: an invisible full-size rect captures mousemove. Snap to the nearest date, draw a `.cross` vertical line and a `.dot` circle (r=4) per series, and show `#tooltip` near the cursor (position: fixed, clientX/Y + 12, flipped if it would overflow). The tooltip shows the date and one `.t-row` per service, sorted by value descending, formatted. Hide on mouseleave.
  - Hovering a legend item or table row: add class `dim` to the other lines (nice to have).
  - No data → `<div class="empty">No data for this selection</div>`.
- **Table** `#services tbody`: one row per item in `services` (already sorted worst first).
  - Columns: status badge (critical/warning/ok/unknown with icons `!` `▲` `✓` `?` and labels), a colour swatch with the service name, region, requests, error rate %, p95 ("— " if null), spend, and a change cell: `.change` text such as "errors **4.7×** · p95 **4.1×**" using ratios of `health.recent` to `health.baseline` (one decimal), or "steady" if both are within ±15%.
  - Clicking a row sets the service filter (clicking the selected service again clears it). The selected row gets class `selected`.

Number formatting: `Intl.NumberFormat('en-US')`, with dates parsed as UTC (`new Date(d + 'T00:00:00Z')`, `timeZone: 'UTC'`) so the day labels don't shift.

## `README.md` spec (the reviewer reads this; keep it tight)

Sections:
- **Run it**: `python run.py` → http://127.0.0.1:8000, then `python run.py test`. Needs Python 3.10+, and nothing else.
- **What the page answers**: the 4 questions above, one line each.
- **Data issues found and what I did**: the table above, plus the reassignment rule in one sentence and why (a naive lower-casing would give payments-api a fake 6× traffic spike on Oct 19 and leave web-gateway with a hole).
- **How "getting worse" is decided**: last 7 days vs the 21 days before, ending at the selected end date, using full history even for short ranges. The thresholds: error rate ≥1.5× and +0.1 pp; p95 ≥1.3×; spend ≥1.25×; critical at ≥3× errors or ≥2× p95. "Since" = the earliest day from which every day is over the threshold.
- **API**: the 3 endpoints with one example each.
- **Tests**: what is covered (each cleaning rule on a tiny input, the real file's exact fix list, weighted error rate, alert detection incl. "only search is flagged", API errors 404/400/422).
- **Decisions and caveats**: p95 is a median of the daily p95s (a true p95 isn't recoverable from daily aggregates); error rate is traffic-weighted; data cleaned once at startup, in memory.
- **One thing I'd change**: the thresholds are hand-picked for this dataset. With more history I'd learn a per-service baseline (e.g. a weekday-aware median ± MAD) so quiet weekends don't mask or trigger alerts, and I'd persist cleaning notes so they can be acknowledged.
- **Where I stopped / not done**: fill in honestly.
- **How it was built**: built with an AI coding assistant (Claude Code) rather than Codex. Plan written first, then implementation, then verified by tests and in a browser.

## Verification (do all of these and report the results)
1. `python run.py test`: all pass. Paste the summary line.
2. Start the server in the background (`python run.py`). Then curl `/api/meta`, `/api/dashboard`, `/api/dashboard?service=search`, `/api/dashboard?start=2026-10-28&end=2026-10-30`, `/api/dashboard?service=nope` (404) and `/api/dashboard?start=2026-10-20&end=2026-10-01` (400), and check that the responses make sense.
3. Check that `node --check static/app.js` passes.
4. **Stop the server you started** (only that process).
5. Do NOT git commit, push or create remote repos. That is the user's decision.
