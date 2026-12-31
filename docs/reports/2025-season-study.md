# Can flexible pitchers win more games?

A season simulation study using Outgetter

Public research report | December 31, 2026 | AI-assisted analysis for the Outgetter project

## Executive summary

Baseball teams traditionally have five starting pitchers and eight relief pitchers. Outgetter tests a different idea: use flexible pitchers in shorter outings, with rolling limits on how many pitches they throw. If the pitchers are equally skilled, that change could help. In a simulation using 2025 data, the full flexible staff gained an average of 2.80 estimated wins versus the traditional staff. When the model instead used the historical skill of actual pitcher types, it lost 1.56 estimated wins. The Detroit Tigers example used the same pitchers across strategies and showed a gain of 1.53 estimated wins. These are modeled outcomes, not actual wins or predictions of a future season.

## Method

Outgetter v0.4.0 was run offline on a local processed 2025 data cache at source revision ac041c5a454634ed97223fde3a5acf6cd2bfc31a [1]. Three staffs were compared: the traditional control (five starters and eight relievers), Treatment A (13 flexible Out-Getters), and Treatment B (11 flexible arms and two late-inning closers). Each scenario used 150 paired simulated seasons with seed 777, a five-day pitch budget of 85, three-day budget of 45, and live side-session cap of 22 pitches. Extra innings and platoon matching were enabled. General payroll runs target approximately $66.39 million in pitching payroll, with small rounding differences in roster costs. The Detroit example held the existing staff constant.

Outgetter estimates wins using runs scored and allowed (Pythagorean wins [2]), keeping offense at league average. FIP is a pitching quality measure based on strikeouts, walks, hit batters and home runs [3]. Talent-neutral mode equalizes average FIP across strategies to examine deployment. Empirical mode incorporates historical pitcher-cohort skill. Paired trials compare strategies under matched random seeds; their confidence intervals describe uncertainty in the average simulated difference, not uncertainty in real baseball.

## Results

Talent-neutral averages: Control 80.71 estimated wins, Treatment A 83.51, and Treatment B 82.74. Treatment A's mean gain was 2.80 wins (95% confidence interval 2.12 to 3.47); it beat Control in 75.3% of trials. Treatment B gained 2.03 wins (interval 1.41 to 2.64). Empirical averages were 80.11, 78.55 and 71.22 respectively. Treatment A lost 1.56 wins (interval -2.15 to -0.98); Treatment B lost 8.89 (interval -9.54 to -8.24).

Under equal talent, Treatment A reduced runs allowed from 724.86 to 697.95 and emergency minor-league innings from 286.21 to 183.73. Third-time-through-the-lineup exposure fell from 8.92% to 0.00%. However, modeled injured-list days increased from 518.77 to 555.83. This makes workload and recovery an important tradeoff.

In Detroit, the same-roster run returned Treatment A's gain of 1.53 estimated wins (interval 0.85 to 2.21), with emergency innings falling from 250.39 to 189.49 and modeled injured-list days rising from 524.75 to 594.30. Its hybrid gain of 0.65 had an interval crossing zero (-0.04 to 1.34).

## Interpretation and limitations

Outgetter's cached evidence review is SUPPORTED_CONDITIONALLY, with five checks passing [1]. Earlier bootstrap evidence favored Treatment A on 100% of 15 talent-neutral rosters but only 20% of empirical rosters. The earlier 30-team same-roster replay favored the flexible strategy on 96.7% of clubs. These cached results are distinct from the fresh trial runs above.

Results support a cautious experiment with starter-caliber multi-inning pitchers. They do not establish that any team can gain wins by replacing starters with existing swingmen. The simulator models fatigue, injured-list risk and platoon matchups, but omits biomechanics, pitch-shape wear and trades. Historical payroll coverage is incomplete and some salaries use a market proxy. Estimated wins hold offense fixed; the intervals do not capture model misspecification. A pilot should track recovery, injury exposure, run prevention and roster costs before expansion.

## References

[1] Outgetter project. Source and methodology, revision ac041c5a454634ed97223fde3a5acf6cd2bfc31a. https://github.com/howlcipher/outgetter/tree/ac041c5a454634ed97223fde3a5acf6cd2bfc31a

[2] Major League Baseball. Pythagorean winning percentage. https://www.mlb.com/glossary/advanced-stats/pythagorean-winning-percentage

[3] Major League Baseball. Fielding independent pitching (FIP). https://www.mlb.com/glossary/advanced-stats/fielding-independent-pitching

[4] Major League Baseball, Baseball Savant. Statcast search. https://baseballsavant.mlb.com/en/statcast_search

Reproducibility: run outgetter-ai simulate --season 2025 --budget-5d 85 --budget-3d 45 --side-session-cap 22 --hybrid-closers 2 --payroll-mult 1.0 --n-seasons 150 --seed 777 --json; append --empirical for the second scenario. Run outgetter-ai team --team DET --season 2025 --n-seasons 150 --seed 777 --json for Detroit. Fresh clones require the processed-data cache for live simulations. Aggregate results are supplied in the companion evidence JSON.