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
| `src/outgetter/data/statcast_calibration.py` | Stratified pitch-level Statcast calibration for TTO, platoons, and inning pitch counts | Implemented |
| `src/outgetter/data/salaries.py` | CSV + cached public Spotrac contracts (`2022–2026`), market fallback, same-season & `t-1` lagged IL rates | Implemented |
| `src/outgetter/cohorts.py` | Cohort classifier, equal-payroll staff builders, talent-neutral counterfactual | Implemented |
| `src/outgetter/sim/fatigue.py` | Rolling 3-day / 5-day pitch-budget state machine with live side-session rules | Implemented |
| `src/outgetter/sim/engine.py` | 162-game Monte Carlo loop (TTO, L/R platoons, extra innings, IL draws, AAA call-ups, daily trace) | Implemented |
| `src/outgetter/sim/sensitivity.py` | 2D Talent-Neutral falsification sweeps (`budget_vs_tto`, `side_session_vs_stress`) | Implemented |
| `src/outgetter/sim/run_baselines.py` | End-to-end cached pipeline runner (`outgetter-sim`) with `--export-demo` | Implemented |
| `app/dashboard.py` | Streamlit + Plotly Executive Brief (memo export + stress timeline), Heatmaps/Sandbox, Data Audit | Implemented |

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

# Or rebuild full 2022–2026 caches, Spotrac salaries, Statcast calibration, and baselines
.venv/bin/outgetter-sim --seasons 2022 2023 2024 2025 2026 --n-seasons 1000 --export-demo
```

## Notes on Data Provenance

- Schedules, pitcher game logs, pitch counts, and IL transactions come from the official MLB Stats API (`statsapi.mlb.com/api/v1`) and are cached under gitignored `data/raw/` and `data/processed/`.
- Expected stats (`xERA`, `xwOBA`), percentile ranks, and stratified pitch-level calibration windows (May 1–4, Jul 1–4, Aug 15–18) come from Statcast via `pybaseball`; FanGraphs `xFIP`, `Stuff+`, and `gmLI` are used when available or supplied via `--fangraphs-csv`.
- Salary precedence is `--salary-csv` (matching `data/sample_salaries_schema.csv`) > public Spotrac contracts (`spotrac_public`, cached from `FishOfPitt116/MLBContracts`) > labeled deterministic market proxy (`estimated_market_model`).
- Prior-season (`t-1`) lagged cohort IL rates mitigate healthy-worker survivorship bias (`>= 15 GS` excluding April-injured starters); Talent-Neutral mode further equalizes base IL hazard while keeping the `1.35x` high-stress inning injury surcharge.
- A compact demo bundle lives in `data/demo/` so Streamlit Community Cloud (`app/dashboard.py`, `requirements.txt`, `.streamlit/config.toml`) renders immediately without fetching external APIs.

## Project Planning

Project milestones, tasks, and acceptance criteria are tracked externally via HowlProject (see `.howlproject` and `.ai-project.toml`) so source code and planning records remain cleanly separated.
