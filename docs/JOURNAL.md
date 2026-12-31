# Engineering & Research Journal — `outgetter`

Chronological log of modeling milestones, calibration fixes, verified metrics, and known caveats across versions `v0.1` to `v0.4`. Local interactive runs append machine-readable entries (`outgetter.journal_entry/v1`) to gitignored `logs/run_journal.jsonl`.

## Entry 5 — v0.4.0: Shareable Mobile-First GitHub Pages Demo & Public Static AI JSON API (2026-12-30)
- **Static site builder (`src/outgetter/site_builder.py`, `outgetter-site`):** Compiles committed `data/demo/` artifacts into a compact static bundle (`data/site_bundle.json`), downloadable Markdown executive memo, OpenAPI 3.1.0 spec, and public read-only HTTPS JSON endpoints (`/api/v1/capabilities.json`, `brief.json`, `brief-empirical.json`, `review.json`, `teams.json`).
- **Mobile-first accessible frontend (`src/outgetter/web/*`):** 5-tab responsive layout (`Overview`, `Live Demo`, `30 MLB Teams`, `Audit & Glossary`, `AI & API`) with WCAG 2.1 AA light/dark themes, semantic landmarks, tap-friendly `?` tooltips, deep-linked URL sharing (`?team=DET&mode=...#teams`), Web Share API fallback, searchable 19-term glossary, Open Graph SVG preview card, and graceful offline fallback when Plotly CDN is unreachable.
- **In-browser paired Monte Carlo mini-simulator:** Deterministic client-side JavaScript engine (`Mulberry32`, Negative Binomial `vm=2.25`, rolling 3/5-day pitch budgets, live side-sessions, high-stress rest, paired Common Random Numbers) lets visitors adjust sliders and test presets directly on a phone or laptop with zero backend server.
- **GitHub Pages automation (`.github/workflows/pages.yml`):** SHA-pinned build and deploy workflow targeting `https://howlcipher.github.io/outgetter/`.

## Entry 4 — v0.3.0: Engine Speedup, 2021 Lag Seed, 30-Team Replay, Payroll Elasticity & Two-Way AI Loop (2026-12-30)

### Changes Implemented
- **Per-game availability caching (`src/outgetter/sim/engine.py`):** Added `_FastArmState.availability_with_load()` and cached `day_avail`/`day_rest` once per game instead of recomputing fatigue 6x per game, skipping trace counters when `capture_trace=False`. Pure 5-season simulation time dropped from `884.6s` to **`396.6s`** (**2.23x faster**), and interactive 25-season team replay runs in **`0.833s`**.
- **40-man depth calibration & 2021 lag seed (`engine.py`, `run_baselines.py`):** Updated default `replacement_fip` from `5.20` to **`4.65`** (grounded in measured 2022–2026 MLB beyond-top-13 FIP of `4.24–4.52`) and added `--lag-seed-season 2021` (`909` pitchers cached) so **all five seasons (`2022–2026`)** now use true `prior_season_lagged` IL rates.
- **30-team same-roster replay & payroll elasticity (`teams.py`, `audit.py`):** Added canonical 30-team MLB registry (`108`..`158`), `build_team_staff_suite` (exact same 13 players and payroll across all three strategies), `run_league_team_replay`, and `run_payroll_elasticity_sweep` (65%–150% payroll tiers).
- **Two-way AI loop & OpenAPI 3.1 (`ai_interface.py`, `api.py`, `journal.py`):** Added deterministic 5-check `outgetter.review/v1` scorecard (`outgetter-ai review` / `GET /api/v1/review`), `outgetter-ai teams` / `team` (`GET /api/v1/teams`, `POST /api/v1/team-simulate`), `GET /openapi.json`, and writable AI analyst opinions (`outgetter-ai note` / `POST /api/v1/journal` -> `event_type="ai_opinion"`).
- **4-tab Streamlit UX (`app/dashboard.py`, `glossary.py`):** Added Payroll Elasticity chart to Tab 1, dedicated **30-Team MLB Explorer** tab (30-club bar chart + 1-click live club simulation), Automated Evidence Scorecard, and separated **AI Analyst Opinions** vs. **Simulation Run Log** views.

### Measured v0.2.0 vs. v0.3.0 Metrics (`2022–2026`, `n=1,000` per season & strategy)

| Metric (5-Year Talent-Neutral Mean) | v0.2.0 (`rep_fip=5.20`, 2022 unlagged) | v0.3.0 (`rep_fip=4.65`, 2021 lag seed) | Real MLB 2022–2026 |
| --- | :---: | :---: | :---: |
| Control Runs Allowed / 162 | 762.81 | **742.81** | 693.9–747.7 |
| Control Pythag Wins | 76.86 | **78.81** | — |
| Treatment A Pythag Wins | 80.07 (+3.21) | **81.44 (+2.63)** | — |
| Treatment B Pythag Wins | 79.28 (+2.42) | **80.94 (+2.13)** | — |
| Control Extra Innings / 162 | 23.41 | **24.13** | 16.5–17.8 |
| Pure 5-Season Sim Time (5 × 6,000 trials) | 884.6s | **396.6s (2.23x faster)** | — |

### Automated Evidence Scorecard, 30-Team Replay & Payroll Elasticity Highlights
- **Evidence Scorecard (`outgetter.review/v1`):** **`SUPPORTED_CONDITIONALLY`** (**5 / 5 `PASS`**):
  - `mlb_realism_check`: `PASS` (max extra-inning diff `7.7/162`, mean abs Team RA diff `27.4`; `2025` Control TN is `725.4` vs. MLB `720.5`, `+4.9` runs).
  - `crn_statistical_significance`: `PASS` (`95% CI low = +2.50 W`, `P(A beats Control) = 71.2%`).
  - `bootstrap_sign_consistency`: `PASS` (TN positive on `100.0%` of 15 rosters; Empirical positive on `20.0%`).
  - `sensitivity_falsification_check`: `PASS` (`budget_vs_tto` spans `+0.96` to `+4.21 W`, monotonic).
  - `league_team_replay_breadth`: `PASS` (**29 of 30** real 2025 MLB rosters gain wins; mean **`+2.525 W`**, median **`+2.441 W`**).
- **2025 30-Team Same-Roster Extrema:** Top gainers: `PIT` (`+4.74 W`), `STL` (`+4.40 W`), `MIN` (`+4.38 W`), `CLE` (`+4.08 W`), `HOU` (`+4.01 W`). Only club favoring traditional roles: `PHI` (`−0.45 W`, `$129.1M` top-heavy rotation).
- **2025 Payroll Elasticity (65%–150% of median):** Talent-Neutral Treatment A beats Control across all 5 payroll tiers (`+1.57 W` at 65% to `+3.06 W` at 125%; `+2.06 W` at 150%), while Empirical cohorts remain negative across all 5 tiers (`−1.73` to `−8.46 W`).
- **Demo bundle size:** `data/demo/` is `152K` across 11 files (`calibration_audit`, `roster_bootstrap`, `payroll_elasticity`, `team_replay`, `sensitivity`, `daily_trace`, `outcomes_sample`, `summary`, `il_compare`, `salary_coverage`, `empirical_calibration`).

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
