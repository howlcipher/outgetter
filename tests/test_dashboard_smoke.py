"""Offline smoke tests for Streamlit dashboard helper functions."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

import pandas as pd

DASHBOARD_PATH = Path(__file__).resolve().parents[1] / "app" / "dashboard.py"


def _load_dashboard_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("outgetter_dashboard", DASHBOARD_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_dashboard_tables_memo_and_plotly_figures() -> None:
    dash = _load_dashboard_module()
    summary_df = pd.DataFrame(
        [
            {
                "season": 2025,
                "strategy": "control",
                "is_talent_neutral": True,
                "actual_payroll_usd": 75_000_000.0,
                "mean_fip": 4.10,
                "runs_allowed_mean": 715.0,
                "pythag_wins_mean": 82.0,
                "pythag_wins_p10": 75.0,
                "pythag_wins_p50": 82.0,
                "pythag_wins_p90": 89.0,
                "il_days_mean": 180.0,
                "aaa_innings_mean": 120.0,
                "hl_ra9_7_9": 3.90,
                "live_side_sessions_mean": 0.0,
                "tto3_plus_pct": 11.0,
                "extra_innings_mean": 14.0,
            },
            {
                "season": 2025,
                "strategy": "treatment_a",
                "is_talent_neutral": True,
                "actual_payroll_usd": 74_800_000.0,
                "mean_fip": 4.10,
                "runs_allowed_mean": 690.0,
                "pythag_wins_mean": 84.5,
                "pythag_wins_p10": 78.0,
                "pythag_wins_p50": 84.5,
                "pythag_wins_p90": 91.0,
                "il_days_mean": 165.0,
                "aaa_innings_mean": 85.0,
                "hl_ra9_7_9": 3.70,
                "live_side_sessions_mean": 20.0,
                "tto3_plus_pct": 0.0,
                "extra_innings_mean": 13.5,
            },
        ]
    )
    table = dash.build_comparison_table(summary_df)
    assert len(table) == 2
    assert "Extra Innings" in table.columns

    outcomes_df = pd.DataFrame(
        [
            {"strategy": "control", "pythagorean_wins": 80.0},
            {"strategy": "control", "pythagorean_wins": 84.0},
            {"strategy": "treatment_a", "pythagorean_wins": 83.0},
            {"strategy": "treatment_a", "pythagorean_wins": 86.0},
        ]
    )
    trace_df = pd.DataFrame(
        [
            {"game_num": 1, "strategy": "control", "cumulative_aaa_innings": 0},
            {"game_num": 2, "strategy": "control", "cumulative_aaa_innings": 3},
            {"game_num": 1, "strategy": "treatment_a", "cumulative_aaa_innings": 0},
            {"game_num": 2, "strategy": "treatment_a", "cumulative_aaa_innings": 1},
        ]
    )
    sens_df = pd.DataFrame(
        [
            {
                "grid_name": "budget_vs_tto",
                "param_x": 75.0,
                "param_y": 1.00,
                "win_delta_a_vs_control": 0.5,
            },
            {
                "grid_name": "budget_vs_tto",
                "param_x": 85.0,
                "param_y": 1.11,
                "win_delta_a_vs_control": 3.1,
            },
        ]
    )
    fig_dist = dash.make_win_distribution_figure(outcomes_df, "Test Dist")
    fig_trend = dash.make_season_trend_figure(summary_df)
    fig_trace = dash.make_daily_trace_figure(trace_df)
    fig_heat = dash.make_sensitivity_heatmap(
        sens_df, "budget_vs_tto", "Test Heat", "Budget", "TTO3+"
    )
    assert len(fig_dist.data) == 2
    assert len(fig_trend.data) == 2
    assert len(fig_trace.data) == 2
    assert len(fig_heat.data) == 1

    memo = dash.build_executive_memo(table, "2025", "Talent-Neutral Counterfactual", sens_df)
    assert "outgetter Front-Office Memo" in memo
    assert "Falsification Sweep Summary" in memo

    takeaway_pos = dash.build_plain_english_takeaway(
        table,
        "Talent-Neutral Counterfactual",
        "2025",
        {
            "treatment_a_vs_control": {
                "n_trials": 100,
                "prob_treatment_wins": 0.72,
                "win_delta_ci95_low": 1.8,
                "win_delta_ci95_high": 3.2,
            }
        },
    )
    assert "+2.50 wins" in takeaway_pos
    assert "72.0%" in takeaway_pos

    from outgetter.glossary import CHART_EXPLAINERS, COLUMN_TOOLTIPS, GLOSSARY, WIDGET_TOOLTIPS

    for col in table.columns:
        assert str(col) in COLUMN_TOOLTIPS
    assert len(GLOSSARY) >= 15
    assert len(WIDGET_TOOLTIPS) >= 14
    assert len(CHART_EXPLAINERS) >= 7

    elast_df = pd.DataFrame(
        [
            {"payroll_multiplier": 0.65, "is_talent_neutral": True, "win_delta_a_vs_control": 3.0},
            {"payroll_multiplier": 1.00, "is_talent_neutral": True, "win_delta_a_vs_control": 3.4},
            {
                "payroll_multiplier": 0.65,
                "is_talent_neutral": False,
                "win_delta_a_vs_control": -1.5,
            },
        ]
    )
    fig_el = dash.make_payroll_elasticity_figure(elast_df)
    assert len(fig_el.data) == 2

    team_df = pd.DataFrame(
        [
            {
                "team_abbr": "DET",
                "team_name": "Detroit Tigers",
                "win_delta_a_vs_control": 2.4,
                "roster_payroll_m": 60.0,
                "roster_mean_fip": 3.7,
                "prob_a_beats_control": 0.72,
            },
            {
                "team_abbr": "COL",
                "team_name": "Colorado Rockies",
                "win_delta_a_vs_control": -0.5,
                "roster_payroll_m": 55.0,
                "roster_mean_fip": 4.9,
                "prob_a_beats_control": 0.44,
            },
        ]
    )
    fig_tm = dash.make_team_replay_figure(team_df)
    assert len(fig_tm.data) == 2
