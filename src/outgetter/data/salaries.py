"""Historical pitcher salary ingestion and empirical IL-days-per-100-IP rates.

Objective:
    Ingest optional Cot's/Spotrac pitcher salary CSVs and cached public Spotrac
    contract tables (with a transparent market fallback when rows are absent),
    reconstruct non-overlapping pitcher IL stints from MLB Stats API transactions,
    and compute both same-season and prior-season (t-1) lagged cohort IL rates.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from outgetter.cohorts import classify_cohort

MLB_MIN_SALARIES: dict[int, float] = {
    2022: 700_000.0,
    2023: 720_000.0,
    2024: 740_000.0,
    2025: 760_000.0,
    2026: 780_000.0,
}

SPOTRAC_BASE_URL = "https://raw.githubusercontent.com/FishOfPitt116/MLBContracts/main/dataset"

_NUM_RE = re.compile(r"^\$?\s*([0-9][0-9,]*(?:\.[0-9]+)?)\s*([kKmM]?)\s*$")


def parse_salary_usd(value: str | float | int) -> float:
    """Parse Cot's/Spotrac salary strings such as ``'$12.5M'`` or ``'850K'``."""
    if isinstance(value, (int, float)):
        parsed = float(value)
        if parsed < 0:
            raise ValueError(f"negative salary: {parsed}")
        return parsed
    text = str(value).strip()
    match = _NUM_RE.match(text)
    if not match:
        raise ValueError(f"invalid salary format: {value!r}")
    amount = float(match.group(1).replace(",", ""))
    suffix = match.group(2).lower()
    if suffix == "m":
        amount *= 1_000_000.0
    elif suffix == "k":
        amount *= 1_000.0
    if amount < 0:
        raise ValueError(f"negative salary: {amount}")
    return amount


def _norm_name(name: str) -> str:
    nfkd = unicodedata.normalize("NFKD", str(name))
    stripped = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    cleaned = re.sub(r"[^a-z0-9]+", " ", stripped.lower()).strip()
    return re.sub(r"\b(jr|sr|ii|iii|iv)\b$", "", cleaned).strip()


def _is_pitcher_position(position: object) -> bool:
    if position is None or (isinstance(position, float) and np.isnan(position)):
        return False
    text = str(position).strip().upper()
    if not text:
        return False
    return any(tok in ("P", "TWP") or tok.startswith(("SP", "RP", "CL")) for tok in text.split("/"))


def load_salary_csv(path: Path) -> pd.DataFrame:
    """Load and validate a historical pitcher salary CSV."""
    df = pd.read_csv(path)
    if "salary_usd" not in df.columns:
        raise ValueError("salary CSV must contain a 'salary_usd' column")
    if "player_id" not in df.columns and "player_name" not in df.columns:
        raise ValueError("salary CSV must contain 'player_id' or 'player_name'")

    out = df.copy()
    out["salary_usd"] = [parse_salary_usd(v) for v in out["salary_usd"]]
    if "player_id" in out.columns:
        out["player_id"] = pd.to_numeric(out["player_id"], errors="coerce")
    if "player_name" in out.columns:
        out["name_key"] = [_norm_name(n) for n in out["player_name"]]
    if "season" in out.columns:
        out["season"] = pd.to_numeric(out["season"], errors="coerce")
    return out


def expand_spotrac_contracts(contracts_df: pd.DataFrame, players_df: pd.DataFrame) -> pd.DataFrame:
    """Join public Spotrac contracts with player names and expand multi-year deals."""
    if contracts_df.empty or players_df.empty:
        return pd.DataFrame(
            columns=[
                "season",
                "name_key",
                "salary_usd",
                "fangraphs_id",
                "contract_type",
                "service_time",
                "position",
            ]
        )
    filtered_players = players_df
    if "position" in players_df.columns:
        filtered_players = players_df[players_df["position"].map(_is_pitcher_position)]
    if filtered_players.empty:
        return pd.DataFrame(
            columns=[
                "season",
                "name_key",
                "salary_usd",
                "fangraphs_id",
                "contract_type",
                "service_time",
                "position",
            ]
        )
    merged = contracts_df.merge(
        filtered_players[["player_id", "fangraphs_id", "first_name", "last_name", "position"]],
        on="player_id",
        how="inner",
    )
    rows: list[dict[str, object]] = []
    for _, r in merged.iterrows():
        start_yr = int(r["year"])
        dur = max(1, int(r["duration"])) if pd.notna(r.get("duration")) else 1
        total_val = float(r["value"]) if pd.notna(r.get("value")) else 0.0
        if total_val <= 0:
            continue
        aav_usd = (total_val / dur) * 1_000_000.0
        full_name = f"{r.get('first_name', '')} {r.get('last_name', '')}".strip()
        nkey = _norm_name(full_name)
        if not nkey:
            continue
        for yr in range(start_yr, min(start_yr + dur, 2028)):
            if yr < 2022:
                continue
            rows.append(
                {
                    "season": yr,
                    "signed_year": start_yr,
                    "name_key": nkey,
                    "salary_usd": aav_usd,
                    "fangraphs_id": r.get("fangraphs_id"),
                    "contract_type": str(r.get("type", "")),
                    "service_time": r.get("service_time"),
                    "position": str(r.get("position", "")),
                }
            )
    if not rows:
        return pd.DataFrame(
            columns=[
                "season",
                "name_key",
                "salary_usd",
                "fangraphs_id",
                "contract_type",
                "service_time",
                "position",
            ]
        )
    out = pd.DataFrame(rows)
    out = out.sort_values(["name_key", "season", "signed_year"]).drop_duplicates(
        subset=["name_key", "season"], keep="last"
    )
    return out.drop(columns=["signed_year"]).reset_index(drop=True)


def fetch_spotrac_salaries(
    raw_dir: Path = Path("data/raw"),
    force_refresh: bool = False,
    session: requests.Session | None = None,
    timeout_seconds: float = 20.0,
) -> pd.DataFrame:
    """Download and cache public Spotrac contract CSVs into ``data/raw/spotrac/``."""
    cache_dir = raw_dir / "spotrac"
    contracts_path = cache_dir / "contracts_spotrac.csv"
    players_path = cache_dir / "players.csv"

    def _download(url: str, dest: Path) -> bool:
        if not force_refresh and dest.is_file():
            return True
        http = session if session is not None else requests.Session()
        try:
            resp = http.get(url, timeout=timeout_seconds)
            resp.raise_for_status()
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(resp.text, encoding="utf-8")
            return True
        except Exception:
            return dest.is_file()

    ok_c = _download(f"{SPOTRAC_BASE_URL}/contracts_spotrac.csv", contracts_path)
    ok_p = _download(f"{SPOTRAC_BASE_URL}/players.csv", players_path)
    if not (ok_c and ok_p):
        return pd.DataFrame()
    return expand_spotrac_contracts(pd.read_csv(contracts_path), pd.read_csv(players_path))


def _estimate_salary_usd(row: pd.Series, season: int) -> float:
    """Deterministic market/arbitration salary proxy for rows missing CSV data."""
    min_sal = MLB_MIN_SALARIES.get(season, 760_000.0)
    ip = float(row.get("total_ip", 0.0))
    gs = int(row.get("games_started", 0))
    gf = int(row.get("games_finished", 0))
    fip = float(row.get("fip", 4.30))
    quality = max(0.25, (4.85 - fip) / 1.35)
    workload = max(0.0, ip / 100.0)

    if ip >= 120 and gs >= 18:
        est = min_sal + (workload**1.35) * (quality**1.6) * 11_500_000.0
    elif gf >= 15 and fip < 3.9:
        est = min_sal + (quality**1.55) * 6_200_000.0
    elif float(row.get("ip_per_app", 0.0)) >= 1.8:
        est = min_sal + (workload**1.2) * (quality**1.4) * 8_500_000.0
    else:
        est = min_sal + (workload**1.1) * (quality**1.25) * 3_400_000.0
    return float(np.clip(round(est, -3), min_sal, 36_000_000.0))


def attach_salaries(
    metrics_df: pd.DataFrame,
    season: int,
    salary_csv: Path | None = None,
    spotrac_df: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Attach pitcher salaries (CSV > public Spotrac > market proxy) with provenance."""
    out = metrics_df.copy()
    out["name_key"] = [_norm_name(n) for n in out["player_name"]]
    out["cohort"] = [
        classify_cohort(float(ip_a), int(gs), int(rel))
        for ip_a, gs, rel in zip(
            out["ip_per_app"], out["games_started"], out["relief_appearances"], strict=True
        )
    ]

    csv_by_id: dict[int, float] = {}
    csv_by_name: dict[str, float] = {}
    if salary_csv is not None and salary_csv.is_file():
        sal_df = load_salary_csv(salary_csv)
        if "season" in sal_df.columns:
            sal_df = sal_df[sal_df["season"] == season]
        for _, srow in sal_df.iterrows():
            if "player_id" in sal_df.columns and pd.notna(srow.get("player_id")):
                csv_by_id[int(srow["player_id"])] = float(srow["salary_usd"])
            if "name_key" in sal_df.columns and srow.get("name_key"):
                csv_by_name[str(srow["name_key"])] = float(srow["salary_usd"])

    spotrac_by_name: dict[str, float] = {}
    if spotrac_df is not None and not spotrac_df.empty:
        sp = spotrac_df[spotrac_df["season"] == season]
        for _, srow in sp.iterrows():
            nkey = str(srow.get("name_key", ""))
            if nkey:
                spotrac_by_name[nkey] = float(srow["salary_usd"])

    salaries: list[float] = []
    sources: list[str] = []
    for _, row in out.iterrows():
        pid = int(row["player_id"])
        nkey = str(row["name_key"])
        if pid in csv_by_id:
            salaries.append(csv_by_id[pid])
            sources.append("csv")
        elif nkey in csv_by_name:
            salaries.append(csv_by_name[nkey])
            sources.append("csv")
        elif nkey in spotrac_by_name:
            salaries.append(spotrac_by_name[nkey])
            sources.append("spotrac_public")
        else:
            salaries.append(_estimate_salary_usd(row, season))
            sources.append("estimated_market_model")

    out["salary_usd"] = salaries
    out["salary_source"] = sources
    return out.drop(columns=["name_key"])


def _reconstruct_stints(
    il_df: pd.DataFrame,
    pitcher_ids: set[int],
    season: int,
    season_start: date | None = None,
    season_end: date | None = None,
) -> tuple[dict[int, int], dict[int, int]]:
    reg_start = season_start if season_start is not None else date(season, 3, 27)
    reg_end = season_end if season_end is not None else date(season, 9, 30)
    per_pitcher_days: dict[int, int] = {}
    per_pitcher_stints: dict[int, int] = {}
    if il_df.empty:
        return per_pitcher_days, per_pitcher_stints

    p_il = il_df[il_df["player_id"].isin(pitcher_ids)].copy()
    p_il = p_il.sort_values(["player_id", "effective_date", "transaction_id"])
    for pid, grp in p_il.groupby("player_id"):
        stint_start: date | None = None
        days_total = 0
        stints_count = 0
        for _, tx in grp.iterrows():
            eff_raw = str(tx.get("effective_date") or tx.get("date") or "").strip()
            if not eff_raw:
                continue
            try:
                eff_date = date.fromisoformat(eff_raw[:10])
            except ValueError:
                continue
            action = str(tx.get("il_action", "other"))
            if action in ("placed", "transferred"):
                if stint_start is None:
                    stint_start = max(eff_date, reg_start)
                    stints_count += 1
            elif action == "activated" and stint_start is not None:
                if eff_date >= reg_start:
                    end_d = min(eff_date, reg_end)
                    if end_d >= stint_start:
                        days_total += max(1, (end_d - stint_start).days)
                else:
                    # Activated before Opening Day: zero regular-season days missed.
                    stints_count = max(0, stints_count - 1)
                stint_start = None
        if stint_start is not None and stint_start <= reg_end:
            days_total += max(1, (reg_end - stint_start).days)
        per_pitcher_days[int(pid)] = days_total
        per_pitcher_stints[int(pid)] = stints_count
    return per_pitcher_days, per_pitcher_stints


def _aggregate_il_rates(
    df: pd.DataFrame,
    cohort_col: str,
    season: int,
    rate_method: str,
) -> pd.DataFrame:
    rates = df.groupby(cohort_col, as_index=False).agg(
        sample_pitchers=("player_id", "count"),
        sample_ip=("total_ip", "sum"),
        total_il_stints=("il_stints", "sum"),
        total_il_days=("il_days", "sum"),
    )
    rates = rates.rename(columns={cohort_col: "cohort"})
    rates["season"] = season
    rates["rate_method"] = rate_method
    rates["il_days_per_100_ip"] = np.where(
        rates["sample_ip"] > 0, rates["total_il_days"] * 100.0 / rates["sample_ip"], 0.0
    )
    rates["il_stints_per_100_ip"] = np.where(
        rates["sample_ip"] > 0, rates["total_il_stints"] * 100.0 / rates["sample_ip"], 0.0
    )
    rates["mean_stint_days"] = np.where(
        rates["total_il_stints"] > 0, rates["total_il_days"] / rates["total_il_stints"], 15.0
    )
    return rates.sort_values("cohort").reset_index(drop=True)


def compute_empirical_il_rates(
    il_df: pd.DataFrame,
    metrics_df: pd.DataFrame,
    season: int,
    season_start: date | None = None,
    season_end: date | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Reconstruct non-overlapping pitcher IL stints and same-season cohort IL rates."""
    out = metrics_df.copy()
    if "cohort" not in out.columns:
        out["cohort"] = [
            classify_cohort(float(ip_a), int(gs), int(rel))
            for ip_a, gs, rel in zip(
                out["ip_per_app"], out["games_started"], out["relief_appearances"], strict=True
            )
        ]

    pitcher_ids = {int(pid) for pid in out["player_id"]}
    days_map, stints_map = _reconstruct_stints(
        il_df, pitcher_ids, season, season_start=season_start, season_end=season_end
    )
    out["il_days"] = [days_map.get(int(pid), 0) for pid in out["player_id"]]
    out["il_stints"] = [stints_map.get(int(pid), 0) for pid in out["player_id"]]
    rates = _aggregate_il_rates(out, "cohort", season, rate_method="same_season")
    return out, rates


def compute_lagged_il_rates(
    il_df: pd.DataFrame,
    metrics_df: pd.DataFrame,
    prior_metrics_df: pd.DataFrame | None,
    season: int,
    season_start: date | None = None,
    season_end: date | None = None,
) -> pd.DataFrame:
    """Compute IL rates grouped by prior-season (t-1) cohort to curb survivorship bias."""
    out, same_rates = compute_empirical_il_rates(
        il_df, metrics_df, season, season_start=season_start, season_end=season_end
    )
    if prior_metrics_df is None or prior_metrics_df.empty:
        return same_rates

    prior_cohort_map: dict[int, str] = {}
    for _, prow in prior_metrics_df.iterrows():
        prior_cohort_map[int(prow["player_id"])] = classify_cohort(
            float(prow["ip_per_app"]),
            int(prow["games_started"]),
            int(prow["relief_appearances"]),
        )
    out["lagged_cohort"] = [
        prior_cohort_map.get(int(pid), str(cur_cohort))
        for pid, cur_cohort in zip(out["player_id"], out["cohort"], strict=True)
    ]
    return _aggregate_il_rates(out, "lagged_cohort", season, rate_method="prior_season_lagged")


def enrich_salaries_and_il(
    season: int,
    metrics_df: pd.DataFrame,
    il_df: pd.DataFrame,
    processed_dir: Path = Path("data/processed"),
    salary_csv: Path | None = None,
    spotrac_df: pd.DataFrame | None = None,
    prior_metrics_df: pd.DataFrame | None = None,
    season_start: date | None = None,
    season_end: date | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Attach salaries, compute same-season & t-1 lagged IL rates, and save Parquet files."""
    with_sal = attach_salaries(metrics_df, season, salary_csv=salary_csv, spotrac_df=spotrac_df)
    enriched, rates_same = compute_empirical_il_rates(
        il_df, with_sal, season, season_start=season_start, season_end=season_end
    )
    rates_lagged = compute_lagged_il_rates(
        il_df,
        with_sal,
        prior_metrics_df,
        season,
        season_start=season_start,
        season_end=season_end,
    )
    processed_dir.mkdir(parents=True, exist_ok=True)
    enriched.to_parquet(processed_dir / f"pitcher_enriched_{season}.parquet", index=False)
    rates_same.to_parquet(processed_dir / f"il_rates_{season}.parquet", index=False)
    rates_lagged.to_parquet(processed_dir / f"il_rates_lagged_{season}.parquet", index=False)
    return enriched, rates_same, rates_lagged
