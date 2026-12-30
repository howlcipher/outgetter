# outgetter

An MLB pitching-staff Monte Carlo simulation engine testing whether a positionless pool of 13 interchangeable multi-inning pitchers using short 15 to 22 pitch live outings can outperform, or match at lower variance and injury cost, a traditional 5-starter plus 8-reliever staff at equal payroll. The simulator uses real 2022 to 2026 regular-season schedules, pitch counts, and Injured List (IL) transactions cached locally as Parquet files so simulations and dashboards run offline without hitting external APIs. Canonical project planning metadata is tracked externally through HowlProject under the `.howlproject` identifier `outgetter`.

## Architecture

```mermaid
flowchart LR
    API["MLB Stats API & pybaseball"] --> RAW["data/raw (JSON cache)"]
    RAW --> PQ["data/processed (Parquet)"]
    PQ --> COH["cohorts.py (Equal-payroll staffs)"]
    COH --> SIM["sim/engine.py & sim/fatigue.py"]
    SIM --> UI["app/dashboard.py (Streamlit + Plotly)"]
```

| Module | Responsibility | Status |
| --- | --- | --- |
| `src/outgetter/data/mlb_api.py` | Cached fetcher for schedules, pitcher game logs, and IL transactions to Parquet | Implemented |
| `src/outgetter/data/statcast_enrichment.py` | Statcast expected stats, percentile ranks, and optional FanGraphs metrics by MLBAM ID | Implemented |
| `src/outgetter/data/salaries.py` | Cot's/Spotrac CSV ingestion (`data/sample_salaries_schema.csv`), market fallback, empirical IL rates | Implemented |
| `src/outgetter/cohorts.py` | Cohort classifier, equal-payroll staff builders, talent-neutral counterfactual | Implemented |
| `src/outgetter/sim/fatigue.py` | Rolling 3-day / 5-day pitch-budget state machine with live side-session rules | Implemented |
| `src/outgetter/sim/engine.py` | 162-game Monte Carlo loop with TTO penalties, Leverage Index, IL draws, and AAA call-ups | Implemented |
| `src/outgetter/sim/run_baselines.py` | End-to-end cached pipeline runner (`outgetter-sim`) across single or multiple seasons | Implemented |
| `app/dashboard.py` | Streamlit + Plotly Executive Brief, What-If Sandbox, and Methodology Audit | Implemented |

## Quickstart

```bash
uv venv --python 3.11 .venv
uv pip install --python .venv/bin/python -e ".[dev]"

# Run lint, formatting, and offline tests
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pytest -q

# Fetch and cache the 2025 MLB regular season locally (writes gitignored data/)
.venv/bin/outgetter-fetch --season 2025

# Run end-to-end enrichment + 1,000-season Monte Carlo baselines (2022 to 2026)
.venv/bin/outgetter-sim --seasons 2022 2023 2024 2025 2026 --n-seasons 1000

# Launch the offline Streamlit dashboard
.venv/bin/streamlit run app/dashboard.py
```

## Notes on Data Provenance

- Schedules, pitcher game logs, pitch counts, and IL transactions come from the official MLB Stats API (`statsapi.mlb.com/api/v1`) and are cached under gitignored `data/raw/` and `data/processed/`.
- Expected stats (`xERA`, `xwOBA`) and percentile ranks come from Statcast via `pybaseball`; FanGraphs `xFIP`, `Stuff+`, and `gmLI` are used when available or supplied via `--fangraphs-csv`, otherwise transparently derived with explicit provenance columns (`xfip_source`, `stuff_plus_source`, `gm_li_source`).
- Historical pitcher salaries can be supplied via `--salary-csv` matching `data/sample_salaries_schema.csv`; missing rows use a labeled deterministic market proxy (`salary_source = "estimated_market_model"`).
- Pythagorean Wins hold run-scoring constant at `league_runs_per_game * 162` to isolate pitching variance, while simulated game offense tracks in-game Leverage Index (`7th-9th`, `|diff| <= 2`).

## Project Planning

Project milestones, tasks, and acceptance criteria are tracked externally via HowlProject (see `.howlproject` and `.ai-project.toml`) so source code and planning records remain cleanly separated.
