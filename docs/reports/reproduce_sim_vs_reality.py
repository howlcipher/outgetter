"""Reproduce the 5-year (2022-2026) Outgetter Simulation vs. Reality study.

Compares Outgetter's same-roster Control simulation directly against observed
MLB regular-season outcomes (runs allowed, pitching-only Pythagorean wins,
own-offense team wins, extra innings, and pitching depth beyond the top 13
arms) across all 150 club-seasons (30 clubs x 5 seasons), then measures the
5-year Out-Getter (Treatment A) and Hybrid (Treatment B) counterfactuals.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import math
import statistics
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats

from outgetter.data.statcast_calibration import load_calibration
from outgetter.sim.engine import (
    SeasonSimOutcome,
    SimulationConfig,
    compute_paired_comparison,
    extract_team_schedule_dates,
    load_season_inputs,
    simulate_suite,
)
from outgetter.teams import MLB_TEAMS, build_team_staff_suite

ROOT = Path(__file__).resolve().parents[2]
SEASONS: tuple[int, ...] = (2022, 2023, 2024, 2025, 2026)
PYTHAG_EXP = 1.83


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _input_hashes(processed_dir: Path, seasons: Sequence[int]) -> dict[str, str]:
    files = [
        "empirical_calibration_2025.json",
        "sim_summary_all_seasons.parquet",
        "calibration_audit_all_seasons.parquet",
    ]
    for yr in seasons:
        files.extend(
            [
                f"schedules_{yr}.parquet",
                f"pitcher_game_logs_{yr}.parquet",
                f"pitcher_enriched_{yr}.parquet",
                f"il_rates_lagged_{yr}.parquet",
                f"il_transactions_{yr}.parquet",
            ]
        )
    hashes: dict[str, str] = {}
    for name in sorted(files):
        p = processed_dir / name
        if not p.is_file():
            raise FileNotFoundError(f"missing required processed input: {p}")
        hashes[name] = _sha256_file(p)
    return hashes


def _pythag(rs: float, ra: float, games: float = 162.0) -> float:
    rs_e = max(rs, 1.0) ** PYTHAG_EXP
    ra_e = max(ra, 1.0) ** PYTHAG_EXP
    return games * rs_e / (rs_e + ra_e)


def _error_metrics(actual: Sequence[float], predicted: Sequence[float]) -> dict[str, float]:
    a = np.asarray(actual, dtype=float)
    p = np.asarray(predicted, dtype=float)
    diff = p - a
    r_val = (
        float(stats.pearsonr(a, p).statistic)
        if len(a) >= 3 and np.std(a) > 0 and np.std(p) > 0
        else 0.0
    )
    rho_val = (
        float(stats.spearmanr(a, p).statistic)
        if len(a) >= 3 and np.std(a) > 0 and np.std(p) > 0
        else 0.0
    )
    return {
        "n": len(a),
        "actual_mean": round(float(np.mean(a)), 3),
        "sim_mean": round(float(np.mean(p)), 3),
        "actual_std": round(float(np.std(a, ddof=1)), 3) if len(a) >= 2 else 0.0,
        "sim_std": round(float(np.std(p, ddof=1)), 3) if len(p) >= 2 else 0.0,
        "mean_bias": round(float(np.mean(diff)), 3),
        "mae": round(float(np.mean(np.abs(diff))), 3),
        "rmse": round(float(np.sqrt(np.mean(diff**2))), 3),
        "pearson_r": round(r_val, 4),
        "spearman_rho": round(rho_val, 4),
        "r2": round(r_val**2, 4),
    }


def _extract_club_reality(
    sched_df: pd.DataFrame,
    logs_df: pd.DataFrame,
    team_id: int,
    season_lg_rs_162: float,
) -> dict[str, float | int]:
    home = sched_df[sched_df["home_team_id"] == team_id]
    away = sched_df[sched_df["away_team_id"] == team_id]
    games = len(home) + len(away)
    wins = int((home["home_score"] > home["away_score"]).sum()) + int(
        (away["away_score"] > away["home_score"]).sum()
    )
    losses = int((home["home_score"] < home["away_score"]).sum()) + int(
        (away["away_score"] < away["home_score"]).sum()
    )
    rs = float(home["home_score"].sum() + away["away_score"].sum())
    ra = float(home["away_score"].sum() + away["home_score"].sum())

    club_logs = logs_df[logs_df["team_id"] == team_id]
    game_ip = club_logs.groupby("game_pk")["ip_decimal"].sum()
    extra_inns = float(np.maximum(0.0, game_ip - 9.0).sum())
    by_pitcher = club_logs.groupby("player_id")["ip_decimal"].sum().sort_values(ascending=False)
    total_ip = float(by_pitcher.sum())
    top13_ip = float(by_pitcher.iloc[:13].sum())
    beyond13_ip = float(by_pitcher.iloc[13:].sum())

    return {
        "actual_games": int(games),
        "actual_wins": wins,
        "actual_losses": losses,
        "actual_rs": round(rs, 1),
        "actual_ra": round(ra, 1),
        "actual_pythag_wins_own_rs": round(_pythag(rs, ra, float(games)), 3),
        "actual_pythag_wins_lg_rs": round(_pythag(season_lg_rs_162, ra, 162.0), 3),
        "actual_extra_innings": round(extra_inns, 2),
        "actual_extra_innings_per_162": round(extra_inns * 162.0 / max(games, 1), 2),
        "actual_pitchers_used": int(len(by_pitcher)),
        "actual_total_ip": round(total_ip, 2),
        "actual_beyond_top13_ip": round(beyond13_ip, 2),
        "actual_top13_ip_share": round(top13_ip / max(total_ip, 1e-6), 4),
    }


def _recompute_paired(
    control: dict[int, SeasonSimOutcome],
    treatment: dict[int, SeasonSimOutcome],
) -> dict[str, float]:
    if control.keys() != treatment.keys():
        raise ValueError("mismatched trial IDs in raw-trial audit")
    trials = sorted(control)
    diffs = [treatment[i].pythagorean_wins - control[i].pythagorean_wins for i in trials]
    mean = statistics.mean(diffs)
    std = statistics.stdev(diffs)
    margin = 1.96 * std / math.sqrt(len(trials))

    def tto(row: SeasonSimOutcome) -> float:
        return row.tto3_plus_innings * 100.0 / max(row.total_innings, 1)

    return {
        "n_trials": float(len(trials)),
        "win_delta_mean": mean,
        "win_delta_std": std,
        "win_delta_ci95_low": mean - margin,
        "win_delta_ci95_high": mean + margin,
        "prob_treatment_wins": sum(d > 0 for d in diffs) / len(trials),
        "ra_delta_mean": statistics.mean(
            treatment[i].total_runs_allowed - control[i].total_runs_allowed for i in trials
        ),
        "aaa_ip_delta_mean": statistics.mean(
            treatment[i].aaa_innings - control[i].aaa_innings for i in trials
        ),
        "il_days_delta_mean": statistics.mean(
            treatment[i].il_days_lost - control[i].il_days_lost for i in trials
        ),
        "tto3_delta_pp": statistics.mean(tto(treatment[i]) - tto(control[i]) for i in trials),
    }


def _ci_class(low: float, high: float) -> str:
    if low > 0:
        return "positive"
    if high < 0:
        return "negative"
    return "uncertain"


def _row_digest(row: dict[str, Any]) -> str:
    encoded = json.dumps(row, sort_keys=True, allow_nan=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _simulate_club_season(
    season: int,
    team_id: int,
    enriched_df: pd.DataFrame,
    sched_df: pd.DataFrame,
    logs_df: pd.DataFrame,
    il_rates: pd.DataFrame | None,
    cal: Any,
    season_lg_rpg: float,
    n_seasons: int,
    seed: int,
) -> tuple[dict[str, Any], dict[str, dict[str, float]]]:
    suite, meta = build_team_staff_suite(
        enriched_df, team_id=team_id, season=season, hybrid_closer_count=2
    )
    dates = extract_team_schedule_dates(sched_df, team_id=team_id)
    cfg = SimulationConfig.from_calibration(
        cal,
        seed=seed,
        n_seasons=n_seasons,
        league_runs_per_game=season_lg_rpg,
    )
    outs, sums = simulate_suite(suite, dates, cfg, il_rates_df=il_rates)
    by_sum = {s.strategy: s for s in sums}
    by_out = {
        st: [o for o in outs if o.strategy == st]
        for st in ("control", "treatment_a", "treatment_b")
    }
    pair_a = compute_paired_comparison(by_out["control"], by_out["treatment_a"])
    pair_b = compute_paired_comparison(by_out["control"], by_out["treatment_b"])

    indexed = {st: {o.trial: o for o in rows} for st, rows in by_out.items()}
    recomputed: dict[str, dict[str, float]] = {}
    for st_name, reported in (("treatment_a", pair_a), ("treatment_b", pair_b)):
        calc = _recompute_paired(indexed["control"], indexed[st_name])
        for field in (
            "win_delta_mean",
            "win_delta_std",
            "win_delta_ci95_low",
            "win_delta_ci95_high",
            "prob_treatment_wins",
            "ra_delta_mean",
            "aaa_ip_delta_mean",
            "il_days_delta_mean",
            "tto3_delta_pp",
        ):
            if abs(calc[field] - float(getattr(reported, field))) > 0.0001:
                raise ValueError(
                    f"raw audit mismatch {season} {meta['team_abbr']} {st_name} {field}: "
                    f"{calc[field]} vs {getattr(reported, field)}"
                )
        recomputed[st_name] = {k: round(v, 4) for k, v in calc.items()}

    reality = _extract_club_reality(sched_df, logs_df, team_id, season_lg_rpg * 162.0)
    ctrl = by_sum["control"]
    ta = by_sum["treatment_a"]
    tb = by_sum["treatment_b"]
    actual_rs = float(reality["actual_rs"])
    actual_ra = float(reality["actual_ra"])
    sim_ctrl_wins_own_rs = _pythag(
        actual_rs, ctrl.runs_allowed_mean, float(reality["actual_games"])
    )
    sim_a_wins_own_rs = _pythag(actual_rs, ta.runs_allowed_mean, float(reality["actual_games"]))
    row: dict[str, Any] = {
        "season": season,
        "team_id": team_id,
        "team_abbr": str(meta["team_abbr"]),
        "team_name": str(meta["team_name"]),
        "seed": seed,
        "n_seasons": n_seasons,
        "roster_payroll_m": round(float(meta["roster_payroll_usd"]) / 1_000_000.0, 2),
        "roster_mean_fip": round(float(meta["roster_mean_fip"]), 3),
        "il_rate_method": (
            str(il_rates["rate_method"].iloc[0])
            if il_rates is not None and not il_rates.empty
            else "default"
        ),
        **reality,
        "sim_control_ra": round(ctrl.runs_allowed_mean, 2),
        "sim_control_ra_std": round(ctrl.runs_allowed_std, 2),
        "sim_control_wins_lg_rs": round(ctrl.pythag_wins_mean, 3),
        "sim_control_wins_own_rs": round(sim_ctrl_wins_own_rs, 3),
        "sim_control_aaa_ip": round(ctrl.aaa_innings_mean, 2),
        "sim_control_il_days": round(ctrl.il_days_mean, 2),
        "sim_control_extra_innings": round(ctrl.extra_innings_mean, 2),
        "sim_control_tto3_pct": round(ctrl.tto3_plus_pct, 2),
        "sim_a_ra": round(ta.runs_allowed_mean, 2),
        "sim_a_wins_lg_rs": round(ta.pythag_wins_mean, 3),
        "sim_a_wins_own_rs": round(sim_a_wins_own_rs, 3),
        "sim_a_aaa_ip": round(ta.aaa_innings_mean, 2),
        "sim_a_il_days": round(ta.il_days_mean, 2),
        "sim_a_extra_innings": round(ta.extra_innings_mean, 2),
        "sim_a_tto3_pct": round(ta.tto3_plus_pct, 2),
        "sim_a_live_ss": round(ta.live_side_sessions_mean, 2),
        "sim_b_ra": round(tb.runs_allowed_mean, 2),
        "sim_b_wins_lg_rs": round(tb.pythag_wins_mean, 3),
        "sim_b_aaa_ip": round(tb.aaa_innings_mean, 2),
        "sim_b_il_days": round(tb.il_days_mean, 2),
        "win_delta_a": round(pair_a.win_delta_mean, 3),
        "win_delta_a_ci95_low": round(pair_a.win_delta_ci95_low, 3),
        "win_delta_a_ci95_high": round(pair_a.win_delta_ci95_high, 3),
        "win_delta_a_class": _ci_class(pair_a.win_delta_ci95_low, pair_a.win_delta_ci95_high),
        "prob_a_beats_control": round(pair_a.prob_treatment_wins, 4),
        "ra_delta_a": round(pair_a.ra_delta_mean, 2),
        "aaa_ip_delta_a": round(pair_a.aaa_ip_delta_mean, 2),
        "il_days_delta_a": round(pair_a.il_days_delta_mean, 2),
        "tto3_delta_pp_a": round(pair_a.tto3_delta_pp, 2),
        "win_delta_b": round(pair_b.win_delta_mean, 3),
        "win_delta_b_ci95_low": round(pair_b.win_delta_ci95_low, 3),
        "win_delta_b_ci95_high": round(pair_b.win_delta_ci95_high, 3),
        "win_delta_b_class": _ci_class(pair_b.win_delta_ci95_low, pair_b.win_delta_ci95_high),
        "ra_residual_ctrl": round(ctrl.runs_allowed_mean - actual_ra, 2),
        "win_residual_own_rs_ctrl": round(sim_ctrl_wins_own_rs - float(reality["actual_wins"]), 2),
        "win_residual_lg_rs_ctrl": round(
            ctrl.pythag_wins_mean - float(reality["actual_pythag_wins_lg_rs"]), 2
        ),
        "depth_ip_residual_ctrl": round(
            ctrl.aaa_innings_mean - float(reality["actual_beyond_top13_ip"]), 2
        ),
        "extra_inn_residual_ctrl": round(
            ctrl.extra_innings_mean - float(reality["actual_extra_innings_per_162"]), 2
        ),
    }
    return row, recomputed


def _build_baseline_reconciliation(processed_dir: Path) -> dict[str, Any]:
    df = pd.read_parquet(processed_dir / "sim_summary_all_seasons.parquet")
    out: dict[str, Any] = {}
    for mode_flag, mode_key in ((True, "talent_neutral"), (False, "empirical_cohorts")):
        sub = df[df["is_talent_neutral"] == mode_flag]
        mode_map: dict[str, dict[str, float]] = {}
        for strat in ("control", "treatment_a", "treatment_b"):
            st_df = sub[sub["strategy"] == strat]
            if st_df.empty:
                continue
            mode_map[strat] = {
                "n_seasons_per_year": int(st_df["n_seasons"].iloc[0]),
                "mean_fip": round(float(st_df["mean_fip"].mean()), 3),
                "runs_allowed_mean": round(float(st_df["runs_allowed_mean"].mean()), 2),
                "pythag_wins_mean": round(float(st_df["pythag_wins_mean"].mean()), 3),
                "aaa_innings_mean": round(float(st_df["aaa_innings_mean"].mean()), 2),
                "il_days_mean": round(float(st_df["il_days_mean"].mean()), 2),
                "tto3_plus_pct": round(float(st_df["tto3_plus_pct"].mean()), 2),
                "extra_innings_mean": round(float(st_df["extra_innings_mean"].mean()), 2),
            }
        out[mode_key] = mode_map
    return out


def _summarize_group(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    return {
        "club_seasons": len(rows),
        "runs_allowed_vs_reality": _error_metrics(
            [float(r["actual_ra"]) for r in rows], [float(r["sim_control_ra"]) for r in rows]
        ),
        "pitching_wins_lg_rs_vs_reality": _error_metrics(
            [float(r["actual_pythag_wins_lg_rs"]) for r in rows],
            [float(r["sim_control_wins_lg_rs"]) for r in rows],
        ),
        "own_rs_wins_vs_actual_wins": _error_metrics(
            [float(r["actual_wins"]) for r in rows],
            [float(r["sim_control_wins_own_rs"]) for r in rows],
        ),
        "own_rs_wins_vs_actual_pythag": _error_metrics(
            [float(r["actual_pythag_wins_own_rs"]) for r in rows],
            [float(r["sim_control_wins_own_rs"]) for r in rows],
        ),
        "extra_innings_per_162_vs_reality": _error_metrics(
            [float(r["actual_extra_innings_per_162"]) for r in rows],
            [float(r["sim_control_extra_innings"]) for r in rows],
        ),
        "depth_ip_vs_reality": _error_metrics(
            [float(r["actual_beyond_top13_ip"]) for r in rows],
            [float(r["sim_control_aaa_ip"]) for r in rows],
        ),
        "counterfactual": {
            "win_delta_a_mean": round(float(np.mean([r["win_delta_a"] for r in rows])), 3),
            "win_delta_a_median": round(float(np.median([r["win_delta_a"] for r in rows])), 3),
            "win_delta_a_min": round(float(np.min([r["win_delta_a"] for r in rows])), 3),
            "win_delta_a_max": round(float(np.max([r["win_delta_a"] for r in rows])), 3),
            "win_delta_b_mean": round(float(np.mean([r["win_delta_b"] for r in rows])), 3),
            "club_seasons_a_positive": int(sum(float(r["win_delta_a"]) > 0 for r in rows)),
            "club_seasons_a_ci_positive": int(
                sum(r["win_delta_a_class"] == "positive" for r in rows)
            ),
            "club_seasons_b_ci_positive": int(
                sum(r["win_delta_b_class"] == "positive" for r in rows)
            ),
            "ra_delta_a_mean": round(float(np.mean([r["ra_delta_a"] for r in rows])), 2),
            "aaa_ip_delta_a_mean": round(float(np.mean([r["aaa_ip_delta_a"] for r in rows])), 2),
            "aaa_ip_reduced_count": int(sum(float(r["aaa_ip_delta_a"]) < 0 for r in rows)),
            "il_days_delta_a_mean": round(float(np.mean([r["il_days_delta_a"] for r in rows])), 2),
            "il_days_increased_count": int(sum(float(r["il_days_delta_a"]) > 0 for r in rows)),
            "tto3_delta_pp_a_mean": round(float(np.mean([r["tto3_delta_pp_a"] for r in rows])), 2),
            "live_ss_a_mean": round(float(np.mean([r["sim_a_live_ss"] for r in rows])), 2),
        },
    }


def run_study(
    processed_dir: Path,
    n_seasons: int,
    seed: int,
    alt_seed: int,
) -> dict[str, Any]:
    hashes_before = _input_hashes(processed_dir, SEASONS)
    cal = load_calibration(processed_dir / "empirical_calibration_2025.json", 2025)
    source_rev = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()

    club_rows: list[dict[str, Any]] = []
    season_lg_rpgs: dict[int, float] = {}
    season_lg_rpgs_exact: dict[int, float] = {}
    season_data: dict[
        int, tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame | None]
    ] = {}
    total_games = 0

    for yr in SEASONS:
        sched, enriched, il_rates = load_season_inputs(yr, processed_dir)
        logs = pd.read_parquet(processed_dir / f"pitcher_game_logs_{yr}.parquet")
        lg_rpg = float((sched["home_score"] + sched["away_score"]).mean() / 2.0)
        season_lg_rpgs_exact[yr] = lg_rpg
        season_lg_rpgs[yr] = round(lg_rpg, 4)
        season_data[yr] = (sched, enriched, logs, il_rates)
        total_games += len(sched)

        team_ids = sorted(
            int(t) for t in enriched["team_id"].dropna().unique() if int(t) in MLB_TEAMS
        )
        if len(team_ids) != 30:
            raise ValueError(f"season {yr} has {len(team_ids)} MLB clubs (expected 30)")
        for tid in team_ids:
            case_seed = seed + yr * 100 + tid
            row, _ = _simulate_club_season(
                season=yr,
                team_id=tid,
                enriched_df=enriched,
                sched_df=sched,
                logs_df=logs,
                il_rates=il_rates,
                cal=cal,
                season_lg_rpg=lg_rpg,
                n_seasons=n_seasons,
                seed=case_seed,
            )
            club_rows.append(row)
        print(
            f"[sim-vs-reality] season={yr} completed 30 clubs (n={n_seasons}, lg_rpg={lg_rpg:.3f})",
            flush=True,
        )

    # Stratified replay & alternate-seed audit (15 club-seasons: low/mid/high payroll per year)
    replay_cases: list[dict[str, Any]] = []
    exact_matches = 0
    alt_ci_changes = 0
    for yr in SEASONS:
        yr_rows = sorted(
            [r for r in club_rows if r["season"] == yr], key=lambda x: float(x["roster_payroll_m"])
        )
        picks = [yr_rows[0], yr_rows[len(yr_rows) // 2], yr_rows[-1]]
        sched, enriched, logs, il_rates = season_data[yr]
        for orig in picks:
            tid = int(orig["team_id"])
            replay_row, _ = _simulate_club_season(
                season=yr,
                team_id=tid,
                enriched_df=enriched,
                sched_df=sched,
                logs_df=logs,
                il_rates=il_rates,
                cal=cal,
                season_lg_rpg=season_lg_rpgs_exact[yr],
                n_seasons=n_seasons,
                seed=int(orig["seed"]),
            )
            matched = _row_digest(replay_row) == _row_digest(orig)
            if not matched:
                raise ValueError(f"replay digest mismatch for {yr} {orig['team_abbr']}")
            exact_matches += 1

            alt_row, _ = _simulate_club_season(
                season=yr,
                team_id=tid,
                enriched_df=enriched,
                sched_df=sched,
                logs_df=logs,
                il_rates=il_rates,
                cal=cal,
                season_lg_rpg=season_lg_rpgs_exact[yr],
                n_seasons=n_seasons,
                seed=alt_seed + yr * 100 + tid,
            )
            class_changed = alt_row["win_delta_a_class"] != orig["win_delta_a_class"]
            if class_changed:
                alt_ci_changes += 1
            replay_cases.append(
                {
                    "season": yr,
                    "team_abbr": orig["team_abbr"],
                    "tier": (
                        "low" if orig is picks[0] else ("median" if orig is picks[1] else "high")
                    ),
                    "exact_replay_match": matched,
                    "primary_sha256": _row_digest(orig),
                    "primary_win_delta_a": orig["win_delta_a"],
                    "primary_class_a": orig["win_delta_a_class"],
                    "alt_seed_win_delta_a": alt_row["win_delta_a"],
                    "alt_seed_class_a": alt_row["win_delta_a_class"],
                    "class_changed": class_changed,
                }
            )
    print(
        f"[sim-vs-reality] replay audit PASS: {exact_matches}/15 exact, "
        f"{alt_ci_changes}/15 alt-seed class changes",
        flush=True,
    )

    hashes_after = _input_hashes(processed_dir, SEASONS)
    if hashes_before != hashes_after:
        raise ValueError("processed input hashes changed during simulation run")

    by_season = {
        str(yr): {
            "league_rpg": season_lg_rpgs[yr],
            **_summarize_group([r for r in club_rows if r["season"] == yr]),
        }
        for yr in SEASONS
    }

    franchises: list[dict[str, Any]] = []
    for tid, (abbr, name) in sorted(MLB_TEAMS.items(), key=lambda kv: kv[1][0]):
        sub = [r for r in club_rows if int(r["team_id"]) == tid]
        deltas = [float(r["win_delta_a"]) for r in sub]
        franchises.append(
            {
                "team_abbr": abbr,
                "team_name": name,
                "mean_payroll_m": round(float(np.mean([r["roster_payroll_m"] for r in sub])), 2),
                "mean_actual_ra": round(float(np.mean([r["actual_ra"] for r in sub])), 1),
                "mean_sim_control_ra": round(float(np.mean([r["sim_control_ra"] for r in sub])), 1),
                "mean_ra_error": round(float(np.mean([r["ra_residual_ctrl"] for r in sub])), 1),
                "mean_win_delta_a": round(float(np.mean(deltas)), 3),
                "min_win_delta_a": round(float(np.min(deltas)), 3),
                "max_win_delta_a": round(float(np.max(deltas)), 3),
                "positive_seasons": int(sum(d > 0 for d in deltas)),
                "mean_aaa_ip_delta_a": round(float(np.mean([r["aaa_ip_delta_a"] for r in sub])), 1),
                "mean_il_days_delta_a": round(
                    float(np.mean([r["il_days_delta_a"] for r in sub])), 1
                ),
            }
        )
    franchises.sort(key=lambda x: float(x["mean_win_delta_a"]), reverse=True)

    sorted_by_pay = sorted(club_rows, key=lambda r: float(r["roster_payroll_m"]))
    quartiles: list[dict[str, Any]] = []
    edges = [0, 38, 75, 113, 150]
    for q_idx in range(4):
        sub = sorted_by_pay[edges[q_idx] : edges[q_idx + 1]]
        summary = _summarize_group(sub)
        quartiles.append(
            {
                "quartile": f"Q{q_idx + 1}",
                "payroll_range_m": [
                    float(sub[0]["roster_payroll_m"]),
                    float(sub[-1]["roster_payroll_m"]),
                ],
                "club_seasons": len(sub),
                "mean_payroll_m": round(float(np.mean([r["roster_payroll_m"] for r in sub])), 2),
                "ra_mae": summary["runs_allowed_vs_reality"]["mae"],
                "ra_bias": summary["runs_allowed_vs_reality"]["mean_bias"],
                "win_delta_a_mean": summary["counterfactual"]["win_delta_a_mean"],
                "win_delta_b_mean": summary["counterfactual"]["win_delta_b_mean"],
                "club_seasons_a_ci_positive": summary["counterfactual"][
                    "club_seasons_a_ci_positive"
                ],
                "aaa_ip_delta_a_mean": summary["counterfactual"]["aaa_ip_delta_a_mean"],
                "il_days_delta_a_mean": summary["counterfactual"]["il_days_delta_a_mean"],
            }
        )

    sorted_res = sorted(club_rows, key=lambda r: float(r["ra_residual_ctrl"]))
    residual_cols = (
        "season",
        "team_abbr",
        "team_name",
        "actual_ra",
        "sim_control_ra",
        "ra_residual_ctrl",
        "roster_mean_fip",
        "actual_beyond_top13_ip",
        "sim_control_aaa_ip",
    )
    largest_negative = [{k: r[k] for k in residual_cols} for r in sorted_res[:5]]
    largest_positive = [{k: r[k] for k in residual_cols} for r in sorted_res[-5:][::-1]]

    versions = {
        pkg: importlib.metadata.version(pkg)
        for pkg in ("outgetter", "pandas", "numpy", "scipy", "matplotlib")
    }
    return {
        "schema": "outgetter.sim_vs_reality_study/v1",
        "source_revision": source_rev,
        "python": sys.version.split()[0],
        "versions": versions,
        "seasons": list(SEASONS),
        "total_mlb_games": total_games,
        "inputs": {
            "n_seasons_per_club_season": n_seasons,
            "primary_seed_base": seed,
            "alternate_seed_base": alt_seed,
            "rolling_3day_max_pitches": 45,
            "rolling_5day_max_pitches": 85,
            "live_side_session_max_pitches": 22,
            "hybrid_closer_count": 2,
            "replacement_fip": 4.65,
            "calibration_source": cal.calibration_source,
            "tto_multipliers": list(cal.tto_multipliers),
            "il_rate_method": "prior_season_lagged",
        },
        "input_sha256": hashes_before,
        "overall": _summarize_group(club_rows),
        "by_season": by_season,
        "payroll_quartiles": quartiles,
        "franchises_5yr": franchises,
        "baseline_1000_trial_reconciliation": _build_baseline_reconciliation(processed_dir),
        "largest_ra_residuals": {
            "sim_below_actual_top5": largest_negative,
            "sim_above_actual_top5": largest_positive,
        },
        "reproducibility_audit": {
            "cases_checked": len(replay_cases),
            "exact_replay_matches": exact_matches,
            "alt_seed_ci_class_changes": alt_ci_changes,
            "cases": replay_cases,
        },
        "raw_trial_audit": {
            "status": "PASS",
            "cases": len(club_rows),
            "paired_comparisons": len(club_rows) * 2,
            "max_tolerance": 0.0001,
            "method": (
                "Independent Python statistics recomputation over trial-indexed "
                "SeasonSimOutcome objects for every Treatment A and B comparison."
            ),
        },
        "input_hashes_unchanged": True,
        "club_seasons": club_rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--processed-dir", type=Path, default=ROOT / "data/processed")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--n-seasons", type=int, default=60)
    parser.add_argument("--seed", type=int, default=777)
    parser.add_argument("--alt-seed", type=int, default=2026)
    args = parser.parse_args()

    payload = run_study(
        processed_dir=args.processed_dir.resolve(),
        n_seasons=args.n_seasons,
        seed=args.seed,
        alt_seed=args.alt_seed,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(payload, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8"
    )
    size = args.output.stat().st_size
    print(f"[sim-vs-reality] wrote {args.output} ({size:,} bytes)", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
