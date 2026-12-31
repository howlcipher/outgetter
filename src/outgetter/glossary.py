"""Shared plain-English glossary, tooltips, and chart reading guides.

Serves as the single source of truth for both human-facing dashboard tooltips
and machine-readable AI context payloads returned by ``outgetter-ai`` and the
local HTTP API.
"""

from __future__ import annotations

GLOSSARY: dict[str, dict[str, str]] = {
    "FIP": {
        "term": "FIP (Fielding Independent Pitching)",
        "short": "Run-prevention metric using only strikeouts, walks, hit batters, and home runs.",
        "plain_english": (
            "Measures how well a pitcher prevents runs based strictly on events they control "
            "(strikeouts, walks, hit-by-pitches, and home runs), scaled like ERA. Lower is better."
        ),
        "why_it_matters": (
            "Removes luck and team defense so we compare pitchers on repeatable skill."
        ),
    },
    "xFIP": {
        "term": "xFIP (Expected FIP)",
        "short": "FIP variant that normalizes home-run spikes toward league-average rates.",
        "plain_english": (
            "Similar to FIP, but smooths out noisy home-run fluctuations. In outgetter, xFIP uses "
            "FanGraphs when supplied or a Statcast xERA + expected-HR blend labeled by source."
        ),
        "why_it_matters": "Provides a steadier baseline when comparing smaller-sample relievers.",
    },
    "Pythagorean Wins": {
        "term": "Pythagorean Wins",
        "short": "Expected 162-game wins holding offense constant at league average.",
        "plain_english": (
            "Estimates how many games out of 162 a team would win given its runs allowed and a "
            "fixed league-average offense. Higher is better."
        ),
        "why_it_matters": (
            "Isolates pitching-staff run prevention without letting random hitting streaks "
            "muddy the comparison."
        ),
    },
    "Wins p10 / p50 / p90": {
        "term": "Wins p10 / p50 / p90 (Percentiles)",
        "short": "Downside (10th), median (50th), and upside (90th) season win outcomes.",
        "plain_english": (
            "Across 1,000 simulated seasons, p10 is a rough injury/luck year, p50 is the typical "
            "middle season, and p90 is a strong healthy year."
        ),
        "why_it_matters": ("Shows variance and floor protection, not just the average win total."),
    },
    "Times Through the Order (TTO3+ %)": {
        "term": "Times Through the Order (TTO3+ %)",
        "short": "Share of innings pitched against batters seeing the same pitcher a 3rd+ time.",
        "plain_english": (
            "Hitters tend to hit better the third and fourth time they face the same pitcher in "
            "one game because they adjust to the pitcher's velocity and pitch mix."
        ),
        "why_it_matters": (
            "Avoiding TTO3+ is the core strategic mechanism behind short multi-inning outings."
        ),
    },
    "Live Side-Session": {
        "term": "Live Side-Session",
        "short": "Short 15-22 pitch low-leverage game outing replacing a practice bullpen.",
        "plain_english": (
            "Traditional starters throw ~20-30 practice pitches between starts with zero outs "
            "recorded. In Treatment A/B, a rested arm can throw a brief live inning instead and "
            "still stay available on a tight pitch limit."
        ),
        "why_it_matters": ("Turns routine maintenance throws into productive regular-season outs."),
    },
    "Talent-Neutral Counterfactual": {
        "term": "Talent-Neutral Counterfactual",
        "short": "Sets all 3 staffs to the exact same FIP and base injury rate.",
        "plain_english": (
            "In real MLB, the best pitchers usually become starters while weaker arms become "
            "swingmen. This mode equalizes talent and base injury risk to test pure strategy."
        ),
        "why_it_matters": (
            "Separates 'who is pitching' (selection bias) from 'how we deploy them' (strategy)."
        ),
    },
    "Empirical Cohorts": {
        "term": "Empirical Cohorts (Real MLB Talent)",
        "short": "Uses real pitchers' actual FIP, salary, and cohort-specific injury rates.",
        "plain_english": (
            "Builds equal-payroll staffs from actual MLB starters, relievers, and swingmen "
            "with their real historical performance and Spotrac contract AAVs."
        ),
        "why_it_matters": (
            "Shows what a club would actually get today if it bought existing MLB swingmen "
            "instead of converting starter-level talent into a pool."
        ),
    },
    "High-Leverage 7th-9th RA/9": {
        "term": "High-Leverage 7th-9th RA/9",
        "short": "Runs allowed per 9 innings in close games (within 2 runs) from the 7th on.",
        "plain_english": (
            "Measures crunch-time run prevention late in tight games and extra innings. Lower is "
            "better."
        ),
        "why_it_matters": (
            "Tests whether removing dedicated closers hurts late-inning game protection."
        ),
    },
    "AAA Replacement IP": {
        "term": "AAA Replacement IP (Minor-League Depth)",
        "short": "Innings covered by call-ups when the 13-man staff is injured or tired.",
        "plain_english": (
            "Whenever active MLB arms are on the Injured List or out of rest budget, the team "
            "must call up a replacement-level (5.20 FIP) arm from Triple-A."
        ),
        "why_it_matters": (
            "Hidden roster stress shows up here; fewer AAA innings means better roster resilience."
        ),
    },
    "IL Days & Prior-Season Lagged IL": {
        "term": "IL Days & Prior-Season (t-1) Lagged IL",
        "short": "Injured List days lost, tagged by last season's role to curb bias.",
        "plain_english": (
            "If a starter tears a ligament in April after 2 starts, same-season stats fail to "
            "classify them as a starter. Lagging roles to last year (t-1) keeps them in the "
            "starter bucket where they started the season."
        ),
        "why_it_matters": ("Fixes healthy-worker survivorship bias in real MLB injury rates."),
    },
    "Platoon Matching (L/R)": {
        "term": "Platoon Matching (L/R)",
        "short": "Matching pitcher handedness to opposing batting pockets (3-batter min).",
        "plain_english": (
            "Pitchers generally perform better against hitters who bat from the same side "
            "(left vs. left, right vs. right). Under MLB's 3-batter minimum, managers look for "
            "handedness pockets."
        ),
        "why_it_matters": (
            "Captures a realistic tactical edge available to flexible multi-inning staffs."
        ),
    },
    "Extra Innings (Ghost Runner)": {
        "term": "Extra Innings (Automatic Runner)",
        "short": "Innings 10-14 begin with a runner on second base (MLB rule since 2020).",
        "plain_english": (
            "Because a runner starts on second base with zero outs, run scoring roughly doubles "
            "(~2.15x via RE24) compared with a normal empty-bases inning."
        ),
        "why_it_matters": (
            "Models modern MLB game endings realistically instead of inflating tie streaks."
        ),
    },
    "Common Random Numbers (CRN)": {
        "term": "Common Random Numbers (CRN)",
        "short": "Tests all 3 strategies against the exact same random season shocks.",
        "plain_english": (
            "Every simulated trial feeds identical opposing offense, pitch-count randomness, and "
            "handedness pockets to Control, Treatment A, and Treatment B."
        ),
        "why_it_matters": (
            "Cuts simulation noise sharply so we can compute valid paired 95% confidence intervals "
            "and win probabilities."
        ),
    },
    "Multi-Roster Bootstrap": {
        "term": "Multi-Roster Bootstrap",
        "short": "Re-runs the comparison across many different equal-payroll roster draws.",
        "plain_english": (
            "Instead of trusting just one lucky or unlucky set of 13 players, we randomly build "
            "15 different equal-payroll staffs and verify whether the pattern repeats."
        ),
        "why_it_matters": (
            "Tests whether conclusions reflect pitching strategy rather than one specific roster."
        ),
    },
    "2D Falsification Heatmap": {
        "term": "2D Falsification Heatmap",
        "short": "Stress-tests assumptions across a grid to see where the pool wins or breaks.",
        "plain_english": (
            "Blue cells favor Treatment A (Out-Getter Pool); red cells favor Control. Changing "
            "TTO penalties, pitch budgets, and stress limits reveals which assumptions drive the "
            "result."
        ),
        "why_it_matters": (
            "Prevents overconfidence by making model sensitivity immediately visible."
        ),
    },
    "30-Team Real Roster Replay": {
        "term": "30-Team Real Roster Replay",
        "short": "Tests each MLB club's exact top-13 pitchers under both deployment formats.",
        "plain_english": (
            "Takes one real team's top 13 innings pitchers and simulates their actual 162-game "
            "schedule twice: once in a traditional 5-starter + 8-reliever setup and once as a "
            "flexible Out-Getter pool. Zero player swaps and zero payroll difference."
        ),
        "why_it_matters": (
            "Shows how much strategy alone could help specific front offices with the pitchers "
            "already on their roster."
        ),
    },
    "Payroll Elasticity": {
        "term": "Payroll Elasticity",
        "short": "Checks how strategy win deltas shift from low (65%) to high (150%) payrolls.",
        "plain_english": (
            "Re-runs equal-payroll comparisons across small-market, median, and big-market "
            "budgets to see whether the pool works better for budget teams or high spenders."
        ),
        "why_it_matters": (
            "Small-market clubs often lack deep rotations, so testing payroll tiers reveals "
            "where flexibility pays off most."
        ),
    },
    "Evidence Scorecard & AI Opinions": {
        "term": "Evidence Scorecard & AI Opinions",
        "short": "Automated quantitative checks separated from recorded AI analyst reviews.",
        "plain_english": (
            "Five deterministic checks audit realism, statistical confidence, bootstrap "
            "consistency, sensitivity monotonicity, and 30-team breadth. External AI agents can "
            "append signed opinions to the journal without overwriting simulation logs."
        ),
        "why_it_matters": (
            "Keeps hard evidence cleanly separated from model commentary so humans can audit both."
        ),
    },
}

WIDGET_TOOLTIPS: dict[str, str] = {
    "season_scope": (
        "View the 5-year combined average (2022-2026) or zoom into one specific MLB season."
    ),
    "comparison_mode": (
        "Talent-Neutral gives all 3 staffs identical skill and base injury risk to isolate pure "
        "deployment strategy. Empirical uses real MLB players' actual FIP and injury rates."
    ),
    "metric_win_delta": (
        "Expected extra wins (or losses) for the 13-arm Out-Getter Pool relative to a classic "
        "5-starter + 8-reliever staff at the same payroll."
    ),
    "metric_il_delta": (
        "Difference in team Injured List days lost per season. Lower is healthier (green arrow)."
    ),
    "metric_tto_delta": (
        "Reduction in percentage-point share of innings where hitters face the same pitcher a "
        "3rd+ time. Lower reduces batter familiarity."
    ),
    "metric_tb_wins": (
        "Mean simulated Pythagorean wins for the Hybrid staff (11 multi-inning Out-Getters plus "
        "2 dedicated late-inning closers), with its 10th-to-90th percentile range."
    ),
    "sandbox_season": "Choose which cached MLB season's rosters and schedule to test.",
    "budget_5d": (
        "Maximum pitches an Out-Getter may throw over any rolling 5-day calendar window."
    ),
    "budget_3d": (
        "Maximum pitches an Out-Getter may throw over any rolling 3-day calendar window."
    ),
    "ss_cap": (
        "Maximum pitches allowed in a short 'live side-session' game outing (set to 0 to disable "
        "live side-sessions completely)."
    ),
    "closer_cnt": (
        "Number of dedicated 1-inning high-leverage closers reserved in Treatment B (Hybrid)."
    ),
    "n_trials": "How many paired 162-game seasons to simulate per strategy in the sandbox.",
    "payroll_tier": "Scales the equal-payroll target down (75%) or up (135%) vs. MLB median.",
    "sb_tn": "Check to equalize FIP and base injury rates across all 3 staffs.",
    "sb_platoon": "Check to reward matching L/R pitcher handedness against 3-batter pockets.",
    "sb_extras": "Check to play 10th-14th extra innings with MLB's automatic runner on 2nd base.",
    "team_select": (
        "Pick any MLB club to inspect its actual top-13 pitchers and test the exact same "
        "roster under traditional vs. Out-Getter deployment."
    ),
    "team_trials": (
        "Number of paired 162-game seasons to run for the selected club in the live replay."
    ),
}

COLUMN_TOOLTIPS: dict[str, str] = {
    "Strategy": "Deployment format being simulated (all three share the same payroll target).",
    "Payroll ($M)": "Total active 13-man pitching payroll in millions of USD.",
    "Staff FIP": "Average Fielding Independent Pitching across the 13 arms (lower is better).",
    "Runs Allowed": "Mean total opponent runs allowed per 162-game season (lower is better).",
    "Pythag Wins": "Expected 162-game wins holding offense constant (higher is better).",
    "Wins p10": "10th-percentile downside season wins (bad luck / heavy injuries).",
    "Wins p50": "Median (50th-percentile) typical season wins.",
    "Wins p90": "90th-percentile upside season wins (good health / low stress).",
    "IL Days": "Mean active-staff Injured List days lost per season (lower is healthier).",
    "AAA IP": "Mean innings forced to Triple-A call-ups due to IL or fatigue (lower is better).",
    "HL 7-9 RA/9": "Runs allowed per 9 innings in close 7th-9th & extra innings (lower is better).",
    "Live Side-Sessions": "Mean short 15-22 pitch live maintenance outings recorded per season.",
    "TTO3+ %": "Percent of innings pitched facing batters a 3rd+ time in the same game.",
    "Extra Innings": "Mean extra innings played per 162 games (real MLB averages ~17-18).",
}

CHART_EXPLAINERS: dict[str, str] = {
    "win_distribution": (
        "How to read: Each shape shows the spread of simulated 162-game wins across trials. "
        "Higher center = better average performance; narrower height = more consistent seasons."
    ),
    "season_trend": (
        "How to read: Tracks mean expected wins year by year from 2022 to 2026 so you can check "
        "whether one strategy's edge repeats across different MLB run environments."
    ),
    "daily_trace": (
        "How to read: Follows one representative 162-game season day by day. Steeper upward "
        "jumps mean the 13-man staff ran out of rested or healthy arms and had to call up AAA "
        "depth pitchers."
    ),
    "heatmap_budget_tto": (
        "How to read: Each box shows Treatment A wins minus Control wins (paired). Deeper blue "
        "favors the Out-Getter pool; red favors traditional starters. Notice how the edge grows "
        "as the 3rd-time-through-the-order penalty steepens."
    ),
    "heatmap_ss_stress": (
        "How to read: Tests whether live side-sessions (left-to-right, 0 = off) and the "
        "high-stress inning rest trigger (top-to-bottom) meaningfully alter Treatment A's lead."
    ),
    "payroll_elasticity": (
        "How to read: Each line tracks Treatment A minus Control wins from small-market (65%) "
        "to big-market (150%) budgets. Above 0.0 favors the Out-Getter pool."
    ),
    "team_replay": (
        "How to read: Every bar replays one real MLB club's top-13 pitchers on its actual "
        "162-game schedule. Blue bars gain wins switching those exact arms to an Out-Getter pool."
    ),
}
