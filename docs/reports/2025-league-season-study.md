# Can flexible pitchers win more games?

2025 full-league payroll and deployment study

AI-assisted research for Outgetter | January 1, 2027 (revised edition)

## Executive summary

Across all 30 clubs, the all-flexible staff (A) averaged +2.55 modeled wins relative to a traditional staff. Results ranged from Philadelphia Phillies (-0.50) to St. Louis Cardinals (+4.81). 29 clubs had a primary 95% interval wholly above zero; 28 did so at both seeds. The hybrid staff (B) averaged +1.98. A reduced emergency minor-league innings for 30 clubs and increased modeled injured-list days for 30. The league-wide averages describe these simulated clubs equally; they are not a pooled confidence interval or actual standings.

## Study design

Each club uses its top 13 pitchers by 2025 innings at identical staff payroll across three strategies: Control (five starters and eight relievers), A (13 flexible pitchers), B (11 flexible pitchers and two closers). MLB generally limits active rosters to 13 pitchers before September [6]. Flexible pitchers work shorter outings within rolling limits. The model uses a five-day pitch cap of 85, three-day cap of 45 and live side-session cap of 22. It uses the club schedule and historical pitcher inputs, with league-average offense. Each club has 200 paired simulated seasons at seed 777, an exact repeat, and 200 at seed 2026. A seed is the starting point for random draws. The exact repeat adds no independent samples. All divisions and clubs follow the MLB 2025 standings [2]. Historical calibration inputs are drawn from the local processed cache [1, 5].

A modeled win is a run-based Pythagorean estimate [3]. A change of +2 means two additional expected wins over a season. FIP summarizes pitching effectiveness using strikeouts, walks, hit batters and home runs [4]. Lower is better. The horizontal bars show approximate paired 95% confidence intervals for simulation means; crossing zero means that the simulated direction is uncertain. AAA IP counts innings thrown by emergency minor-league replacements. IL days counts modeled injured-list days. Negative changes indicate reductions. Intervals exclude uncertainty about real-world assumptions and are not adjusted for multiple comparisons.

## Payroll sensitivity

With equal talent, A gained +1.71 to +3.13 wins. With historical cohorts, A ranged from -7.93 to +0.14. Roster quality matters to the interpretation.

Ten previously reproduced and raw-audited payroll cases are retained from the preceding study, with matching input hashes and unchanged simulation source. The five budgets are percentages of the estimated median pitching-staff cost. Equal-talent mode matches mean FIP across strategies; historical cohorts select different pitcher groups. The largest realized cost difference from target is 0.48%. Some salaries use market proxies. Budgets describe pitcher costs only.

### Equal talent

| Budget | Target | Control wins | A: mean [95% CI] | B: mean [95% CI] | Max cost error | A: seed 2026 |
|---|---|---|---|---|---|---|
| 50% | $33.19M | 77.10 | +2.22 [+1.67, +2.77] | +1.86 [+1.32, +2.41] | 0.12% | +2.10 |
| 75% | $49.79M | 75.46 | +1.71 [+1.23, +2.18] | +1.56 [+1.08, +2.03] | 0.20% | +1.70 |
| 100% | $66.39M | 80.97 | +2.68 [+2.10, +3.26] | +1.98 [+1.41, +2.54] | 0.22% | +2.71 |
| 125% | $82.99M | 81.26 | +3.13 [+2.57, +3.69] | +2.72 [+2.16, +3.29] | 0.48% | +2.64 |
| 175% | $116.18M | 80.99 | +2.87 [+2.28, +3.45] | +2.51 [+1.92, +3.10] | 0.32% | +2.70 |

### Historical cohorts

| Budget | Target | Control wins | A: mean [95% CI] | B: mean [95% CI] | Max cost error | A: seed 2026 |
|---|---|---|---|---|---|---|
| 50% | $33.19M | 75.79 | +0.14 [-0.40, +0.67] | -0.03 [-0.53, +0.47] | 0.12% | +0.01 |
| 75% | $49.79M | 76.54 | -7.78 [-8.32, -7.24] | +1.41 [+0.85, +1.98] | 0.20% | -7.60 |
| 100% | $66.39M | 80.37 | -1.52 [-2.06, -0.97] | -8.72 [-9.31, -8.14] | 0.22% | -1.18 |
| 125% | $82.99M | 79.25 | -1.20 [-1.74, -0.65] | -8.61 [-9.17, -8.05] | 0.48% | -0.75 |
| 175% | $116.18M | 80.35 | -7.93 [-8.49, -7.37] | +0.08 [-0.45, +0.62] | 0.32% | -8.22 |

### Historical cohort quality

| Budget | Control FIP | A FIP | B FIP | A: AAA IP | A: IL days |
|---|---|---|---|---|---|
| 50% | 4.09 | 4.37 | 4.23 | -58.2 | +0.1 |
| 75% | 4.23 | 4.87 | 4.09 | -82.2 | -7.4 |
| 100% | 3.83 | 4.13 | 4.53 | -82.0 | -4.7 |
| 125% | 3.77 | 4.20 | 4.66 | -51.0 | +3.0 |
| 175% | 3.80 | 4.60 | 3.95 | -55.3 | +6.0 |

## AL team results

| Division | Club | Staff cost | Control W | A: mean [95% CI] | B: mean [95% CI] | A: AAA IP | A: IL days | A: seed 2 |
|---|---|---|---|---|---|---|---|---|
| AL Central | CLE | $35.47M | 78.94 | +4.16 [+3.51, +4.81] | +3.39 [+2.81, +3.96] | -43.4 | +80.5 | +4.30 |
| AL Central | DET | $45.30M | 79.64 | +1.54 [+0.91, +2.16] | +0.60 [-0.00, +1.19] | -62.4 | +67.4 | +1.46 |
| AL Central | KC | $65.42M | 78.40 | +3.09 [+2.47, +3.72] | +2.38 [+1.83, +2.92] | -34.7 | +94.2 | +2.81 |
| AL Central | MIN | $46.56M | 77.71 | +4.26 [+3.70, +4.81] | +2.62 [+2.09, +3.15] | -35.5 | +69.1 | +4.01 |
| AL Central | CWS | $22.19M | 73.17 | +1.65 [+1.16, +2.14] | +1.58 [+1.09, +2.06] | -36.0 | +81.8 | +1.90 |
| AL East | TOR | $114.99M | 74.23 | +0.57 [+0.04, +1.11] | +0.59 [+0.03, +1.14] | -50.8 | +66.7 | +0.20 |
| AL East | NYY | $83.79M | 79.90 | +0.83 [+0.28, +1.38] | +1.22 [+0.68, +1.77] | -54.8 | +63.6 | +0.72 |
| AL East | BOS | $88.98M | 78.22 | +2.97 [+2.37, +3.57] | +2.27 [+1.66, +2.88] | -60.2 | +65.8 | +2.70 |
| AL East | TB | $22.79M | 76.86 | +3.64 [+3.05, +4.23] | +2.83 [+2.29, +3.38] | -50.1 | +64.7 | +3.83 |
| AL East | BAL | $73.02M | 74.80 | +1.99 [+1.43, +2.55] | +1.38 [+0.84, +1.91] | -35.7 | +91.9 | +2.21 |
| AL West | SEA | $42.55M | 80.51 | +1.97 [+1.38, +2.56] | +1.05 [+0.48, +1.61] | -46.2 | +70.5 | +2.13 |
| AL West | HOU | $68.84M | 78.94 | +3.19 [+2.65, +3.74] | +2.28 [+1.74, +2.81] | -70.4 | +46.7 | +3.11 |
| AL West | TEX | $85.26M | 81.81 | +1.34 [+0.76, +1.92] | +1.25 [+0.70, +1.80] | -46.8 | +86.8 | +1.75 |
| AL West | ATH | $48.79M | 73.04 | +2.72 [+2.15, +3.29] | +3.08 [+2.59, +3.57] | -45.2 | +68.8 | +2.44 |
| AL West | LAA | $56.11M | 68.17 | +1.91 [+1.41, +2.40] | +1.88 [+1.40, +2.37] | -24.2 | +74.0 | +1.72 |

## NL team results

| Division | Club | Staff cost | Control W | A: mean [95% CI] | B: mean [95% CI] | A: AAA IP | A: IL days | A: seed 2 |
|---|---|---|---|---|---|---|---|---|
| NL Central | MIL | $45.51M | 82.28 | +3.69 [+3.11, +4.27] | +2.63 [+2.04, +3.22] | -74.5 | +69.4 | +3.80 |
| NL Central | CHC | $63.86M | 77.56 | +3.38 [+2.78, +3.97] | +2.92 [+2.33, +3.50] | -69.0 | +116.4 | +2.89 |
| NL Central | CIN | $67.36M | 80.61 | +2.40 [+1.78, +3.02] | +2.10 [+1.51, +2.69] | -39.7 | +67.6 | +2.53 |
| NL Central | STL | $74.57M | 76.80 | +4.81 [+4.24, +5.37] | +3.37 [+2.78, +3.96] | -69.0 | +51.9 | +5.07 |
| NL Central | PIT | $43.86M | 79.79 | +4.48 [+3.86, +5.09] | +3.63 [+3.09, +4.18] | -61.1 | +52.0 | +4.17 |
| NL East | PHI | $129.10M | 83.13 | -0.50 [-1.09, +0.09] | -0.26 [-0.79, +0.28] | -48.4 | +73.8 | -0.20 |
| NL East | NYM | $108.69M | 80.33 | +2.15 [+1.59, +2.71] | +1.20 [+0.60, +1.79] | -29.7 | +69.3 | +1.97 |
| NL East | MIA | $36.93M | 77.21 | +2.34 [+1.73, +2.94] | +2.01 [+1.45, +2.58] | -38.7 | +92.4 | +1.83 |
| NL East | ATL | $78.20M | 80.73 | +2.35 [+1.78, +2.91] | +1.99 [+1.38, +2.59] | -35.1 | +92.5 | +2.74 |
| NL East | WSH | $41.95M | 72.05 | +2.63 [+2.07, +3.20] | +1.45 [+0.93, +1.98] | -38.5 | +80.3 | +2.39 |
| NL West | LAD | $131.99M | 83.55 | +3.04 [+2.42, +3.66] | +1.76 [+1.16, +2.36] | -65.2 | +60.1 | +2.72 |
| NL West | SD | $78.29M | 80.25 | +2.95 [+2.31, +3.59] | +1.90 [+1.32, +2.48] | -69.1 | +46.6 | +2.50 |
| NL West | SF | $72.54M | 81.37 | +2.66 [+1.99, +3.34] | +1.22 [+0.64, +1.79] | -62.1 | +54.7 | +2.51 |
| NL West | AZ | $105.12M | 76.39 | +2.10 [+1.51, +2.68] | +2.12 [+1.55, +2.69] | -47.1 | +79.2 | +1.70 |
| NL West | COL | $47.62M | 67.32 | +2.15 [+1.63, +2.68] | +3.07 [+2.55, +3.59] | -38.0 | +69.7 | +2.27 |

## What other research says

### When to pull the starter

Finigan, Mills and Stone [9] studied MLB games from 2008–2017. Replacing a starter reduced runs in the immediate inning, yet estimated game-win probability did not improve. A fresh arm helps in the moment, but using the bullpen now can cost options later. Their observational analysis cannot reproduce an entire new staff system.

### How batters learn

Brill, Deshpande and Wyner [7] found little evidence for a sharp drop in pitcher performance exactly when the batting order turns over. Fatigue can change gradually. Test smaller, smoother fatigue penalties before trusting a fixed cutoff.

### Workload and elbow injury

Chalmers and colleagues [10] linked longer outings and recent workload increases with subsequent elbow ligament tears. This supports examining workload, although the study does not test thirteen flexible pitchers or establish causation.

### A contrasting injury finding

Saltzman and colleagues [11] examined MLB starting pitchers from 2010–2015. Most measures of accumulated seasonal workload showed no significant relationship with later injured-list placement. Different injury definitions and time windows matter; daily limits alone cannot establish safety.

### The opener in practice

MLB's account of the Rays' opener experiment [12] describes short opening appearances followed by longer outings or several relievers. The approach is a practical precedent for flexible roles, although pitcher quality and game selection make its effect difficult to isolate.

## Limitations and next steps

The simulator evaluates a hypothetical deployment strategy using historical inputs. It does not validate future performance, clinical injury outcomes or actual team wins. Brill, Deshpande and Wyner found limited evidence for sharp performance discontinuities between trips through the batting order after adjustment [7]. This motivates testing the model's fatigue assumptions rather than treating the third trip as a universal threshold. MLB's 2024 injury report identifies several potential contributors to pitcher injury, including emphasis on velocity and effort [8]. The model cannot capture all of these mechanisms. A real pilot should predefine workload and availability monitoring, involve medical and coaching staff, and test workload limits on holdout seasons. Historical cohort comparisons combine changes in selection and deployment; matching average FIP alone does not identify a causal effect. No spending or recruitment decision should rely solely on these estimates.

## Reproduction and audit

All 30 clubs were freshly executed at both seeds, with exact seed-777 replays and 90 arithmetic checks. The six previous division winners matched both prior seeds exactly. Input SHA-256 hashes were unchanged. An additional primary run for each club independently recalculated both paired comparisons from raw trial outcomes using Python statistics. Together with 20 previously audited payroll comparisons, 80 primary paired comparisons passed. Across 60 club comparisons, 3 confidence-interval classifications changed at seed 2026 (TOR A, TOR B, SEA B). This verifies the recorded computations and reproducibility within the same engine; model accuracy remains a separate question.

## References

[1] Outgetter simulation source
https://github.com/howlcipher/outgetter/tree/132c359b7132af73019c8e93620d9dff47897fa0

[2] MLB. 2025 division standings.
https://www.mlb.com/standings/2025

[3] MLB. Pythagorean winning percentage.
https://www.mlb.com/glossary/advanced-stats/pythagorean-winning-percentage

[4] MLB. Fielding independent pitching.
https://www.mlb.com/glossary/advanced-stats/fielding-independent-pitching

[5] MLB / Baseball Savant. Statcast search.
https://baseballsavant.mlb.com/en/statcast_search

[6] MLB. 26-man roster rules.
https://www.mlb.com/glossary/transactions/26-man-roster

[7] Brill, Deshpande & Wyner (2023). A Bayesian analysis of the time through the order penalty in baseball. Preprint.
https://arxiv.org/abs/2210.06724

[8] MLB (2024). Report on injuries to pitchers.
https://www.mlb.com/news/mlb-releases-report-on-pitcher-injuries-2024

[9] Finigan, Mills & Stone (2020). Pulling starters. Journal of Behavioral and Experimental Economics.
https://www.sciencedirect.com/science/article/abs/pii/S2214804320300409

[10] Chalmers et al. (2021). Workload and UCL tears in professional baseball. OJSM conference abstract.
https://doi.org/10.1177/2325967121S00269

[11] Saltzman et al. (2018). How many innings can we throw? Journal of Shoulder and Elbow Surgery.
https://doi.org/10.1016/j.jse.2018.04.007

[12] MLB (2019). How has a year of the opener changed baseball?
https://www.mlb.com/news/how-has-a-year-of-the-opener-changed-baseball
