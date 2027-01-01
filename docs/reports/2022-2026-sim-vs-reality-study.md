# Outgetter Five-Year Simulation vs. Reality Study (2022–2026)

**Scope:** 150 MLB club-seasons (30 clubs × 5 regular seasons, 12,148 games) | **Model:** Outgetter v0.4.0 | **Date:** January 1, 2027

## 1. Executive Summary

This study tests Outgetter's 162-game pitching-staff simulator directly against five full MLB regular seasons (2022–2026), then measures what happens across all 150 club-seasons when every club's real top-13 pitchers are redeployed into a flexible Out-Getter pool at identical roster payroll [1, 2].

### Key Benchmarks (Control Simulation vs. Observed MLB)

- **Runs Allowed correlation:** Simulated traditional Control staffs track real MLB team runs allowed with Pearson r = 0.809 (Spearman ρ = 0.731, R² = 0.654), mean bias +38.0 runs, MAE 54.9 runs, and RMSE 66.4 runs per team-season.
- **Team wins accuracy:** Holding offense at league average, pitching-only Pythagorean wins correlate at r = 0.791 (MAE 5.56 W) [3]. Pairing simulated Control runs allowed with each club's actual runs scored tracks observed MLB standings at r = 0.874 (bias -3.97 W, MAE 6.00 W).
- **Known systematic gap (extra innings):** Simulated Control averages 24.1 extra innings per 162 games versus 17.3 observed in MLB (bias +6.8 innings), because the inning-by-inning run model slightly over-generates tied games entering the 10th.
- **Depth innings alignment:** Simulated Control uses 246.1 emergency AAA innings per season versus 278.0 actual MLB innings thrown outside each club's top 13 arms (bias -31.9 IP, r = 0.036).

### Key Five-Year Counterfactual Findings

- **Out-Getter Pool (A, 13 flexible arms):** Averages +2.40 modeled wins over Control (median +2.30, range -0.05 to +6.68 W), gaining wins in 149/150 club-seasons (134/150 with 95% confidence intervals wholly above zero).
- **Hybrid Staff (B, 11 flexible + 2 closers):** Averages +1.84 modeled wins over Control (122/150 with 95% confidence intervals above zero).
- **Workload tradeoff:** Treatment A reduces emergency AAA innings in 144/150 club-seasons (mean -35.8 IP) while increasing modeled injured-list days in 149/150 club-seasons (mean +80.8 days). All results are modeled expectations, not observed standings or medical predictions.

## 2. Data, Study Design, and Audit Controls

All inputs come from cached MLB Stats API regular-season schedules, pitcher game logs, and Injured List transactions across 2022–2026 (plus 2021 as the lag seed so every season uses `prior_season_lagged` injury rates rather than same-season hindsight) [1, 5]. Pitchers outside the top 13 by innings pitched measure real-world organizational depth consumption.

### Simulation Parameters

- **Sample:** 12,148 completed MLB games across 30 clubs and 5 regular seasons (150 club-seasons; 2022–2026 modern 13-pitcher active-roster era) [6].
- **Paired trials:** `60` Common-Random-Numbers 162-game trials per club-season (`Control`, `Treatment A`, `Treatment B` share identical roster payroll and identical per-game RNG streams).
- **Workload rules:** Rolling 3-day cap `45` pitches, rolling 5-day cap `85` pitches, live side-session cap `22` pitches, replacement AAA FIP `4.65`, hybrid closer count `2`.
- **Reproducibility & raw-trial audit:** Independent Python `statistics` recomputation verified all 300 paired comparisons (150 club-seasons, max tolerance `0.0001`). Stratified exact-seed replays matched 15/15 digests identically; alternate-seed checks shifted 3/15 confidence-interval classifications.

<!-- pagebreak -->

## 3. Simulation vs. Reality: Accuracy and Systematic Gaps

Evaluating Control against actual MLB outcomes isolates how faithfully Outgetter's underlying FIP-driven pitching model reproduces real baseball before considering any counterfactual strategy [3, 4].

![Figure 1: Runs Allowed Control Simulation vs. MLB Reality](figures/sim_vs_reality_2022_2026/fig1_sim_vs_reality_ra.png)

### Overall Error Summary (150 Club-Seasons)

| Benchmark | Actual Mean | Sim Mean | Bias (Sim−Act) | MAE | RMSE | Pearson r |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Team Runs Allowed | 719.8 | 757.9 | +38.0 | 54.9 | 66.4 | 0.809 |
| Pitching-Only Pythag W | 81.50 | 77.46 | -4.04 | 5.56 | 6.85 | 0.791 |
| Own-RS Wins vs. Actual W | 80.99 | 77.02 | -3.97 | 6.00 | 7.40 | 0.874 |
| Own-RS Wins vs. Own Pythag | 81.15 | 77.02 | -4.13 | 5.55 | 6.82 | 0.919 |
| Extra Innings / 162 | 17.3 | 24.1 | +6.8 | 7.4 | 8.4 | 0.226 |
| Depth IP vs. AAA IP | 278.0 | 246.1 | -31.9 | 67.3 | 85.0 | 0.036 |

![Figure 2: Team Wins Control Simulation vs. MLB Results](figures/sim_vs_reality_2022_2026/fig2_sim_vs_reality_wins.png)

### Season-by-Season Reality vs. Control Calibration

| Year | Lg RPG | Act RA | Sim RA | Bias | MAE | r (RA) | PW MAE | Extra (A/S) | Depth IP (A/S) |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: | :---: |
| 2022 | 4.283 | 693.9 | 737.3 | +43.4 | 57.9 | 0.846 | 6.17 | 17.6 / 25.1 | 270.2 / 303.5 |
| 2023 | 4.616 | 747.7 | 787.7 | +40.0 | 53.4 | 0.833 | 5.20 | 16.5 / 23.3 | 285.1 / 241.1 |
| 2024 | 4.393 | 711.4 | 749.6 | +38.2 | 55.2 | 0.662 | 5.63 | 17.8 / 24.3 | 276.6 / 238.1 |
| 2025 | 4.447 | 720.5 | 755.7 | +35.2 | 58.5 | 0.810 | 5.83 | 17.6 / 23.9 | 283.4 / 229.6 |
| 2026 | 4.481 | 725.6 | 759.0 | +33.4 | 49.5 | 0.839 | 4.97 | 16.8 / 24.0 | 274.9 / 218.1 |

![Figure 3: Season-by-Season Reality vs. Control vs. Out-Getter Pool](figures/sim_vs_reality_2022_2026/fig3_yearly_calibration.png)

### Largest Runs-Allowed Residuals (Why Reality Diverges)

Because Outgetter uses Fielding Independent Pitching (FIP) and modeled fatigue instead of team defense, BABIP sequencing, ballpark factors, or mid-season trades, clubs with extreme defense, Rockies altitude effects, or severe injury luck produce the largest residuals.

| Club-Season (Sim > Actual) | Act RA | Sim RA | Diff | Mean FIP | Depth / AAA IP |
| --- | ---: | ---: | ---: | ---: | :---: |
| 2022 LAD | 513 | 678.1 | +165.2 | 3.40 | 319 / 273 |
| 2024 CLE | 621 | 773.2 | +152.2 | 3.99 | 273 / 245 |
| 2022 HOU | 518 | 660.0 | +142.0 | 3.34 | 128 / 265 |
| 2026 LAD | 600 | 736.7 | +136.7 | 3.56 | 290 / 185 |
| 2023 MIL | 647 | 775.1 | +128.1 | 4.20 | 210 / 224 |

| Club-Season (Sim < Actual) | Act RA | Sim RA | Diff | Mean FIP | Depth / AAA IP |
| --- | ---: | ---: | ---: | ---: | :---: |
| 2025 COL | 1021 | 872.1 | -148.9 | 4.79 | 344 / 247 |
| 2026 ATH | 937 | 838.3 | -98.7 | 4.58 | 334 / 231 |
| 2025 WSH | 899 | 812.9 | -86.1 | 4.41 | 267 / 252 |
| 2026 COL | 944 | 859.1 | -84.8 | 4.64 | 302 / 250 |
| 2024 COL | 929 | 854.1 | -74.8 | 4.64 | 264 / 244 |

<!-- pagebreak -->

## 4. Five-Year Counterfactual: Out-Getter Pool Across MLB

Every club-season below holds the 13 pitchers and total roster payroll strictly identical across Control, Treatment A, and Treatment B. Differences therefore reflect simulated deployment rules alone, not talent swaps.

### Yearly Counterfactual Summary (30 Clubs per Year)

| Year | A ΔW Mean | B ΔW Mean | A > 0 | A 95% CI > 0 | A ΔRA | A ΔAAA IP | A ΔIL Days |
| ---: | ---: | ---: | :---: | :---: | ---: | ---: | ---: |
| 2022 | +2.33 | +1.65 | 30/30 | 27/30 | -22.8 | -26.6 | +88.9 |
| 2023 | +2.17 | +1.77 | 30/30 | 27/30 | -23.1 | -25.2 | +84.4 |
| 2024 | +2.44 | +1.84 | 29/30 | 27/30 | -24.4 | -46.3 | +74.9 |
| 2025 | +2.66 | +2.03 | 30/30 | 27/30 | -26.6 | -48.7 | +74.1 |
| 2026 | +2.40 | +1.92 | 30/30 | 26/30 | -24.0 | -32.2 | +81.5 |

### Counterfactual by Pitching Payroll Quartile (150 Club-Seasons)

| Quartile | Staff Cost Range | n | RA Bias | RA MAE | A ΔW | B ΔW | A CI > 0 |
| --- | :---: | ---: | ---: | ---: | ---: | ---: | :---: |
| Q1 | $14.1M–$41.0M | 38 | +31.0 | 53.3 | +2.50 | +1.86 | 35/38 |
| Q2 | $41.5M–$57.7M | 37 | +16.4 | 53.2 | +2.42 | +2.06 | 34/37 |
| Q3 | $59.1M–$83.8M | 38 | +46.1 | 53.9 | +2.33 | +1.81 | 36/38 |
| Q4 | $84.8M–$151.4M | 37 | +58.5 | 59.2 | +2.35 | +1.64 | 29/37 |

![Figure 4: 30-Franchise 5-Year Mean Out-Getter Effect](figures/sim_vs_reality_2022_2026/fig4_franchise_5yr_deltas.png)

![Figure 5: Depth-vs-Injury Tradeoff and Selection Bias](figures/sim_vs_reality_2022_2026/fig5_workload_and_selection_bias.png)

<!-- pagebreak -->

### Selection Bias Check (1,000-Trial League-Wide Baseline)

Comparing the five-year 1,000-trial league-wide baseline confirms why talent-neutral or same-roster framing is necessary. In historical MLB rosters, the best pitchers are assigned starter roles while lower-FIP arms rarely sit in swingman cohorts:

| Baseline Mode | Control W (FIP) | Out-Getter A W (FIP) | Hybrid B W (FIP) |
| --- | :---: | :---: | :---: |
| Equal Talent (pure strategy) | 78.81 (3.94) | 81.44 (3.94) | 80.94 (3.94) |
| Empirical Cohorts (real MLB) | 78.81 (3.94) | 73.62 (4.50) | 72.92 (4.45) |

### All 30 MLB Franchises (Five-Year Means, 2022–2026)

| Abbr | Franchise | Avg Cost | Act RA | Sim RA | Error | A ΔW Mean (Min to Max) | + Yrs |
| --- | --- | ---: | ---: | ---: | ---: | :---: | :---: |
| LAD | Los Angeles Dodgers | $94.3M | 636.2 | 736.0 | +99.8 | +3.74 (+1.89 to +6.68) | 5/5 |
| CLE | Cleveland Guardians | $27.6M | 653.6 | 733.4 | +79.8 | +3.40 (+2.00 to +4.74) | 5/5 |
| PIT | Pittsburgh Pirates | $34.9M | 746.0 | 756.2 | +10.2 | +2.99 (+1.48 to +5.06) | 5/5 |
| BOS | Boston Red Sox | $75.4M | 719.4 | 743.5 | +24.1 | +2.94 (+1.93 to +4.15) | 5/5 |
| MIL | Milwaukee Brewers | $43.3M | 645.6 | 737.7 | +92.1 | +2.90 (+2.03 to +4.46) | 5/5 |
| SD | San Diego Padres | $74.8M | 655.8 | 740.2 | +84.4 | +2.88 (+1.75 to +4.84) | 5/5 |
| NYM | New York Mets | $109.8M | 695.6 | 741.7 | +46.1 | +2.86 (+0.88 to +4.55) | 5/5 |
| BAL | Baltimore Orioles | $45.2M | 718.4 | 754.4 | +36.0 | +2.67 (+2.10 to +3.19) | 5/5 |
| STL | St. Louis Cardinals | $66.9M | 737.6 | 756.7 | +19.1 | +2.65 (+1.09 to +4.17) | 5/5 |
| MIA | Miami Marlins | $32.7M | 750.0 | 759.9 | +9.9 | +2.62 (+1.00 to +5.68) | 5/5 |
| COL | Colorado Rockies | $46.1M | 944.8 | 863.9 | -80.9 | +2.61 (+1.85 to +3.90) | 5/5 |
| TB | Tampa Bay Rays | $36.1M | 655.0 | 735.5 | +80.5 | +2.52 (+1.38 to +3.95) | 5/5 |
| MIN | Minnesota Twins | $46.3M | 729.6 | 749.4 | +19.8 | +2.50 (+0.63 to +4.04) | 5/5 |
| ATH | Athletics | $31.4M | 842.4 | 812.0 | -30.4 | +2.44 (+1.13 to +4.94) | 5/5 |
| TEX | Texas Rangers | $81.3M | 704.2 | 749.8 | +45.6 | +2.40 (+0.67 to +3.84) | 5/5 |
| CWS | Chicago White Sox | $53.0M | 766.6 | 780.5 | +13.9 | +2.37 (+0.96 to +3.74) | 5/5 |
| HOU | Houston Astros | $82.2M | 659.2 | 753.8 | +94.6 | +2.31 (+1.65 to +3.14) | 5/5 |
| AZ | Arizona Diamondbacks | $79.4M | 760.8 | 778.2 | +17.4 | +2.29 (+1.00 to +3.52) | 5/5 |
| WSH | Washington Nationals | $42.0M | 835.6 | 822.9 | -12.7 | +2.22 (+0.85 to +3.12) | 5/5 |
| NYY | New York Yankees | $99.1M | 643.8 | 732.4 | +88.6 | +2.18 (+0.65 to +3.32) | 5/5 |
| ATL | Atlanta Braves | $83.5M | 658.4 | 705.4 | +47.0 | +2.13 (+1.19 to +2.72) | 5/5 |
| CHC | Chicago Cubs | $72.0M | 695.0 | 768.1 | +73.1 | +2.09 (+1.06 to +3.47) | 5/5 |
| SEA | Seattle Mariners | $46.7M | 661.0 | 722.9 | +61.9 | +2.04 (-0.05 to +4.07) | 4/5 |
| SF | San Francisco Giants | $76.3M | 711.8 | 724.8 | +13.0 | +1.97 (+0.03 to +3.05) | 5/5 |
| TOR | Toronto Blue Jays | $103.6M | 701.6 | 757.8 | +56.2 | +1.93 (+0.33 to +4.20) | 5/5 |
| KC | Kansas City Royals | $50.5M | 752.0 | 786.4 | +34.4 | +1.89 (+0.44 to +3.33) | 5/5 |
| CIN | Cincinnati Reds | $44.2M | 767.4 | 788.5 | +21.1 | +1.79 (+0.66 to +2.54) | 5/5 |
| PHI | Philadelphia Phillies | $103.1M | 683.4 | 712.6 | +29.2 | +1.73 (+0.59 to +3.49) | 5/5 |
| LAA | Los Angeles Angels | $61.9M | 776.6 | 789.7 | +13.1 | +1.60 (+0.70 to +2.60) | 5/5 |
| DET | Detroit Tigers | $60.2M | 687.6 | 741.8 | +54.2 | +1.36 (+0.37 to +2.74) | 5/5 |

## 5. Independent Verification (HowlWriter and HowlProof)

Automated tooling checked prose cleanliness, numeric consistency, package integrity, and scoped research claims. Verification establishes what the recorded files support; it does not certify real-world clinical safety or future MLB standings.

- **Style and leakage check:** `2` errors and `1` warnings on reader-facing prose (`HowlWriter` linter).
- **Numeric evidence check:** Audited `668` detected figures against the generated plain-text evidence sheet (`388` advisory heuristic flags; year labels, bracketed citations, and rounded aggregates reviewed separately).
- **Publication package verification:** Final frozen bundle (PDF, Markdown, evidence JSON, 5 figures, and scripts) evaluated via the `publication` profile (`PROVEN` when layout and SHA-256 manifest match; exact run ID and digests recorded in `docs/reports/2022-2026-sim-vs-reality-verification.md`).
- **Claim bundle verification (`hp-20270101-181932-4797fc691183`):** Evaluated `7` claims plus bundle integrity (`6/8` checks verified, `0` refuted, `1` inconclusive hypothesis, `1` value judgment requiring external validation). Overall verdict: **`INSUFFICIENT_EVIDENCE`** (reflects honest refusal to certify forward-looking MLB adoption hypotheses or value judgments).

## 6. Limitations, Practical Guidance, and References

### Model Limitations

- FIP vs. run prevention: Defense, ballpark factors (notably Coors Field), framing, and sequencing variance are omitted from FIP-based run generation [4].
- Extra-innings over-prediction: The simulated Control averages roughly seven extra innings more per 162 games than MLB reality, warranting a future recalibration of late-game tie-state run scoring.
- Injury mechanism limits: MLB's 2024 injury report highlights velocity, effort, and biomechanical contributors beyond rolling pitch counts [8]. Higher modeled IL days under Treatment A reflect increased per-arm appearance frequency in this simulator rather than a proven biological hazard.
- Times-through-the-order nuance: Brill, Deshpande, and Wyner (2023) found limited evidence for sharp cliff-edge discontinuities after adjustment [7]; teams should test smoother fatigue curves on holdout seasons.
- Salary proxies and offense invariance: Public Spotrac contracts cover most arms while remaining pitchers use deterministic market proxies. Pythagorean wins hold offense constant unless paired explicitly with actual club runs scored [3].

### Practical Recommendation

Treat these five-year results as a strong case for controlled, starter-caliber piloting rather than immediate full-roster conversion. Any front-office trial should recruit comparable-skill arms, monitor velocity/recovery markers with medical staff, predefine pause triggers for injury signals, and track true run prevention (including defense and BABIP) alongside emergency minor-league innings.

### Reproducibility

```bash
python docs/reports/reproduce_sim_vs_reality.py --output outgetter_sim_vs_reality_2022_2026_evidence.json
python docs/reports/render_sim_vs_reality.py --evidence outgetter_sim_vs_reality_2022_2026_evidence.json --markdown docs/reports/2022-2026-sim-vs-reality-study.md --pdf src/outgetter/web/outgetter_sim_vs_reality_2022_2026_report.pdf --figures-dir docs/reports/figures/sim_vs_reality_2022_2026
```

## References

[1] Outgetter source repository (`d3146d45c573`). https://github.com/howlcipher/outgetter/tree/d3146d45c5733935ea4893736d4643391cf36090

[2] Major League Baseball. Regular-season standings (2022–2026). https://www.mlb.com/standings

[3] Major League Baseball. Pythagorean winning percentage glossary. https://www.mlb.com/glossary/advanced-stats/pythagorean-winning-percentage

[4] Major League Baseball. Fielding Independent Pitching (FIP) glossary. https://www.mlb.com/glossary/advanced-stats/fielding-independent-pitching

[5] Major League Baseball / Baseball Savant. Statcast search. https://baseballsavant.mlb.com/en/statcast_search

[6] Major League Baseball. 26-man active roster rules (13-pitcher limit). https://www.mlb.com/glossary/transactions/26-man-roster

[7] Brill, R. S., Deshpande, S. K., & Wyner, A. J. (2023). A Bayesian analysis of the time through the order penalty in baseball. arXiv preprint. https://arxiv.org/abs/2210.06724

[8] Major League Baseball (2024). Report on injuries to pitchers. https://www.mlb.com/news/mlb-releases-report-on-pitcher-injuries-2024
