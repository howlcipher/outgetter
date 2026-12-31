"""MLB empirical calibration audits and multi-roster bootstrap robustness checks.

Objective:
    Compare simulated Control pitching-staff distributions against observed
    MLB regular-season benchmarks (runs allowed, score overdispersion, extra
    innings, and depth innings beyond the top 13 arms) and evaluate whether
    strategy deltas hold across many random equal-payroll roster builds.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from outgetter.cohorts import (
    build_equal_payroll_staffs,
    build_talent_neutral_suite,
    estimate_league_median_pitching_payroll,
)
from outgetter.sim.engine import (
    SimulationConfig,
    compute_paired_comparison,
    extract_team_schedule_dates,
    simulate_suite,
)
from outgetter.teams import MLB_TEAMS, build_team_staff_suite


def compute_mlb_calibration_audit(
    processed_dir: Path,
    seasons: Sequence[int],
    summary_df: pd.DataFrame,
) -> pd.DataFrame:
    """Compare simulated Control outcomes against real MLB team-season benchmarks."""
    rows: list[dict[str, object]] = []
    for yr in sorted(set(int(s) for s in seasons)):
        sched_path = processed_dir / f"schedules_{yr}.parquet"
        logs_path = processed_dir / f"pitcher_game_logs_{yr}.parquet"
        if not (sched_path.is_file() and logs_path.is_file()):
            continue

        sc = pd.read_parquet(sched_path)
        lg = pd.read_parquet(logs_path)
        if sc.empty or lg.empty:
            continue

        rpg = float((sc["home_score"] + sc["away_score"]).mean() / 2.0)
        home_ra = sc.groupby("home_team_id")["away_score"].sum()
        away_ra = sc.groupby("away_team_id")["home_score"].sum()
        team_ra = home_ra.add(away_ra, fill_value=0)
        all_scores = pd.concat([sc["home_score"], sc["away_score"]]).dropna().astype(float)
        var_to_mean = float(all_scores.var() / all_scores.mean()) if all_scores.mean() > 0 else 1.0

        game_ip = lg.groupby(["game_pk", "team_id"])["ip_decimal"].sum()
        extra_game_pct = float((game_ip > 9.01).mean() * 100.0)
        extra_inns_162 = float(np.maximum(0.0, game_ip - 9.0).mean() * 162.0)

        beyond13_ips: list[float] = []
        for _, grp in lg.groupby("team_id"):
            by_p = grp.groupby("player_id")["ip_decimal"].sum().sort_values(ascending=False)
            beyond13_ips.append(float(by_p.iloc[13:].sum()))
        mlb_beyond13 = float(np.mean(beyond13_ips)) if beyond13_ips else 0.0

        ctrl_rows = summary_df[(summary_df["season"] == yr) & (summary_df["strategy"] == "control")]
        if ctrl_rows.empty:
            continue
        for _, crow in ctrl_rows.iterrows():
            sim_ra = float(crow["runs_allowed_mean"])
            sim_extra = (
                float(crow["extra_innings_mean"]) if "extra_innings_mean" in crow.index else 0.0
            )
            mode_label = (
                "talent_neutral" if bool(crow["is_talent_neutral"]) else "empirical_cohorts"
            )
            rows.append(
                {
                    "season": yr,
                    "mode": mode_label,
                    "mlb_rpg": round(rpg, 3),
                    "mlb_team_ra_mean": round(float(team_ra.mean()), 1),
                    "mlb_team_ra_std": round(float(team_ra.std()), 1),
                    "mlb_score_var_to_mean": round(var_to_mean, 2),
                    "mlb_extra_game_pct": round(extra_game_pct, 2),
                    "mlb_extra_innings_per_162": round(extra_inns_162, 1),
                    "mlb_beyond_top13_ip": round(mlb_beyond13, 1),
                    "sim_control_ra_mean": round(sim_ra, 1),
                    "sim_control_extra_innings": round(sim_extra, 1),
                    "sim_control_aaa_ip": round(float(crow["aaa_innings_mean"]), 1),
                    "sim_control_il_days": round(float(crow["il_days_mean"]), 1),
                    "ra_diff_vs_mlb": round(sim_ra - float(team_ra.mean()), 1),
                    "extra_inn_diff_vs_mlb": round(sim_extra - extra_inns_162, 1),
                }
            )
    return pd.DataFrame(rows)


def run_roster_bootstrap(
    enriched_df: pd.DataFrame,
    schedule_dates: Sequence[date],
    il_rates_df: pd.DataFrame | None,
    season: int,
    config: SimulationConfig,
    n_rosters: int = 15,
    trials_per_roster: int = 40,
    seed: int = 42,
) -> pd.DataFrame:
    """Evaluate strategy stability across independent equal-payroll roster builds."""
    rows: list[dict[str, object]] = []
    for r_idx in range(n_rosters):
        roster_seed = seed + 100 * r_idx
        emp_suite = build_equal_payroll_staffs(
            enriched_df,
            season=season,
            hybrid_closer_count=config.hybrid_closer_count,
            seed=roster_seed,
        )
        tn_suite = build_talent_neutral_suite(emp_suite)
        run_cfg = replace(config, seed=roster_seed + 10_000, n_seasons=trials_per_roster)

        for suite in (emp_suite, tn_suite):
            outs, sums = simulate_suite(suite, schedule_dates, run_cfg, il_rates_df=il_rates_df)
            by_sum = {s.strategy: s for s in sums}
            ctrl_o = [o for o in outs if o.strategy == "control"]
            ta_o = [o for o in outs if o.strategy == "treatment_a"]
            tb_o = [o for o in outs if o.strategy == "treatment_b"]
            pair_a = compute_paired_comparison(ctrl_o, ta_o)
            pair_b = compute_paired_comparison(ctrl_o, tb_o)
            rows.append(
                {
                    "season": season,
                    "roster_idx": r_idx,
                    "is_talent_neutral": suite.is_talent_neutral,
                    "control_fip": round(by_sum["control"].mean_fip, 3),
                    "treatment_a_fip": round(by_sum["treatment_a"].mean_fip, 3),
                    "control_wins": round(by_sum["control"].pythag_wins_mean, 3),
                    "treatment_a_wins": round(by_sum["treatment_a"].pythag_wins_mean, 3),
                    "treatment_b_wins": round(by_sum["treatment_b"].pythag_wins_mean, 3),
                    "win_delta_a_vs_control": round(pair_a.win_delta_mean, 3),
                    "win_delta_b_vs_control": round(pair_b.win_delta_mean, 3),
                    "prob_a_beats_control": pair_a.prob_treatment_wins,
                    "ra_delta_a_vs_control": round(pair_a.ra_delta_mean, 2),
                }
            )
    return pd.DataFrame(rows)


def run_payroll_elasticity_sweep(
    enriched_df: pd.DataFrame,
    schedule_dates: Sequence[date],
    il_rates_df: pd.DataFrame | None,
    season: int,
    config: SimulationConfig,
    payroll_multipliers: Sequence[float] = (0.65, 0.85, 1.0, 1.25, 1.50),
    n_seasons: int = 150,
    seed: int = 42,
) -> pd.DataFrame:
    """Measure Treatment A minus Control deltas across payroll tiers (small to big market)."""
    base_payroll = estimate_league_median_pitching_payroll(enriched_df)
    rows: list[dict[str, object]] = []
    for m_idx, mult in enumerate(payroll_multipliers):
        target_pay = base_payroll * float(mult)
        emp_suite = build_equal_payroll_staffs(
            enriched_df,
            season=season,
            target_payroll_usd=target_pay,
            hybrid_closer_count=config.hybrid_closer_count,
            seed=seed + season + m_idx * 17,
        )
        tn_suite = build_talent_neutral_suite(emp_suite)
        run_cfg = replace(config, seed=seed + season + m_idx * 1000, n_seasons=n_seasons)

        for suite in (emp_suite, tn_suite):
            outs, sums = simulate_suite(suite, schedule_dates, run_cfg, il_rates_df=il_rates_df)
            by_sum = {s.strategy: s for s in sums}
            ctrl_o = [o for o in outs if o.strategy == "control"]
            ta_o = [o for o in outs if o.strategy == "treatment_a"]
            pair_a = compute_paired_comparison(ctrl_o, ta_o)
            rows.append(
                {
                    "season": season,
                    "payroll_multiplier": round(float(mult), 2),
                    "target_payroll_m": round(target_pay / 1_000_000.0, 2),
                    "is_talent_neutral": suite.is_talent_neutral,
                    "control_fip": round(by_sum["control"].mean_fip, 3),
                    "treatment_a_fip": round(by_sum["treatment_a"].mean_fip, 3),
                    "control_wins": round(by_sum["control"].pythag_wins_mean, 3),
                    "treatment_a_wins": round(by_sum["treatment_a"].pythag_wins_mean, 3),
                    "treatment_b_wins": round(by_sum["treatment_b"].pythag_wins_mean, 3),
                    "win_delta_a_vs_control": round(pair_a.win_delta_mean, 3),
                    "win_delta_a_ci95_low": round(pair_a.win_delta_ci95_low, 3),
                    "win_delta_a_ci95_high": round(pair_a.win_delta_ci95_high, 3),
                    "prob_a_beats_control": pair_a.prob_treatment_wins,
                    "aaa_ip_delta_a": round(pair_a.aaa_ip_delta_mean, 2),
                }
            )
    return pd.DataFrame(rows)


def run_league_team_replay(
    enriched_df: pd.DataFrame,
    sched_df: pd.DataFrame,
    il_rates_df: pd.DataFrame | None,
    season: int,
    config: SimulationConfig,
    n_seasons: int = 100,
) -> pd.DataFrame:
    """Replay every MLB club's actual top-13 pitchers under Control vs. Out-Getter rules."""
    rows: list[dict[str, object]] = []
    if "team_id" not in enriched_df.columns:
        return pd.DataFrame(rows)

    team_ids = sorted(
        int(t) for t in enriched_df["team_id"].dropna().unique() if int(t) in MLB_TEAMS
    )
    for tid in team_ids:
        club_count = int((enriched_df["team_id"] == tid).sum())
        if club_count < 13:
            continue
        suite, meta = build_team_staff_suite(
            enriched_df,
            team_id=tid,
            season=season,
            hybrid_closer_count=config.hybrid_closer_count,
        )
        team_dates = extract_team_schedule_dates(sched_df, team_id=tid)
        run_cfg = replace(config, seed=config.seed + tid, n_seasons=n_seasons)
        outs, sums = simulate_suite(suite, team_dates, run_cfg, il_rates_df=il_rates_df)
        by_sum = {s.strategy: s for s in sums}
        ctrl_o = [o for o in outs if o.strategy == "control"]
        ta_o = [o for o in outs if o.strategy == "treatment_a"]
        tb_o = [o for o in outs if o.strategy == "treatment_b"]
        pair_a = compute_paired_comparison(ctrl_o, ta_o)
        pair_b = compute_paired_comparison(ctrl_o, tb_o)
        rows.append(
            {
                "season": season,
                "team_id": tid,
                "team_abbr": meta["team_abbr"],
                "team_name": meta["team_name"],
                "roster_payroll_m": round(float(meta["roster_payroll_usd"]) / 1_000_000.0, 2),  # type: ignore[arg-type]
                "roster_mean_fip": meta["roster_mean_fip"],
                "control_wins": round(by_sum["control"].pythag_wins_mean, 3),
                "treatment_a_wins": round(by_sum["treatment_a"].pythag_wins_mean, 3),
                "treatment_b_wins": round(by_sum["treatment_b"].pythag_wins_mean, 3),
                "win_delta_a_vs_control": round(pair_a.win_delta_mean, 3),
                "win_delta_b_vs_control": round(pair_b.win_delta_mean, 3),
                "prob_a_beats_control": pair_a.prob_treatment_wins,
                "ra_delta_a_vs_control": round(pair_a.ra_delta_mean, 2),
                "aaa_ip_delta_a": round(pair_a.aaa_ip_delta_mean, 2),
                "tto3_ctrl_pct": round(by_sum["control"].tto3_plus_pct, 2),
                "live_side_sessions_a": round(by_sum["treatment_a"].live_side_sessions_mean, 2),
            }
        )
    df = pd.DataFrame(rows)
    if not df.empty:
        df = df.sort_values("win_delta_a_vs_control", ascending=False).reset_index(drop=True)
    return df
