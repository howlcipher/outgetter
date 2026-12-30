"""2D falsification sensitivity sweeps for pitching-staff simulation assumptions."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from datetime import date

import pandas as pd

from outgetter.cohorts import StaffSuite, build_talent_neutral_suite
from outgetter.sim.engine import SimulationConfig, simulate_strategy, summarize_outcomes

DEFAULT_BUDGETS_5D: tuple[int, ...] = (65, 75, 85, 95, 105)
DEFAULT_TTO3_MULTS: tuple[float, ...] = (1.00, 1.05, 1.11, 1.17, 1.23)
DEFAULT_SS_CAPS: tuple[int, ...] = (0, 15, 18, 22, 26)
DEFAULT_HS_THRESHOLDS: tuple[int, ...] = (20, 23, 25, 28, 32)


def _sweep_pair(
    tn_suite: StaffSuite,
    schedule_dates: Sequence[date],
    il_rates_df: pd.DataFrame | None,
    cfg: SimulationConfig,
) -> dict[str, float]:
    ctrl_outs = simulate_strategy(tn_suite.control, schedule_dates, cfg, il_rates_df=il_rates_df)
    ta_cfg = replace(cfg, seed=cfg.seed + 10_000)
    ta_outs = simulate_strategy(
        tn_suite.treatment_a, schedule_dates, ta_cfg, il_rates_df=il_rates_df
    )
    ctrl_sum = summarize_outcomes(tn_suite.control, ctrl_outs)
    ta_sum = summarize_outcomes(tn_suite.treatment_a, ta_outs)
    return {
        "control_wins": round(ctrl_sum.pythag_wins_mean, 3),
        "treatment_a_wins": round(ta_sum.pythag_wins_mean, 3),
        "win_delta_a_vs_control": round(ta_sum.pythag_wins_mean - ctrl_sum.pythag_wins_mean, 3),
        "ra_delta_a_vs_control": round(ta_sum.runs_allowed_mean - ctrl_sum.runs_allowed_mean, 3),
        "aaa_ip_delta": round(ta_sum.aaa_innings_mean - ctrl_sum.aaa_innings_mean, 2),
        "il_days_delta": round(ta_sum.il_days_mean - ctrl_sum.il_days_mean, 2),
        "live_side_sessions_a": round(ta_sum.live_side_sessions_mean, 2),
    }


def run_falsification_sweeps(
    suite: StaffSuite,
    schedule_dates: Sequence[date],
    il_rates_df: pd.DataFrame | None,
    base_config: SimulationConfig,
    n_seasons: int = 120,
    budgets_5d: Sequence[int] = DEFAULT_BUDGETS_5D,
    tto3_mults: Sequence[float] = DEFAULT_TTO3_MULTS,
    ss_caps: Sequence[int] = DEFAULT_SS_CAPS,
    hs_thresholds: Sequence[int] = DEFAULT_HS_THRESHOLDS,
) -> pd.DataFrame:
    """Run 2D Talent-Neutral falsification grids testing where the pool wins or breaks."""
    tn_suite = suite if suite.is_talent_neutral else build_talent_neutral_suite(suite)
    rows: list[dict[str, object]] = []

    for b5 in budgets_5d:
        b3 = min(base_config.rolling_3day_max_pitches, b5)
        for tto3 in tto3_mults:
            t0, t1, _, _ = base_config.tto_multipliers
            tto4 = max(tto3, round(tto3 + 0.11, 4))
            cfg = replace(
                base_config,
                n_seasons=n_seasons,
                rolling_3day_max_pitches=b3,
                rolling_5day_max_pitches=b5,
                tto_multipliers=(t0, t1, tto3, tto4),
            )
            metrics = _sweep_pair(tn_suite, schedule_dates, il_rates_df, cfg)
            rows.append(
                {
                    "grid_name": "budget_vs_tto",
                    "param_x_name": "rolling_5day_max_pitches",
                    "param_x": float(b5),
                    "param_y_name": "tto3_multiplier",
                    "param_y": float(tto3),
                    **metrics,
                }
            )

    for ss_cap in ss_caps:
        for hs_thr in hs_thresholds:
            enable_ss = ss_cap > 0
            cfg = replace(
                base_config,
                n_seasons=n_seasons,
                enable_live_side_sessions=enable_ss,
                live_side_session_max_pitches=ss_cap if enable_ss else 0,
                live_side_session_next_day_max_pitches=ss_cap if enable_ss else 0,
                high_stress_inning_pitches=hs_thr,
            )
            metrics = _sweep_pair(tn_suite, schedule_dates, il_rates_df, cfg)
            rows.append(
                {
                    "grid_name": "side_session_vs_stress",
                    "param_x_name": "live_side_session_cap",
                    "param_x": float(ss_cap),
                    "param_y_name": "high_stress_inning_pitches",
                    "param_y": float(hs_thr),
                    **metrics,
                }
            )

    return pd.DataFrame(rows)
