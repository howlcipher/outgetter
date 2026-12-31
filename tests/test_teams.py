"""Offline unit tests for 30-team MLB registry, same-roster replay, and payroll elasticity."""

from __future__ import annotations

import pandas as pd
import pytest

from outgetter.sim.audit import run_league_team_replay, run_payroll_elasticity_sweep
from outgetter.sim.engine import SimulationConfig, synthetic_mlb_schedule
from outgetter.teams import (
    MLB_TEAMS,
    build_team_staff_suite,
    list_mlb_teams,
    resolve_team,
)
from tests.test_cohorts import _synthetic_pool


def _club_pool() -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    for tid in (116, 119):
        for i in range(15):
            is_sp = i < 5
            rows.append(
                {
                    "player_id": tid * 100 + i,
                    "player_name": f"Team{tid} P{i}",
                    "pitch_hand": "L" if i % 4 == 0 else "R",
                    "team_id": tid,
                    "appearances": 28 if is_sp else 55,
                    "total_ip": 150.0 - i * 4.0 if is_sp else 75.0 - (i - 5) * 3.0,
                    "ip_per_app": 5.4 if is_sp else 1.2,
                    "games_started": 27 if is_sp else 0,
                    "relief_appearances": 0 if is_sp else 55,
                    "fip": 3.4 + (i % 5) * 0.25,
                    "xfip": 3.5 + (i % 5) * 0.22,
                    "stuff_plus": 105.0 - i,
                    "gm_li": 1.0 if is_sp else 1.8 - (i - 5) * 0.08,
                    "pitches_per_ip": 16.3,
                    "salary_usd": 8_000_000.0 if is_sp else 2_000_000.0,
                    "salary_source": "spotrac_public",
                    "cohort": "traditional_starter" if is_sp else "one_inning_reliever",
                }
            )
    return pd.DataFrame(rows)


def test_resolve_team_handles_id_alias_name_and_errors() -> None:
    assert len(MLB_TEAMS) == 30
    assert len(list_mlb_teams()) == 30
    assert resolve_team(116) == (116, "DET", "Detroit Tigers")
    assert resolve_team("OAK") == (133, "ATH", "Athletics")
    assert resolve_team("TBR") == (139, "TB", "Tampa Bay Rays")
    assert resolve_team("tigers") == (116, "DET", "Detroit Tigers")
    with pytest.raises(ValueError, match="unknown"):
        resolve_team("XYZ")


def test_build_team_staff_suite_preserves_exact_roster_and_payroll() -> None:
    df = _club_pool()
    suite, meta = build_team_staff_suite(df, team_id=116, season=2025, hybrid_closer_count=2)
    ids_ctrl = {p.player_id for p in suite.control.pitchers}
    ids_a = {p.player_id for p in suite.treatment_a.pitchers}
    ids_b = {p.player_id for p in suite.treatment_b.pitchers}
    assert ids_ctrl == ids_a == ids_b
    assert len(ids_ctrl) == 13
    assert suite.control.total_payroll_usd == pytest.approx(suite.treatment_a.total_payroll_usd)
    assert suite.control.mean_fip == pytest.approx(suite.treatment_a.mean_fip)
    assert meta["team_abbr"] == "DET"
    assert len(meta["roster"]) == 13  # type: ignore[arg-type]


def test_league_team_replay_and_payroll_elasticity() -> None:
    df = _club_pool()
    dates = synthetic_mlb_schedule(2025)
    sched_df = pd.DataFrame(
        [
            {
                "game_date": d.isoformat(),
                "home_team_id": 116,
                "away_team_id": 119,
            }
            for d in dates
        ]
    )
    cfg = SimulationConfig(seed=99, n_seasons=15)
    replay = run_league_team_replay(
        df, sched_df, il_rates_df=None, season=2025, config=cfg, n_seasons=15
    )
    assert len(replay) == 2
    assert set(replay["team_abbr"]) == {"DET", "LAD"}

    elast = run_payroll_elasticity_sweep(
        _synthetic_pool(),
        dates,
        il_rates_df=None,
        season=2025,
        config=cfg,
        payroll_multipliers=(0.8, 1.2),
        n_seasons=15,
    )
    assert len(elast) == 4
    assert set(elast["is_talent_neutral"]) == {False, True}
