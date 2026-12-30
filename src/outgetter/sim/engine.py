"""162-game Monte Carlo pitching-staff simulation engine.

Models inning-by-inning runs allowed across real MLB off-day schedule cadence,
Times Through the Order (TTO) penalties, Leverage Index deployment, rolling
pitch-budget fatigue with live side-sessions, empirical IL injury draws, and
AAA replacement-level call-ups.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from outgetter.cohorts import (
    COHORT_OUTGETTER,
    COHORT_RELIEVER,
    COHORT_STARTER,
    ROLE_CLOSER,
    ROLE_MIDDLE,
    ROLE_OUTGETTER,
    ROLE_SETUP,
    ROLE_STARTER,
    PitchingStaff,
    StaffSuite,
)
from outgetter.sim.fatigue import (
    FatiguePolicy,
    one_inning_reliever_policy,
    traditional_starter_policy,
)

DEFAULT_TTO_MULTIPLIERS: tuple[float, float, float, float] = (0.94, 1.00, 1.11, 1.22)
DEFAULT_IL_RATES: dict[str, tuple[float, float]] = {
    # (stints_per_100_ip, mean_stint_days)
    COHORT_STARTER: (0.45, 36.0),
    COHORT_RELIEVER: (0.40, 28.0),
    COHORT_OUTGETTER: (0.42, 30.0),
    "other_depth": (0.42, 30.0),
}


@dataclass(frozen=True)
class SimulationConfig:
    """Parameters governing a Monte Carlo pitching-staff experiment."""

    seed: int = 42
    n_seasons: int = 1000
    rolling_3day_max_pitches: int = 45
    rolling_5day_max_pitches: int = 85
    live_side_session_max_pitches: int = 22
    live_side_session_next_day_max_pitches: int = 22
    post_side_session_max_pitches: int = 60
    max_single_outing_pitches: int = 60
    max_consecutive_days: int = 2
    high_stress_inning_pitches: int = 25
    high_stress_rest_days: int = 1
    min_available_pitches: int = 12
    hybrid_closer_count: int = 2
    tto_multipliers: tuple[float, float, float, float] = DEFAULT_TTO_MULTIPLIERS
    league_runs_per_game: float = 4.45
    ra_per_er: float = 1.09
    pythag_exponent: float = 1.83
    replacement_fip: float = 5.20
    enable_live_side_sessions: bool = True
    enable_il_injuries: bool = True

    def outgetter_policy(self) -> FatiguePolicy:
        return FatiguePolicy(
            rolling_3day_max_pitches=self.rolling_3day_max_pitches,
            rolling_5day_max_pitches=self.rolling_5day_max_pitches,
            live_side_session_max_pitches=(
                self.live_side_session_max_pitches if self.enable_live_side_sessions else 0
            ),
            live_side_session_next_day_max_pitches=(
                self.live_side_session_next_day_max_pitches if self.enable_live_side_sessions else 0
            ),
            post_side_session_max_pitches=self.post_side_session_max_pitches,
            max_single_outing_pitches=self.max_single_outing_pitches,
            max_consecutive_days=self.max_consecutive_days,
            high_stress_inning_pitches=self.high_stress_inning_pitches,
            high_stress_rest_days=self.high_stress_rest_days,
            min_available_pitches=self.min_available_pitches,
        )


@dataclass(frozen=True)
class SeasonSimOutcome:
    """Simulated outcomes for a single 162-game regular season."""

    trial: int
    season: int
    strategy: str
    is_talent_neutral: bool
    total_runs_allowed: int
    pythagorean_wins: float
    il_days_lost: int
    il_stints: int
    aaa_innings: int
    hl_runs_allowed_7_9: int
    hl_innings_7_9: int
    live_side_sessions: int
    tto3_plus_innings: int
    total_innings: int


@dataclass(frozen=True)
class StrategySummary:
    """Aggregated Monte Carlo summary statistics for one strategy and season."""

    season: int
    strategy: str
    is_talent_neutral: bool
    n_seasons: int
    target_payroll_usd: float
    actual_payroll_usd: float
    payroll_delta_pct: float
    mean_fip: float
    runs_allowed_mean: float
    runs_allowed_std: float
    runs_allowed_p10: float
    runs_allowed_p50: float
    runs_allowed_p90: float
    pythag_wins_mean: float
    pythag_wins_std: float
    pythag_wins_p10: float
    pythag_wins_p50: float
    pythag_wins_p90: float
    il_days_mean: float
    il_stints_mean: float
    aaa_innings_mean: float
    hl_ra9_7_9: float
    live_side_sessions_mean: float
    tto3_plus_pct: float


class _FastArmState:
    """Low-overhead ordinal-day tracker matching ``PitcherFatigueState`` semantics."""

    __slots__ = (
        "policy",
        "il_return_day",
        "last_day",
        "recent_days",
        "recent_pitches",
        "recent_max_inn",
        "recent_is_ss",
    )

    def __init__(self, policy: FatiguePolicy) -> None:
        self.policy = policy
        self.il_return_day = -10_000
        self.last_day = -10_000
        self.recent_days: list[int] = []
        self.recent_pitches: list[int] = []
        self.recent_max_inn: list[int] = []
        self.recent_is_ss: list[bool] = []

    def reset(self) -> None:
        self.il_return_day = -10_000
        self.last_day = -10_000
        self.recent_days.clear()
        self.recent_pitches.clear()
        self.recent_max_inn.clear()
        self.recent_is_ss.clear()

    def _prune(self, day_ord: int) -> None:
        if len(self.recent_days) > 10:
            cutoff = day_ord - 7
            keep = 0
            for i, d in enumerate(self.recent_days):
                if d >= cutoff:
                    keep = i
                    break
            else:
                keep = len(self.recent_days)
            if keep > 0:
                self.recent_days = self.recent_days[keep:]
                self.recent_pitches = self.recent_pitches[keep:]
                self.recent_max_inn = self.recent_max_inn[keep:]
                self.recent_is_ss = self.recent_is_ss[keep:]

    def availability(self, day_ord: int) -> tuple[bool, int, bool, bool]:
        """Return ``(available, max_pitches, live_ss_eligible, is_post_ss_window)``."""
        if day_ord < self.il_return_day:
            return (False, 0, False, False)
        self._prune(day_ord)
        pol = self.policy
        days = self.recent_days
        pitches = self.recent_pitches
        max_inns = self.recent_max_inn
        is_ss = self.recent_is_ss

        n = len(days)
        if n > 0 and days[-1] == day_ord:
            return (False, 0, False, False)

        # Count consecutive calendar days immediately prior.
        consec = 0
        cursor = day_ord - 1
        idx = n - 1
        while idx >= 0 and days[idx] == cursor:
            consec += 1
            cursor -= 1
            idx -= 1
        if consec >= pol.max_consecutive_days:
            return (False, 0, False, False)

        load_2 = 0
        load_4 = 0
        yest_ss = False
        has_yest = False
        two_ago_count = 0
        two_ago_ss = False
        hs_start = day_ord - pol.high_stress_rest_days
        w2_start = day_ord - 2
        w4_start = day_ord - 4
        yest = day_ord - 1
        for i in range(n - 1, -1, -1):
            d = days[i]
            if d < w4_start:
                break
            p = pitches[i]
            load_4 += p
            if pol.high_stress_rest_days > 0 and hs_start <= d < day_ord:
                if max_inns[i] >= pol.high_stress_inning_pitches:
                    return (False, 0, False, False)
            if d >= w2_start:
                load_2 += p
                if d == yest:
                    has_yest = True
                    yest_ss = is_ss[i]
                elif d == w2_start:
                    two_ago_count += 1
                    two_ago_ss = is_ss[i]

        rem_5 = pol.rolling_5day_max_pitches - load_4
        if rem_5 < pol.min_available_pitches:
            return (False, 0, False, False)

        is_post_ss = False
        if load_2 == 0:
            budget = min(pol.max_single_outing_pitches, rem_5)
        elif not has_yest and two_ago_count == 1 and two_ago_ss:
            budget = min(pol.post_side_session_max_pitches, rem_5)
            is_post_ss = True
        elif has_yest and two_ago_count == 0 and yest_ss:
            rem_3 = pol.rolling_3day_max_pitches - load_2
            budget = min(pol.live_side_session_next_day_max_pitches, rem_3, rem_5)
        else:
            rem_3 = pol.rolling_3day_max_pitches - load_2
            if rem_3 < pol.min_available_pitches:
                return (False, 0, False, False)
            budget = min(pol.max_single_outing_pitches, rem_3, rem_5)

        if budget < pol.min_available_pitches:
            return (False, 0, False, False)

        ss_elig = (
            pol.live_side_session_max_pitches > 0
            and load_2 == 0
            and load_4 <= pol.live_side_session_max_pitches
        )
        return (True, budget, ss_elig, is_post_ss)

    def record(self, day_ord: int, total_pitches: int, max_inn_pitches: int, is_ss: bool) -> None:
        self.last_day = day_ord
        self.recent_days.append(day_ord)
        self.recent_pitches.append(total_pitches)
        self.recent_max_inn.append(max_inn_pitches)
        self.recent_is_ss.append(is_ss)

    def days_rest(self, day_ord: int) -> int:
        return 10 if self.last_day < 0 else day_ord - self.last_day

    def load_5day(self, day_ord: int) -> int:
        w4_start = day_ord - 4
        return sum(
            p for d, p in zip(self.recent_days, self.recent_pitches, strict=True) if d >= w4_start
        )


def extract_team_schedule_dates(
    schedule_df: pd.DataFrame,
    team_id: int | None = None,
) -> list[date]:
    """Extract a sorted 162-game list of real MLB calendar dates for one team."""
    if schedule_df.empty:
        return synthetic_mlb_schedule(2025)
    if team_id is None:
        team_id = int(schedule_df["home_team_id"].iloc[0])
    mask = (schedule_df["home_team_id"] == team_id) | (schedule_df["away_team_id"] == team_id)
    dates = sorted(date.fromisoformat(str(d)[:10]) for d in schedule_df.loc[mask, "game_date"])
    if len(dates) >= 162:
        return dates[:162]
    return synthetic_mlb_schedule(dates[0].year if dates else 2025)


def synthetic_mlb_schedule(season: int) -> list[date]:
    """Generate a deterministic 162-game MLB-cadence schedule with regular off days."""
    cursor = date(season, 3, 27)
    out: list[date] = []
    block = 0
    while len(out) < 162:
        out.append(cursor)
        block += 1
        if block == 6:
            cursor += timedelta(days=2)  # periodic off day
            block = 0
        else:
            cursor += timedelta(days=1)
    return out


def _il_rate_lookup(il_rates_df: pd.DataFrame | None) -> dict[str, tuple[float, float]]:
    rates = dict(DEFAULT_IL_RATES)
    if il_rates_df is None or il_rates_df.empty:
        return rates
    for _, row in il_rates_df.iterrows():
        cohort = str(row["cohort"])
        stints = float(row.get("il_stints_per_100_ip", 0.0))
        mean_days = float(row.get("mean_stint_days", 28.0))
        if stints > 0 and mean_days > 0:
            rates[cohort] = (min(stints, 2.0), min(max(mean_days, 10.0), 90.0))
    return rates


def _policy_for_pitcher(strategy: str, role: str, cfg: SimulationConfig) -> FatiguePolicy:
    if strategy == "control":
        if role == ROLE_STARTER:
            return traditional_starter_policy()
        return one_inning_reliever_policy()
    if strategy == "treatment_b" and role == ROLE_CLOSER:
        return one_inning_reliever_policy()
    return cfg.outgetter_policy()


def _poisson_from_u(lam: float, u: float) -> int:
    """Exact inverse-CDF Poisson draw for small ``lam`` without scalar C-API overhead."""
    prob = math.exp(-lam)
    cdf = prob
    k = 0
    while u > cdf and k < 15:
        k += 1
        prob *= lam / k
        cdf += prob
    return k


def _league_il_baseline(il_rates_df: pd.DataFrame | None) -> tuple[float, float]:
    """Return IP-weighted league-average ``(stints_per_100_ip, mean_stint_days)``."""
    if il_rates_df is None or il_rates_df.empty:
        return (0.42, 32.0)
    total_ip = float(il_rates_df["sample_ip"].sum())
    if total_ip <= 0:
        return (0.42, 32.0)
    stints = float(il_rates_df["total_il_stints"].sum())
    days = float(il_rates_df["total_il_days"].sum())
    stints_per_100 = min(stints * 100.0 / total_ip, 2.0)
    mean_days = min(max((days / stints) if stints > 0 else 32.0, 10.0), 90.0)
    return (stints_per_100, mean_days)


def _pythagorean_wins(runs_scored: float, runs_allowed: float, exp: float) -> float:
    rs_e = max(runs_scored, 1.0) ** exp
    ra_e = max(runs_allowed, 1.0) ** exp
    return 162.0 * rs_e / (rs_e + ra_e)


def simulate_strategy(
    staff: PitchingStaff,
    schedule_dates: Sequence[date],
    config: SimulationConfig,
    il_rates_df: pd.DataFrame | None = None,
) -> list[SeasonSimOutcome]:
    """Run ``config.n_seasons`` 162-game Monte Carlo trials for one pitching staff."""
    rng = np.random.default_rng(config.seed)
    day_ords = [d.toordinal() for d in schedule_dates]
    season_end_ord = day_ords[-1]
    n_pitchers = len(staff.pitchers)
    strategy = staff.strategy

    fips = [p.fip for p in staff.pitchers]
    ppis = [p.pitches_per_ip for p in staff.pitchers]
    roles = [p.assigned_role for p in staff.pitchers]
    rate_map = _il_rate_lookup(il_rates_df)
    if staff.is_talent_neutral:
        # Equalize base IL hazard across cohorts to remove >=15 GS survivorship bias.
        lg_stints, lg_days = _league_il_baseline(il_rates_df)
        il_probs = [lg_stints / 100.0] * n_pitchers
        il_means = [lg_days] * n_pitchers
    else:
        il_probs = [rate_map.get(p.cohort, (0.42, 30.0))[0] / 100.0 for p in staff.pitchers]
        il_means = [rate_map.get(p.cohort, (0.42, 30.0))[1] for p in staff.pitchers]

    starters_idx = [i for i, r in enumerate(roles) if r == ROLE_STARTER]
    closers_idx = [i for i, r in enumerate(roles) if r == ROLE_CLOSER]
    setup_idx = [i for i, r in enumerate(roles) if r == ROLE_SETUP]
    middle_idx = [i for i, r in enumerate(roles) if r == ROLE_MIDDLE]
    outgetters_idx = [i for i, r in enumerate(roles) if r == ROLE_OUTGETTER]
    arms = [
        _FastArmState(_policy_for_pitcher(strategy, roles[i], config)) for i in range(n_pitchers)
    ]

    tto0, tto1, tto2, tto3 = config.tto_multipliers
    rep_fip = config.replacement_fip
    ra_per_er = config.ra_per_er
    rs_const = config.league_runs_per_game * 162.0
    runs_per_inn_offense = config.league_runs_per_game / 9.0
    hs_threshold = config.high_stress_inning_pitches
    ss_max = config.live_side_session_max_pitches
    enable_ss = config.enable_live_side_sessions
    enable_il = config.enable_il_injuries
    n_games = len(day_ords)

    outcomes: list[SeasonSimOutcome] = []

    for trial in range(config.n_seasons):
        for arm in arms:
            arm.reset()
        offense_grid = rng.poisson(runs_per_inn_offense, size=(n_games, 9)).tolist()
        pitch_z_grid = rng.standard_normal(size=(n_games, 9)).tolist()
        il_u_grid = rng.random(size=(n_games, 9)).tolist()
        ra_u_grid = rng.random(size=(n_games, 9)).tolist()
        rotation_ptr = 0
        total_ra = 0
        il_days_lost = 0
        il_stints = 0
        aaa_innings = 0
        hl_ra_7_9 = 0
        hl_inn_7_9 = 0
        live_ss_count = 0
        tto3_inn = 0
        total_inn = 0

        for g_idx, day_ord in enumerate(day_ords):
            off_row = offense_grid[g_idx]
            pz_row = pitch_z_grid[g_idx]
            ilu_row = il_u_grid[g_idx]
            rau_row = ra_u_grid[g_idx]
            team_score = 0
            opp_score = 0
            # Track per-game outings as [total_pitches, max_inn_pitches, is_ss, batters_faced].
            game_usage: dict[int, list[int]] = {}
            game_ss_flag: dict[int, bool] = {}

            def _avail(idx: int, d: int = day_ord) -> tuple[bool, int, bool, bool]:
                return arms[idx].availability(d)

            def _pick_best(
                candidates: list[int],
                prefer_fip: bool = False,
                d: int = day_ord,
                usage: dict[int, list[int]] = game_usage,
            ) -> int | None:
                best_i: int | None = None
                best_key: tuple[float, float, float] | None = None
                for i in candidates:
                    if i in usage:
                        continue
                    ok, max_p, _, is_post_ss = _avail(i, d)
                    if not ok or max_p < 12:
                        continue
                    if prefer_fip:
                        key = (fips[i], float(arms[i].load_5day(d)), -float(arms[i].days_rest(d)))
                    else:
                        post_bonus = 0.0 if is_post_ss else 1.0
                        key = (
                            post_bonus,
                            float(arms[i].load_5day(d)) - arms[i].days_rest(d) * 5.0,
                            fips[i],
                        )
                    if best_key is None or key < best_key:
                        best_key = key
                        best_i = i
                return best_i

            current_idx: int | None = None
            current_budget = 0
            current_pitches = 0
            current_bf = 0
            current_is_ss_outing = False
            current_inns = 0

            # Opening pitcher selection for inning 1.
            if strategy == "control":
                if starters_idx:
                    cand = starters_idx[rotation_ptr % len(starters_idx)]
                    rotation_ptr += 1
                    ok, max_p, _, _ = _avail(cand)
                    if ok:
                        current_idx = cand
                        current_budget = min(max_p, 100)
                if current_idx is None:
                    current_idx = -1  # AAA spot starter
                    current_budget = 85
            else:
                pool = outgetters_idx if outgetters_idx else list(range(n_pitchers))
                picked = _pick_best(pool, prefer_fip=False)
                if picked is not None:
                    ok, max_p, ss_elig, _ = _avail(picked)
                    current_idx = picked
                    current_budget = min(max_p, 60)
                    current_is_ss_outing = False
                    # When opening pitcher is absent (rare), fallback AAA.
                else:
                    current_idx = -1
                    current_budget = 85

            for inn in range(1, 10):
                team_score += off_row[inn - 1]
                diff = abs(team_score - opp_score)
                is_hl = inn >= 7 and diff <= 2

                # Determine whether to switch pitcher before this inning.
                need_switch = current_inns > 0 and (
                    current_pitches + 12 > current_budget
                    or (
                        strategy == "control"
                        and current_idx in starters_idx
                        and inn >= 7
                        and current_pitches >= 92
                    )
                    or (strategy != "control" and current_is_ss_outing and current_inns >= 1)
                    or (strategy != "control" and current_bf >= 18)  # cap out-getters at 2 TTO
                    or (
                        strategy == "control"
                        and current_idx not in starters_idx
                        and current_idx != -1
                        and current_inns >= 1
                        and current_pitches >= 18
                    )
                )
                if strategy == "control" and inn == 9 and is_hl and current_idx not in closers_idx:
                    need_switch = True
                elif (
                    strategy == "control"
                    and inn == 8
                    and is_hl
                    and current_idx in starters_idx
                    and current_pitches >= 82
                ):
                    need_switch = True
                elif (
                    strategy == "treatment_b"
                    and inn >= 8
                    and is_hl
                    and current_idx not in closers_idx
                ):
                    need_switch = True

                if need_switch:
                    current_idx = None
                    current_pitches = 0
                    current_bf = 0
                    current_inns = 0
                    current_is_ss_outing = False

                    if strategy == "control":
                        if is_hl and inn == 9:
                            current_idx = _pick_best(closers_idx, prefer_fip=True) or _pick_best(
                                setup_idx, prefer_fip=True
                            )
                        elif is_hl and inn in (7, 8):
                            current_idx = _pick_best(setup_idx, prefer_fip=True) or _pick_best(
                                middle_idx, prefer_fip=True
                            )
                        else:
                            current_idx = _pick_best(middle_idx, prefer_fip=False) or _pick_best(
                                setup_idx, prefer_fip=False
                            )
                        if current_idx is not None:
                            _, max_p, _, _ = _avail(current_idx)
                            current_budget = min(max_p, 32)
                        else:
                            current_idx = -1
                            current_budget = 60
                    elif strategy == "treatment_b" and inn >= 8 and is_hl:
                        picked = _pick_best(closers_idx, prefer_fip=True) or _pick_best(
                            outgetters_idx, prefer_fip=True
                        )
                        if picked is not None:
                            _, max_p, _, _ = _avail(picked)
                            current_idx = picked
                            current_budget = min(max_p, 32)
                        else:
                            current_idx = -1
                            current_budget = 60
                    else:
                        pool = outgetters_idx if outgetters_idx else list(range(n_pitchers))
                        if is_hl:
                            picked = _pick_best(pool, prefer_fip=True)
                            if picked is not None:
                                _, max_p, _, _ = _avail(picked)
                                current_idx = picked
                                current_budget = min(max_p, 40)
                        else:
                            # Proactively look for a rested live side-session opportunity.
                            ss_picked: int | None = None
                            if enable_ss and inn >= 6:
                                for i in pool:
                                    if i in game_usage:
                                        continue
                                    ok, max_p, ss_elig, _ = _avail(i)
                                    if ok and ss_elig and max_p >= ss_max:
                                        ss_picked = i
                                        break
                            if ss_picked is not None:
                                current_idx = ss_picked
                                current_budget = ss_max
                                current_is_ss_outing = True
                            else:
                                picked = _pick_best(pool, prefer_fip=False)
                                if picked is not None:
                                    _, max_p, _, _ = _avail(picked)
                                    current_idx = picked
                                    current_budget = min(max_p, 60)
                        if current_idx is None:
                            current_idx = -1
                            current_budget = 60

                # Determine TTO bucket from batters faced so far.
                tto_idx = min(3, current_bf // 9)
                if tto_idx == 0:
                    tto_mult = tto0
                elif tto_idx == 1:
                    tto_mult = tto1
                elif tto_idx == 2:
                    tto_mult = tto2
                else:
                    tto_mult = tto3
                if tto_idx >= 2:
                    tto3_inn += 1

                if current_idx == -1:
                    eff_fip = rep_fip
                    base_ppi = 17.0
                    aaa_innings += 1
                else:
                    eff_fip = fips[current_idx]
                    base_ppi = ppis[current_idx]

                # Draw inning pitch count and enforce realistic live side-session cap.
                inn_pitches = int(max(8, min(36, round(base_ppi + 3.6 * pz_row[inn - 1]))))
                if current_is_ss_outing:
                    inn_pitches = min(ss_max, max(15, inn_pitches))

                # Include unearned-run factor (RA/ER) and light intra-outing fatigue penalty.
                fatigue_mult = 1.08 if current_pitches >= 80 else 1.0
                lam = max(0.05, (eff_fip * ra_per_er / 9.0) * tto_mult * fatigue_mult)
                ra = _poisson_from_u(lam, rau_row[inn - 1])

                opp_score += ra
                total_ra += ra
                total_inn += 1
                if is_hl:
                    hl_ra_7_9 += ra
                    hl_inn_7_9 += 1

                bf_add = 3 + ra + (1 if inn_pitches >= 14 else 0)
                current_pitches += inn_pitches
                current_bf += bf_add
                current_inns += 1

                if current_idx is not None and current_idx >= 0:
                    if current_idx not in game_usage:
                        game_usage[current_idx] = [inn_pitches, inn_pitches]
                        game_ss_flag[current_idx] = current_is_ss_outing
                    else:
                        game_usage[current_idx][0] += inn_pitches
                        if inn_pitches > game_usage[current_idx][1]:
                            game_usage[current_idx][1] = inn_pitches
                        if inn_pitches >= hs_threshold:
                            game_ss_flag[current_idx] = False

                    # Empirical IL draw per inning pitched with stress surcharge.
                    if enable_il:
                        stress = 1.35 if inn_pitches >= hs_threshold else 1.0
                        if ilu_row[inn - 1] < il_probs[current_idx] * stress:
                            stint = int(
                                min(
                                    120,
                                    max(10, round(rng.gamma(2.0, il_means[current_idx] / 2.0))),
                                )
                            )
                            arms[current_idx].il_return_day = day_ord + stint
                            il_stints += 1
                            il_days_lost += max(1, min(stint, season_end_ord - day_ord + 1))
                            # Pitcher exits immediately after injury.
                            current_pitches = current_budget + 100

            # Commit end-of-game pitcher fatigue records.
            for idx, (tot_p, max_p) in game_usage.items():
                is_ss = game_ss_flag[idx] and tot_p <= ss_max and max_p < hs_threshold
                if is_ss:
                    live_ss_count += 1
                arms[idx].record(day_ord, tot_p, max_p, is_ss)

        py_wins = _pythagorean_wins(rs_const, float(total_ra), config.pythag_exponent)
        outcomes.append(
            SeasonSimOutcome(
                trial=trial,
                season=staff.season,
                strategy=strategy,
                is_talent_neutral=staff.is_talent_neutral,
                total_runs_allowed=total_ra,
                pythagorean_wins=py_wins,
                il_days_lost=il_days_lost,
                il_stints=il_stints,
                aaa_innings=aaa_innings,
                hl_runs_allowed_7_9=hl_ra_7_9,
                hl_innings_7_9=hl_inn_7_9,
                live_side_sessions=live_ss_count,
                tto3_plus_innings=tto3_inn,
                total_innings=total_inn,
            )
        )

    return outcomes


def summarize_outcomes(
    staff: PitchingStaff,
    outcomes: Sequence[SeasonSimOutcome],
) -> StrategySummary:
    """Aggregate Monte Carlo trial outcomes into summary percentiles and rates."""
    if not outcomes:
        raise ValueError("outcomes is empty")
    ra = np.array([o.total_runs_allowed for o in outcomes], dtype=float)
    wins = np.array([o.pythagorean_wins for o in outcomes], dtype=float)
    il_days = np.array([o.il_days_lost for o in outcomes], dtype=float)
    il_stints = np.array([o.il_stints for o in outcomes], dtype=float)
    aaa = np.array([o.aaa_innings for o in outcomes], dtype=float)
    ss = np.array([o.live_side_sessions for o in outcomes], dtype=float)
    hl_ra = sum(o.hl_runs_allowed_7_9 for o in outcomes)
    hl_inn = sum(o.hl_innings_7_9 for o in outcomes)
    tto3 = sum(o.tto3_plus_innings for o in outcomes)
    tot_inn = sum(o.total_innings for o in outcomes)
    return StrategySummary(
        season=staff.season,
        strategy=staff.strategy,
        is_talent_neutral=staff.is_talent_neutral,
        n_seasons=len(outcomes),
        target_payroll_usd=staff.target_payroll_usd,
        actual_payroll_usd=staff.total_payroll_usd,
        payroll_delta_pct=staff.payroll_delta_pct,
        mean_fip=staff.mean_fip,
        runs_allowed_mean=float(ra.mean()),
        runs_allowed_std=float(ra.std(ddof=1)) if len(ra) > 1 else 0.0,
        runs_allowed_p10=float(np.percentile(ra, 10)),
        runs_allowed_p50=float(np.percentile(ra, 50)),
        runs_allowed_p90=float(np.percentile(ra, 90)),
        pythag_wins_mean=float(wins.mean()),
        pythag_wins_std=float(wins.std(ddof=1)) if len(wins) > 1 else 0.0,
        pythag_wins_p10=float(np.percentile(wins, 10)),
        pythag_wins_p50=float(np.percentile(wins, 50)),
        pythag_wins_p90=float(np.percentile(wins, 90)),
        il_days_mean=float(il_days.mean()),
        il_stints_mean=float(il_stints.mean()),
        aaa_innings_mean=float(aaa.mean()),
        hl_ra9_7_9=float(hl_ra * 9.0 / hl_inn) if hl_inn > 0 else 0.0,
        live_side_sessions_mean=float(ss.mean()),
        tto3_plus_pct=float(tto3 * 100.0 / tot_inn) if tot_inn > 0 else 0.0,
    )


def simulate_suite(
    suite: StaffSuite,
    schedule_dates: Sequence[date],
    config: SimulationConfig,
    il_rates_df: pd.DataFrame | None = None,
) -> tuple[list[SeasonSimOutcome], list[StrategySummary]]:
    """Simulate Control, Treatment A, and Treatment B with paired RNG streams."""
    all_outcomes: list[SeasonSimOutcome] = []
    summaries: list[StrategySummary] = []
    for idx, staff in enumerate((suite.control, suite.treatment_a, suite.treatment_b)):
        # Offset seed deterministically per strategy for reproducible comparisons.
        strat_cfg = SimulationConfig(**{**config.__dict__, "seed": config.seed + idx * 10_000})
        outs = simulate_strategy(staff, schedule_dates, strat_cfg, il_rates_df=il_rates_df)
        all_outcomes.extend(outs)
        summaries.append(summarize_outcomes(staff, outs))
    return all_outcomes, summaries


def check_fast_arm_parity(
    policy: FatiguePolicy, day_offset_pitches: Sequence[tuple[int, int, int]]
) -> bool:
    """Internal helper confirming ``_FastArmState`` matches ``PitcherFatigueState``."""
    from outgetter.sim.fatigue import PitcherFatigueState

    base_d = date(2025, 4, 1)
    fast = _FastArmState(policy)
    ref = PitcherFatigueState(pitcher_id=1, policy=policy)
    for offset, pitches, max_inn in day_offset_pitches:
        d = base_d + timedelta(days=offset)
        f_ok, f_max, f_ss, f_post = fast.availability(d.toordinal())
        r_dec = ref.availability(d)
        if (f_ok, f_max, f_ss, f_post) != (
            r_dec.available,
            r_dec.max_pitches,
            r_dec.live_side_session_eligible,
            r_dec.is_post_side_session_window,
        ):
            return False
        if f_ok and pitches <= f_max:
            ref = ref.record_outing(d, pitches=pitches, max_inning_pitches=max_inn)
            rec = ref.history[-1]
            fast.record(
                d.toordinal(), rec.pitches, rec.max_inning_pitches, rec.is_live_side_session
            )
    return True


def load_season_inputs(
    season: int,
    processed_dir: Path = Path("data/processed"),
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Load cached schedule, enriched pitchers, and empirical IL rates for a season."""
    sched = pd.read_parquet(processed_dir / f"schedules_{season}.parquet")
    enriched = pd.read_parquet(processed_dir / f"pitcher_enriched_{season}.parquet")
    il_rates = pd.read_parquet(processed_dir / f"il_rates_{season}.parquet")
    return sched, enriched, il_rates


def summarize_dataframe(summaries: Sequence[StrategySummary]) -> pd.DataFrame:
    """Convert a sequence of ``StrategySummary`` dataclasses into a tidy DataFrame."""
    return pd.DataFrame([s.__dict__ for s in summaries])


def outcomes_dataframe(outcomes: Sequence[SeasonSimOutcome]) -> pd.DataFrame:
    """Convert a sequence of ``SeasonSimOutcome`` dataclasses into a tidy DataFrame."""
    return pd.DataFrame([o.__dict__ for o in outcomes])
