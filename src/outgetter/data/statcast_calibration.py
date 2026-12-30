"""Empirical pitch-level Statcast calibration for TTO, platoons, and inning pitch counts.

Objective:
    Pull stratified regular-season pitch-by-pitch Statcast windows via
    ``pybaseball.statcast`` (cached under ``data/raw/{season}/``) and derive
    empirical Times Through the Order (TTO) multipliers, L/R platoon multipliers,
    and single-inning pitch-count dispersion saved to ``data/processed/``.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import pandas as pd

DEFAULT_TTO: tuple[float, float, float, float] = (0.94, 1.00, 1.11, 1.22)
STRATIFIED_WINDOWS: tuple[tuple[str, str], ...] = (
    ("05-01", "05-04"),
    ("07-01", "07-04"),
    ("08-15", "08-18"),
)


@dataclass(frozen=True)
class EmpiricalCalibration:
    """Empirical simulation parameters calibrated from pitch-level Statcast data."""

    season: int
    tto_multipliers: tuple[float, float, float, float]
    platoon_same_hand_mult: float
    platoon_opp_hand_mult: float
    inning_pitches_mean: float
    inning_pitches_std: float
    high_stress_inning_rate: float
    sample_pitches: int
    sample_pa: int
    sample_pitcher_innings: int
    calibration_source: str

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2, sort_keys=True)


def default_calibration(season: int) -> EmpiricalCalibration:
    """Return literature-default calibration when Statcast pitch data is absent."""
    return EmpiricalCalibration(
        season=season,
        tto_multipliers=DEFAULT_TTO,
        platoon_same_hand_mult=0.94,
        platoon_opp_hand_mult=1.04,
        inning_pitches_mean=16.5,
        inning_pitches_std=4.8,
        high_stress_inning_rate=0.075,
        sample_pitches=0,
        sample_pa=0,
        sample_pitcher_innings=0,
        calibration_source="default_prior",
    )


def calibrate_from_statcast_pitches(
    pitches_df: pd.DataFrame,
    season: int,
    min_bucket_pa: int = 50,
) -> EmpiricalCalibration:
    """Derive empirical TTO, platoon, and inning-pitch parameters from Statcast rows."""
    if pitches_df.empty:
        return default_calibration(season)

    df = pitches_df.copy()
    sample_pitches = len(df)

    # Inning pitch-count distribution per (game_pk, inning, pitcher).
    if {"game_pk", "inning", "pitcher"}.issubset(df.columns):
        inn_counts = df.groupby(["game_pk", "inning", "pitcher"]).size().to_numpy(dtype=float)
        # Filter partial relief transitions < 5 pitches when estimating full-inning shape.
        full_inns = inn_counts[inn_counts >= 5]
        if len(full_inns) >= 10:
            inn_mean = float(np.mean(full_inns))
            inn_std = float(np.clip(np.std(full_inns, ddof=1), 2.5, 8.0))
            hs_rate = float(np.mean(full_inns >= 25.0))
            sample_inns = len(full_inns)
        else:
            inn_mean, inn_std, hs_rate, sample_inns = 16.5, 4.8, 0.075, len(inn_counts)
    else:
        inn_mean, inn_std, hs_rate, sample_inns = 16.5, 4.8, 0.075, 0

    pa_df = df.copy()
    if "woba_denom" in pa_df.columns and "woba_value" in pa_df.columns:
        pa_df["woba_denom_num"] = pd.to_numeric(pa_df["woba_denom"], errors="coerce").fillna(0.0)
        pa_df["woba_value_num"] = pd.to_numeric(pa_df["woba_value"], errors="coerce").fillna(0.0)
        pa_df = pa_df[pa_df["woba_denom_num"] > 0]
    else:
        pa_df = pa_df.iloc[0:0]

    sample_pa = int(pa_df["woba_denom_num"].sum()) if not pa_df.empty else 0
    if pa_df.empty or sample_pa < min_bucket_pa:
        return EmpiricalCalibration(
            season=season,
            tto_multipliers=DEFAULT_TTO,
            platoon_same_hand_mult=0.94,
            platoon_opp_hand_mult=1.04,
            inning_pitches_mean=round(inn_mean, 3),
            inning_pitches_std=round(inn_std, 3),
            high_stress_inning_rate=round(hs_rate, 4),
            sample_pitches=sample_pitches,
            sample_pa=sample_pa,
            sample_pitcher_innings=sample_inns,
            calibration_source="statcast_partial_prior",
        )

    lg_woba = float(pa_df["woba_value_num"].sum() / pa_df["woba_denom_num"].sum())

    # Times Through the Order multipliers anchored to overall league wOBA.
    tto_list = list(DEFAULT_TTO)
    if "n_thruorder_pitcher" in pa_df.columns and lg_woba > 0:
        tto_num = pd.to_numeric(pa_df["n_thruorder_pitcher"], errors="coerce").fillna(1).astype(int)
        pa_df["tto_bucket"] = np.clip(tto_num, 1, 4)
        for bucket in (1, 2, 3, 4):
            sub = pa_df[pa_df["tto_bucket"] == bucket]
            denom = float(sub["woba_denom_num"].sum())
            if denom >= min_bucket_pa:
                woba_b = float(sub["woba_value_num"].sum() / denom)
                mult = float(np.clip((woba_b / lg_woba) ** 1.35, 0.85, 1.35))
                tto_list[bucket - 1] = round(mult, 4)
        # Preserve non-decreasing TTO2 -> TTO3 -> TTO4 curve against tiny-bucket noise.
        if tto_list[2] < tto_list[1]:
            tto_list[2] = max(tto_list[1], DEFAULT_TTO[2])
        if tto_list[3] < tto_list[2]:
            tto_list[3] = max(tto_list[2], DEFAULT_TTO[3])

    same_mult, opp_mult = 0.94, 1.04
    if {"p_throws", "stand"}.issubset(pa_df.columns) and lg_woba > 0:
        same_mask = pa_df["p_throws"].astype(str) == pa_df["stand"].astype(str)
        for mask, is_same in ((same_mask, True), (~same_mask, False)):
            sub = pa_df[mask]
            denom = float(sub["woba_denom_num"].sum())
            if denom >= min_bucket_pa:
                woba_p = float(sub["woba_value_num"].sum() / denom)
                ratio = float(np.clip((woba_p / lg_woba) ** 1.35, 0.88, 1.12))
                if is_same:
                    same_mult = round(ratio, 4)
                else:
                    opp_mult = round(ratio, 4)

    return EmpiricalCalibration(
        season=season,
        tto_multipliers=(tto_list[0], tto_list[1], tto_list[2], tto_list[3]),
        platoon_same_hand_mult=same_mult,
        platoon_opp_hand_mult=opp_mult,
        inning_pitches_mean=round(inn_mean, 3),
        inning_pitches_std=round(inn_std, 3),
        high_stress_inning_rate=round(hs_rate, 4),
        sample_pitches=sample_pitches,
        sample_pa=sample_pa,
        sample_pitcher_innings=sample_inns,
        calibration_source="statcast_stratified_pitches",
    )


def _default_statcast_window_fetcher(start_dt: str, end_dt: str) -> pd.DataFrame:
    import pybaseball

    return pybaseball.statcast(start_dt=start_dt, end_dt=end_dt)


def fetch_and_calibrate_season(
    season: int,
    raw_dir: Path = Path("data/raw"),
    processed_dir: Path = Path("data/processed"),
    force_refresh: bool = False,
    statcast_fetcher: Callable[[str, str], pd.DataFrame] | None = None,
) -> EmpiricalCalibration:
    """Fetch/cache stratified Statcast windows and save empirical calibration JSON."""
    raw_path = raw_dir / f"{season}/statcast_pitch_sample.parquet"
    json_path = processed_dir / f"empirical_calibration_{season}.json"

    if not force_refresh and raw_path.is_file():
        pitches_df = pd.read_parquet(raw_path)
    else:
        fetcher = (
            statcast_fetcher if statcast_fetcher is not None else _default_statcast_window_fetcher
        )
        chunks: list[pd.DataFrame] = []
        keep_cols = [
            "game_pk",
            "pitcher",
            "p_throws",
            "stand",
            "inning",
            "at_bat_number",
            "pitch_number",
            "n_thruorder_pitcher",
            "woba_value",
            "woba_denom",
            "events",
        ]
        for start_md, end_md in STRATIFIED_WINDOWS:
            try:
                part = fetcher(f"{season}-{start_md}", f"{season}-{end_md}")
            except Exception:
                part = pd.DataFrame()
            if part is not None and not part.empty:
                cols = [c for c in keep_cols if c in part.columns]
                chunks.append(part[cols].copy())
        pitches_df = pd.concat(chunks, ignore_index=True) if chunks else pd.DataFrame()
        if not pitches_df.empty:
            raw_path.parent.mkdir(parents=True, exist_ok=True)
            pitches_df.to_parquet(raw_path, index=False)

    cal = calibrate_from_statcast_pitches(pitches_df, season)
    processed_dir.mkdir(parents=True, exist_ok=True)
    json_path.write_text(cal.to_json() + "\n", encoding="utf-8")
    return cal


def load_calibration(path: Path, season: int) -> EmpiricalCalibration:
    """Load an ``EmpiricalCalibration`` JSON artifact or fall back to defaults."""
    if not path.is_file():
        return default_calibration(season)
    raw = json.loads(path.read_text(encoding="utf-8"))
    tto = raw.get("tto_multipliers", list(DEFAULT_TTO))
    return EmpiricalCalibration(
        season=int(raw.get("season", season)),
        tto_multipliers=(float(tto[0]), float(tto[1]), float(tto[2]), float(tto[3])),
        platoon_same_hand_mult=float(raw.get("platoon_same_hand_mult", 0.94)),
        platoon_opp_hand_mult=float(raw.get("platoon_opp_hand_mult", 1.04)),
        inning_pitches_mean=float(raw.get("inning_pitches_mean", 16.5)),
        inning_pitches_std=float(raw.get("inning_pitches_std", 4.8)),
        high_stress_inning_rate=float(raw.get("high_stress_inning_rate", 0.075)),
        sample_pitches=int(raw.get("sample_pitches", 0)),
        sample_pa=int(raw.get("sample_pa", 0)),
        sample_pitcher_innings=int(raw.get("sample_pitcher_innings", 0)),
        calibration_source=str(raw.get("calibration_source", "default_prior")),
    )
