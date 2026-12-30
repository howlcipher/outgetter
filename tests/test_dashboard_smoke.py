"""Offline smoke tests for Streamlit dashboard helper functions."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pandas as pd

DASHBOARD_PATH = Path(__file__).resolve().parents[1] / "app" / "dashboard.py"


def _load_dashboard_module():
    spec = importlib.util.spec_from_file_location("outgetter_dashboard", DASHBOARD_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_dashboard_comparison_table_and_plotly_figures() -> None:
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
                "tto3_plus_pct": 22.0,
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
                "live_side_sessions_mean": 48.0,
                "tto3_plus_pct": 4.5,
            },
        ]
    )
    table = dash.build_comparison_table(summary_df)
    assert len(table) == 2
    assert "Pythag Wins" in table.columns
    assert "Live Side-Sessions" in table.columns

    outcomes_df = pd.DataFrame(
        [
            {"strategy": "control", "pythagorean_wins": 80.0},
            {"strategy": "control", "pythagorean_wins": 84.0},
            {"strategy": "treatment_a", "pythagorean_wins": 83.0},
            {"strategy": "treatment_a", "pythagorean_wins": 86.0},
        ]
    )
    fig_dist = dash.make_win_distribution_figure(outcomes_df, "Test Dist")
    fig_trend = dash.make_season_trend_figure(summary_df)
    assert len(fig_dist.data) == 2
    assert len(fig_trend.data) == 2
