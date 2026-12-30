"""Offline unit tests for the 162-game Monte Carlo pitching-staff simulator."""

from __future__ import annotations

import time

import pytest

from outgetter.cohorts import (
    build_equal_payroll_staffs,
    build_talent_neutral_suite,
)
from outgetter.sim.engine import (
    SimulationConfig,
    check_fast_arm_parity,
    simulate_daily_trace,
    simulate_strategy,
    simulate_suite,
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
