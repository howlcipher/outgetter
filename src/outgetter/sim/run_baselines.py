"""End-to-end baseline runner for caching MLB data and running Monte Carlo suites.

Objective:
    Fetch/reuse cached MLB Stats API and Statcast Parquet datasets for one or
    more regular seasons, attach salary CSVs (or labeled market estimates),
    build equal-payroll Control, Treatment A, and Treatment B staffs (both
    empirical and talent-neutral counterfactuals), and save simulation results
    under ``data/processed/`` for the offline Streamlit dashboard.
"""

from __future__ import annotations

import argparse
import json
import time
from collections.abc import Sequence
from pathlib import Path

import pandas as pd

from outgetter.cohorts import build_equal_payroll_staffs, build_talent_neutral_suite
from outgetter.data.mlb_api import build_season_cache
from outgetter.data.salaries import enrich_salaries_and_il
from outgetter.data.statcast_enrichment import enrich_season_metrics
from outgetter.sim.engine import (
    SimulationConfig,
    extract_team_schedule_dates,
    outcomes_dataframe,
    simulate_suite,
    summarize_dataframe,
)


def run_season_baseline(
    season: int,
    n_seasons: int = 1000,
    seed: int = 42,
    raw_dir: Path = Path("data/raw"),
    processed_dir: Path = Path("data/processed"),
    salary_csv: Path | None = None,
    fangraphs_csv: Path | None = None,
    force_refresh: bool = False,
) -> pd.DataFrame:
    """Run full data enrichment and 6-mode Monte Carlo simulation for one season."""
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
    enriched_df, il_rates_df = enrich_salaries_and_il(
        season=season,
        metrics_df=metrics_df,
        il_df=il_df,
        processed_dir=processed_dir,
        salary_csv=salary_csv,
    )

    emp_suite = build_equal_payroll_staffs(
        enriched_df=enriched_df,
        season=season,
        hybrid_closer_count=2,
        seed=seed + season,
    )
    tn_suite = build_talent_neutral_suite(emp_suite)

    # Derive league runs/game from the actual season schedule scores when available.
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

    cfg = SimulationConfig(seed=seed + season, n_seasons=n_seasons, league_runs_per_game=lg_rpg)
    sched_dates = extract_team_schedule_dates(sched_df)

    emp_outs, emp_sums = simulate_suite(emp_suite, sched_dates, cfg, il_rates_df=il_rates_df)
    tn_outs, tn_sums = simulate_suite(tn_suite, sched_dates, cfg, il_rates_df=il_rates_df)

    out_df = outcomes_dataframe(emp_outs + tn_outs)
    sum_df = summarize_dataframe(emp_sums + tn_sums)
    processed_dir.mkdir(parents=True, exist_ok=True)
    out_df.to_parquet(processed_dir / f"sim_outcomes_{season}.parquet", index=False)
    sum_df.to_parquet(processed_dir / f"sim_summary_{season}.parquet", index=False)
    elapsed = time.perf_counter() - t0
    print(
        f"[outgetter-sim] season={season} n={n_seasons} lg_rpg={lg_rpg:.3f} elapsed={elapsed:.1f}s"
    )
    return sum_df


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for running cached baseline pitching-staff simulations."""
    parser = argparse.ArgumentParser(
        prog="outgetter-sim",
        description="Run end-to-end data enrichment and Monte Carlo pitching-staff simulations.",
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
    parser.add_argument("--force-refresh", action="store_true")
    args = parser.parse_args(argv)

    summaries: list[pd.DataFrame] = []
    for season in args.seasons:
        summaries.append(
            run_season_baseline(
                season=season,
                n_seasons=args.n_seasons,
                seed=args.seed,
                raw_dir=args.raw_dir,
                processed_dir=args.processed_dir,
                salary_csv=args.salary_csv,
                fangraphs_csv=args.fangraphs_csv,
                force_refresh=args.force_refresh,
            )
        )

    all_df = pd.concat(summaries, ignore_index=True)
    consolidated = args.processed_dir / "sim_summary_all_seasons.parquet"
    all_df.to_parquet(consolidated, index=False)
    print(
        json.dumps(
            {
                "seasons": args.seasons,
                "rows": len(all_df),
                "summary_path": str(consolidated),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
