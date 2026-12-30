"""Offline unit tests for cohort classification, equal-payroll staffs, and counterfactual."""

from __future__ import annotations

import pandas as pd
import pytest

from outgetter.cohorts import (
    COHORT_OTHER,
    COHORT_OUTGETTER,
    COHORT_RELIEVER,
    COHORT_STARTER,
    build_equal_payroll_staffs,
    build_talent_neutral_suite,
    classify_cohort,
)


def _synthetic_pool() -> pd.DataFrame:
    rows = []
    # 12 starters
    for i in range(12):
        rows.append(
            {
                "player_id": 100 + i,
                "player_name": f"Starter {i}",
                "pitch_hand": "R",
                "team_id": 1 + (i % 4),
                "total_ip": 150.0,
                "ip_per_app": 5.5,
                "games_started": 27,
                "relief_appearances": 0,
                "fip": 3.2 + i * 0.12,
                "xfip": 3.3 + i * 0.11,
                "stuff_plus": 108 - i * 1.5,
                "gm_li": 1.0,
                "pitches_per_ip": 16.2,
                "salary_usd": 2_000_000 + i * 1_800_000,
            }
        )
    # 20 relievers
    for i in range(20):
        rows.append(
            {
                "player_id": 200 + i,
                "player_name": f"Reliever {i}",
                "pitch_hand": "L" if i % 3 == 0 else "R",
                "team_id": 1 + (i % 4),
                "total_ip": 60.0,
                "ip_per_app": 1.0,
                "games_started": 0,
                "relief_appearances": 60,
                "fip": 3.0 + i * 0.10,
                "xfip": 3.1 + i * 0.09,
                "stuff_plus": 115 - i * 1.2,
                "gm_li": 1.9 - i * 0.05,
                "pitches_per_ip": 16.8,
                "salary_usd": 800_000 + i * 450_000,
            }
        )
    # 24 out-getters / swingmen
    for i in range(24):
        rows.append(
            {
                "player_id": 300 + i,
                "player_name": f"Outgetter {i}",
                "pitch_hand": "L" if i % 2 == 0 else "R",
                "team_id": 1 + (i % 4),
                "total_ip": 85.0,
                "ip_per_app": 2.8,
                "games_started": 6,
                "relief_appearances": 24,
                "fip": 3.4 + i * 0.08,
                "xfip": 3.5 + i * 0.07,
                "stuff_plus": 106 - i * 1.0,
                "gm_li": 1.1,
                "pitches_per_ip": 16.5,
                "salary_usd": 1_000_000 + i * 700_000,
            }
        )
    return pd.DataFrame(rows)


def test_classify_cohort_boundaries() -> None:
    assert classify_cohort(4.5, 15, 0) == COHORT_STARTER
    assert classify_cohort(1.3, 0, 60) == COHORT_RELIEVER
    assert classify_cohort(2.5, 0, 30) == COHORT_OUTGETTER
    assert classify_cohort(1.6, 4, 10) == COHORT_OUTGETTER
    assert classify_cohort(4.3, 10, 2) == COHORT_OTHER


def test_equal_payroll_staffs_and_talent_neutral_counterfactual() -> None:
    pool = _synthetic_pool()
    target = 75_000_000.0
    suite = build_equal_payroll_staffs(
        pool, season=2025, target_payroll_usd=target, hybrid_closer_count=2, seed=42
    )
    for staff in (suite.control, suite.treatment_a, suite.treatment_b):
        assert len(staff.pitchers) == 13
        assert abs(staff.payroll_delta_pct) <= 2.5

    ctrl_roles = [p.assigned_role for p in suite.control.pitchers]
    assert ctrl_roles.count("starter") == 5
    assert ctrl_roles.count("closer") == 1
    assert ctrl_roles.count("setup") == 2
    assert ctrl_roles.count("middle_reliever") == 5

    tb_roles = [p.assigned_role for p in suite.treatment_b.pitchers]
    assert tb_roles.count("outgetter") == 11
    assert tb_roles.count("closer") == 2

    tn = build_talent_neutral_suite(suite)
    assert tn.is_talent_neutral is True
    assert tn.treatment_a.mean_fip == pytest.approx(tn.control.mean_fip)
    assert tn.treatment_b.mean_fip == pytest.approx(tn.control.mean_fip)
    assert tn.treatment_a.mean_xfip == pytest.approx(tn.control.mean_xfip)
    assert tn.treatment_a.total_payroll_usd == suite.treatment_a.total_payroll_usd
