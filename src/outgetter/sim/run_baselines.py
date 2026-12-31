"""End-to-end baseline runner for caching MLB data, calibration, and Monte Carlo suites.

Objective:
    Fetch/reuse cached MLB Stats API, Statcast, and public Spotrac contract
    datasets chronologically across one or more seasons, compute prior-season
    (t-1) lagged cohort IL rates, run calibrated 6-mode Monte Carlo baselines,
    produce daily stress traces and 2D falsification sensitivity sweeps, and
    optionally export a compact committed demo snapshot under ``data/demo/``.
"""

from __future__ import annotations

import argparse
import json
import shutil
import time
from collections.abc import Sequence
from datetime import date
from pathlib import Path

import pandas as pd

from outgetter.cohorts import build_equal_payroll_staffs, build_talent_neutral_suite
from outgetter.data.mlb_api import build_season_cache
from outgetter.data.salaries import enrich_salaries_and_il, fetch_spotrac_salaries
from outgetter.data.statcast_calibration import (
    EmpiricalCalibration,
    default_calibration,
    fetch_and_calibrate_season,
)
from outgetter.data.statcast_enrichment import enrich_season_metrics
from outgetter.journal import JournalEntry, append_journal_entry, configure_logging
from outgetter.sim.audit import (
    compute_mlb_calibration_audit,
    run_league_team_replay,
    run_payroll_elasticity_sweep,
    run_roster_bootstrap,
)
from outgetter.sim.engine import (
    SimulationConfig,
    extract_team_schedule_dates,
    outcomes_dataframe,
    simulate_daily_trace,
    simulate_suite,
    summarize_dataframe,
)
from outgetter.sim.sensitivity import run_falsification_sweeps


def run_season_baseline(
    season: int,
    n_seasons: int = 1000,
    seed: int = 42,
    raw_dir: Path = Path("data/raw"),
    processed_dir: Path = Path("data/processed"),
    salary_csv: Path | None = None,
    fangraphs_csv: Path | None = None,
    spotrac_df: pd.DataFrame | None = None,
    prior_metrics_df: pd.DataFrame | None = None,
    calibration: EmpiricalCalibration | None = None,
    force_refresh: bool = False,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Run enrichment, lagged IL, and 6-mode Monte Carlo simulation for one season."""
    t0 = time.perf_counter()
    sched_path = processed_dir / f"schedules_{season}.parquet"
    logs_path = processed_dir / f"pitcher_game_logs_{season}.parquet"
    il_path = processed_dir / f"il_transactions_{season}.parquet"

    if force_refresh or not (sched_path.is_file() and logs_path.is_file() and il_path.is_file()):
        build_season_cache(
            season=season,
            raw_dir=raw_dir,
            processed_dir=processed_dir,
            force_refresh=force_refresh,
        )

    sched_df = pd.read_parquet(sched_path)
    logs_df = pd.read_parquet(logs_path)
    il_df = pd.read_parquet(il_path)

    metrics_df = enrich_season_metrics(
        season=season,
        logs_df=logs_df,
        raw_dir=raw_dir,
        processed_dir=processed_dir,
        force_refresh=force_refresh,
        fangraphs_csv=fangraphs_csv,
    )
    season_start: date | None = None
    season_end: date | None = None
    if not sched_df.empty and "game_date" in sched_df.columns:
        parsed_dates = [date.fromisoformat(str(d)[:10]) for d in sched_df["game_date"].dropna()]
        if parsed_dates:
            season_start = min(parsed_dates)
            season_end = max(parsed_dates)

    enriched_df, _rates_same, rates_lagged = enrich_salaries_and_il(
        season=season,
        metrics_df=metrics_df,
        il_df=il_df,
        processed_dir=processed_dir,
        salary_csv=salary_csv,
        spotrac_df=spotrac_df,
        prior_metrics_df=prior_metrics_df,
        season_start=season_start,
        season_end=season_end,
    )

    emp_suite = build_equal_payroll_staffs(
        enriched_df=enriched_df,
        season=season,
        hybrid_closer_count=2,
        seed=seed + season,
    )
    tn_suite = build_talent_neutral_suite(emp_suite)

    if (
        not sched_df.empty
        and sched_df["home_score"].notna().all()
        and sched_df["away_score"].notna().all()
    ):
        lg_rpg = float(
            (sched_df["home_score"].astype(float) + sched_df["away_score"].astype(float)).mean()
            / 2.0
        )
    else:
        lg_rpg = 4.45

    cal = calibration if calibration is not None else default_calibration(season)
    cfg = SimulationConfig.from_calibration(
        cal,
        seed=seed + season,
        n_seasons=n_seasons,
        league_runs_per_game=lg_rpg,
    )
    sched_dates = extract_team_schedule_dates(sched_df)

    emp_outs, emp_sums = simulate_suite(emp_suite, sched_dates, cfg, il_rates_df=rates_lagged)
    tn_outs, tn_sums = simulate_suite(tn_suite, sched_dates, cfg, il_rates_df=rates_lagged)

    out_df = outcomes_dataframe(emp_outs + tn_outs)
    sum_df = summarize_dataframe(emp_sums + tn_sums)
    processed_dir.mkdir(parents=True, exist_ok=True)
    out_df.to_parquet(processed_dir / f"sim_outcomes_{season}.parquet", index=False)
    sum_df.to_parquet(processed_dir / f"sim_summary_{season}.parquet", index=False)

    sal_cov = (
        enriched_df["salary_source"]
        .value_counts()
        .rename_axis("salary_source")
        .reset_index(name="pitchers")
    )
    sal_cov["season"] = season
    sal_cov.to_parquet(processed_dir / f"salary_coverage_{season}.parquet", index=False)

    elapsed = time.perf_counter() - t0
    rate_method = str(rates_lagged["rate_method"].iloc[0]) if not rates_lagged.empty else "none"
    sp_share = float((enriched_df["salary_source"] == "spotrac_public").mean() * 100.0)
    print(
        f"[outgetter-sim] season={season} n={n_seasons} lg_rpg={lg_rpg:.3f} "
        f"il={rate_method} spotrac={sp_share:.1f}% elapsed={elapsed:.1f}s"
    )
    return sum_df, metrics_df


def export_demo_bundle(
    processed_dir: Path,
    demo_dir: Path,
    demo_season: int = 2025,
    sample_trials: int = 150,
) -> None:
    """Export a compact offline demo snapshot suitable for Streamlit Community Cloud."""
    demo_dir.mkdir(parents=True, exist_ok=True)
    for src_name in (
        "sim_summary_all_seasons.parquet",
        f"sim_daily_trace_{demo_season}.parquet",
        f"sim_sensitivity_{demo_season}.parquet",
        f"empirical_calibration_{demo_season}.json",
        "salary_coverage_all_seasons.parquet",
        "calibration_audit_all_seasons.parquet",
        f"roster_bootstrap_{demo_season}.parquet",
        f"payroll_elasticity_{demo_season}.parquet",
        f"team_replay_{demo_season}.parquet",
    ):
        src = processed_dir / src_name
        if src.is_file():
            shutil.copy2(src, demo_dir / src_name)

    out_path = processed_dir / f"sim_outcomes_{demo_season}.parquet"
    if out_path.is_file():
        outs = pd.read_parquet(out_path)
        sample = outs[outs["trial"] < sample_trials].copy()
        sample.to_parquet(demo_dir / "sim_outcomes_sample.parquet", index=False)

    same_p = processed_dir / f"il_rates_{demo_season}.parquet"
    lag_p = processed_dir / f"il_rates_lagged_{demo_season}.parquet"
    parts = [pd.read_parquet(p) for p in (same_p, lag_p) if p.is_file()]
    if parts:
        pd.concat(parts, ignore_index=True).to_parquet(
            demo_dir / f"il_rates_compare_{demo_season}.parquet", index=False
        )


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for running cached baseline pitching-staff simulations."""
    parser = argparse.ArgumentParser(
        prog="outgetter-sim",
        description="Run end-to-end enrichment, calibration, and Monte Carlo simulations.",
    )
    parser.add_argument(
        "--seasons",
        type=int,
        nargs="+",
        default=[2025],
        help="MLB season year(s), e.g. --seasons 2022 2023 2024 2025 2026",
    )
    parser.add_argument("--n-seasons", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--raw-dir", type=Path, default=Path("data/raw"))
    parser.add_argument("--processed-dir", type=Path, default=Path("data/processed"))
    parser.add_argument("--salary-csv", type=Path, default=None)
    parser.add_argument("--fangraphs-csv", type=Path, default=None)
    parser.add_argument("--calibration-season", type=int, default=2025)
    parser.add_argument("--skip-spotrac", action="store_true")
    parser.add_argument("--skip-statcast-calibration", action="store_true")
    parser.add_argument("--sweep-trials", type=int, default=100)
    parser.add_argument("--bootstrap-rosters", type=int, default=15)
    parser.add_argument("--bootstrap-trials", type=int, default=40)
    parser.add_argument("--elasticity-trials", type=int, default=150)
    parser.add_argument("--team-replay-trials", type=int, default=100)
    parser.add_argument("--lag-seed-season", type=int, default=None)
    parser.add_argument("--no-journal", action="store_true")
    parser.add_argument("--export-demo", action="store_true")
    parser.add_argument("--demo-dir", type=Path, default=Path("data/demo"))
    parser.add_argument("--force-refresh", action="store_true")
    args = parser.parse_args(argv)
    configure_logging()
    run_t0 = time.perf_counter()

    spotrac_df = (
        pd.DataFrame()
        if args.skip_spotrac
        else fetch_spotrac_salaries(raw_dir=args.raw_dir, force_refresh=args.force_refresh)
    )
    if args.skip_statcast_calibration:
        cal = default_calibration(args.calibration_season)
    else:
        cal = fetch_and_calibrate_season(
            args.calibration_season,
            raw_dir=args.raw_dir,
            processed_dir=args.processed_dir,
            force_refresh=args.force_refresh,
        )

    ordered_seasons = sorted(set(args.seasons))
    summaries: list[pd.DataFrame] = []
    prior_metrics: pd.DataFrame | None = None
    prior_season: int | None = None

    if args.lag_seed_season is not None:
        seed_yr = int(args.lag_seed_season)
        seed_logs_p = args.processed_dir / f"pitcher_game_logs_{seed_yr}.parquet"
        seed_metrics_p = args.processed_dir / f"pitcher_season_metrics_{seed_yr}.parquet"
        if args.force_refresh or not seed_metrics_p.is_file():
            if args.force_refresh or not seed_logs_p.is_file():
                build_season_cache(
                    season=seed_yr,
                    raw_dir=args.raw_dir,
                    processed_dir=args.processed_dir,
                    force_refresh=args.force_refresh,
                )
            seed_logs = pd.read_parquet(seed_logs_p)
            prior_metrics = enrich_season_metrics(
                season=seed_yr,
                logs_df=seed_logs,
                raw_dir=args.raw_dir,
                processed_dir=args.processed_dir,
                force_refresh=args.force_refresh,
                fangraphs_csv=args.fangraphs_csv,
            )
            prior_season = seed_yr
            print(f"[outgetter-sim] lag_seed_season={seed_yr} cached ({len(prior_metrics)} arms)")
        else:
            prior_metrics = pd.read_parquet(seed_metrics_p)
            prior_season = seed_yr
    for season in ordered_seasons:
        use_prior = prior_metrics if prior_season == season - 1 else None
        if use_prior is None:
            prev_p = args.processed_dir / f"pitcher_season_metrics_{season - 1}.parquet"
            if prev_p.is_file():
                use_prior = pd.read_parquet(prev_p)
        sum_df, metrics_df = run_season_baseline(
            season=season,
            n_seasons=args.n_seasons,
            seed=args.seed,
            raw_dir=args.raw_dir,
            processed_dir=args.processed_dir,
            salary_csv=args.salary_csv,
            fangraphs_csv=args.fangraphs_csv,
            spotrac_df=spotrac_df,
            prior_metrics_df=use_prior,
            calibration=cal,
            force_refresh=args.force_refresh,
        )
        summaries.append(sum_df)
        prior_metrics = metrics_df
        prior_season = season

    all_df = pd.concat(summaries, ignore_index=True)
    consolidated = args.processed_dir / "sim_summary_all_seasons.parquet"
    all_df.to_parquet(consolidated, index=False)

    sal_files = sorted(args.processed_dir.glob("salary_coverage_*.parquet"))
    if sal_files:
        sal_parts = [
            pd.read_parquet(p) for p in sal_files if p.name != "salary_coverage_all_seasons.parquet"
        ]
        if sal_parts:
            pd.concat(sal_parts, ignore_index=True).to_parquet(
                args.processed_dir / "salary_coverage_all_seasons.parquet", index=False
            )

    focus_season = 2025 if 2025 in ordered_seasons else ordered_seasons[-1]
    sched_f = pd.read_parquet(args.processed_dir / f"schedules_{focus_season}.parquet")
    enr_f = pd.read_parquet(args.processed_dir / f"pitcher_enriched_{focus_season}.parquet")
    lag_p = args.processed_dir / f"il_rates_lagged_{focus_season}.parquet"
    il_f = pd.read_parquet(
        lag_p if lag_p.is_file() else args.processed_dir / f"il_rates_{focus_season}.parquet"
    )
    dates_f = extract_team_schedule_dates(sched_f)
    emp_suite = build_equal_payroll_staffs(
        enr_f, season=focus_season, seed=args.seed + focus_season
    )
    tn_suite = build_talent_neutral_suite(emp_suite)
    trace_cfg = SimulationConfig.from_calibration(cal, seed=args.seed + focus_season, n_seasons=1)
    traces = [
        simulate_daily_trace(st_obj, dates_f, trace_cfg, il_rates_df=il_f)
        for st_obj in (tn_suite.control, tn_suite.treatment_a, tn_suite.treatment_b)
    ]
    pd.concat(traces, ignore_index=True).to_parquet(
        args.processed_dir / f"sim_daily_trace_{focus_season}.parquet", index=False
    )

    audit_df = compute_mlb_calibration_audit(args.processed_dir, ordered_seasons, all_df)
    if not audit_df.empty:
        audit_df.to_parquet(
            args.processed_dir / "calibration_audit_all_seasons.parquet", index=False
        )

    if args.sweep_trials > 0:
        sweep_df = run_falsification_sweeps(
            tn_suite, dates_f, il_f, trace_cfg, n_seasons=args.sweep_trials
        )
        sweep_df.to_parquet(
            args.processed_dir / f"sim_sensitivity_{focus_season}.parquet", index=False
        )

    boot_rows = 0
    if args.bootstrap_rosters > 0 and args.bootstrap_trials > 0:
        boot_df = run_roster_bootstrap(
            enr_f,
            dates_f,
            il_f,
            season=focus_season,
            config=trace_cfg,
            n_rosters=args.bootstrap_rosters,
            trials_per_roster=args.bootstrap_trials,
            seed=args.seed + focus_season,
        )
        boot_rows = len(boot_df)
        boot_df.to_parquet(
            args.processed_dir / f"roster_bootstrap_{focus_season}.parquet", index=False
        )

    elasticity_rows = 0
    if args.elasticity_trials > 0:
        elast_df = run_payroll_elasticity_sweep(
            enr_f,
            dates_f,
            il_f,
            season=focus_season,
            config=trace_cfg,
            n_seasons=args.elasticity_trials,
            seed=args.seed,
        )
        elasticity_rows = len(elast_df)
        elast_df.to_parquet(
            args.processed_dir / f"payroll_elasticity_{focus_season}.parquet", index=False
        )

    replay_rows = 0
    if args.team_replay_trials > 0:
        replay_df = run_league_team_replay(
            enr_f,
            sched_f,
            il_f,
            season=focus_season,
            config=trace_cfg,
            n_seasons=args.team_replay_trials,
        )
        replay_rows = len(replay_df)
        replay_df.to_parquet(
            args.processed_dir / f"team_replay_{focus_season}.parquet", index=False
        )

    if args.export_demo:
        export_demo_bundle(args.processed_dir, args.demo_dir, demo_season=focus_season)

    elapsed_total = round(time.perf_counter() - run_t0, 2)
    if not args.no_journal:
        tn_sub = all_df[all_df["is_talent_neutral"]]
        ctrl_mean_w = float(tn_sub[tn_sub["strategy"] == "control"]["pythag_wins_mean"].mean())
        ta_mean_w = float(tn_sub[tn_sub["strategy"] == "treatment_a"]["pythag_wins_mean"].mean())
        ctrl_ex = float(tn_sub[tn_sub["strategy"] == "control"]["extra_innings_mean"].mean())
        append_journal_entry(
            JournalEntry(
                event_type="baseline_run",
                actor="outgetter-sim",
                season=",".join(str(s) for s in ordered_seasons),
                mode="empirical_and_talent_neutral",
                data_source="processed",
                params={
                    "n_seasons": args.n_seasons,
                    "seed": args.seed,
                    "calibration_source": cal.calibration_source,
                    "lag_seed_season": args.lag_seed_season,
                    "sweep_trials": args.sweep_trials,
                    "bootstrap_rosters": args.bootstrap_rosters,
                    "elasticity_trials": args.elasticity_trials,
                    "team_replay_trials": args.team_replay_trials,
                },
                metrics={
                    "tn_control_wins_mean": round(ctrl_mean_w, 2),
                    "tn_treatment_a_wins_mean": round(ta_mean_w, 2),
                    "tn_control_extra_innings_mean": round(ctrl_ex, 2),
                    "audit_rows": len(audit_df),
                    "bootstrap_rows": boot_rows,
                    "elasticity_rows": elasticity_rows,
                    "team_replay_rows": replay_rows,
                },
                notes="Full baseline suite rebuild via outgetter-sim.",
                elapsed_seconds=elapsed_total,
            )
        )

    print(
        json.dumps(
            {
                "seasons": ordered_seasons,
                "focus_season": focus_season,
                "rows": len(all_df),
                "audit_rows": len(audit_df),
                "bootstrap_rows": boot_rows,
                "elasticity_rows": elasticity_rows,
                "team_replay_rows": replay_rows,
                "calibration_source": cal.calibration_source,
                "summary_path": str(consolidated),
                "demo_exported": bool(args.export_demo),
                "elapsed_seconds": elapsed_total,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
