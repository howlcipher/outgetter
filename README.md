# outgetter

An MLB pitching-staff Monte Carlo simulation engine testing whether a positionless pool of 13 interchangeable multi-inning pitchers using short 15 to 22 pitch live outings can outperform, or match at lower variance and injury cost, a traditional 5-starter plus 8-reliever staff at equal payroll. The simulator uses real 2021 to 2026 regular-season schedules, pitch counts, and Injured List (IL) transactions cached locally as Parquet files so simulations, the 4-tab viewer-friendly Streamlit dashboard, and the two-way AI CLI/API run offline without hitting external APIs. Canonical project planning metadata is tracked externally through HowlProject under the `.howlproject` identifier `outgetter`.

**Live Mobile-Friendly Demo (GitHub Pages):** <https://howlcipher.github.io/outgetter/> — explore 2022–2026 MLB data, run a live paired 162-game Monte Carlo mini-simulator directly in your browser, inspect all 30 MLB teams, read the searchable glossary, and fetch public read-only AI JSON endpoints (`/api/v1/review.json`, `/api/v1/brief.json`, `/api/v1/teams.json`, `/openapi.json`).

## Architecture

```mermaid
flowchart LR
    API["MLB Stats API & pybaseball"] --> RAW["data/raw (JSON cache)"]
    RAW --> PQ["data/processed (Parquet)"]
    PQ --> COH["cohorts.py & teams.py"]
    COH --> SIM["sim/engine.py, fatigue.py & audit.py"]
    SIM --> UI["app/dashboard.py (4-Tab Explorer + Scorecard)"]
    SIM --> AI["outgetter-ai CLI & outgetter-api (OpenAPI 3.1)"]
    AI --> JRN["logs/run_journal.jsonl (Runs & AI Opinions)"]
```

| Module | Responsibility | Status |
| --- | --- | --- |
| `src/outgetter/data/mlb_api.py` | Cached fetcher for schedules, pitcher game logs, and IL transactions to Parquet | Implemented |
| `src/outgetter/data/statcast_enrichment.py` | Statcast expected stats, percentile ranks, and optional FanGraphs metrics by MLBAM ID | Implemented |
| `src/outgetter/data/statcast_calibration.py` | Stratified pitch-level Statcast calibration for TTO, platoons, and inning pitch counts | Implemented |
| `src/outgetter/data/salaries.py` | CSV + Unicode-normalized pitcher-only Spotrac contracts (`2022–2026`), market fallback, regular-season clamped & `t-1` lagged IL rates | Implemented |
| `src/outgetter/cohorts.py` | Cohort classifier, equal-payroll staff builders, talent-neutral counterfactual | Implemented |
| `src/outgetter/teams.py` | Canonical 30-team MLB registry and same-roster counterfactual staff builder | Implemented |
| `src/outgetter/sim/fatigue.py` | Rolling 3-day / 5-day pitch-budget state machine with live side-session rules | Implemented |
| `src/outgetter/sim/engine.py` | Cached-availability 162-game CRN Monte Carlo loop (Negative Binomial runs, RE24 ghost runner, TTO, L/R platoons, IL draws, AAA depth `4.65` FIP, paired CIs) | Implemented |
| `src/outgetter/sim/audit.py` | Real 2022–2026 MLB calibration audit, multi-roster bootstrap, payroll elasticity sweep, and 30-team league replay | Implemented |
| `src/outgetter/sim/sensitivity.py` | 2D Talent-Neutral CRN falsification sweeps (`budget_vs_tto`, `side_session_vs_stress`) | Implemented |
| `src/outgetter/glossary.py` | Shared plain-English glossary, widget/column tooltips, and chart explainers | Implemented |
| `src/outgetter/journal.py` | Structured stderr logging and append-only `logs/run_journal.jsonl` (simulation runs + validated AI opinions) | Implemented |
| `src/outgetter/ai_interface.py` | Versioned `outgetter-ai` CLI (`describe`, `summary`, `review`, `teams`, `team`, `simulate`, `note`, `journal`, `serve`) | Implemented |
| `src/outgetter/api.py` | Zero-dependency loopback-only `outgetter-api` HTTP JSON server with OpenAPI 3.1.0 | Implemented |
| `src/outgetter/site_builder.py` | Static GitHub Pages generator (`outgetter-site`) with in-browser JS demo and public AI JSON endpoints | Implemented |
| `src/outgetter/sim/run_baselines.py` | End-to-end cached pipeline runner (`outgetter-sim`) with `--lag-seed-season`, audit, bootstrap, elasticity, 30-team replay, journal, and `--export-demo` | Implemented |
| `app/dashboard.py` | 4-tab Streamlit + Plotly dashboard (Executive Brief + Payroll Elasticity, Sandbox, 30-Team MLB Explorer, Audit/Glossary/AI Opinions) | Implemented |

## Quickstart

```bash
uv venv --python 3.11 .venv
uv pip install --python .venv/bin/python -e ".[dev]"

# Run lint, formatting, type checks, and offline tests
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/mypy src tests app
.venv/bin/pytest -q

# Launch immediately on the compact committed demo snapshot (data/demo/)
.venv/bin/streamlit run app/dashboard.py

# Build the shareable mobile-first GitHub Pages static site locally
.venv/bin/outgetter-site --data-dir data/demo --output-dir site

# AI-friendly discovery, scorecard review, 30-team replay, bounded simulation, opinion logging, and HTTP API
.venv/bin/outgetter-ai describe --json
.venv/bin/outgetter-ai review --season all --json
.venv/bin/outgetter-ai teams --season 2025 --json
.venv/bin/outgetter-ai team --team DET --season 2025 --n-seasons 150 --json
.venv/bin/outgetter-ai simulate --season 2025 --budget-5d 85 --n-seasons 150 --json
.venv/bin/outgetter-ai note --actor my-agent --verdict APPROVE_WITH_CAVEATS --summary "..." --json
.venv/bin/outgetter-api --host 127.0.0.1 --port 8765

# Rebuild full 2022–2026 baselines with 2021 lag seed, audit, bootstrap, elasticity, 30-team replay, and demo bundle
.venv/bin/outgetter-sim --lag-seed-season 2021 --seasons 2022 2023 2024 2025 2026 --n-seasons 1000 --export-demo
```

## Documentation & AI Adoption

- [AGENTS.md](AGENTS.md) — concise quickstart and verification gates for AI coding agents.
- [docs/AI_ADOPTION.md](docs/AI_ADOPTION.md) — CLI/HTTP/OpenAPI 3.1 schemas, opinion guardrails, and security boundaries.
- [docs/JOURNAL.md](docs/JOURNAL.md) — chronological engineering and calibration journal (`v0.1.0` → `v0.3.0`).

## Notes on Data Provenance

- Schedules, pitcher game logs, pitch counts, and IL transactions come from the official MLB Stats API (`statsapi.mlb.com/api/v1`) and are cached under gitignored `data/raw/` and `data/processed/`.
- Expected stats (`xERA`, `xwOBA`), percentile ranks, and stratified pitch-level calibration windows (May 1–4, Jul 1–4, Aug 15–18) come from Statcast via `pybaseball`; FanGraphs `xFIP`, `Stuff+`, and `gmLI` are used when available or supplied via `--fangraphs-csv`.
- Salary precedence is `--salary-csv` (matching `data/sample_salaries_schema.csv`) > public Spotrac pitcher-only contracts (`spotrac_public`, cached from `FishOfPitt116/MLBContracts` with NFKD diacritic and suffix normalization) > labeled deterministic market proxy (`estimated_market_model`).
- Prior-season (`t-1`) lagged cohort IL rates (including `--lag-seed-season 2021` for `2022`) clamped to the regular season mitigate healthy-worker survivorship bias (`>= 15 GS` excluding April-injured starters); Talent-Neutral mode further equalizes base IL hazard while keeping the `1.35x` high-stress inning injury surcharge.
- A compact demo bundle lives in `data/demo/` so Streamlit Community Cloud (`app/dashboard.py`, `requirements.txt`, `.streamlit/config.toml`) renders immediately without fetching external APIs.

## Project Planning

Project milestones, tasks, and acceptance criteria are tracked externally via HowlProject (see `.howlproject` and `.ai-project.toml`) so source code and planning records remain cleanly separated.

## Full-league 2025 season simulation report

Read the [full 30-team PDF study](https://howlcipher.github.io/outgetter/downloads/outgetter_2025_season_report.pdf)
and [aggregate simulation evidence](https://howlcipher.github.io/outgetter/downloads/outgetter_2025_season_evidence.json).
The study covers all 30 MLB clubs, five payroll levels in two talent modes, division breakdowns,
workload tradeoffs, exact replays and independent raw-trial paired arithmetic.
The [editable report](docs/reports/2025-league-season-study.md) and
[reproduction script](docs/reports/reproduce_league_study.py) are included.

From the Outgetter environment with the matching processed 2025 cache:

```bash
.venv/bin/python docs/reports/reproduce_league_study.py --output /tmp/study.json
.venv/bin/python docs/reports/render_league_study.py --evidence /tmp/study.json --pdf /tmp/study.pdf --markdown /tmp/study.md
```

The ten previously audited payroll cases are retained with input and source provenance.
The earlier reports and aggregate evidence remain in `docs/reports/` for historical comparison.

## Five-year Simulation vs. Reality report (2022–2026)

Read the [five-year Simulation vs. Reality PDF report](https://howlcipher.github.io/outgetter/downloads/outgetter_sim_vs_reality_2022_2026_report.pdf)
and [aggregate evidence JSON](https://howlcipher.github.io/outgetter/downloads/outgetter_sim_vs_reality_2022_2026_evidence.json).
The study evaluates Outgetter's same-roster Control simulator against actual MLB runs allowed,
pitching-only and own-offense team wins, extra innings, and pitching depth across all 150
club-seasons (30 clubs × 5 seasons, `prior_season_lagged` IL rates), then measures five-year
Out-Getter and Hybrid counterfactuals with independent raw-trial audits, HowlWriter checks, and
HowlProof `publication` + `research` verification. See the
[editable Markdown report](docs/reports/2022-2026-sim-vs-reality-study.md) and
[verification record](docs/reports/2022-2026-sim-vs-reality-verification.md).

```bash
.venv/bin/python docs/reports/reproduce_sim_vs_reality.py --output /tmp/svr.json
.venv/bin/python docs/reports/render_sim_vs_reality.py \
  --evidence /tmp/svr.json \
  --markdown /tmp/svr.md \
  --pdf /tmp/svr.pdf \
  --figures-dir /tmp/svr_figures \
  --howlwriter-python /path/to/howlwriter/.venv/bin/python
```
