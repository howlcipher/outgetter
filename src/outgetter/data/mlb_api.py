"""Cached MLB Stats API fetcher for regular-season schedules, game logs, and IL transactions.

Objective:
    Fetch official MLB regular-season schedules, pitcher game-by-game box scores,
    and Injured List (IL) transactions from ``statsapi.mlb.com/api/v1``, store
    immutable raw JSON responses under ``data/raw/{season}/``, and materialize
    deterministic Parquet tables under ``data/processed/`` so downstream
    simulations and dashboards run entirely offline.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

BASE_URL = "https://statsapi.mlb.com/api/v1"
DEFAULT_TIMEOUT_SECONDS = 20.0
DEFAULT_BATCH_SIZE = 50
DEFAULT_MAX_WORKERS = 6

_IL_LENGTH_RE = re.compile(r"\b(7|10|15|60)-day\s+(?:concussion\s+)?injured\s+list\b", re.I)


def parse_innings_pitched(ip_value: str | float | int | None) -> tuple[int, float]:
    """Convert MLB innings-pitched notation (e.g. ``'5.1'``) to ``(outs, decimal_ip)``."""
    if ip_value is None:
        return (0, 0.0)
    text = str(ip_value).strip()
    if not text:
        return (0, 0.0)
    if "." not in text:
        whole = int(text)
        if whole < 0:
            raise ValueError(f"negative innings pitched: {text!r}")
        return (whole * 3, float(whole))
    whole_str, frac_str = text.split(".", maxsplit=1)
    whole = int(whole_str)
    frac = int(frac_str)
    if whole < 0 or frac not in (0, 1, 2):
        raise ValueError(f"invalid MLB innings-pitched notation: {text!r}")
    outs = whole * 3 + frac
    return (outs, outs / 3.0)


def classify_il_transaction(description: str) -> tuple[str, int | None]:
    """Classify an MLB transaction description into ``(il_action, il_length_days)``."""
    low = description.lower()
    action = "other"
    if "transferred" in low:
        action = "transferred"
    elif "placed" in low:
        action = "placed"
    elif "activated" in low:
        action = "activated"

    matches = [int(m.group(1)) for m in _IL_LENGTH_RE.finditer(description)]
    # For transfers ("from the 15-day ... to the 60-day ..."), use the destination list length.
    length_days = matches[-1] if matches else None
    return (action, length_days)


def _month_windows(season: int) -> list[tuple[date, date]]:
    start = date(season, 2, 15)
    end = date(season, 10, 15)
    windows: list[tuple[date, date]] = []
    cursor = start
    while cursor <= end:
        chunk_end = min(cursor + timedelta(days=27), end)
        windows.append((cursor, chunk_end))
        cursor = chunk_end + timedelta(days=1)
    return windows


def _default_session() -> requests.Session:
    session = requests.Session()
    retry = Retry(
        total=3,
        backoff_factor=0.5,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET",),
    )
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    session.headers.update({"User-Agent": "outgetter/0.1.0"})
    return session


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    tmp_path.write_text(
        json.dumps(payload, separators=(",", ":"), sort_keys=True), encoding="utf-8"
    )
    tmp_path.replace(path)


class MLBStatsClient:
    """HTTP client for ``statsapi.mlb.com/api/v1`` backed by disk JSON caching."""

    def __init__(
        self,
        raw_dir: Path,
        session: requests.Session | None = None,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
        force_refresh: bool = False,
        base_url: str = BASE_URL,
    ) -> None:
        self.raw_dir = raw_dir
        self.session = session if session is not None else _default_session()
        self.timeout_seconds = timeout_seconds
        self.force_refresh = force_refresh
        self.base_url = base_url.rstrip("/")

    def get_json(
        self,
        endpoint: str,
        params: dict[str, str | int],
        cache_relpath: str,
    ) -> dict[str, Any]:
        """Fetch JSON from an MLB Stats API endpoint, reading from cache when present."""
        cache_path = self.raw_dir / cache_relpath
        if not self.force_refresh and cache_path.is_file():
            return json.loads(cache_path.read_text(encoding="utf-8"))

        url = f"{self.base_url}/{endpoint.lstrip('/')}"
        response = self.session.get(url, params=params, timeout=self.timeout_seconds)
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict):
            raise ValueError(f"expected JSON object from {url}, got {type(payload).__name__}")
        _write_json_atomic(cache_path, payload)
        return payload


def _extract_schedule_rows(payload: dict[str, Any], season: int) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for day_block in payload.get("dates", []):
        fallback_date = day_block.get("date", "")
        for game in day_block.get("games", []):
            status = game.get("status", {})
            abstract = str(status.get("abstractGameState", ""))
            detailed = str(status.get("detailedState", ""))
            coded = str(status.get("codedGameState", ""))
            if "postponed" in detailed.lower() or "cancelled" in detailed.lower():
                continue
            if abstract != "Final" and coded not in {"F", "O"}:
                continue
            teams = game.get("teams", {})
            away = teams.get("away", {})
            home = teams.get("home", {})
            rows.append(
                {
                    "season": season,
                    "game_pk": int(game["gamePk"]),
                    "game_date": str(game.get("officialDate") or fallback_date),
                    "double_header": str(game.get("doubleHeader", "N")),
                    "game_number": int(game.get("gameNumber", 1)),
                    "away_team_id": int(away["team"]["id"]),
                    "home_team_id": int(home["team"]["id"]),
                    "away_score": away.get("score"),
                    "home_score": home.get("score"),
                    "venue_id": game.get("venue", {}).get("id"),
                    "status_detailed": detailed,
                }
            )

    columns = [
        "season",
        "game_pk",
        "game_date",
        "double_header",
        "game_number",
        "away_team_id",
        "home_team_id",
        "away_score",
        "home_score",
        "venue_id",
        "status_detailed",
    ]
    if not rows:
        return pd.DataFrame(columns=columns)

    df = pd.DataFrame(rows)
    df = df.drop_duplicates(subset=["game_pk"], keep="last")
    df = df.sort_values(["game_date", "game_pk"]).reset_index(drop=True)
    return df


def fetch_schedule(
    season: int,
    client: MLBStatsClient,
    processed_dir: Path,
) -> pd.DataFrame:
    """Fetch and cache the completed MLB regular-season schedule to Parquet."""
    payload = client.get_json(
        "schedule",
        params={"sportId": 1, "season": season, "gameType": "R"},
        cache_relpath=f"{season}/schedule.json",
    )
    df = _extract_schedule_rows(payload, season)
    processed_dir.mkdir(parents=True, exist_ok=True)
    out_path = processed_dir / f"schedules_{season}.parquet"
    df.to_parquet(out_path, index=False)
    return df


def _fetch_season_pitcher_ids(season: int, client: MLBStatsClient) -> list[int]:
    limit = 2000
    offset = 0
    pitcher_ids: set[int] = set()
    while True:
        payload = client.get_json(
            "stats",
            params={
                "stats": "season",
                "group": "pitching",
                "season": season,
                "gameType": "R",
                "playerPool": "ALL",
                "limit": limit,
                "offset": offset,
            },
            cache_relpath=f"{season}/season_pitchers_{offset}.json",
        )
        stats_blocks = payload.get("stats", [])
        splits = stats_blocks[0].get("splits", []) if stats_blocks else []
        total_splits = int(stats_blocks[0].get("totalSplits", len(splits))) if stats_blocks else 0
        for split in splits:
            player = split.get("player", {})
            if "id" in player:
                pitcher_ids.add(int(player["id"]))
        offset += len(splits)
        if not splits or offset >= total_splits:
            break
    return sorted(pitcher_ids)


def _chunk_ids(ids: Sequence[int], batch_size: int) -> list[list[int]]:
    if batch_size <= 0:
        raise ValueError("batch_size must be positive")
    return [list(ids[i : i + batch_size]) for i in range(0, len(ids), batch_size)]


def _extract_game_log_rows(payload: dict[str, Any], season: int) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for person in payload.get("people", []):
        player_id = int(person["id"])
        full_name = str(person.get("fullName", ""))
        pitch_hand = str(person.get("pitchHand", {}).get("code", ""))
        stats_blocks = person.get("stats", [])
        if not stats_blocks:
            continue
        for split in stats_blocks[0].get("splits", []):
            stat = split.get("stat", {})
            game_pk = split.get("game", {}).get("gamePk")
            if game_pk is None:
                continue
            ip_str = str(stat.get("inningsPitched", "0.0"))
            outs_field = stat.get("outs")
            if outs_field is not None:
                outs = int(outs_field)
                decimal_ip = outs / 3.0
            else:
                outs, decimal_ip = parse_innings_pitched(ip_str)
            pitches = stat.get("numberOfPitches")
            rows.append(
                {
                    "season": season,
                    "game_pk": int(game_pk),
                    "game_date": str(split.get("date", "")),
                    "player_id": player_id,
                    "player_name": full_name,
                    "pitch_hand": pitch_hand,
                    "team_id": int(split["team"]["id"]) if split.get("team") else None,
                    "opponent_id": int(split["opponent"]["id"]) if split.get("opponent") else None,
                    "is_home": bool(split.get("isHome", False)),
                    "games_started": int(stat.get("gamesStarted", 0)),
                    "games_finished": int(stat.get("gamesFinished", 0)),
                    "innings_pitched_str": ip_str,
                    "outs": outs,
                    "ip_decimal": decimal_ip,
                    "pitches": int(pitches) if pitches is not None else None,
                    "strikes": int(stat["strikes"]) if stat.get("strikes") is not None else None,
                    "batters_faced": int(stat.get("battersFaced", 0)),
                    "hits": int(stat.get("hits", 0)),
                    "strikeouts": int(stat.get("strikeOuts", 0)),
                    "walks": int(stat.get("baseOnBalls", 0)),
                    "hit_by_pitch": int(stat.get("hitByPitch", 0)),
                    "home_runs": int(stat.get("homeRuns", 0)),
                    "runs": int(stat.get("runs", 0)),
                    "earned_runs": int(stat.get("earnedRuns", 0)),
                    "inherited_runners": int(stat.get("inheritedRunners", 0)),
                    "inherited_runners_scored": int(stat.get("inheritedRunnersScored", 0)),
                }
            )
    return rows


def fetch_pitcher_game_logs(
    season: int,
    client: MLBStatsClient,
    processed_dir: Path,
    batch_size: int = DEFAULT_BATCH_SIZE,
    max_workers: int = DEFAULT_MAX_WORKERS,
) -> pd.DataFrame:
    """Fetch and cache all pitcher regular-season game logs via batched hydration."""
    pitcher_ids = _fetch_season_pitcher_ids(season, client)
    batches = _chunk_ids(pitcher_ids, batch_size)

    def _load_batch(batch: list[int]) -> list[dict[str, Any]]:
        joined = ",".join(str(pid) for pid in batch)
        digest = hashlib.sha256(joined.encode("utf-8")).hexdigest()[:12]
        payload = client.get_json(
            "people",
            params={
                "personIds": joined,
                "hydrate": f"stats(group=[pitching],type=[gameLog],season={season},gameType=R)",
            },
            cache_relpath=f"{season}/game_logs/batch_{digest}.json",
        )
        return _extract_game_log_rows(payload, season)

    all_rows: list[dict[str, Any]] = []
    if batches:
        workers = max(1, min(max_workers, len(batches)))
        with ThreadPoolExecutor(max_workers=workers) as executor:
            for batch_rows in executor.map(_load_batch, batches):
                all_rows.extend(batch_rows)

    columns = [
        "season",
        "game_pk",
        "game_date",
        "player_id",
        "player_name",
        "pitch_hand",
        "team_id",
        "opponent_id",
        "is_home",
        "games_started",
        "games_finished",
        "innings_pitched_str",
        "outs",
        "ip_decimal",
        "pitches",
        "strikes",
        "batters_faced",
        "hits",
        "strikeouts",
        "walks",
        "hit_by_pitch",
        "home_runs",
        "runs",
        "earned_runs",
        "inherited_runners",
        "inherited_runners_scored",
    ]
    if not all_rows:
        df = pd.DataFrame(columns=columns)
    else:
        df = pd.DataFrame(all_rows)
        df = df.drop_duplicates(subset=["game_pk", "player_id"], keep="last")
        df = df.sort_values(["game_date", "game_pk", "player_id"]).reset_index(drop=True)

    processed_dir.mkdir(parents=True, exist_ok=True)
    df.to_parquet(processed_dir / f"pitcher_game_logs_{season}.parquet", index=False)
    return df


def fetch_il_transactions(
    season: int,
    client: MLBStatsClient,
    processed_dir: Path,
) -> pd.DataFrame:
    """Fetch and cache MLB Injured List (IL) transactions for a season."""
    rows: list[dict[str, Any]] = []
    for start_d, end_d in _month_windows(season):
        start_s = start_d.isoformat()
        end_s = end_d.isoformat()
        payload = client.get_json(
            "transactions",
            params={"sportId": 1, "startDate": start_s, "endDate": end_s},
            cache_relpath=f"{season}/transactions/tx_{start_s}_{end_s}.json",
        )
        for tx in payload.get("transactions", []):
            desc = str(tx.get("description") or "")
            if "injured list" not in desc.lower():
                continue
            person = tx.get("person") or {}
            if "id" not in person:
                continue
            il_action, il_length_days = classify_il_transaction(desc)
            to_team = tx.get("toTeam") or {}
            from_team = tx.get("fromTeam") or {}
            rows.append(
                {
                    "season": season,
                    "transaction_id": int(tx["id"]),
                    "player_id": int(person["id"]),
                    "player_name": str(person.get("fullName", "")),
                    "type_code": str(tx.get("typeCode", "")),
                    "date": str(tx.get("date", "")),
                    "effective_date": str(tx.get("effectiveDate") or tx.get("date", "")),
                    "to_team_id": int(to_team["id"]) if to_team.get("id") is not None else None,
                    "from_team_id": (
                        int(from_team["id"]) if from_team.get("id") is not None else None
                    ),
                    "il_action": il_action,
                    "il_length_days": il_length_days,
                    "description": desc,
                }
            )

    columns = [
        "season",
        "transaction_id",
        "player_id",
        "player_name",
        "type_code",
        "date",
        "effective_date",
        "to_team_id",
        "from_team_id",
        "il_action",
        "il_length_days",
        "description",
    ]
    if not rows:
        df = pd.DataFrame(columns=columns)
    else:
        df = pd.DataFrame(rows)
        df = df.drop_duplicates(subset=["transaction_id"], keep="last")
        df = df.sort_values(["effective_date", "transaction_id"]).reset_index(drop=True)

    processed_dir.mkdir(parents=True, exist_ok=True)
    df.to_parquet(processed_dir / f"il_transactions_{season}.parquet", index=False)
    return df


def build_season_cache(
    season: int,
    raw_dir: Path = Path("data/raw"),
    processed_dir: Path = Path("data/processed"),
    force_refresh: bool = False,
    session: requests.Session | None = None,
    batch_size: int = DEFAULT_BATCH_SIZE,
    max_workers: int = DEFAULT_MAX_WORKERS,
) -> dict[str, int]:
    """Build local raw JSON and processed Parquet caches for one MLB season."""
    client = MLBStatsClient(raw_dir=raw_dir, session=session, force_refresh=force_refresh)
    schedule_df = fetch_schedule(season, client, processed_dir)
    logs_df = fetch_pitcher_game_logs(
        season,
        client,
        processed_dir,
        batch_size=batch_size,
        max_workers=max_workers,
    )
    il_df = fetch_il_transactions(season, client, processed_dir)
    return {
        "schedule_games": len(schedule_df),
        "pitcher_appearances": len(logs_df),
        "unique_pitchers": int(logs_df["player_id"].nunique()) if not logs_df.empty else 0,
        "il_transactions": len(il_df),
    }


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for fetching and caching MLB regular-season data."""
    parser = argparse.ArgumentParser(
        prog="outgetter-fetch",
        description="Fetch and cache MLB regular-season schedules, pitcher game logs, and IL data.",
    )
    parser.add_argument("--season", type=int, required=True, help="MLB season year (e.g. 2025)")
    parser.add_argument("--raw-dir", type=Path, default=Path("data/raw"))
    parser.add_argument("--processed-dir", type=Path, default=Path("data/processed"))
    parser.add_argument("--force-refresh", action="store_true")
    parser.add_argument("--batch-size", type=int, default=DEFAULT_BATCH_SIZE)
    parser.add_argument("--max-workers", type=int, default=DEFAULT_MAX_WORKERS)
    args = parser.parse_args(argv)

    summary = build_season_cache(
        season=args.season,
        raw_dir=args.raw_dir,
        processed_dir=args.processed_dir,
        force_refresh=args.force_refresh,
        batch_size=args.batch_size,
        max_workers=args.max_workers,
    )
    print(json.dumps({"season": args.season, **summary}, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
