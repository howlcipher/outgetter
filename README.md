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
| `src/outgetter/data/mlb_api.py` | Cached fetcher for schedules, pitcher game logs, and IL transactions to Parquet | Implemented (2025 validated) |
| `src/outgetter/sim/fatigue.py` | Rolling 3-day / 5-day pitch-budget state machine with live side-session rules | Implemented & unit tested |
| `src/outgetter/data/statcast_enrichment.py` | FanGraphs and Statcast enrichment joined on MLBAM IDs | Planned |
| `src/outgetter/data/salaries.py` | Salary CSV ingestion and empirical IL-days-per-100-IP rates | Planned |
| `src/outgetter/cohorts.py` | Cohort classifier, equal-payroll staff builders, talent-neutral counterfactual | Planned |
| `src/outgetter/sim/engine.py` | 162-game Monte Carlo loop with TTO penalties, Leverage Index, and IL call-ups | Planned |
| `app/dashboard.py` | Streamlit + Plotly Executive Brief, What-If Sandbox, and Methodology Audit | Planned |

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
```

## Project Planning

Project milestones, tasks, and acceptance criteria are tracked externally via HowlProject (see `.howlproject` and `.ai-project.toml`) so source code and planning records remain cleanly separated.
