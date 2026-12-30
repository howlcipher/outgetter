"""Offline unit tests for 2D falsification sensitivity sweeps."""

from __future__ import annotations

from outgetter.cohorts import build_equal_payroll_staffs
from outgetter.sim.engine import SimulationConfig, synthetic_mlb_schedule
from outgetter.sim.sensitivity import run_falsification_sweeps
from tests.test_cohorts import _synthetic_pool


def test_falsification_sweeps_show_higher_win_delta_at_steeper_tto() -> None:
    suite = build_equal_payroll_staffs(
        _synthetic_pool(), season=2025, target_payroll_usd=75_000_000.0, seed=13
    )
    sched = synthetic_mlb_schedule(2025)
    cfg = SimulationConfig(seed=17, n_seasons=20)

    df = run_falsification_sweeps(
        suite,
        sched,
        il_rates_df=None,
        base_config=cfg,
        n_seasons=20,
        budgets_5d=(85,),
        tto3_mults=(1.00, 1.25),
        ss_caps=(0, 22),
        hs_thresholds=(25,),
    )
    assert len(df) == 4
    bt = df[df["grid_name"] == "budget_vs_tto"].sort_values("param_y")
    assert float(bt.iloc[-1]["win_delta_a_vs_control"]) > float(
        bt.iloc[0]["win_delta_a_vs_control"]
    )
    ss_grid = df[df["grid_name"] == "side_session_vs_stress"].sort_values("param_x")
    assert float(ss_grid.iloc[-1]["live_side_sessions_a"]) > 0.0
    assert float(ss_grid.iloc[0]["live_side_sessions_a"]) == 0.0
