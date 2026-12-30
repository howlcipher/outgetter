"""Historical pitcher salary CSV ingestion and empirical IL-days-per-100-IP rates.

Objective:
    Ingest optional Cot's/Spotrac pitcher salary CSVs (with a transparent market
    fallback when CSV rows are absent), reconstruct non-overlapping pitcher IL
    stints from MLB Stats API transactions, and compute cohort-level empirical
    IL-days-per-100-IP injury rates.
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from outgetter.cohorts import classify_cohort

MLB_MIN_SALARIES: dict[int, float] = {
    2022: 700_000.0,
    2023: 720_000.0,
    2024: 740_000.0,
    2025: 760_000.0,
    2026: 780_000.0,
}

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
    return re.sub(r"[^a-z0-9]+", " ", str(name).lower()).strip()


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
    elif row.get("ip_per_app", 0.0) >= 1.8:
        est = min_sal + (workload**1.2) * (quality**1.4) * 8_500_000.0
    else:
        est = min_sal + (workload**1.1) * (quality**1.25) * 3_400_000.0
    return float(np.clip(round(est, -3), min_sal, 36_000_000.0))


def attach_salaries(
    metrics_df: pd.DataFrame,
    season: int,
    salary_csv: Path | None = None,
) -> pd.DataFrame:
    """Attach CSV pitcher salaries where present and clearly label fallback estimates."""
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
        else:
            salaries.append(_estimate_salary_usd(row, season))
            sources.append("estimated_market_model")

    out["salary_usd"] = salaries
    out["salary_source"] = sources
    return out.drop(columns=["name_key"])


def compute_empirical_il_rates(
    il_df: pd.DataFrame,
    metrics_df: pd.DataFrame,
    season: int,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Reconstruct non-overlapping pitcher IL stints and cohort IL-days-per-100-IP."""
    out = metrics_df.copy()
    if "cohort" not in out.columns:
        out["cohort"] = [
            classify_cohort(float(ip_a), int(gs), int(rel))
            for ip_a, gs, rel in zip(
                out["ip_per_app"], out["games_started"], out["relief_appearances"], strict=True
            )
        ]

    pitcher_ids = set(int(pid) for pid in out["player_id"])
    season_end = date(season, 9, 30)
    per_pitcher_days: dict[int, int] = {}
    per_pitcher_stints: dict[int, int] = {}

    if not il_df.empty:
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
                if action == "placed":
                    if stint_start is None:
                        stint_start = eff_date
                        stints_count += 1
                elif action == "transferred":
                    if stint_start is None:
                        stint_start = eff_date
                        stints_count += 1
                elif action == "activated":
                    if stint_start is not None:
                        end_d = min(eff_date, season_end)
                        if end_d >= stint_start:
                            days_total += max(1, (end_d - stint_start).days)
                        stint_start = None
            if stint_start is not None and stint_start <= season_end:
                days_total += max(1, (season_end - stint_start).days)
            per_pitcher_days[int(pid)] = days_total
            per_pitcher_stints[int(pid)] = stints_count

    out["il_days"] = [per_pitcher_days.get(int(pid), 0) for pid in out["player_id"]]
    out["il_stints"] = [per_pitcher_stints.get(int(pid), 0) for pid in out["player_id"]]

    rates = out.groupby("cohort", as_index=False).agg(
        sample_pitchers=("player_id", "count"),
        sample_ip=("total_ip", "sum"),
        total_il_stints=("il_stints", "sum"),
        total_il_days=("il_days", "sum"),
    )
    rates["season"] = season
    rates["il_days_per_100_ip"] = np.where(
        rates["sample_ip"] > 0, rates["total_il_days"] * 100.0 / rates["sample_ip"], 0.0
    )
    rates["il_stints_per_100_ip"] = np.where(
        rates["sample_ip"] > 0, rates["total_il_stints"] * 100.0 / rates["sample_ip"], 0.0
    )
    rates["mean_stint_days"] = np.where(
        rates["total_il_stints"] > 0, rates["total_il_days"] / rates["total_il_stints"], 15.0
    )
    return out, rates.sort_values("cohort").reset_index(drop=True)


def enrich_salaries_and_il(
    season: int,
    metrics_df: pd.DataFrame,
    il_df: pd.DataFrame,
    processed_dir: Path = Path("data/processed"),
    salary_csv: Path | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Attach salaries, compute empirical IL rates, and save both Parquet outputs."""
    with_sal = attach_salaries(metrics_df, season, salary_csv=salary_csv)
    enriched, rates = compute_empirical_il_rates(il_df, with_sal, season)
    processed_dir.mkdir(parents=True, exist_ok=True)
    enriched.to_parquet(processed_dir / f"pitcher_enriched_{season}.parquet", index=False)
    rates.to_parquet(processed_dir / f"il_rates_{season}.parquet", index=False)
    return enriched, rates
