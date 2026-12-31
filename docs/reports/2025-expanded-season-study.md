# Can flexible pitchers win more games?

Expanded 2025 payroll and division study

December 31, 2026 | AI-assisted analysis for the Outgetter project

## Executive summary

Across five payroll levels, the all-flexible staff (A) changed modeled wins by +1.71 to +3.13 with equal talent, and -7.93 to +0.14 with historical pitcher cohorts. Positive mean differences with confidence intervals above zero occurred at 5 of five equal-talent budgets and 0 of five historical-cohort budgets. The six division winners' same-roster differences ranged from -0.50 to +4.16; 5 of six had intervals entirely above zero at seed 777, and 4 of six did so at both seeds. These are modeled expectations, not actual season standings or predictions.

## Methodology

Compare three thirteen-pitcher staffs: traditional control (five starters and eight relievers), Treatment A (all flexible pitchers), and Treatment B (eleven flexible pitchers and two dedicated closers). A flexible pitcher can cover shorter outings on rolling workload limits. Outgetter v0.4.0 loads a processed 2025 cache offline. The five-day limit is 85 pitches, three-day limit 45 pitches, live side-session cap 22 pitches, with platoon matching and extra innings enabled. Each case runs 200 paired seasons using seed 777, repeats that exact run, then uses independent random seed 2026. Each paired trial compares all three strategies. The second seed changes simulated randomness, not roster construction. The same-seed repeat checks reproducibility; it adds no independent statistical evidence. Payroll levels are preselected at 50%, 75%, 100%, 125% and 175% of the simulator's median staff-cost estimate. Teams are the 2025 division winners, chosen from MLB standings before running the simulations [1, 2].

Pythagorean wins estimate wins from runs scored and runs allowed [3]; the model holds offense at league average. FIP is an estimate of pitcher quality from strikeouts, walks, hit batters and home runs [4]. Equal-talent mode equalizes average FIP; historical cohorts use observed pitcher-type skill. The two modes therefore address different questions. The paired 95% intervals estimate sampling uncertainty in the mean difference using the simulator's normal approximation. They exclude uncertainty in model assumptions. AAA IP means emergency minor-league pitching innings; IL days means modeled injured-list days. Negative AAA or IL changes are reductions.

## Payroll sensitivity

Target costs refer to pitching staffs, not full club payroll. The largest absolute deviation of a realized staff cost from its target was 0.48%. Using an illustrative 5% screening threshold, 0 of ten scenario budgets exceeded that threshold for at least one staff. Such rows warrant caution as equal-cost comparisons. Different budget levels select different rosters, so payroll effects need not be monotonic. The alternative-seed column reports the A mean only; all B intervals and alternate-seed results are retained in the public evidence JSON.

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

## Historical roster quality and workload

The largest negative historical-cohort mean for A occurred at 175% of median payroll (-7.93 wins), where A had average FIP 4.60 versus 3.80 for Control. Lower FIP indicates better modeled pitcher quality. Equal-talent scenarios suppress this average-FIP difference. The historical results combine deployment with roster selection, so they cannot isolate the effect of changing deployment. The table also shows A’s emergency innings and injured-list day changes versus control; both must be tracked when judging feasibility.

| Budget | Control FIP | A FIP | B FIP | A: AAA IP | A: IL days |
|---|---|---|---|---|---|
| 50% | 4.09 | 4.37 | 4.23 | -58.2 | +0.1 |
| 75% | 4.23 | 4.87 | 4.09 | -82.2 | -7.4 |
| 100% | 3.83 | 4.13 | 4.53 | -82.0 | -4.7 |
| 125% | 3.77 | 4.20 | 4.66 | -51.0 | +3.0 |
| 175% | 3.80 | 4.60 | 3.95 | -55.3 | +6.0 |

## Six division winners

The largest A difference was CLE at +4.16 wins; the smallest was PHI at -0.50. A reduced emergency innings in 6 of six clubs and increased modeled injured-list days in 6 of six. The sample comprises the Toronto Blue Jays, Cleveland Guardians, Seattle Mariners, Philadelphia Phillies, Milwaukee Brewers and Los Angeles Dodgers. Each club uses its same top-thirteen pitcher roster across strategies with identical payroll. Division winners are a purposive sample, not a representative league-wide sample. Their estimated wins are calculated with average offense, not their observed team scoring.

| Division | Club | Staff cost | A: mean [95% CI] | B: mean [95% CI] | A: AAA IP | A: IL days | A: seed 2026 |
|---|---|---|---|---|---|---|---|
| AL East | TOR | $114.99M | +0.57 [+0.04, +1.11] | +0.59 [+0.03, +1.14] | -50.8 | +66.7 | +0.20 |
| AL Central | CLE | $35.47M | +4.16 [+3.51, +4.81] | +3.39 [+2.81, +3.96] | -43.4 | +80.5 | +4.30 |
| AL West | SEA | $42.55M | +1.97 [+1.38, +2.56] | +1.05 [+0.48, +1.61] | -46.2 | +70.5 | +2.13 |
| NL East | PHI | $129.10M | -0.50 [-1.09, +0.09] | -0.26 [-0.79, +0.28] | -48.4 | +73.8 | -0.20 |
| NL Central | MIL | $45.51M | +3.69 [+3.11, +4.27] | +2.63 [+2.04, +3.22] | -74.5 | +69.4 | +3.80 |
| NL West | LAD | $131.99M | +3.04 [+2.42, +3.66] | +1.76 [+1.16, +2.36] | -65.2 | +60.1 | +2.72 |

## Reproduction and sensitivity audit

Original study audit: 3 of three original aggregate results reproduced exactly using the earlier 150-trial inputs. All 16 expanded primary scenarios matched their seed-777 replays exactly. 51 runs passed independent arithmetic, trial-count and payroll/FIP consistency checks. Input file SHA-256 hashes were unchanged throughout. Across 32 strategy comparisons, 3 confidence-interval classifications (positive, negative or uncertain) changed under seed 2026: SEA B, TOR A, TOR B. A separate audit reran 16 primary scenarios and recalculated 32 paired comparisons from individual trial outcomes using Python statistics. All numeric paired fields matched. The second seed is a stability check, not a cure for model misspecification or multiple comparisons.

## Recommendations and limitations

A measured pilot should recruit starter-caliber arms rather than assume existing swingmen are interchangeable with starters. Track run prevention, pitcher availability, recovery time and costs in parallel; predefine pause rules and investigate any injury signal. A follow-up study should sample the full league, vary workload limits, use holdout seasons and compare against observed injury/workload data. The simulator approximates fatigue and injured-list hazard, and does not model biomechanics, pitch-shape wear or trades. Some salaries are market-model proxies. Equalizing average FIP does not equalize every pitcher trait or establish a causal effect. The original cached review was SUPPORTED_CONDITIONALLY; the fresh results are separate evidence. No real-world medical or staffing decision should rest solely on these simulations.

## References and reproducibility

[1] Outgetter project, implementation revision c8bada372895657b51067aa469736a96c436d9de.
https://github.com/howlcipher/outgetter/tree/c8bada372895657b51067aa469736a96c436d9de

[2] Major League Baseball. 2025 division standings.
https://www.mlb.com/standings/2025

[3] Major League Baseball. Pythagorean winning percentage.
https://www.mlb.com/glossary/advanced-stats/pythagorean-winning-percentage

[4] Major League Baseball. Fielding independent pitching (FIP).
https://www.mlb.com/glossary/advanced-stats/fielding-independent-pitching

[5] Major League Baseball, Baseball Savant. Statcast search.
https://baseballsavant.mlb.com/en/statcast_search

Reproduce with: python docs/reports/reproduce_expanded_study.py --output study.json
Run in the Outgetter environment with the processed 2025 cache matching the input hashes.
Audit: python docs/reports/audit_expanded_study.py --evidence study.json --output audited.json
Render: python docs/reports/render_expanded_study.py --evidence audited.json
The public aggregate evidence JSON includes source, inputs, versions and result digests.
