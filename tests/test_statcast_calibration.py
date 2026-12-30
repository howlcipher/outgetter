"""Offline unit tests for pitch-level Statcast empirical calibration."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from outgetter.data.statcast_calibration import (
    calibrate_from_statcast_pitches,
    fetch_and_calibrate_season,
    load_calibration,
)


def _synthetic_pitches() -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    # Build 200 PA across TTO 1-4 with increasing wOBA and clear platoon split.
    for tto, woba in ((1, 0.29), (2, 0.31), (3, 0.35), (4, 0.39)):
        for i in range(60):
            same_hand = i % 2 == 0
            adj = -0.03 if same_hand else 0.03
            rows.append(
                {
                    "game_pk": 1000 + i // 4,
                    "pitcher": 500 + (i % 5),
                    "p_throws": "R",
                    "stand": "R" if same_hand else "L",
                    "inning": 1 + (i % 6),
                    "n_thruorder_pitcher": tto,
                    "woba_value": max(0.0, woba + adj),
                    "woba_denom": 1.0,
                }
            )
    return pd.DataFrame(rows)


def test_calibrate_from_statcast_pitches_derives_tto_and_platoon() -> None:
    cal = calibrate_from_statcast_pitches(_synthetic_pitches(), 2025, min_bucket_pa=20)
    assert cal.calibration_source == "statcast_stratified_pitches"
    assert cal.tto_multipliers[0] < cal.tto_multipliers[1] < cal.tto_multipliers[2]
    assert cal.tto_multipliers[2] < cal.tto_multipliers[3]
    assert cal.platoon_same_hand_mult < cal.platoon_opp_hand_mult


def test_fetch_and_calibrate_season_caches_and_reloads(tmp_path: Path) -> None:
    calls = 0

    def fake_fetch(start_dt: str, end_dt: str) -> pd.DataFrame:
        nonlocal calls
        calls += 1
        assert start_dt.startswith("2025-") and end_dt.startswith("2025-")
        return _synthetic_pitches()

    raw_dir = tmp_path / "raw"
    proc_dir = tmp_path / "processed"
    cal = fetch_and_calibrate_season(
        2025, raw_dir=raw_dir, processed_dir=proc_dir, statcast_fetcher=fake_fetch
    )
    assert calls == 3
    assert (proc_dir / "empirical_calibration_2025.json").is_file()

    # Second run reads strictly from raw Parquet cache.
    cal2 = fetch_and_calibrate_season(
        2025, raw_dir=raw_dir, processed_dir=proc_dir, statcast_fetcher=fake_fetch
    )
    assert calls == 3
    assert cal2 == cal

    reloaded = load_calibration(proc_dir / "empirical_calibration_2025.json", 2025)
    assert reloaded == cal
