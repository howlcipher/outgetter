"""Unit tests for the rolling pitch-budget fatigue state machine."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from outgetter.sim.fatigue import (
    FatiguePolicy,
    OutingRecord,
    PitcherFatigueState,
    one_inning_reliever_policy,
    outgetter_pool_policy,
    traditional_starter_policy,
)

D0 = date(2025, 4, 1)


def _day(offset: int) -> date:
    return D0 + timedelta(days=offset)


def test_rested_outgetter_availability_and_live_side_session_entry() -> None:
    state = PitcherFatigueState(pitcher_id=101, policy=outgetter_pool_policy())
    dec = state.availability(_day(0))
    assert dec.available is True
    assert dec.max_pitches == 60
    assert dec.reason == "available"
    assert dec.rolling_3day_load == 0
    assert dec.rolling_5day_load == 0
    assert dec.consecutive_days_prior == 0
    assert dec.live_side_session_eligible is True
    assert dec.is_post_side_session_window is False


def test_state_is_immutable_across_record_outing() -> None:
    base = PitcherFatigueState(pitcher_id=102, policy=outgetter_pool_policy())
    after = base.record_outing(_day(0), pitches=20, inning_pitches=(10, 10))
    assert base.history == ()
    assert len(after.history) == 1
    assert after.history[0].is_live_side_session is True


def test_bulk_outing_depletes_3day_and_caps_5day_window() -> None:
    state = PitcherFatigueState(pitcher_id=103, policy=outgetter_pool_policy())
    state = state.record_outing(_day(0), pitches=60, inning_pitches=(18, 20, 22))
    assert state.history[0].is_live_side_session is False

    # Days 1 and 2 are blocked by rolling 3-day budget (60 > 45).
    d1 = state.availability(_day(1))
    d2 = state.availability(_day(2))
    assert d1.available is False
    assert d1.reason == "rolling_3day_budget_exhausted"
    assert d2.available is False
    assert d2.reason == "rolling_3day_budget_exhausted"

    # Day 3 leaves 85 - 60 = 25 pitches inside the 5-day rolling window.
    d3 = state.availability(_day(3))
    assert d3.available is True
    assert d3.max_pitches == 25
    assert d3.rolling_3day_load == 0
    assert d3.rolling_5day_load == 60
    assert d3.live_side_session_eligible is False

    # Day 5 (off-day recovery): Day 0 drops out of the 5-day window [D1..D4].
    d5 = state.availability(_day(5))
    assert d5.available is True
    assert d5.max_pitches == 60
    assert d5.rolling_5day_load == 0
    assert d5.live_side_session_eligible is True


def test_live_side_session_allows_next_day_short_outing_then_day3_hard_stop() -> None:
    state = PitcherFatigueState(pitcher_id=104, policy=outgetter_pool_policy())
    state = state.record_outing(_day(0), pitches=22, inning_pitches=(11, 11))
    assert state.history[0].is_live_side_session is True

    d1 = state.availability(_day(1))
    assert d1.available is True
    assert d1.max_pitches == 22
    assert d1.reason == "next_day_after_live_side_session"
    assert d1.live_side_session_eligible is False

    state = state.record_outing(_day(1), pitches=20, inning_pitches=(10, 10))
    assert state.history[1].is_live_side_session is False

    # Hard stop prevents pitching 3 consecutive calendar days.
    d2 = state.availability(_day(2))
    assert d2.available is False
    assert d2.reason == "consecutive_days_limit"
    assert d2.consecutive_days_prior == 2

    # After 1 rest day (Day 2), Day 3 carries Day 1's 20 pitches in 3-day window.
    d3 = state.availability(_day(3))
    assert d3.available is True
    assert d3.max_pitches == 25  # min(60, 45 - 20, 85 - 42)
    assert d3.rolling_5day_load == 42


def test_live_side_session_rest_one_day_unlocks_post_side_session_bulk_window() -> None:
    state = PitcherFatigueState(pitcher_id=105, policy=outgetter_pool_policy())
    state = state.record_outing(_day(0), pitches=20, inning_pitches=(10, 10))
    assert state.history[0].is_live_side_session is True

    # Skip Day 1 -> Day 2 opens 45-60 pitch bulk window (20 + 60 = 80 <= 85).
    d2 = state.availability(_day(2))
    assert d2.available is True
    assert d2.max_pitches == 60
    assert d2.is_post_side_session_window is True
    assert d2.reason == "post_live_side_session_window"

    state = state.record_outing(_day(2), pitches=58, inning_pitches=(19, 20, 19))
    assert state.availability(_day(3)).available is False
    assert state.availability(_day(3)).reason == "rolling_5day_budget_exhausted"


def test_live_side_session_exact_pitch_boundary_22_vs_23() -> None:
    base = PitcherFatigueState(pitcher_id=106, policy=outgetter_pool_policy())
    at_22 = base.record_outing(_day(0), pitches=22, inning_pitches=(11, 11))
    at_23 = base.record_outing(_day(0), pitches=23, inning_pitches=(11, 12))

    assert at_22.history[0].is_live_side_session is True
    assert at_23.history[0].is_live_side_session is False

    # 22-pitch outing gets capped at next_day_max (22); 23-pitch outing uses standard 3-day (22).
    assert at_22.availability(_day(1)).reason == "next_day_after_live_side_session"
    assert at_22.availability(_day(1)).max_pitches == 22
    assert at_23.availability(_day(1)).reason == "available"
    assert at_23.availability(_day(1)).max_pitches == 22
    assert at_23.availability(_day(2)).is_post_side_session_window is False
    assert at_23.availability(_day(2)).max_pitches == 22


def test_high_stress_inning_exact_boundary_24_vs_25_and_multi_inning_split() -> None:
    base = PitcherFatigueState(pitcher_id=107, policy=outgetter_pool_policy())

    # 24 pitches in one inning is below the 25-pitch high-stress threshold.
    ok_24 = base.record_outing(_day(0), pitches=24, inning_pitches=(24,))
    assert ok_24.availability(_day(1)).available is True

    # 25 pitches in one inning forces a mandatory rest day.
    stress_25 = base.record_outing(_day(0), pitches=25, inning_pitches=(25,))
    assert stress_25.history[0].is_live_side_session is False
    d1_stress = stress_25.availability(_day(1))
    assert d1_stress.available is False
    assert d1_stress.reason == "high_stress_inning_rest"
    assert stress_25.availability(_day(2)).available is True

    # 28 total pitches across two low-stress innings (14, 14) does NOT trigger hard stop.
    calm_split = base.record_outing(_day(0), pitches=28, inning_pitches=(14, 14))
    assert calm_split.availability(_day(1)).available is True

    # 35 total pitches with one 25-pitch inning (10, 25) DOES trigger hard stop.
    mixed_stress = base.record_outing(_day(0), pitches=35, inning_pitches=(10, 25))
    assert mixed_stress.availability(_day(1)).available is False
    assert mixed_stress.availability(_day(1)).reason == "high_stress_inning_rest"


def test_missing_inning_splits_fail_safe_to_total_pitches() -> None:
    rec = OutingRecord(game_date=_day(0), pitches=26)
    assert rec.max_inning_pitches == 26


def test_same_day_block_chronological_order_and_over_budget_errors() -> None:
    state = PitcherFatigueState(pitcher_id=108, policy=outgetter_pool_policy())
    state = state.record_outing(_day(2), pitches=18, inning_pitches=(18,))

    assert state.availability(_day(2)).available is False
    assert state.availability(_day(2)).reason == "already_pitched_today"

    with pytest.raises(ValueError, match="already_pitched_today"):
        state.record_outing(_day(2), pitches=12, inning_pitches=(12,))

    with pytest.raises(ValueError, match="precedes last outing"):
        state.record_outing(_day(1), pitches=12, inning_pitches=(12,))

    with pytest.raises(ValueError, match="exceeds available budget"):
        state.record_outing(_day(3), pitches=30, inning_pitches=(15, 15))


def test_off_day_cadence_resets_consecutive_streak_and_decays_load() -> None:
    state = PitcherFatigueState(pitcher_id=109, policy=outgetter_pool_policy())
    state = state.record_outing(_day(0), pitches=18, inning_pitches=(18,))
    state = state.record_outing(_day(1), pitches=18, inning_pitches=(18,))
    assert state.availability(_day(2)).reason == "consecutive_days_limit"

    # Day 2 is a team off day; Day 3 streak resets to 0.
    d3 = state.availability(_day(3))
    assert d3.available is True
    assert d3.consecutive_days_prior == 0


def test_role_presets_behave_as_expected() -> None:
    starter = PitcherFatigueState(pitcher_id=201, policy=traditional_starter_policy())
    starter = starter.record_outing(_day(0), pitches=95, inning_pitches=(16, 15, 17, 15, 16, 16))
    for offset in (1, 2, 3, 4):
        assert starter.availability(_day(offset)).available is False
    assert starter.availability(_day(5)).available is True
    assert starter.availability(_day(5)).max_pitches == 110

    reliever = PitcherFatigueState(pitcher_id=202, policy=one_inning_reliever_policy())
    reliever = reliever.record_outing(_day(0), pitches=16, inning_pitches=(16,))
    assert reliever.history[0].is_live_side_session is False
    assert reliever.availability(_day(1)).available is True
    reliever = reliever.record_outing(_day(1), pitches=16, inning_pitches=(16,))
    assert reliever.availability(_day(2)).reason == "consecutive_days_limit"


def test_invalid_policy_and_outing_inputs_raise_value_error() -> None:
    with pytest.raises(ValueError, match="rolling_5day_max_pitches"):
        FatiguePolicy(rolling_3day_max_pitches=60, rolling_5day_max_pitches=50)
    with pytest.raises(ValueError, match="rolling_3day_max_pitches"):
        FatiguePolicy(rolling_3day_max_pitches=0)
    with pytest.raises(ValueError, match="max_consecutive_days"):
        FatiguePolicy(max_consecutive_days=0)
    with pytest.raises(ValueError, match="pitches must be positive"):
        OutingRecord(game_date=_day(0), pitches=0)
    with pytest.raises(ValueError, match="sum\\(inning_pitches\\)"):
        OutingRecord(game_date=_day(0), pitches=20, inning_pitches=(10, 9))
