"""Versioned CLI and programmatic JSON interface for AI agents interacting with outgetter.

Provides deterministic, offline capabilities discovery, plain-English + structured
brief exports, bounded sandbox simulation runs logged to ``logs/run_journal.jsonl``,
and journal inspection. All diagnostic logs route to ``stderr`` so ``stdout``
remains pure JSON for agent consumption.
"""

from __future__ import annotations

import argparse
import json
import math
import time
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from outgetter.cohorts import (
    build_equal_payroll_staffs,
    build_talent_neutral_suite,
    estimate_league_median_pitching_payroll,
)
from outgetter.data.statcast_calibration import load_calibration
from outgetter.glossary import GLOSSARY
from outgetter.journal import (
    JournalEntry,
    append_ai_opinion,
    append_journal_entry,
    configure_logging,
    read_journal_entries,
)
from outgetter.sim.engine import (
    SimulationConfig,
    compute_paired_comparison,
    extract_team_schedule_dates,
    load_season_inputs,
    simulate_suite,
)
from outgetter.teams import build_team_staff_suite, list_mlb_teams, resolve_team

VERSION = "0.3.0"
DEFAULT_PROCESSED_DIR = Path("data/processed")
DEFAULT_DEMO_DIR = Path("data/demo")

PARAMETER_BOUNDS: dict[str, dict[str, Any]] = {
    "season": {"type": "int", "description": "MLB season with local processed Parquet cache."},
    "n_seasons": {"type": "int", "min": 10, "max": 500, "default": 150},
    "rolling_5day_max_pitches": {"type": "int", "min": 45, "max": 120, "default": 85},
    "rolling_3day_max_pitches": {
        "type": "int",
        "min": 20,
        "max": 120,
        "constraint": "<= rolling_5day_max_pitches",
        "default": 45,
    },
    "live_side_session_max_pitches": {"type": "int", "min": 0, "max": 30, "default": 22},
    "hybrid_closer_count": {"type": "int", "min": 0, "max": 4, "default": 2},
    "payroll_multiplier": {"type": "float", "min": 0.5, "max": 1.75, "default": 1.0},
    "run_dispersion_vm": {"type": "float", "min": 1.0, "max": 3.5, "default": 2.25},
    "talent_neutral": {"type": "bool", "default": True},
    "enable_platoon_matching": {"type": "bool", "default": True},
    "enable_extra_innings": {"type": "bool", "default": True},
    "seed": {"type": "int", "default": 777},
}

DEFAULT_CAVEATS: list[str] = [
    (
        "Pythagorean wins hold team offense constant at league average to isolate "
        "pitching-staff run prevention."
    ),
    (
        "Public Spotrac contract AAVs cover most MLB pitchers; remaining arms use a "
        "labeled deterministic market-model proxy."
    ),
    (
        "Empirical mode compares actual MLB swingmen against starters and relievers, "
        "so FIP selection bias favors Control; Talent-Neutral isolates pure deployment."
    ),
    (
        "Simulation models calendar-day fatigue, empirical IL hazard, and platoon "
        "pockets, but does not model biomechanics, pitch-shape wear, or trades."
    ),
]


def resolve_runtime_data_dir(
    processed_dir: Path = DEFAULT_PROCESSED_DIR,
    demo_dir: Path = DEFAULT_DEMO_DIR,
) -> tuple[Path, bool]:
    """Return ``(data_dir, is_demo)``, preferring full local cache over ``data/demo/``."""
    if (processed_dir / "sim_summary_all_seasons.parquet").is_file():
        return processed_dir, False
    if (demo_dir / "sim_summary_all_seasons.parquet").is_file():
        return demo_dir, True
    return processed_dir, False


def _cached_processed_seasons(processed_dir: Path) -> list[int]:
    seasons: list[int] = []
    if not processed_dir.is_dir():
        return seasons
    for path in sorted(processed_dir.glob("pitcher_enriched_*.parquet")):
        stem = path.stem.replace("pitcher_enriched_", "")
        if stem.isdigit():
            yr = int(stem)
            if (processed_dir / f"schedules_{yr}.parquet").is_file():
                seasons.append(yr)
    return seasons


def _available_summary_seasons(data_dir: Path) -> list[int]:
    path = data_dir / "sim_summary_all_seasons.parquet"
    if not path.is_file():
        return []
    df = pd.read_parquet(path)
    return sorted(int(s) for s in df["season"].unique())


def build_capabilities_payload(
    data_dir: Path | None = None,
    processed_dir: Path = DEFAULT_PROCESSED_DIR,
    demo_dir: Path = DEFAULT_DEMO_DIR,
) -> dict[str, object]:
    """Return versioned discovery metadata describing CLI/API contracts and guardrails."""
    if data_dir is None:
        resolved_dir, is_demo = resolve_runtime_data_dir(processed_dir, demo_dir)
    else:
        resolved_dir = data_dir
        is_demo = resolved_dir.resolve() == demo_dir.resolve()

    proc_seasons = _cached_processed_seasons(processed_dir)
    sum_seasons = _available_summary_seasons(resolved_dir)
    return {
        "schema": "outgetter.capabilities/v1",
        "version": VERSION,
        "data_source": "demo" if is_demo else "processed",
        "cached_seasons": sum_seasons,
        "live_simulation_seasons": proc_seasons,
        "live_simulation_available": len(proc_seasons) > 0,
        "cli_commands": [
            "outgetter-ai describe --json",
            "outgetter-ai summary --season all --mode talent_neutral --json",
            "outgetter-ai review --season all --json",
            "outgetter-ai teams --season 2025 --json",
            "outgetter-ai team --team DET --season 2025 --n-seasons 150 --json",
            "outgetter-ai simulate --season 2025 --budget-5d 85 --n-seasons 150 --json",
            (
                "outgetter-ai note --actor <agent> --verdict APPROVE_WITH_CAVEATS "
                "--summary '...' --json"
            ),
            "outgetter-ai journal --limit 20 --json",
            "outgetter-ai serve --host 127.0.0.1 --port 8765",
        ],
        "http_endpoints": [
            {"method": "GET", "path": "/health"},
            {"method": "GET", "path": "/openapi.json"},
            {"method": "GET", "path": "/api/v1/capabilities"},
            {"method": "GET", "path": "/api/v1/brief?season=all&mode=talent_neutral"},
            {"method": "GET", "path": "/api/v1/review?season=all"},
            {"method": "GET", "path": "/api/v1/teams?season=2025"},
            {"method": "GET", "path": "/api/v1/journal?limit=20"},
            {"method": "POST", "path": "/api/v1/journal"},
            {"method": "POST", "path": "/api/v1/simulate"},
            {"method": "POST", "path": "/api/v1/team-simulate"},
        ],
        "parameter_bounds": PARAMETER_BOUNDS,
        "glossary": GLOSSARY,
        "ai_opinion_guardrails": {
            "supported_claims": [
                "Directional deployment effects holding talent and base IL hazard constant.",
                "Contrast between Empirical real-roster selection bias and Talent-Neutral parity.",
                "Sensitivity to TTO3+ penalty, rolling 5-day pitch budgets, and high-stress rest.",
                "Agreement/divergence vs. real 2022-2026 MLB runs, extra innings, and depth IP.",
            ],
            "unsupported_claims": [
                "Guaranteed real-world MLB win increases without converting starter-caliber arms.",
                "Biomechanics or Tommy John injury causation from pitch-count thresholds alone.",
                "Exact contract valuations for pitchers tagged estimated_market_model.",
            ],
            "recommended_review_steps": [
                "Inspect mlb_realism_audit before interpreting win deltas.",
                "Compare Empirical Cohorts vs. Talent-Neutral Counterfactual side by side.",
                "Check roster_bootstrap_summary to verify effects survive roster resampling.",
                "Read caveats and note whether data_source is 'demo' or 'processed'.",
            ],
        },
    }


def _compute_paired_from_outcomes_df(
    outcomes_df: pd.DataFrame,
    is_tn: bool,
    season_filter: int | None,
) -> dict[str, dict[str, object]]:
    if outcomes_df.empty:
        return {}
    df = outcomes_df[outcomes_df["is_talent_neutral"] == is_tn].copy()
    if season_filter is not None and "season" in df.columns:
        df = df[df["season"] == season_filter]
    if df.empty or "trial" not in df.columns:
        return {}

    key_cols = ["season", "trial"] if "season" in df.columns else ["trial"]
    ctrl = df[df["strategy"] == "control"].set_index(key_cols)
    if ctrl.empty:
        return {}

    paired_out: dict[str, dict[str, object]] = {}
    for trt_name in ("treatment_a", "treatment_b"):
        trt = df[df["strategy"] == trt_name].set_index(key_cols)
        shared = ctrl.index.intersection(trt.index)
        if len(shared) == 0:
            continue
        c_sub = ctrl.loc[shared]
        t_sub = trt.loc[shared]
        w_diff = (t_sub["pythagorean_wins"] - c_sub["pythagorean_wins"]).to_numpy(dtype=float)
        n = len(w_diff)
        mean_d = float(w_diff.mean())
        std_d = float(w_diff.std(ddof=1)) if n > 1 else 0.0
        se_d = std_d / math.sqrt(n) if n > 1 else 0.0
        ra_diff = (t_sub["total_runs_allowed"] - c_sub["total_runs_allowed"]).to_numpy(dtype=float)
        aaa_diff = (t_sub["aaa_innings"] - c_sub["aaa_innings"]).to_numpy(dtype=float)
        il_diff = (t_sub["il_days_lost"] - c_sub["il_days_lost"]).to_numpy(dtype=float)
        c_tto = (
            c_sub["tto3_plus_innings"] * 100.0 / c_sub["total_innings"].clip(lower=1)
        ).to_numpy(dtype=float)
        t_tto = (
            t_sub["tto3_plus_innings"] * 100.0 / t_sub["total_innings"].clip(lower=1)
        ).to_numpy(dtype=float)
        paired_out[f"{trt_name}_vs_control"] = {
            "n_trials": n,
            "win_delta_mean": round(mean_d, 3),
            "win_delta_std": round(std_d, 3),
            "win_delta_ci95_low": round(mean_d - 1.96 * se_d, 3),
            "win_delta_ci95_high": round(mean_d + 1.96 * se_d, 3),
            "prob_treatment_wins": round(float(np.mean(w_diff > 0.0)), 4),
            "ra_delta_mean": round(float(ra_diff.mean()), 2),
            "aaa_ip_delta_mean": round(float(aaa_diff.mean()), 2),
            "il_days_delta_mean": round(float(il_diff.mean()), 2),
            "tto3_delta_pp": round(float((t_tto - c_tto).mean()), 2),
        }
    return paired_out


def _summarize_bootstrap(boot_df: pd.DataFrame, is_tn: bool) -> dict[str, object]:
    if boot_df.empty:
        return {}
    sub = boot_df[boot_df["is_talent_neutral"] == is_tn]
    if sub.empty:
        return {}
    deltas = sub["win_delta_a_vs_control"].to_numpy(dtype=float)
    return {
        "n_rosters": int(len(sub)),
        "season": int(sub["season"].iloc[0]),
        "win_delta_a_mean": round(float(deltas.mean()), 3),
        "win_delta_a_min": round(float(deltas.min()), 3),
        "win_delta_a_max": round(float(deltas.max()), 3),
        "share_rosters_favoring_a": round(float(np.mean(deltas > 0.0)), 3),
        "mean_prob_a_beats_control": round(float(sub["prob_a_beats_control"].mean()), 3),
    }


def _load_outcomes_for_brief(data_dir: Path, is_demo: bool) -> pd.DataFrame:
    if is_demo:
        sample_p = data_dir / "sim_outcomes_sample.parquet"
        return pd.read_parquet(sample_p) if sample_p.is_file() else pd.DataFrame()
    files = sorted(data_dir.glob("sim_outcomes_*.parquet"))
    if not files:
        return pd.DataFrame()
    return pd.concat([pd.read_parquet(p) for p in files], ignore_index=True)


def _format_plain_english_brief(
    scope: str,
    mode: str,
    strategies: dict[str, dict[str, object]],
    paired: dict[str, dict[str, object]],
) -> list[str]:
    if "control" not in strategies or "treatment_a" not in strategies:
        return ["No complete Control vs. Treatment A comparison is available for this scope."]
    ctrl = strategies["control"]
    ta = strategies["treatment_a"]
    w_c = float(ctrl["pythag_wins_mean"])  # type: ignore[arg-type]
    w_a = float(ta["pythag_wins_mean"])  # type: ignore[arg-type]
    dw = w_a - w_c
    aaa_c = float(ctrl["aaa_innings_mean"])  # type: ignore[arg-type]
    aaa_a = float(ta["aaa_innings_mean"])  # type: ignore[arg-type]
    tto_c = float(ctrl["tto3_plus_pct"])  # type: ignore[arg-type]
    tto_a = float(ta["tto3_plus_pct"])  # type: ignore[arg-type]

    leader = "Treatment A (13 Out-Getters)" if dw >= 0 else "Control (5 SP + 8 RP)"
    sentences = [
        (
            f"For {scope} in {mode.replace('_', ' ')} mode, {leader} averages "
            f"{max(w_a, w_c):.2f} Pythagorean wins ({abs(dw):.2f} wins ahead of the "
            f"alternative at the same payroll)."
        ),
        (
            f"Treatment A trims 3rd-time-through-the-order exposure from {tto_c:.1f}% to "
            f"{tto_a:.1f}% and shifts emergency AAA innings from {aaa_c:.1f} to {aaa_a:.1f} IP."
        ),
    ]
    pa = paired.get("treatment_a_vs_control")
    if pa:
        prob_val = float(pa["prob_treatment_wins"])  # type: ignore[arg-type]
        lo_val = float(pa["win_delta_ci95_low"])  # type: ignore[arg-type]
        hi_val = float(pa["win_delta_ci95_high"])  # type: ignore[arg-type]
        sentences.append(
            f"Across {pa['n_trials']} paired trials, Treatment A beats Control in "
            f"{prob_val * 100.0:.1f}% of seasons "
            f"(95% CI: {lo_val:+.2f} to {hi_val:+.2f} wins)."
        )
    if mode == "empirical_cohorts":
        sentences.append(
            "In real MLB rosters, starters carry stronger historical FIP than swingmen; "
            "compare against Talent-Neutral mode to separate roster quality from deployment."
        )
    return sentences


def build_summary_brief(
    season: int | str = "all",
    mode: str = "talent_neutral",
    data_dir: Path | None = None,
    processed_dir: Path = DEFAULT_PROCESSED_DIR,
    demo_dir: Path = DEFAULT_DEMO_DIR,
) -> dict[str, object]:
    """Build a versioned JSON brief summarizing cached results for humans and AI agents."""
    if mode not in ("talent_neutral", "empirical_cohorts", "empirical"):
        raise ValueError(f"invalid mode {mode!r}; expected 'talent_neutral' or 'empirical_cohorts'")
    norm_mode = "talent_neutral" if mode == "talent_neutral" else "empirical_cohorts"
    is_tn = norm_mode == "talent_neutral"

    if data_dir is None:
        resolved_dir, is_demo = resolve_runtime_data_dir(processed_dir, demo_dir)
    else:
        resolved_dir = data_dir
        is_demo = resolved_dir.resolve() == demo_dir.resolve()

    summary_path = resolved_dir / "sim_summary_all_seasons.parquet"
    if not summary_path.is_file():
        raise FileNotFoundError(f"no sim_summary_all_seasons.parquet found in {resolved_dir}")

    summary_df = pd.read_parquet(summary_path)
    season_filter: int | None = None
    if str(season).lower() != "all":
        try:
            season_filter = int(season)
        except ValueError as exc:
            raise ValueError(f"invalid season {season!r}; expected integer or 'all'") from exc
        if season_filter not in set(int(s) for s in summary_df["season"].unique()):
            raise ValueError(f"season {season_filter} not found in cached summaries")

    filt = summary_df[summary_df["is_talent_neutral"] == is_tn].copy()
    if season_filter is not None:
        filt = filt[filt["season"] == season_filter]
    if filt.empty:
        raise ValueError(f"no summary rows for season={season!r}, mode={norm_mode!r}")

    strategies: dict[str, dict[str, object]] = {}
    for strat_code, grp in filt.groupby("strategy"):
        extra_mean = (
            float(grp["extra_innings_mean"].mean()) if "extra_innings_mean" in grp.columns else 0.0
        )
        strategies[str(strat_code)] = {
            "seasons_included": sorted(int(s) for s in grp["season"].unique()),
            "n_seasons_per_year": int(grp["n_seasons"].mean()),
            "payroll_usd_mean": round(float(grp["actual_payroll_usd"].mean()), 0),
            "mean_fip": round(float(grp["mean_fip"].mean()), 3),
            "runs_allowed_mean": round(float(grp["runs_allowed_mean"].mean()), 2),
            "pythag_wins_mean": round(float(grp["pythag_wins_mean"].mean()), 2),
            "pythag_wins_p10": round(float(grp["pythag_wins_p10"].mean()), 2),
            "pythag_wins_p50": round(float(grp["pythag_wins_p50"].mean()), 2),
            "pythag_wins_p90": round(float(grp["pythag_wins_p90"].mean()), 2),
            "il_days_mean": round(float(grp["il_days_mean"].mean()), 2),
            "aaa_innings_mean": round(float(grp["aaa_innings_mean"].mean()), 2),
            "hl_ra9_7_9": round(float(grp["hl_ra9_7_9"].mean()), 2),
            "live_side_sessions_mean": round(float(grp["live_side_sessions_mean"].mean()), 2),
            "tto3_plus_pct": round(float(grp["tto3_plus_pct"].mean()), 2),
            "extra_innings_mean": round(extra_mean, 2),
        }

    outcomes_df = _load_outcomes_for_brief(resolved_dir, is_demo)
    paired = _compute_paired_from_outcomes_df(outcomes_df, is_tn, season_filter)

    audit_path = resolved_dir / "calibration_audit_all_seasons.parquet"
    mlb_audit: list[dict[str, object]] = []
    if audit_path.is_file():
        adf = pd.read_parquet(audit_path)
        if season_filter is not None:
            adf = adf[adf["season"] == season_filter]
        adf = adf[adf["mode"] == norm_mode]
        mlb_audit = [{str(k): v for k, v in rec.items()} for rec in adf.to_dict(orient="records")]

    boot_path = resolved_dir / "roster_bootstrap_2025.parquet"
    boot_summary = (
        _summarize_bootstrap(pd.read_parquet(boot_path), is_tn) if boot_path.is_file() else {}
    )

    elast_path = resolved_dir / "payroll_elasticity_2025.parquet"
    elast_rows: list[dict[str, object]] = []
    if elast_path.is_file():
        edf = pd.read_parquet(elast_path)
        edf = edf[edf["is_talent_neutral"] == is_tn]
        elast_rows = [{str(k): v for k, v in rec.items()} for rec in edf.to_dict(orient="records")]

    sens_path = resolved_dir / "sim_sensitivity_2025.parquet"
    sens_bounds: dict[str, dict[str, float]] = {}
    if sens_path.is_file():
        sdf = pd.read_parquet(sens_path)
        for grid_name, gdf in sdf.groupby("grid_name"):
            sens_bounds[str(grid_name)] = {
                "min_win_delta": round(float(gdf["win_delta_a_vs_control"].min()), 3),
                "max_win_delta": round(float(gdf["win_delta_a_vs_control"].max()), 3),
            }

    cal = load_calibration(resolved_dir / "empirical_calibration_2025.json", 2025)
    scope_label = "2022-2026" if season_filter is None else str(season_filter)
    return {
        "schema": "outgetter.summary/v1",
        "scope": scope_label,
        "mode": norm_mode,
        "data_source": "demo" if is_demo else "processed",
        "strategies": strategies,
        "paired_comparisons": paired,
        "mlb_realism_audit": mlb_audit,
        "roster_bootstrap_summary": boot_summary,
        "payroll_elasticity": elast_rows,
        "sensitivity_bounds": sens_bounds,
        "empirical_calibration": asdict(cal),
        "plain_english_summary": _format_plain_english_brief(
            scope_label, norm_mode, strategies, paired
        ),
        "caveats": DEFAULT_CAVEATS,
        "ai_opinion_questions": [
            (
                "Does Treatment A's Talent-Neutral edge exceed noise in the paired 95% CI "
                "and bootstrap?"
            ),
            (
                "How closely does simulated Control match actual MLB RA and extra innings "
                "in the audit?"
            ),
            "What would an MLB front office need to spend in Empirical mode to close the FIP gap?",
            (
                "Which parameter in sensitivity_bounds poses the greatest risk of falsifying "
                "the thesis?"
            ),
        ],
    }


def _validate_sim_params(params: dict[str, Any], processed_dir: Path) -> dict[str, Any]:
    raw_season = params.get("season", 2025)
    try:
        season = int(raw_season)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"invalid season: {raw_season!r}") from exc

    sched_p = processed_dir / f"schedules_{season}.parquet"
    enr_p = processed_dir / f"pitcher_enriched_{season}.parquet"
    if not (sched_p.is_file() and enr_p.is_file()):
        raise FileNotFoundError(
            f"processed cache for season {season} not found under {processed_dir}"
        )

    def _int_bound(key: str, default: int, lo: int, hi: int) -> int:
        val = int(params.get(key, default))
        if not lo <= val <= hi:
            raise ValueError(f"{key}={val} out of bounds [{lo}, {hi}]")
        return val

    def _float_bound(key: str, default: float, lo: float, hi: float) -> float:
        val = float(params.get(key, default))
        if not lo <= val <= hi:
            raise ValueError(f"{key}={val} out of bounds [{lo}, {hi}]")
        return val

    budget_5d = _int_bound("rolling_5day_max_pitches", 85, 45, 120)
    budget_3d = _int_bound("rolling_3day_max_pitches", min(45, budget_5d), 20, 120)
    if budget_3d > budget_5d:
        raise ValueError(
            f"rolling_3day_max_pitches={budget_3d} must be <= rolling_5day_max_pitches={budget_5d}"
        )

    return {
        "season": season,
        "n_seasons": _int_bound("n_seasons", 150, 10, 500),
        "rolling_5day_max_pitches": budget_5d,
        "rolling_3day_max_pitches": budget_3d,
        "live_side_session_max_pitches": _int_bound("live_side_session_max_pitches", 22, 0, 30),
        "hybrid_closer_count": _int_bound("hybrid_closer_count", 2, 0, 4),
        "payroll_multiplier": _float_bound("payroll_multiplier", 1.0, 0.5, 1.75),
        "run_dispersion_vm": _float_bound("run_dispersion_vm", 2.25, 1.0, 3.5),
        "talent_neutral": bool(params.get("talent_neutral", True)),
        "enable_platoon_matching": bool(params.get("enable_platoon_matching", True)),
        "enable_extra_innings": bool(params.get("enable_extra_innings", True)),
        "seed": int(params.get("seed", 777)),
        "notes": str(params.get("notes", "")).strip()[:500],
    }


def run_ai_simulation(
    params: dict[str, object],
    processed_dir: Path = DEFAULT_PROCESSED_DIR,
    journal_path: Path | None = None,
    actor: str = "ai_cli",
) -> dict[str, object]:
    """Run a validated offline CRN simulation suite and append a journal record."""
    from outgetter.sim.engine import compute_paired_comparison

    clean = _validate_sim_params(params, processed_dir)
    season = int(clean["season"])
    t0 = time.perf_counter()

    sched_df, enriched_df, il_rates_df = load_season_inputs(season, processed_dir)
    base_payroll = estimate_league_median_pitching_payroll(enriched_df)
    target_payroll = base_payroll * float(clean["payroll_multiplier"])
    suite = build_equal_payroll_staffs(
        enriched_df,
        season=season,
        target_payroll_usd=target_payroll,
        hybrid_closer_count=int(clean["hybrid_closer_count"]),
        seed=42 + season,
    )
    if clean["talent_neutral"]:
        suite = build_talent_neutral_suite(suite)

    cal = load_calibration(processed_dir / f"empirical_calibration_{season}.json", season)
    ss_cap = int(clean["live_side_session_max_pitches"])
    cfg = SimulationConfig.from_calibration(
        cal,
        seed=int(clean["seed"]),
        n_seasons=int(clean["n_seasons"]),
        rolling_3day_max_pitches=int(clean["rolling_3day_max_pitches"]),
        rolling_5day_max_pitches=int(clean["rolling_5day_max_pitches"]),
        enable_live_side_sessions=ss_cap > 0,
        live_side_session_max_pitches=ss_cap,
        live_side_session_next_day_max_pitches=ss_cap,
        hybrid_closer_count=int(clean["hybrid_closer_count"]),
        run_dispersion_vm=float(clean["run_dispersion_vm"]),
        enable_platoon_matching=bool(clean["enable_platoon_matching"]),
        enable_extra_innings=bool(clean["enable_extra_innings"]),
    )

    outs, sums = simulate_suite(
        suite, extract_team_schedule_dates(sched_df), cfg, il_rates_df=il_rates_df
    )
    ctrl_o = [o for o in outs if o.strategy == "control"]
    ta_o = [o for o in outs if o.strategy == "treatment_a"]
    tb_o = [o for o in outs if o.strategy == "treatment_b"]
    pair_a = asdict(compute_paired_comparison(ctrl_o, ta_o))
    pair_b = asdict(compute_paired_comparison(ctrl_o, tb_o))
    summaries_map = {s.strategy: asdict(s) for s in sums}
    elapsed = round(time.perf_counter() - t0, 3)

    mode_label = "talent_neutral" if clean["talent_neutral"] else "empirical_cohorts"
    paired_dict = {"treatment_a_vs_control": pair_a, "treatment_b_vs_control": pair_b}
    entry = JournalEntry(
        event_type="ai_simulation",
        actor=actor,
        season=str(season),
        mode=mode_label,
        data_source="processed",
        params={k: v for k, v in clean.items() if k != "notes"},
        metrics={
            "control_wins": round(float(summaries_map["control"]["pythag_wins_mean"]), 2),
            "treatment_a_wins": round(float(summaries_map["treatment_a"]["pythag_wins_mean"]), 2),
            "win_delta_a_vs_control": pair_a["win_delta_mean"],
            "prob_a_beats_control": pair_a["prob_treatment_wins"],
            "control_extra_innings": round(
                float(summaries_map["control"]["extra_innings_mean"]), 2
            ),
        },
        notes=str(clean["notes"]),
        elapsed_seconds=elapsed,
    )
    written_path = append_journal_entry(entry, path=journal_path)

    return {
        "schema": "outgetter.simulation/v1",
        "inputs": clean,
        "mode": mode_label,
        "summaries": summaries_map,
        "paired_comparisons": paired_dict,
        "plain_english_summary": _format_plain_english_brief(
            str(season), mode_label, summaries_map, paired_dict
        ),
        "caveats": DEFAULT_CAVEATS,
        "elapsed_seconds": elapsed,
        "journal_logged": True,
        "journal_path": str(written_path),
    }


def build_evidence_review(
    season: int | str = "all",
    data_dir: Path | None = None,
    processed_dir: Path = DEFAULT_PROCESSED_DIR,
    demo_dir: Path = DEFAULT_DEMO_DIR,
) -> dict[str, object]:
    """Run deterministic evidence checks producing a structured review scorecard."""
    if data_dir is None:
        resolved_dir, is_demo = resolve_runtime_data_dir(processed_dir, demo_dir)
    else:
        resolved_dir = data_dir
        is_demo = resolved_dir.resolve() == demo_dir.resolve()

    tn_brief = build_summary_brief(
        season=season,
        mode="talent_neutral",
        data_dir=resolved_dir,
        processed_dir=processed_dir,
        demo_dir=demo_dir,
    )
    emp_brief = build_summary_brief(
        season=season,
        mode="empirical_cohorts",
        data_dir=resolved_dir,
        processed_dir=processed_dir,
        demo_dir=demo_dir,
    )

    checks: list[dict[str, str]] = []
    supporting: list[str] = []
    risks: list[str] = []
    next_exps: list[str] = []

    # 1. MLB realism check.
    audit_rows = tn_brief.get("mlb_realism_audit")
    realism_pass = False
    if isinstance(audit_rows, list) and audit_rows:
        max_ex_err = max(abs(float(r["extra_inn_diff_vs_mlb"])) for r in audit_rows)
        mean_ra_err = float(np.mean([abs(float(r["ra_diff_vs_mlb"])) for r in audit_rows]))
        realism_pass = max_ex_err <= 10.0 and mean_ra_err <= 45.0
        detail = (
            f"Max extra-inning diff: {max_ex_err:.1f}/162 (target <=10); "
            f"mean abs Team RA diff: {mean_ra_err:.1f} (target <=45)."
        )
        checks.append(
            {
                "name": "mlb_realism_check",
                "status": "PASS" if realism_pass else "WARN",
                "detail": detail,
            }
        )
        if realism_pass:
            supporting.append(detail)
        else:
            risks.append(detail)
            next_exps.append("Retune league RA/ER or inning pitch dispersion against MLB totals.")
    else:
        checks.append(
            {
                "name": "mlb_realism_check",
                "status": "WARN",
                "detail": "calibration_audit_all_seasons.parquet not available.",
            }
        )

    # 2. CRN statistical significance.
    paired_tn = tn_brief.get("paired_comparisons")
    pa_tn = paired_tn.get("treatment_a_vs_control") if isinstance(paired_tn, dict) else None
    sig_pass = False
    if isinstance(pa_tn, dict):
        ci_lo = float(pa_tn["win_delta_ci95_low"])
        prob_w = float(pa_tn["prob_treatment_wins"])
        sig_pass = ci_lo > 0.0 and prob_w >= 0.65
        detail = (
            f"Talent-Neutral paired 95% CI low={ci_lo:+.2f} W, "
            f"P(A beats Control)={prob_w * 100.0:.1f}%."
        )
        checks.append(
            {
                "name": "crn_statistical_significance",
                "status": "PASS" if sig_pass else "WARN",
                "detail": detail,
            }
        )
        if sig_pass:
            supporting.append(detail)
        else:
            risks.append(detail)
    else:
        checks.append(
            {
                "name": "crn_statistical_significance",
                "status": "WARN",
                "detail": "Paired CRN trial outcomes unavailable for this scope.",
            }
        )

    # 3. Bootstrap sign consistency vs Empirical selection bias.
    tn_boot = tn_brief.get("roster_bootstrap_summary")
    emp_boot = emp_brief.get("roster_bootstrap_summary")
    boot_pass = False
    emp_bias = False
    if isinstance(tn_boot, dict) and tn_boot:
        share_tn = float(tn_boot["share_rosters_favoring_a"])
        boot_pass = share_tn >= 0.85
        share_emp = (
            float(emp_boot["share_rosters_favoring_a"])
            if isinstance(emp_boot, dict) and emp_boot
            else 0.0
        )
        emp_bias = share_emp < 0.50
        detail = (
            f"TN positive on {share_tn * 100.0:.1f}% of {tn_boot['n_rosters']} rosters; "
            f"Empirical positive on {share_emp * 100.0:.1f}%."
        )
        checks.append(
            {
                "name": "bootstrap_sign_consistency",
                "status": "PASS" if boot_pass else "WARN",
                "detail": detail,
            }
        )
        if boot_pass:
            supporting.append(detail)
        if emp_bias:
            risks.append(
                "Empirical real-MLB swingmen trail starters on baseline FIP, "
                "reversing the win delta unless starter-caliber arms are converted."
            )
            next_exps.append(
                "Test hybrid conversion converting 2-3 young starters into multi-inning arms."
            )
    else:
        checks.append(
            {
                "name": "bootstrap_sign_consistency",
                "status": "WARN",
                "detail": "roster_bootstrap_2025.parquet not available.",
            }
        )

    # 4. Sensitivity falsification check.
    sens_path = resolved_dir / "sim_sensitivity_2025.parquet"
    sens_pass = False
    if sens_path.is_file():
        sdf = pd.read_parquet(sens_path)
        bt = sdf[sdf["grid_name"] == "budget_vs_tto"]
        if not bt.empty:
            by_tto = bt.groupby("param_y")["win_delta_a_vs_control"].mean().sort_index()
            vals = by_tto.to_list()
            monotonic = all(vals[i] <= vals[i + 1] + 0.25 for i in range(len(vals) - 1))
            sens_pass = monotonic and float(bt["win_delta_a_vs_control"].max()) > 0.0
            detail = (
                f"budget_vs_tto spans {float(bt['win_delta_a_vs_control'].min()):+.2f} to "
                f"{float(bt['win_delta_a_vs_control'].max()):+.2f} W; monotonic={monotonic}."
            )
            checks.append(
                {
                    "name": "sensitivity_falsification_check",
                    "status": "PASS" if sens_pass else "WARN",
                    "detail": detail,
                }
            )
            if sens_pass:
                supporting.append(detail)
            else:
                risks.append(detail)
    else:
        checks.append(
            {
                "name": "sensitivity_falsification_check",
                "status": "WARN",
                "detail": "sim_sensitivity_2025.parquet not available.",
            }
        )

    # 5. 30-team same-roster breadth check.
    replay_path = resolved_dir / "team_replay_2025.parquet"
    if replay_path.is_file():
        rdf = pd.read_parquet(replay_path)
        share_pos = float((rdf["win_delta_a_vs_control"] > 0.0).mean()) if not rdf.empty else 0.0
        mean_d = float(rdf["win_delta_a_vs_control"].mean()) if not rdf.empty else 0.0
        replay_pass = share_pos >= 0.70
        detail = (
            f"Same-roster 2025 replay favors Out-Getters on {share_pos * 100.0:.1f}% of "
            f"{len(rdf)} MLB clubs (mean {mean_d:+.2f} W)."
        )
        checks.append(
            {
                "name": "league_team_replay_breadth",
                "status": "PASS" if replay_pass else "WARN",
                "detail": detail,
            }
        )
        if replay_pass:
            supporting.append(detail)
        else:
            risks.append(detail)
    else:
        checks.append(
            {
                "name": "league_team_replay_breadth",
                "status": "WARN",
                "detail": "team_replay_2025.parquet not available.",
            }
        )

    if sig_pass and boot_pass and realism_pass:
        verdict = "SUPPORTED_CONDITIONALLY" if emp_bias else "SUPPORTED"
    elif not sig_pass and not boot_pass:
        verdict = "FALSIFIED"
    else:
        verdict = "INCONCLUSIVE"

    if not next_exps:
        next_exps.append("Evaluate roster-specific deployment via POST /api/v1/team-simulate.")

    return {
        "schema": "outgetter.review/v1",
        "scope": str(tn_brief["scope"]),
        "data_source": "demo" if is_demo else "processed",
        "verdict": verdict,
        "checks": checks,
        "supporting_evidence": supporting,
        "counter_evidence_and_risks": risks,
        "recommended_next_experiments": next_exps,
    }


def build_teams_payload(
    season: int = 2025,
    data_dir: Path | None = None,
    processed_dir: Path = DEFAULT_PROCESSED_DIR,
    demo_dir: Path = DEFAULT_DEMO_DIR,
) -> dict[str, object]:
    """Return canonical 30-team MLB list and cached same-roster replay summary."""
    if data_dir is None:
        resolved_dir, is_demo = resolve_runtime_data_dir(processed_dir, demo_dir)
    else:
        resolved_dir = data_dir
        is_demo = resolved_dir.resolve() == demo_dir.resolve()

    replay_path = resolved_dir / f"team_replay_{season}.parquet"
    replay_rows: list[dict[str, object]] = []
    summary_stats: dict[str, object] = {}
    if replay_path.is_file():
        rdf = pd.read_parquet(replay_path).sort_values("win_delta_a_vs_control", ascending=False)
        replay_rows = [{str(k): v for k, v in rec.items()} for rec in rdf.to_dict(orient="records")]
        if not rdf.empty:
            top = rdf.iloc[0]
            bot = rdf.iloc[-1]
            summary_stats = {
                "teams_evaluated": int(len(rdf)),
                "teams_gaining_wins": int((rdf["win_delta_a_vs_control"] > 0.0).sum()),
                "mean_win_delta": round(float(rdf["win_delta_a_vs_control"].mean()), 3),
                "max_gainer": {
                    "team_abbr": str(top["team_abbr"]),
                    "win_delta": round(float(top["win_delta_a_vs_control"]), 3),
                },
                "min_gainer": {
                    "team_abbr": str(bot["team_abbr"]),
                    "win_delta": round(float(bot["win_delta_a_vs_control"]), 3),
                },
            }
    return {
        "schema": "outgetter.teams/v1",
        "season": int(season),
        "data_source": "demo" if is_demo else "processed",
        "teams": list_mlb_teams(),
        "replay_available": len(replay_rows) > 0,
        "replay_summary": summary_stats,
        "replay_rows": replay_rows,
    }


def run_team_simulation(
    params: dict[str, Any],
    processed_dir: Path = DEFAULT_PROCESSED_DIR,
    journal_path: Path | None = None,
    actor: str = "ai_cli",
) -> dict[str, object]:
    """Simulate a single MLB club's real top-13 roster under all 3 deployment modes."""
    raw_team = params.get("team", "")
    tid, abbr, name = resolve_team(raw_team)

    sim_like = dict(params)
    sim_like.pop("team", None)
    clean = _validate_sim_params(sim_like, processed_dir)
    season = int(clean["season"])
    t0 = time.perf_counter()

    sched_df, enriched_df, il_rates_df = load_season_inputs(season, processed_dir)
    suite, meta = build_team_staff_suite(
        enriched_df,
        team_id=tid,
        season=season,
        hybrid_closer_count=int(clean["hybrid_closer_count"]),
    )
    team_dates = extract_team_schedule_dates(sched_df, team_id=tid)
    cal = load_calibration(processed_dir / f"empirical_calibration_{season}.json", season)
    ss_cap = int(clean["live_side_session_max_pitches"])
    cfg = SimulationConfig.from_calibration(
        cal,
        seed=int(clean["seed"]),
        n_seasons=int(clean["n_seasons"]),
        rolling_3day_max_pitches=int(clean["rolling_3day_max_pitches"]),
        rolling_5day_max_pitches=int(clean["rolling_5day_max_pitches"]),
        enable_live_side_sessions=ss_cap > 0,
        live_side_session_max_pitches=ss_cap,
        live_side_session_next_day_max_pitches=ss_cap,
        hybrid_closer_count=int(clean["hybrid_closer_count"]),
        run_dispersion_vm=float(clean["run_dispersion_vm"]),
        enable_platoon_matching=bool(clean["enable_platoon_matching"]),
        enable_extra_innings=bool(clean["enable_extra_innings"]),
    )
    outs, sums = simulate_suite(suite, team_dates, cfg, il_rates_df=il_rates_df)
    ctrl_o = [o for o in outs if o.strategy == "control"]
    ta_o = [o for o in outs if o.strategy == "treatment_a"]
    tb_o = [o for o in outs if o.strategy == "treatment_b"]
    pair_a = asdict(compute_paired_comparison(ctrl_o, ta_o))
    pair_b = asdict(compute_paired_comparison(ctrl_o, tb_o))
    summaries_map = {s.strategy: asdict(s) for s in sums}
    paired_dict = {"treatment_a_vs_control": pair_a, "treatment_b_vs_control": pair_b}
    elapsed = round(time.perf_counter() - t0, 3)

    entry = JournalEntry(
        event_type="team_simulation",
        actor=actor,
        season=str(season),
        mode=f"team_replay:{abbr}",
        data_source="processed",
        params={"team": abbr, "team_id": tid, **{k: v for k, v in clean.items() if k != "notes"}},
        metrics={
            "control_wins": round(float(summaries_map["control"]["pythag_wins_mean"]), 2),
            "treatment_a_wins": round(float(summaries_map["treatment_a"]["pythag_wins_mean"]), 2),
            "win_delta_a_vs_control": pair_a["win_delta_mean"],
            "prob_a_beats_control": pair_a["prob_treatment_wins"],
        },
        notes=str(clean["notes"]),
        elapsed_seconds=elapsed,
    )
    written_path = append_journal_entry(entry, path=journal_path)
    return {
        "schema": "outgetter.team_simulation/v1",
        "team": {"team_id": tid, "team_abbr": abbr, "team_name": name, "season": season},
        "roster_payroll_usd": meta["roster_payroll_usd"],
        "roster_mean_fip": meta["roster_mean_fip"],
        "roster": meta["roster"],
        "inputs": clean,
        "summaries": summaries_map,
        "paired_comparisons": paired_dict,
        "plain_english_summary": _format_plain_english_brief(
            f"{season} {name} (same 13 pitchers)", "same_roster", summaries_map, paired_dict
        ),
        "caveats": DEFAULT_CAVEATS,
        "elapsed_seconds": elapsed,
        "journal_logged": True,
        "journal_path": str(written_path),
    }


def _emit(payload: dict[str, object], as_json: bool) -> None:
    if as_json:
        print(json.dumps(payload, indent=2, sort_keys=True))
        return
    summary_lines = payload.get("plain_english_summary")
    if isinstance(summary_lines, list) and summary_lines:
        for line in summary_lines:
            print(line)
    else:
        print(json.dumps(payload, indent=2, sort_keys=True))


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for ``outgetter-ai``."""
    configure_logging()
    parser = argparse.ArgumentParser(
        prog="outgetter-ai",
        description="Structured CLI and localhost API for AI agents working with outgetter.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_desc = sub.add_parser("describe", help="Return capabilities, schemas, bounds, and glossary.")
    p_desc.add_argument("--processed-dir", type=Path, default=DEFAULT_PROCESSED_DIR)
    p_desc.add_argument("--demo-dir", type=Path, default=DEFAULT_DEMO_DIR)
    p_desc.add_argument("--json", action="store_true")

    p_sum = sub.add_parser("summary", help="Return versioned summary brief for AI review.")
    p_sum.add_argument("--season", default="all")
    p_sum.add_argument("--mode", default="talent_neutral")
    p_sum.add_argument("--processed-dir", type=Path, default=DEFAULT_PROCESSED_DIR)
    p_sum.add_argument("--demo-dir", type=Path, default=DEFAULT_DEMO_DIR)
    p_sum.add_argument("--json", action="store_true")

    p_sim = sub.add_parser("simulate", help="Run bounded offline CRN simulation and log journal.")
    p_sim.add_argument("--season", type=int, default=2025)
    p_sim.add_argument("--budget-5d", type=int, default=85)
    p_sim.add_argument("--budget-3d", type=int, default=45)
    p_sim.add_argument("--side-session-cap", type=int, default=22)
    p_sim.add_argument("--hybrid-closers", type=int, default=2)
    p_sim.add_argument("--payroll-mult", type=float, default=1.0)
    p_sim.add_argument("--run-dispersion-vm", type=float, default=2.25)
    p_sim.add_argument("--n-seasons", type=int, default=150)
    p_sim.add_argument("--empirical", action="store_true")
    p_sim.add_argument("--no-platoon", action="store_true")
    p_sim.add_argument("--no-extras", action="store_true")
    p_sim.add_argument("--seed", type=int, default=777)
    p_sim.add_argument("--note", default="")
    p_sim.add_argument("--processed-dir", type=Path, default=DEFAULT_PROCESSED_DIR)
    p_sim.add_argument("--journal-path", type=Path, default=None)
    p_sim.add_argument("--json", action="store_true")

    p_jrn = sub.add_parser("journal", help="Read recent structured JSONL run-journal entries.")
    p_jrn.add_argument("--limit", type=int, default=20)
    p_jrn.add_argument("--journal-path", type=Path, default=None)
    p_jrn.add_argument("--json", action="store_true")

    p_rev = sub.add_parser("review", help="Run deterministic evidence scorecard review.")
    p_rev.add_argument("--season", default="all")
    p_rev.add_argument("--processed-dir", type=Path, default=DEFAULT_PROCESSED_DIR)
    p_rev.add_argument("--demo-dir", type=Path, default=DEFAULT_DEMO_DIR)
    p_rev.add_argument("--json", action="store_true")

    p_tms = sub.add_parser("teams", help="List all 30 MLB teams and cached replay summary.")
    p_tms.add_argument("--season", type=int, default=2025)
    p_tms.add_argument("--processed-dir", type=Path, default=DEFAULT_PROCESSED_DIR)
    p_tms.add_argument("--demo-dir", type=Path, default=DEFAULT_DEMO_DIR)
    p_tms.add_argument("--json", action="store_true")

    p_tm = sub.add_parser("team", help="Run same-roster simulation for one MLB club.")
    p_tm.add_argument("--team", required=True)
    p_tm.add_argument("--season", type=int, default=2025)
    p_tm.add_argument("--budget-5d", type=int, default=85)
    p_tm.add_argument("--budget-3d", type=int, default=45)
    p_tm.add_argument("--side-session-cap", type=int, default=22)
    p_tm.add_argument("--hybrid-closers", type=int, default=2)
    p_tm.add_argument("--n-seasons", type=int, default=150)
    p_tm.add_argument("--seed", type=int, default=777)
    p_tm.add_argument("--note", default="")
    p_tm.add_argument("--processed-dir", type=Path, default=DEFAULT_PROCESSED_DIR)
    p_tm.add_argument("--journal-path", type=Path, default=None)
    p_tm.add_argument("--json", action="store_true")

    p_note = sub.add_parser("note", help="Append a structured AI analyst opinion to journal.")
    p_note.add_argument("--actor", required=True)
    p_note.add_argument("--verdict", required=True)
    p_note.add_argument("--summary", required=True)
    p_note.add_argument("--season", default="all")
    p_note.add_argument("--mode", default="talent_neutral")
    p_note.add_argument("--caveat", action="append", default=[])
    p_note.add_argument("--next-experiment", default="")
    p_note.add_argument("--journal-path", type=Path, default=None)
    p_note.add_argument("--json", action="store_true")

    p_srv = sub.add_parser("serve", help="Run localhost-only JSON HTTP API server.")
    p_srv.add_argument("--host", default="127.0.0.1")
    p_srv.add_argument("--port", type=int, default=8765)
    p_srv.add_argument("--allow-remote", action="store_true")
    p_srv.add_argument("--processed-dir", type=Path, default=DEFAULT_PROCESSED_DIR)
    p_srv.add_argument("--demo-dir", type=Path, default=DEFAULT_DEMO_DIR)
    p_srv.add_argument("--journal-path", type=Path, default=None)

    args = parser.parse_args(argv)
    if args.command == "describe":
        payload = build_capabilities_payload(
            processed_dir=args.processed_dir, demo_dir=args.demo_dir
        )
        _emit(payload, as_json=True if args.json else True)
        return 0
    if args.command == "summary":
        payload = build_summary_brief(
            season=args.season,
            mode=args.mode,
            processed_dir=args.processed_dir,
            demo_dir=args.demo_dir,
        )
        _emit(payload, as_json=args.json)
        return 0
    if args.command == "simulate":
        params: dict[str, object] = {
            "season": args.season,
            "rolling_5day_max_pitches": args.budget_5d,
            "rolling_3day_max_pitches": args.budget_3d,
            "live_side_session_max_pitches": args.side_session_cap,
            "hybrid_closer_count": args.hybrid_closers,
            "payroll_multiplier": args.payroll_mult,
            "run_dispersion_vm": args.run_dispersion_vm,
            "n_seasons": args.n_seasons,
            "talent_neutral": not args.empirical,
            "enable_platoon_matching": not args.no_platoon,
            "enable_extra_innings": not args.no_extras,
            "seed": args.seed,
            "notes": args.note,
        }
        payload = run_ai_simulation(
            params,
            processed_dir=args.processed_dir,
            journal_path=args.journal_path,
            actor="ai_cli",
        )
        _emit(payload, as_json=args.json)
        return 0
    if args.command == "journal":
        entries = read_journal_entries(path=args.journal_path, limit=args.limit)
        payload = {"schema": "outgetter.journal/v1", "entries": entries}
        _emit(payload, as_json=True)
        return 0
    if args.command == "review":
        payload = build_evidence_review(
            season=args.season, processed_dir=args.processed_dir, demo_dir=args.demo_dir
        )
        _emit(payload, as_json=True)
        return 0
    if args.command == "teams":
        payload = build_teams_payload(
            season=args.season, processed_dir=args.processed_dir, demo_dir=args.demo_dir
        )
        _emit(payload, as_json=True)
        return 0
    if args.command == "team":
        tm_params: dict[str, Any] = {
            "team": args.team,
            "season": args.season,
            "rolling_5day_max_pitches": args.budget_5d,
            "rolling_3day_max_pitches": args.budget_3d,
            "live_side_session_max_pitches": args.side_session_cap,
            "hybrid_closer_count": args.hybrid_closers,
            "n_seasons": args.n_seasons,
            "seed": args.seed,
            "notes": args.note,
        }
        payload = run_team_simulation(
            tm_params,
            processed_dir=args.processed_dir,
            journal_path=args.journal_path,
            actor="ai_cli",
        )
        _emit(payload, as_json=args.json)
        return 0
    if args.command == "note":
        entry, wpath = append_ai_opinion(
            actor=args.actor,
            verdict=args.verdict,
            summary=args.summary,
            season=args.season,
            mode=args.mode,
            caveats_noted=args.caveat,
            recommended_next_experiment=args.next_experiment,
            path=args.journal_path,
        )
        _emit(
            {
                "schema": "outgetter.journal_write/v1",
                "entry": asdict(entry),
                "journal_path": str(wpath),
            },
            as_json=True,
        )
        return 0
    if args.command == "serve":
        from outgetter.api import create_api_server

        server = create_api_server(
            host=args.host,
            port=args.port,
            processed_dir=args.processed_dir,
            demo_dir=args.demo_dir,
            journal_path=args.journal_path,
            allow_remote=args.allow_remote,
        )
        print(f"outgetter-api listening on http://{args.host}:{args.port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
