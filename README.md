# outgetter

An MLB pitching-staff Monte Carlo simulation engine testing whether a positionless pool of 13 interchangeable multi-inning pitchers using short 15 to 22 pitch live outings can outperform, or match at lower variance and injury cost, a traditional 5-starter plus 8-reliever staff at equal payroll. The simulator uses real 2022 to 2026 regular-season schedules, pitch counts, and Injured List (IL) transactions cached locally as Parquet files so simulations, the viewer-friendly Streamlit dashboard, and the AI CLI/API run offline without hitting external APIs. Canonical project planning metadata is tracked externally through HowlProject under the `.howlproject` identifier `outgetter`.

## Architecture

```mermaid
flowchart LR
    API["MLB Stats API & pybaseball"] --> RAW["data/raw (JSON cache)"]
    RAW --> PQ["data/processed (Parquet)"]
    PQ --> COH["cohorts.py (Equal-payroll staffs)"]
    COH --> SIM["sim/engine.py, fatigue.py & audit.py"]
    SIM --> UI["app/dashboard.py (Tooltips, Glossary, Audit)"]
    SIM --> AI["outgetter-ai CLI & outgetter-api HTTP"]
    AI --> JRN["logs/run_journal.jsonl"]
```

| Module | Responsibility | Status |
| --- | --- | --- |
| `src/outgetter/data/mlb_api.py` | Cached fetcher for schedules, pitcher game logs, and IL transactions to Parquet | Implemented |
| `src/outgetter/data/statcast_enrichment.py` | Statcast expected stats, percentile ranks, and optional FanGraphs metrics by MLBAM ID | Implemented |
| `src/outgetter/data/statcast_calibration.py` | Stratified pitch-level Statcast calibration for TTO, platoons, and inning pitch counts | Implemented |
| `src/outgetter/data/salaries.py` | CSV + Unicode-normalized pitcher-only Spotrac contracts (`2022–2026`), market fallback, regular-season clamped & `t-1` lagged IL rates | Implemented |
| `src/outgetter/cohorts.py` | Cohort classifier, equal-payroll staff builders, talent-neutral counterfactual | Implemented |
| `src/outgetter/sim/fatigue.py` | Rolling 3-day / 5-day pitch-budget state machine with live side-session rules | Implemented |
| `src/outgetter/sim/engine.py` | 162-game CRN Monte Carlo loop (Negative Binomial runs, RE24 ghost runner, TTO, L/R platoons, IL draws, AAA call-ups, paired CIs) | Implemented |
| `src/outgetter/sim/audit.py` | Real 2022–2026 MLB calibration audit and multi-roster bootstrap robustness checks | Implemented |
| `src/outgetter/sim/sensitivity.py` | 2D Talent-Neutral CRN falsification sweeps (`budget_vs_tto`, `side_session_vs_stress`) | Implemented |
| `src/outgetter/glossary.py` | Shared plain-English glossary, widget/column tooltips, and chart explainers | Implemented |
| `src/outgetter/journal.py` | Structured stderr logging and append-only `logs/run_journal.jsonl` tracker | Implemented |
| `src/outgetter/ai_interface.py` | Versioned `outgetter-ai` CLI (`describe`, `summary`, `simulate`, `journal`, `serve`) | Implemented |
| `src/outgetter/api.py` | Zero-dependency loopback-only `outgetter-api` HTTP JSON server | Implemented |
| `src/outgetter/sim/run_baselines.py` | End-to-end cached pipeline runner (`outgetter-sim`) with audit, bootstrap, journal, and `--export-demo` | Implemented |
| `app/dashboard.py` | Plain-English Streamlit + Plotly dashboard with tooltips, glossary, audit tables, memo + AI JSON brief exports | Implemented |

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

# AI-friendly discovery, brief export, bounded simulation, and local HTTP API
.venv/bin/outgetter-ai describe --json
.venv/bin/outgetter-ai summary --season all --mode talent_neutral --json
.venv/bin/outgetter-ai simulate --season 2025 --budget-5d 85 --n-seasons 150 --json
.venv/bin/outgetter-api --host 127.0.0.1 --port 8765

# Rebuild full 2022–2026 caches, calibration audit, bootstrap, and demo bundle
.venv/bin/outgetter-sim --seasons 2022 2023 2024 2025 2026 --n-seasons 1000 --export-demo
```

## Documentation & AI Adoption

- [AGENTS.md](AGENTS.md) — concise quickstart and verification gates for AI coding agents.
- [docs/AI_ADOPTION.md](docs/AI_ADOPTION.md) — CLI/HTTP schemas, opinion guardrails, and security boundaries.
- [docs/JOURNAL.md](docs/JOURNAL.md) — chronological engineering and calibration journal (v1 → v3).

## Notes on Data Provenance

- Schedules, pitcher game logs, pitch counts, and IL transactions come from the official MLB Stats API (`statsapi.mlb.com/api/v1`) and are cached under gitignored `data/raw/` and `data/processed/`.
- Expected stats (`xERA`, `xwOBA`), percentile ranks, and stratified pitch-level calibration windows (May 1–4, Jul 1–4, Aug 15–18) come from Statcast via `pybaseball`; FanGraphs `xFIP`, `Stuff+`, and `gmLI` are used when available or supplied via `--fangraphs-csv`.
- Salary precedence is `--salary-csv` (matching `data/sample_salaries_schema.csv`) > public Spotrac pitcher-only contracts (`spotrac_public`, cached from `FishOfPitt116/MLBContracts` with NFKD diacritic and suffix normalization) > labeled deterministic market proxy (`estimated_market_model`).
- Prior-season (`t-1`) lagged cohort IL rates clamped to the regular season mitigate healthy-worker survivorship bias (`>= 15 GS` excluding April-injured starters); Talent-Neutral mode further equalizes base IL hazard while keeping the `1.35x` high-stress inning injury surcharge.
- A compact demo bundle lives in `data/demo/` so Streamlit Community Cloud (`app/dashboard.py`, `requirements.txt`, `.streamlit/config.toml`) renders immediately without fetching external APIs.

## Project Planning

Project milestones, tasks, and acceptance criteria are tracked externally via HowlProject (see `.howlproject` and `.ai-project.toml`) so source code and planning records remain cleanly separated.
