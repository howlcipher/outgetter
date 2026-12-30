# Engineering & Research Journal — `outgetter`

Chronological log of modeling milestones, calibration fixes, verified metrics, and known caveats across versions `v0.1` to `v0.2`. Local interactive runs append machine-readable entries (`outgetter.journal_entry/v1`) to gitignored `logs/run_journal.jsonl`.

## Entry 3 — v0.2.0: Realism Calibration, Normal-Viewer UX, and AI Interface (2026-12-30)

### Changes Implemented
- **Fixed extra-inning RNG reuse bug (`src/outgetter/sim/engine.py`):** Replaced scalar Poisson offense grid + reused `rau_row[inn - 1]` extra-inning uniform with independent `offense_u_grid` draws so both teams receive independent inning scoring shocks in innings 10–14.
- **Overdispersed inning scoring & RE24 ghost runner (`engine.py`):** Added exact inverse-CDF Negative Binomial sampler (`run_dispersion_vm = 2.25`, matching real 2022–2026 MLB `score_var/mean` of `2.17–2.37`) and updated automatic-runner scaling from `1.45` to `2.15` (RE24 runner-on-2nd, 0 outs).
- **Common Random Numbers (CRN) & Multi-Roster Bootstrap (`engine.py`, `sensitivity.py`, `audit.py`):** Paired Control, Treatment A, and Treatment B on identical random seeds, added `compute_paired_comparison` (95% CI + `prob_treatment_wins`), added `compute_mlb_calibration_audit`, and added `run_roster_bootstrap` (15 random equal-payroll builds × 40 CRN seasons).
- **Spotrac & IL hygiene (`src/outgetter/data/salaries.py`):** Added Unicode NFKD diacritic and generational suffix normalization (rescuing accented/suffixed pitchers such as Cristopher Sánchez, Carlos Rodón, Edwin Díaz, Andrés Muñoz, Randy Rodríguez, and Lance McCullers Jr.), pitcher-only position filtering (excluding non-pitcher collisions while keeping `SP/SP2`), and regular-season IL date clamping (dropping pre-Opening-Day activations).
- **Normal-viewer UX & tooltips (`glossary.py`, `app/dashboard.py`):** Added plain-English *Start Here* guide, dynamic takeaway banner, `?` hover tooltips across widgets/metrics/table headers, chart reading guides, Baseball & Simulation Glossary, MLB Realism Audit table, Multi-Roster Bootstrap table, Run Journal view, and AI JSON Brief download.
- **AI adoption & traceability (`journal.py`, `ai_interface.py`, `api.py`, `AGENTS.md`, `docs/AI_ADOPTION.md`):** Added structured `stderr` logging, JSONL run journal (`logs/run_journal.jsonl`), versioned `outgetter-ai` CLI (`describe`, `summary`, `simulate`, `journal`, `serve`), and loopback-only `outgetter-api` HTTP JSON server (`127.0.0.1:8765`).

### Measured Before vs. After Calibration (`2022–2026`, `n=1,000` trials per season & strategy)

| Metric (5-Year Talent-Neutral Mean) | v0.1.0 (Poisson + RNG bug) | v0.2.0 (NegBin + RE24 + CRN) | Real MLB 2022–2026 |
| --- | :---: | :---: | :---: |
| Control Extra Innings / 162 | 79.8 | 23.4 | 16.5–17.8 |
| Control Runs Allowed / 162 | 803.4 | 762.8 | 693.9–747.7 |
| Control Pythag Wins | 73.00 | 76.86 | — |
| Treatment A Pythag Wins | 75.58 (+2.58) | 80.07 (+3.21) | — |
| Treatment B Pythag Wins | 75.00 (+2.00) | 79.28 (+2.42) | — |
| Treatment A AAA IP | 266.0 (−98.4 vs. Ctrl) | 201.2 (−98.2 vs. Ctrl) | 270.2–285.1 beyond top 13 |
| Treatment A Live Side-Sessions | 14.9 | 22.8 | — |
| Treatment A TTO3+ % | 0.00% (vs. 8.64%) | 0.00% (vs. 9.48%) | — |

### 2025 Paired CRN, Bootstrap & Falsification Highlights
- **2025 Talent-Neutral paired (`n=1,000`):** Treatment A − Control = **`+3.487 W`** (95% CI: `+3.167` to `+3.807`), `P(A beats Control) = 75.3%`, `−34.18 RA`, `−93.35 AAA IP`, `+53.68 IL days`, `−9.05 pp TTO3+`.
- **15-Roster Bootstrap (2025, 40 CRN seasons/roster):**
  - *Empirical Cohorts:* mean **`−3.093 W`** (range `−12.369` to `+1.935`), positive on **20.0%** of roster draws (`prob_mean = 0.292`).
  - *Talent-Neutral:* mean **`+3.204 W`** (range `+1.617` to `+4.846`), positive on **100.0%** of roster draws (`prob_mean = 0.822`).
- **2D Falsification Sweeps (2025 Talent-Neutral):**
  - `budget_vs_tto`: `+0.665 W` (`65p`, `TTO3+=1.00`) to `+5.289 W` (`105p`, `TTO3+=1.23`).
  - `side_session_vs_stress`: `+2.381 W` (`ss_cap=0`, `stress=32`) to `+4.031 W` (`ss_cap=26`, `stress=23`).
- **2025 Lagged IL (`t-1`) vs. Same-Season:** `traditional_starter` moves from `0.40` stints / `15.77` days per 100 IP to `0.62` stints / `33.43` days per 100 IP after regular-season clamping.
- **Public Spotrac pitcher-only coverage:** `2022: 680/871 (78.1%)`, `2023: 667/863 (77.3%)`, `2024: 656/855 (76.7%)`, `2025: 663/873 (75.9%)`, `2026: 438/868 (50.5%)`.

### Remaining Open Caveats
- **2022 Talent-Neutral Control RA gap (`+80.7` runs vs. MLB `693.9`):** Because `2022` has no cached `2021` prior-season cohort file, `2022` still uses `same_season` IL rates; `2025` (`+22.8` Empirical / `+23.2` TN) and `2026` (`+6.9` Empirical / `+7.2` TN) track real MLB closely.
- **Runtime optimization opportunity:** Exact pure-Python Negative Binomial inverse-CDF evaluation raised full 5-season `outgetter-sim` rebuild time to `1,249.86s` (~21 min). Caching offense draws in NumPy (`rng.negative_binomial`) and memoizing `(lam, vm)` PMFs is a clean future speedup while keeping single interactive `outgetter-ai simulate --n-seasons 25` runs fast (`2.16s`).
- **Demo bundle size:** `data/demo/` is `124K` across 9 files (offline-ready for Streamlit Community Cloud and read-only AI inspection).

## Entry 2 — v0.1.0 Enhancement Pass (2026-12-30)
- Added cached public Spotrac contracts (`FishOfPitt116/MLBContracts`), stratified 3×4-day Statcast pitch calibration (`49,405` pitches in 2025), prior-season (`t-1`) lagged IL rates, L/R platoon matching, 162-game AAA stress timeline, 2D falsification heatmaps, Markdown Executive Memo export, `data/demo/` (`100K`), `mypy` CI, and SHA-pinned Node-24 GitHub Actions.
- Flagged elevated `extra_innings_mean` (`79.8–87.8`) as the top calibration issue, resolved in Entry 3 above.

## Entry 1 — v0.1.0 Initial Scaffold & 2025 Pipeline (2026-12-30)
- Created `howlcipher/outgetter`, Python 3.11 environment, rolling pitch-budget fatigue state machine (`fatigue.py`), cached MLB Stats API pipeline (`mlb_api.py`, 2025 verified: `2,430` games, `20,870` appearances, `873` pitchers, `1,670` IL transactions), equal-payroll staff builders (`cohorts.py`), Monte Carlo loop (`engine.py`), and initial offline Streamlit dashboard (`app/dashboard.py`).
