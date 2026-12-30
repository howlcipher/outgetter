"""Offline unit tests for Statcast and optional FanGraphs enrichment."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from outgetter.data.statcast_enrichment import (
    compute_season_aggregates,
    enrich_season_metrics,
)


def _sample_logs() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "season": 2025,
                "game_pk": 1,
                "game_date": "2025-04-01",
                "player_id": 1001,
                "player_name": "Starter One",
                "pitch_hand": "R",
                "team_id": 116,
                "opponent_id": 114,
                "is_home": True,
                "games_started": 1,
                "games_finished": 0,
                "innings_pitched_str": "6.0",
                "outs": 18,
                "ip_decimal": 6.0,
                "pitches": 90,
                "strikes": 60,
                "batters_faced": 24,
                "hits": 5,
                "strikeouts": 7,
                "walks": 1,
                "hit_by_pitch": 0,
                "home_runs": 1,
                "runs": 2,
                "earned_runs": 2,
                "inherited_runners": 0,
                "inherited_runners_scored": 0,
            },
            {
                "season": 2025,
                "game_pk": 1,
                "game_date": "2025-04-01",
                "player_id": 1002,
                "player_name": "Reliever Two",
                "pitch_hand": "L",
                "team_id": 116,
                "opponent_id": 114,
                "is_home": True,
                "games_started": 0,
                "games_finished": 1,
                "innings_pitched_str": "1.0",
                "outs": 3,
                "ip_decimal": 1.0,
                "pitches": 14,
                "strikes": 10,
                "batters_faced": 3,
                "hits": 0,
                "strikeouts": 2,
                "walks": 0,
                "hit_by_pitch": 0,
                "home_runs": 0,
                "runs": 0,
                "earned_runs": 0,
                "inherited_runners": 1,
                "inherited_runners_scored": 0,
            },
        ]
    )


def test_compute_season_aggregates_calibrates_cfip_and_rates() -> None:
    agg, c_fip = compute_season_aggregates(_sample_logs(), 2025)
    assert len(agg) == 2
    assert isinstance(c_fip, float)
    s = agg[agg["player_id"] == 1001].iloc[0]
    assert s["total_ip"] == 6.0
    assert s["pitches_per_ip"] == 15.0
    assert s["k_pct"] == 7 / 24


def test_enrich_season_metrics_provenance_and_offline_cache(tmp_path: Path) -> None:
    exp_df = pd.DataFrame([{"player_id": 1001, "xera": 3.40, "est_woba": 0.295, "woba": 0.300}])
    pct_df = pd.DataFrame(
        [
            {
                "player_id": 1001,
                "fb_velocity": 80,
                "whiff_percent": 75,
                "chase_percent": 65,
                "fb_spin": 70,
                "brl_percent": 30,
            },
            {
                "player_id": 1002,
                "fb_velocity": 95,
                "whiff_percent": 90,
                "chase_percent": 80,
                "fb_spin": 85,
                "brl_percent": 20,
            },
        ]
    )
    calls = {"exp": 0, "pct": 0}

    def fake_exp(season: int) -> pd.DataFrame:
        assert season == 2025
        calls["exp"] += 1
        return exp_df

    def fake_pct(season: int) -> pd.DataFrame:
        assert season == 2025
        calls["pct"] += 1
        return pct_df

    def fake_empty_fg(season: int) -> pd.DataFrame:
        del season
        return pd.DataFrame()

    raw_dir = tmp_path / "raw"
    proc_dir = tmp_path / "processed"
    out = enrich_season_metrics(
        2025,
        _sample_logs(),
        raw_dir=raw_dir,
        processed_dir=proc_dir,
        expected_fetcher=fake_exp,
        percentile_fetcher=fake_pct,
        fg_fetcher=fake_empty_fg,
    )
    assert len(out) == 2
    assert (proc_dir / "pitcher_season_metrics_2025.parquet").is_file()
    r1 = out[out["player_id"] == 1001].iloc[0]
    r2 = out[out["player_id"] == 1002].iloc[0]
    assert r1["xfip_source"] == "statcast_xera_blend"
    assert r1["stuff_plus_source"] == "statcast_composite"
    assert r2["stuff_plus"] > r1["stuff_plus"]
    assert r2["gm_li"] > r1["gm_li"]

    # Second run reuses cached Statcast Parquet files.
    enrich_season_metrics(
        2025,
        _sample_logs(),
        raw_dir=raw_dir,
        processed_dir=proc_dir,
        expected_fetcher=fake_exp,
        percentile_fetcher=fake_pct,
        fg_fetcher=fake_empty_fg,
    )
    assert calls == {"exp": 1, "pct": 1}
