"""Statcast and optional FanGraphs metric enrichment joined by MLBAM player ID.

Objective:
    Aggregate pitcher game logs into season workload and FIP metrics, fetch and
    cache Statcast expected stats and percentile ranks via ``pybaseball`` (plus
    optional FanGraphs data when available or supplied via CSV), and write
    ``data/processed/pitcher_season_metrics_{season}.parquet`` with explicit
    source-provenance columns.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import numpy as np
import pandas as pd

DEFAULT_CFIP = 3.10


def compute_season_aggregates(
    logs_df: pd.DataFrame,
    season: int,
) -> tuple[pd.DataFrame, float]:
    """Aggregate game logs to season pitcher totals and return ``(metrics_df, c_fip)``."""
    if logs_df.empty:
        return pd.DataFrame(), DEFAULT_CFIP

    df = logs_df.copy()
    lg_ip = float(df["outs"].sum()) / 3.0
    if lg_ip > 0:
        lg_era = float(df["earned_runs"].sum()) * 9.0 / lg_ip
        lg_fip_raw = (
            13.0 * float(df["home_runs"].sum())
            + 3.0 * float(df["walks"].sum() + df["hit_by_pitch"].sum())
            - 2.0 * float(df["strikeouts"].sum())
        ) / lg_ip
        c_fip = lg_era - lg_fip_raw
    else:
        c_fip = DEFAULT_CFIP

    df["relief_flag"] = (df["games_started"] == 0).astype(int)
    df["pitches_filled"] = df["pitches"].fillna(0).astype(float)

    # Pick each pitcher's primary team (most appearances in season).
    team_counts = (
        df.dropna(subset=["team_id"])
        .groupby(["player_id", "team_id"], as_index=False)
        .size()
        .sort_values(["player_id", "size", "team_id"], ascending=[True, False, True])
        .drop_duplicates(subset=["player_id"], keep="first")[["player_id", "team_id"]]
    )

    agg = df.groupby("player_id", as_index=False).agg(
        player_name=("player_name", "first"),
        pitch_hand=("pitch_hand", "first"),
        appearances=("game_pk", "count"),
        games_started=("games_started", "sum"),
        relief_appearances=("relief_flag", "sum"),
        games_finished=("games_finished", "sum"),
        total_outs=("outs", "sum"),
        total_pitches=("pitches_filled", "sum"),
        batters_faced=("batters_faced", "sum"),
        hits=("hits", "sum"),
        strikeouts=("strikeouts", "sum"),
        walks=("walks", "sum"),
        hit_by_pitch=("hit_by_pitch", "sum"),
        home_runs=("home_runs", "sum"),
        runs=("runs", "sum"),
        earned_runs=("earned_runs", "sum"),
        inherited_runners=("inherited_runners", "sum"),
        inherited_runners_scored=("inherited_runners_scored", "sum"),
    )
    agg = agg.merge(team_counts, on="player_id", how="left")
    agg["season"] = season
    agg["total_ip"] = agg["total_outs"] / 3.0
    agg["ip_per_app"] = np.where(agg["appearances"] > 0, agg["total_ip"] / agg["appearances"], 0.0)
    agg["pitches_per_ip"] = np.where(
        agg["total_ip"] > 0, agg["total_pitches"] / agg["total_ip"], 16.5
    )
    agg["pitches_per_ip"] = agg["pitches_per_ip"].clip(lower=11.0, upper=24.0)
    agg["pitches_per_app"] = np.where(
        agg["appearances"] > 0, agg["total_pitches"] / agg["appearances"], 0.0
    )
    agg["era"] = np.where(agg["total_ip"] > 0, agg["earned_runs"] * 9.0 / agg["total_ip"], np.nan)

    fip_num = (
        13.0 * agg["home_runs"]
        + 3.0 * (agg["walks"] + agg["hit_by_pitch"])
        - 2.0 * agg["strikeouts"]
    )
    raw_fip = np.where(agg["total_ip"] > 0, fip_num / agg["total_ip"] + c_fip, 5.20)
    # Empirical-Bayes shrinkage toward league baseline for tiny-sample arms (< 20 IP).
    weight = agg["total_ip"] / (agg["total_ip"] + 15.0)
    agg["fip_raw"] = np.clip(raw_fip, 1.0, 12.0)
    lg_fip_mean = float(np.average(agg["fip_raw"], weights=np.maximum(agg["total_ip"], 0.1)))
    agg["fip"] = np.clip(weight * agg["fip_raw"] + (1.0 - weight) * lg_fip_mean, 1.5, 8.5)
    agg["c_fip"] = c_fip

    agg["k_pct"] = np.where(agg["batters_faced"] > 0, agg["strikeouts"] / agg["batters_faced"], 0.0)
    agg["bb_pct"] = np.where(agg["batters_faced"] > 0, agg["walks"] / agg["batters_faced"], 0.0)
    agg["k_bb_pct"] = agg["k_pct"] - agg["bb_pct"]
    agg["hr_per_9"] = np.where(agg["total_ip"] > 0, agg["home_runs"] * 9.0 / agg["total_ip"], 0.0)
    return agg.sort_values("player_id").reset_index(drop=True), c_fip


def _cached_parquet(
    cache_path: Path,
    fetcher: Callable[[], pd.DataFrame],
    force_refresh: bool,
) -> pd.DataFrame:
    if not force_refresh and cache_path.is_file():
        return pd.read_parquet(cache_path)
    try:
        df = fetcher()
    except Exception:
        if cache_path.is_file():
            return pd.read_parquet(cache_path)
        return pd.DataFrame()
    if df is None or df.empty:
        return pd.DataFrame()
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(cache_path, index=False)
    return df


def _default_expected_fetcher(season: int) -> pd.DataFrame:
    import pybaseball

    return pybaseball.statcast_pitcher_expected_stats(season, minPA=1)


def _default_percentile_fetcher(season: int) -> pd.DataFrame:
    import pybaseball

    return pybaseball.statcast_pitcher_percentile_ranks(season)


def _default_fangraphs_fetcher(season: int) -> pd.DataFrame:
    import pybaseball

    return pybaseball.pitching_stats(season, qual=1)


def _compute_stuff_plus_composite(pct_df: pd.DataFrame) -> pd.DataFrame:
    if pct_df.empty or "player_id" not in pct_df.columns:
        return pd.DataFrame(columns=["player_id", "stuff_plus_comp"])

    cols = [
        ("fb_velocity", False),
        ("whiff_percent", False),
        ("chase_percent", False),
        ("fb_spin", False),
        ("brl_percent", True),
    ]
    work = pd.DataFrame({"player_id": pct_df["player_id"].astype(int)})
    score_cols: list[str] = []
    for col, invert in cols:
        if col in pct_df.columns:
            vals = pd.to_numeric(pct_df[col], errors="coerce")
            work[col] = (100.0 - vals) if invert else vals
            score_cols.append(col)
    if not score_cols:
        return pd.DataFrame(columns=["player_id", "stuff_plus_comp"])

    raw_score = work[score_cols].mean(axis=1, skipna=True)
    valid = raw_score.dropna()
    if len(valid) > 1 and float(valid.std(ddof=0)) > 0:
        z = (raw_score - float(valid.mean())) / float(valid.std(ddof=0))
        work["stuff_plus_comp"] = (100.0 + 10.0 * z).clip(65.0, 145.0)
    else:
        work["stuff_plus_comp"] = 100.0
    return work[["player_id", "stuff_plus_comp"]].drop_duplicates("player_id", keep="first")


def _load_optional_fangraphs(
    season: int,
    raw_dir: Path,
    fangraphs_csv: Path | None,
    fg_fetcher: Callable[[int], pd.DataFrame] | None,
    force_refresh: bool,
) -> pd.DataFrame:
    if fangraphs_csv is not None and fangraphs_csv.is_file():
        fg = pd.read_csv(fangraphs_csv)
    else:
        fetcher = fg_fetcher if fg_fetcher is not None else _default_fangraphs_fetcher
        fg = _cached_parquet(
            raw_dir / f"{season}/fangraphs_pitching.parquet",
            lambda: fetcher(season),
            force_refresh,
        )
    if fg.empty:
        return pd.DataFrame()

    col_map = {c.lower(): c for c in fg.columns}
    id_col = col_map.get("player_id") or col_map.get("mlbamid") or col_map.get("key_mlbam")
    if id_col is None:
        return pd.DataFrame()

    out = pd.DataFrame({"player_id": pd.to_numeric(fg[id_col], errors="coerce")})
    out = out.dropna(subset=["player_id"])
    out["player_id"] = out["player_id"].astype(int)
    for target, candidates in (
        ("fg_xfip", ("xfip",)),
        ("fg_stuff_plus", ("stuff+", "stuff_plus")),
        ("fg_gm_li", ("gmli", "gm_li")),
    ):
        for cand in candidates:
            if cand in col_map:
                out[target] = pd.to_numeric(fg.loc[out.index, col_map[cand]], errors="coerce")
                break
    return out.drop_duplicates("player_id", keep="first")


def enrich_season_metrics(
    season: int,
    logs_df: pd.DataFrame,
    raw_dir: Path = Path("data/raw"),
    processed_dir: Path = Path("data/processed"),
    force_refresh: bool = False,
    fangraphs_csv: Path | None = None,
    expected_fetcher: Callable[[int], pd.DataFrame] | None = None,
    percentile_fetcher: Callable[[int], pd.DataFrame] | None = None,
    fg_fetcher: Callable[[int], pd.DataFrame] | None = None,
) -> pd.DataFrame:
    """Enrich season pitcher aggregates with Statcast and optional FanGraphs metrics."""
    agg, c_fip = compute_season_aggregates(logs_df, season)
    if agg.empty:
        return agg

    exp_fn = expected_fetcher if expected_fetcher is not None else _default_expected_fetcher
    pct_fn = percentile_fetcher if percentile_fetcher is not None else _default_percentile_fetcher

    exp_df = _cached_parquet(
        raw_dir / f"{season}/statcast_expected.parquet",
        lambda: exp_fn(season),
        force_refresh,
    )
    pct_df = _cached_parquet(
        raw_dir / f"{season}/statcast_percentiles.parquet",
        lambda: pct_fn(season),
        force_refresh,
    )

    out = agg.copy()
    if not exp_df.empty and "player_id" in exp_df.columns:
        keep_exp = [
            c
            for c in ("player_id", "xera", "est_woba", "woba", "est_ba", "est_slg")
            if c in exp_df.columns
        ]
        exp_clean = exp_df[keep_exp].copy()
        exp_clean["player_id"] = pd.to_numeric(exp_clean["player_id"], errors="coerce")
        exp_clean = exp_clean.dropna(subset=["player_id"])
        exp_clean["player_id"] = exp_clean["player_id"].astype(int)
        exp_clean = exp_clean.rename(columns={"est_woba": "xwoba"}).drop_duplicates("player_id")
        out = out.merge(exp_clean, on="player_id", how="left")
    else:
        for col in ("xera", "xwoba", "woba", "est_ba", "est_slg"):
            out[col] = np.nan

    if not pct_df.empty and "player_id" in pct_df.columns:
        keep_pct = [
            c
            for c in (
                "player_id",
                "fb_velocity",
                "whiff_percent",
                "chase_percent",
                "fb_spin",
                "brl_percent",
                "hard_hit_percent",
            )
            if c in pct_df.columns
        ]
        pct_clean = pct_df[keep_pct].copy()
        pct_clean["player_id"] = pd.to_numeric(pct_clean["player_id"], errors="coerce")
        pct_clean = pct_clean.dropna(subset=["player_id"])
        pct_clean["player_id"] = pct_clean["player_id"].astype(int)
        pct_clean = pct_clean.drop_duplicates("player_id")
        out = out.merge(pct_clean, on="player_id", how="left")
        stuff_comp = _compute_stuff_plus_composite(pct_clean)
        out = out.merge(stuff_comp, on="player_id", how="left")
    else:
        out["stuff_plus_comp"] = np.nan

    fg_df = _load_optional_fangraphs(season, raw_dir, fangraphs_csv, fg_fetcher, force_refresh)
    if not fg_df.empty:
        out = out.merge(fg_df, on="player_id", how="left")
    else:
        out["fg_xfip"] = np.nan
        out["fg_stuff_plus"] = np.nan
        out["fg_gm_li"] = np.nan

    # Expected FIP fallback using league HR-per-BF rate when FanGraphs xFIP is absent.
    lg_bf = float(out["batters_faced"].sum())
    lg_hr_rate = float(out["home_runs"].sum()) / lg_bf if lg_bf > 0 else 0.03
    exp_hr = out["batters_faced"] * lg_hr_rate
    exp_fip = np.where(
        out["total_ip"] > 0,
        (13.0 * exp_hr + 3.0 * (out["walks"] + out["hit_by_pitch"]) - 2.0 * out["strikeouts"])
        / out["total_ip"]
        + c_fip,
        5.20,
    )
    weight = out["total_ip"] / (out["total_ip"] + 15.0)
    exp_fip_shrunk = np.clip(weight * exp_fip + (1.0 - weight) * out["fip"], 1.5, 8.5)
    blend_xfip = np.where(
        out["xera"].notna(),
        np.clip(0.65 * out["xera"].astype(float) + 0.35 * exp_fip_shrunk, 1.5, 8.5),
        exp_fip_shrunk,
    )
    has_fg_xfip = out["fg_xfip"].notna() if "fg_xfip" in out.columns else False
    out["xfip"] = np.where(has_fg_xfip, out["fg_xfip"], blend_xfip)
    out["xfip_source"] = np.where(has_fg_xfip, "fangraphs", "statcast_xera_blend")

    has_fg_stuff = out["fg_stuff_plus"].notna() if "fg_stuff_plus" in out.columns else False
    out["stuff_plus"] = np.where(
        has_fg_stuff,
        out["fg_stuff_plus"],
        out["stuff_plus_comp"].fillna(100.0),
    )
    out["stuff_plus_source"] = np.where(
        has_fg_stuff,
        "fangraphs",
        np.where(out["stuff_plus_comp"].notna(), "statcast_composite", "neutral_fallback"),
    )

    rel_apps = np.maximum(out["relief_appearances"], 1)
    finish_share = np.where(out["relief_appearances"] > 0, out["games_finished"] / rel_apps, 0.0)
    ir_per_rel = np.where(out["relief_appearances"] > 0, out["inherited_runners"] / rel_apps, 0.0)
    emp_li = np.where(
        out["ip_per_app"] >= 4.5,
        1.00,
        np.clip(
            0.85
            + 0.35 * finish_share
            + 0.25 * np.minimum(1.0, ir_per_rel)
            + 0.20 * np.maximum(0.0, (4.2 - out["fip"]) / 2.0),
            0.60,
            2.20,
        ),
    )
    has_fg_li = out["fg_gm_li"].notna() if "fg_gm_li" in out.columns else False
    out["gm_li"] = np.where(has_fg_li, out["fg_gm_li"], emp_li)
    out["gm_li_source"] = np.where(has_fg_li, "fangraphs", "empirical_role")

    out = out.drop(columns=["fg_xfip", "fg_stuff_plus", "fg_gm_li", "stuff_plus_comp"])
    processed_dir.mkdir(parents=True, exist_ok=True)
    out.to_parquet(processed_dir / f"pitcher_season_metrics_{season}.parquet", index=False)
    return out
