"""Offline unit tests for the cached MLB Stats API pipeline."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb
import pytest

from outgetter.data.mlb_api import (
    MLBStatsClient,
    build_season_cache,
    classify_il_transaction,
    parse_innings_pitched,
)


class _FakeResponse:
    def __init__(self, payload: dict[str, Any]) -> None:
        self._payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict[str, Any]:
        return self._payload


class _FakeSession:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def get(
        self,
        url: str,
        params: dict[str, Any],
        timeout: float,
    ) -> _FakeResponse:
        del timeout
        self.calls.append((url, dict(params)))
        if url.endswith("/schedule"):
            return _FakeResponse(
                {
                    "dates": [
                        {
                            "date": "2025-04-01",
                            "games": [
                                {
                                    "gamePk": 1001,
                                    "officialDate": "2025-04-01",
                                    "doubleHeader": "N",
                                    "gameNumber": 1,
                                    "status": {
                                        "abstractGameState": "Final",
                                        "detailedState": "Final",
                                        "codedGameState": "F",
                                    },
                                    "teams": {
                                        "away": {"team": {"id": 116}, "score": 3},
                                        "home": {"team": {"id": 114}, "score": 2},
                                    },
                                    "venue": {"id": 5},
                                },
                                {
                                    "gamePk": 1002,
                                    "officialDate": "2025-04-01",
                                    "status": {
                                        "abstractGameState": "Preview",
                                        "detailedState": "Postponed",
                                        "codedGameState": "P",
                                    },
                                    "teams": {
                                        "away": {"team": {"id": 110}},
                                        "home": {"team": {"id": 111}},
                                    },
                                },
                                # Duplicate Final entry should deduplicate cleanly.
                                {
                                    "gamePk": 1001,
                                    "officialDate": "2025-04-01",
                                    "status": {
                                        "abstractGameState": "Final",
                                        "detailedState": "Final",
                                        "codedGameState": "F",
                                    },
                                    "teams": {
                                        "away": {"team": {"id": 116}, "score": 3},
                                        "home": {"team": {"id": 114}, "score": 2},
                                    },
                                },
                            ],
                        }
                    ]
                }
            )
        if url.endswith("/stats"):
            return _FakeResponse(
                {
                    "stats": [
                        {
                            "totalSplits": 2,
                            "splits": [
                                {"player": {"id": 500001}},
                                {"player": {"id": 500002}},
                            ],
                        }
                    ]
                }
            )
        if url.endswith("/people"):
            return _FakeResponse(
                {
                    "people": [
                        {
                            "id": 500001,
                            "fullName": "Alex Example",
                            "pitchHand": {"code": "R"},
                            "stats": [
                                {
                                    "splits": [
                                        {
                                            "date": "2025-04-01",
                                            "game": {"gamePk": 1001},
                                            "team": {"id": 116},
                                            "opponent": {"id": 114},
                                            "isHome": False,
                                            "stat": {
                                                "gamesStarted": 1,
                                                "gamesFinished": 0,
                                                "inningsPitched": "5.1",
                                                "outs": 16,
                                                "numberOfPitches": 84,
                                                "strikes": 55,
                                                "battersFaced": 22,
                                                "hits": 4,
                                                "strikeOuts": 7,
                                                "baseOnBalls": 1,
                                                "hitByPitch": 0,
                                                "homeRuns": 1,
                                                "runs": 2,
                                                "earnedRuns": 2,
                                            },
                                        },
                                        # Duplicate appearance to prove dedupe on (game_pk, pid).
                                        {
                                            "date": "2025-04-01",
                                            "game": {"gamePk": 1001},
                                            "team": {"id": 116},
                                            "opponent": {"id": 114},
                                            "isHome": False,
                                            "stat": {
                                                "gamesStarted": 1,
                                                "inningsPitched": "5.1",
                                                "outs": 16,
                                                "numberOfPitches": 84,
                                                "battersFaced": 22,
                                            },
                                        },
                                    ]
                                }
                            ],
                        },
                        {
                            "id": 500002,
                            "fullName": "Jordan Sample",
                            "pitchHand": {"code": "L"},
                            "stats": [
                                {
                                    "splits": [
                                        {
                                            "date": "2025-04-01",
                                            "game": {"gamePk": 1001},
                                            "team": {"id": 114},
                                            "opponent": {"id": 116},
                                            "isHome": True,
                                            "stat": {
                                                "gamesStarted": 0,
                                                "gamesFinished": 1,
                                                "inningsPitched": "1.2",
                                                "numberOfPitches": 21,
                                                "battersFaced": 6,
                                                "strikeOuts": 2,
                                                "baseOnBalls": 0,
                                                "homeRuns": 0,
                                                "runs": 0,
                                                "earnedRuns": 0,
                                            },
                                        }
                                    ]
                                }
                            ],
                        },
                    ]
                }
            )
        if url.endswith("/transactions"):
            if params["startDate"] == "2025-03-15":
                return _FakeResponse(
                    {
                        "transactions": [
                            {
                                "id": 9001,
                                "typeCode": "SC",
                                "date": "2025-04-01",
                                "effectiveDate": "2025-04-01",
                                "person": {"id": 500001, "fullName": "Alex Example"},
                                "toTeam": {"id": 116},
                                "description": (
                                    "Team placed RHP Alex Example on the 15-day injured list."
                                ),
                            },
                            {
                                "id": 9002,
                                "typeCode": "TR",
                                "date": "2025-04-02",
                                "person": {"id": 500003, "fullName": "Ignore Me"},
                                "description": "Team optioned RHP Ignore Me to Triple-A.",
                            },
                        ]
                    }
                )
            return _FakeResponse({"transactions": []})
        raise AssertionError(f"unexpected URL: {url}")


def test_parse_innings_pitched_valid_and_invalid() -> None:
    assert parse_innings_pitched("5.0") == (15, 5.0)
    assert parse_innings_pitched("5.1") == (16, pytest.approx(16 / 3.0))
    assert parse_innings_pitched("0.2") == (2, pytest.approx(2 / 3.0))
    assert parse_innings_pitched(None) == (0, 0.0)
    with pytest.raises(ValueError, match="invalid MLB innings-pitched"):
        parse_innings_pitched("5.3")


def test_classify_il_transaction_actions_and_lengths() -> None:
    assert classify_il_transaction("Club placed RHP Foo on the 15-day injured list.") == (
        "placed",
        15,
    )
    assert classify_il_transaction(
        "Club transferred RHP Foo from the 15-day injured list to the 60-day injured list."
    ) == ("transferred", 60)
    assert classify_il_transaction("Club activated RHP Foo from the 10-day injured list.") == (
        "activated",
        10,
    )
    assert classify_il_transaction("Club placed C Bar on the 7-day concussion injured list.") == (
        "placed",
        7,
    )


def test_build_season_cache_dedupes_writes_parquet_and_reuses_raw_cache(tmp_path: Path) -> None:
    raw_dir = tmp_path / "raw"
    processed_dir = tmp_path / "processed"
    session = _FakeSession()

    summary = build_season_cache(
        season=2025,
        raw_dir=raw_dir,
        processed_dir=processed_dir,
        session=session,  # type: ignore[arg-type]
        batch_size=50,
        max_workers=2,
    )
    assert summary == {
        "schedule_games": 1,
        "pitcher_appearances": 2,
        "unique_pitchers": 2,
        "il_transactions": 1,
    }
    first_call_count = len(session.calls)
    assert first_call_count > 0

    # Verify Parquet outputs are queryable offline via DuckDB.
    con = duckdb.connect()
    sched_row = con.execute(
        "SELECT COUNT(*) FROM read_parquet(?)",
        [str(processed_dir / "schedules_2025.parquet")],
    ).fetchone()
    assert sched_row is not None
    assert sched_row[0] == 1

    log_rows = con.execute(
        "SELECT player_id, outs, pitches FROM read_parquet(?) ORDER BY player_id",
        [str(processed_dir / "pitcher_game_logs_2025.parquet")],
    ).fetchall()
    assert log_rows == [(500001, 16, 84), (500002, 5, 21)]

    il_rows = con.execute(
        "SELECT transaction_id, il_action, il_length_days FROM read_parquet(?)",
        [str(processed_dir / "il_transactions_2025.parquet")],
    ).fetchall()
    assert il_rows == [(9001, "placed", 15)]

    # Second run must serve strictly from raw JSON cache with ZERO HTTP requests.
    second_session = _FakeSession()
    client = MLBStatsClient(raw_dir=raw_dir, session=second_session)  # type: ignore[arg-type]
    assert client.get_json("schedule", {"sportId": 1}, "2025/schedule.json")["dates"]
    assert second_session.calls == []

    summary_cached = build_season_cache(
        season=2025,
        raw_dir=raw_dir,
        processed_dir=processed_dir,
        session=second_session,  # type: ignore[arg-type]
    )
    assert summary_cached == summary
    assert second_session.calls == []
