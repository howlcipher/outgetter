"""Offline unit tests for the 162-game Monte Carlo pitching-staff simulator."""

from __future__ import annotations

import time
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from outgetter.cohorts import (
    build_equal_payroll_staffs,
    build_talent_neutral_suite,
)
from outgetter.sim.audit import compute_mlb_calibration_audit, run_roster_bootstrap
from outgetter.sim.engine import (
    SimulationConfig,
    _inning_runs_from_u,
    check_fast_arm_parity,
    compute_paired_comparison,
    simulate_daily_trace,
    simulate_strategy,
    simulate_suite,
    summarize_dataframe,
    summarize_outcomes,
    synthetic_mlb_schedule,
)
from outgetter.sim.fatigue import outgetter_pool_policy
from tests.test_cohorts import _synthetic_pool


def test_fast_arm_state_matches_pitcher_fatigue_state_exactly() -> None:
    seq = [
        (0, 20, 10),
        (1, 20, 10),
        (2, 15, 15),
        (3, 22, 12),
        (5, 18, 18),
        (7, 55, 20),
        (8, 15, 15),
        (11, 25, 25),
        (12, 15, 15),
        (13, 18, 18),
    ]
    assert check_fast_arm_parity(outgetter_pool_policy(), seq) is True


def test_simulation_is_deterministic_and_exhibits_expected_structural_effects() -> None:
    suite = build_equal_payroll_staffs(
        _synthetic_pool(), season=2025, target_payroll_usd=75_000_000.0, seed=42
    )
    tn = build_talent_neutral_suite(suite)
    sched = synthetic_mlb_schedule(2025)
    cfg = SimulationConfig(seed=123, n_seasons=30, enable_extra_innings=True)

    outs_1, sums_1 = simulate_suite(tn, sched, cfg)
    outs_2, _ = simulate_suite(tn, sched, cfg)
    assert [o.total_runs_allowed for o in outs_1] == [o.total_runs_allowed for o in outs_2]

    by_strat = {s.strategy: s for s in sums_1}
    assert by_strat["treatment_a"].live_side_sessions_mean > 0.0
    assert by_strat["control"].live_side_sessions_mean == 0.0
    assert by_strat["treatment_a"].tto3_plus_pct < by_strat["control"].tto3_plus_pct
    assert by_strat["control"].tto3_plus_pct >= 10.0
    assert by_strat["control"].extra_innings_mean > 0.0
    assert sums_1[0].pythag_wins_p10 <= sums_1[0].pythag_wins_p50 <= sums_1[0].pythag_wins_p90


def test_platoon_matching_and_daily_trace_output() -> None:
    suite = build_equal_payroll_staffs(
        _synthetic_pool(), season=2025, target_payroll_usd=75_000_000.0, seed=11
    )
    tn = build_talent_neutral_suite(suite)
    sched = synthetic_mlb_schedule(2025)

    cfg_on = SimulationConfig(seed=55, n_seasons=40, enable_platoon_matching=True)
    cfg_off = SimulationConfig(seed=55, n_seasons=40, enable_platoon_matching=False)
    ra_on = summarize_outcomes(tn.treatment_a, simulate_strategy(tn.treatment_a, sched, cfg_on))
    ra_off = summarize_outcomes(tn.treatment_a, simulate_strategy(tn.treatment_a, sched, cfg_off))
    assert ra_on.runs_allowed_mean <= ra_off.runs_allowed_mean + 5.0

    trace = simulate_daily_trace(tn.treatment_a, sched, cfg_on)
    assert len(trace) == 162
    assert trace["game_num"].iloc[0] == 1
    assert trace["game_num"].iloc[-1] == 162
    assert (trace["available_arms"] <= trace["healthy_arms"]).all()
    assert trace["cumulative_aaa_innings"].is_monotonic_increasing


def test_simulation_il_triggers_and_speed_sanity() -> None:
    suite = build_equal_payroll_staffs(
        _synthetic_pool(), season=2025, target_payroll_usd=75_000_000.0, seed=7
    )
    sched = synthetic_mlb_schedule(2025)
    cfg = SimulationConfig(seed=99, n_seasons=100, enable_il_injuries=True)

    t0 = time.perf_counter()
    outs = simulate_strategy(suite.treatment_a, sched, cfg)
    elapsed = time.perf_counter() - t0
    summary = summarize_outcomes(suite.treatment_a, outs)

    assert len(outs) == 100
    assert elapsed < 4.5
    assert summary.il_stints_mean > 0.0
    assert summary.il_days_mean > 0.0
    assert summary.pythag_wins_mean == pytest.approx(sum(o.pythagorean_wins for o in outs) / 100.0)


def test_negbin_overdispersion_extra_innings_crn_and_audit(tmp_path: Path) -> None:
    rng = np.random.default_rng(123)
    us = rng.random(25_000)
    lam = 4.45 / 9.0
    draws = np.array([_inning_runs_from_u(lam, 2.25, float(u)) for u in us], dtype=float)
    assert draws.mean() == pytest.approx(lam, abs=0.04)
    assert (draws.var() / draws.mean()) > 1.8

    pool = _synthetic_pool()
    suite = build_equal_payroll_staffs(pool, season=2025, target_payroll_usd=75_000_000.0, seed=5)
    tn = build_talent_neutral_suite(suite)
    sched = synthetic_mlb_schedule(2025)
    cfg = SimulationConfig(seed=321, n_seasons=40, enable_extra_innings=True)

    outs, sums = simulate_suite(tn, sched, cfg)
    ctrl_sum = next(s for s in sums if s.strategy == "control")
    # Independent NegBin extra innings + RE24 ghost runner should sit well below the old 80+ bug.
    assert 10.0 <= ctrl_sum.extra_innings_mean <= 45.0

    ctrl_o = [o for o in outs if o.strategy == "control"]
    ta_o = [o for o in outs if o.strategy == "treatment_a"]
    paired = compute_paired_comparison(ctrl_o, ta_o)
    assert paired.n_trials == 40
    assert paired.win_delta_ci95_low <= paired.win_delta_mean <= paired.win_delta_ci95_high
    assert 0.0 <= paired.prob_treatment_wins <= 1.0

    boot = run_roster_bootstrap(
        pool, sched, il_rates_df=None, season=2025, config=cfg, n_rosters=2, trials_per_roster=10
    )
    assert len(boot) == 4
    assert set(boot["is_talent_neutral"]) == {False, True}

    pd.DataFrame(
        [
            {
                "home_team_id": 1,
                "away_team_id": 2,
                "home_score": 4,
                "away_score": 3,
                "game_pk": 1,
            },
            {
                "home_team_id": 2,
                "away_team_id": 1,
                "home_score": 5,
                "away_score": 5,
                "game_pk": 2,
            },
        ]
    ).to_parquet(tmp_path / "schedules_2025.parquet", index=False)
    pd.DataFrame(
        [
            {"game_pk": 1, "team_id": 1, "player_id": 10, "ip_decimal": 9.0},
            {"game_pk": 2, "team_id": 1, "player_id": 10, "ip_decimal": 10.0},
        ]
    ).to_parquet(tmp_path / "pitcher_game_logs_2025.parquet", index=False)
    audit = compute_mlb_calibration_audit(tmp_path, [2025], summarize_dataframe(sums))
    assert len(audit) == 1
    assert "ra_diff_vs_mlb" in audit.columns
    assert "extra_inn_diff_vs_mlb" in audit.columns


def test_availability_with_load_matches_availability_and_load_5day() -> None:
    from datetime import date, timedelta

    from outgetter.sim.engine import _FastArmState

    arm = _FastArmState(outgetter_pool_policy())
    d0 = date(2025, 4, 1).toordinal()
    arm.record(d0, 20, 12, True)
    arm.record(d0 + 2, 35, 20, False)
    for off in range(1, 8):
        d = d0 + off
        ok, budget, ss_elig, post_ss, load_5 = arm.availability_with_load(d)
        assert (ok, budget, ss_elig, post_ss) == arm.availability(d)
        assert load_5 == arm.load_5day(d)
    _ = timedelta(days=1)
