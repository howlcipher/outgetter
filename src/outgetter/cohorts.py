"""Pitcher cohort classification, equal-payroll staff builders, and counterfactuals.

Classifies pitchers from regular-season workload patterns into traditional
starters, one-inning relievers, and multi-inning out-getters/swingmen, then
constructs payroll-matched 13-man staffs for Monte Carlo comparison.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np
import pandas as pd

COHORT_STARTER = "traditional_starter"
COHORT_RELIEVER = "one_inning_reliever"
COHORT_OUTGETTER = "outgetter_swingman"
COHORT_OTHER = "other_depth"

ROLE_STARTER = "starter"
ROLE_CLOSER = "closer"
ROLE_SETUP = "setup"
ROLE_MIDDLE = "middle_reliever"
ROLE_OUTGETTER = "outgetter"


def classify_cohort(
    ip_per_app: float,
    games_started: int,
    relief_appearances: int,
) -> str:
    """Classify a pitcher into a pitching-staff role cohort from season usage."""
    if ip_per_app >= 4.5 and games_started >= 15:
        return COHORT_STARTER
    if ip_per_app <= 1.3:
        return COHORT_RELIEVER
    if 1.8 <= ip_per_app <= 4.2:
        return COHORT_OUTGETTER
    if games_started >= 3 and relief_appearances >= 5 and ip_per_app >= 1.5:
        return COHORT_OUTGETTER
    return COHORT_OTHER


@dataclass(frozen=True)
class PitcherProfile:
    """Immutable pitcher representation consumed by the Monte Carlo simulator."""

    player_id: int
    player_name: str
    pitch_hand: str
    cohort: str
    assigned_role: str
    fip: float
    xfip: float
    stuff_plus: float
    gm_li: float
    pitches_per_ip: float
    salary_usd: float
    total_ip: float


@dataclass(frozen=True)
class PitchingStaff:
    """A 13-man active pitching staff assigned to a deployment strategy."""

    strategy: str
    season: int
    pitchers: tuple[PitcherProfile, ...]
    target_payroll_usd: float
    is_talent_neutral: bool = False

    @property
    def total_payroll_usd(self) -> float:
        return float(sum(p.salary_usd for p in self.pitchers))

    @property
    def payroll_delta_pct(self) -> float:
        if self.target_payroll_usd <= 0:
            return 0.0
        return (self.total_payroll_usd - self.target_payroll_usd) / self.target_payroll_usd * 100.0

    @property
    def mean_fip(self) -> float:
        return float(np.mean([p.fip for p in self.pitchers])) if self.pitchers else 0.0

    @property
    def mean_xfip(self) -> float:
        return float(np.mean([p.xfip for p in self.pitchers])) if self.pitchers else 0.0

    @property
    def mean_stuff_plus(self) -> float:
        return float(np.mean([p.stuff_plus for p in self.pitchers])) if self.pitchers else 100.0


@dataclass(frozen=True)
class StaffSuite:
    """Matched Control, Treatment A, and Treatment B 13-man staffs for one season."""

    season: int
    target_payroll_usd: float
    hybrid_closer_count: int
    control: PitchingStaff
    treatment_a: PitchingStaff
    treatment_b: PitchingStaff
    is_talent_neutral: bool = False


def estimate_league_median_pitching_payroll(enriched_df: pd.DataFrame) -> float:
    """Estimate league-median 13-man active pitching payroll across MLB teams."""
    if enriched_df.empty:
        raise ValueError("enriched_df is empty")
    if "team_id" not in enriched_df.columns or enriched_df["team_id"].dropna().empty:
        top13 = enriched_df.nlargest(min(13, len(enriched_df)), "total_ip")
        return float(top13["salary_usd"].sum())

    team_payrolls: list[float] = []
    for _, grp in enriched_df.dropna(subset=["team_id"]).groupby("team_id"):
        active = grp.nlargest(min(13, len(grp)), "total_ip")
        team_payrolls.append(float(active["salary_usd"].sum()))
    return float(np.median(team_payrolls))


def _row_to_profile(row: pd.Series, assigned_role: str) -> PitcherProfile:
    return PitcherProfile(
        player_id=int(row["player_id"]),
        player_name=str(row.get("player_name", f"Pitcher {int(row['player_id'])}")),
        pitch_hand=str(row.get("pitch_hand", "R") or "R"),
        cohort=str(row["cohort"]),
        assigned_role=assigned_role,
        fip=float(row["fip"]),
        xfip=float(row.get("xfip", row["fip"])),
        stuff_plus=float(row.get("stuff_plus", 100.0)),
        gm_li=float(row.get("gm_li", 1.0)),
        pitches_per_ip=float(row.get("pitches_per_ip", 16.5)),
        salary_usd=float(row["salary_usd"]),
        total_ip=float(row.get("total_ip", 0.0)),
    )


def _match_pool_to_target(
    pool_df: pd.DataFrame,
    count: int,
    target_sum: float,
    rng: np.random.Generator,
    restarts: int = 40,
    swaps_per_restart: int = 60,
) -> pd.DataFrame:
    """Select ``count`` unique rows whose salaries best match ``target_sum``."""
    n = len(pool_df)
    if n < count:
        raise ValueError(f"pool has {n} pitchers, fewer than required {count}")
    if count == 0:
        return pool_df.iloc[0:0].copy()
    if n == count:
        return pool_df.copy()

    salaries = pool_df["salary_usd"].to_numpy(dtype=float)
    best_idx = np.arange(count)
    best_err = abs(float(salaries[best_idx].sum()) - target_sum)

    for _ in range(restarts):
        chosen = rng.choice(n, size=count, replace=False)
        chosen_set = set(int(i) for i in chosen)
        cur_sum = float(salaries[chosen].sum())
        cur_err = abs(cur_sum - target_sum)

        available = [i for i in range(n) if i not in chosen_set]
        for _ in range(swaps_per_restart):
            if not available or cur_err <= target_sum * 0.002:
                break
            out_pos = int(rng.integers(0, count))
            in_pos = int(rng.integers(0, len(available)))
            out_idx = int(chosen[out_pos])
            in_idx = available[in_pos]
            new_sum = cur_sum - salaries[out_idx] + salaries[in_idx]
            new_err = abs(new_sum - target_sum)
            if new_err < cur_err:
                chosen[out_pos] = in_idx
                available[in_pos] = out_idx
                cur_sum = new_sum
                cur_err = new_err

        if cur_err < best_err:
            best_err = cur_err
            best_idx = chosen.copy()
            if best_err <= target_sum * 0.002:
                break

    return pool_df.iloc[sorted(int(i) for i in best_idx)].copy()


def _assign_control_roles(
    starters_df: pd.DataFrame,
    relievers_df: pd.DataFrame,
) -> tuple[PitcherProfile, ...]:
    profiles = [_row_to_profile(row, ROLE_STARTER) for _, row in starters_df.iterrows()]
    rel_sorted = relievers_df.sort_values(["gm_li", "stuff_plus"], ascending=[False, False])
    for idx, (_, row) in enumerate(rel_sorted.iterrows()):
        if idx == 0:
            role = ROLE_CLOSER
        elif idx in (1, 2):
            role = ROLE_SETUP
        else:
            role = ROLE_MIDDLE
        profiles.append(_row_to_profile(row, role))
    return tuple(profiles)


def _match_multi_slot_payroll(
    pool_a: pd.DataFrame,
    count_a: int,
    pool_b: pd.DataFrame,
    count_b: int,
    target_payroll: float,
    rng: np.random.Generator,
    share_a_hint: float,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Match two disjoint role sub-pools jointly to ``target_payroll``."""
    best_pair: tuple[pd.DataFrame, pd.DataFrame] | None = None
    best_err = float("inf")
    for share in np.linspace(max(0.20, share_a_hint - 0.18), min(0.95, share_a_hint + 0.18), 7):
        target_a = target_payroll * float(share)
        pick_a = _match_pool_to_target(
            pool_a, count_a, target_a, rng, restarts=20, swaps_per_restart=40
        )
        rem_b_pool = pool_b[~pool_b["player_id"].isin(pick_a["player_id"])]
        target_b = max(0.0, target_payroll - float(pick_a["salary_usd"].sum()))
        pick_b = _match_pool_to_target(
            rem_b_pool, count_b, target_b, rng, restarts=20, swaps_per_restart=40
        )
        total = float(pick_a["salary_usd"].sum()) + float(pick_b["salary_usd"].sum())
        err = abs(total - target_payroll)
        if err < best_err:
            best_err = err
            best_pair = (pick_a, pick_b)
            if err <= target_payroll * 0.005:
                break
    assert best_pair is not None
    return best_pair


def build_equal_payroll_staffs(
    enriched_df: pd.DataFrame,
    season: int,
    target_payroll_usd: float | None = None,
    hybrid_closer_count: int = 2,
    seed: int = 42,
    min_pitcher_ip: float = 15.0,
) -> StaffSuite:
    """Build three equal-payroll 13-man pitching staffs for a season."""
    if not 0 <= hybrid_closer_count <= 4:
        raise ValueError("hybrid_closer_count must be between 0 and 4")

    rng = np.random.default_rng(seed)
    df = enriched_df.copy()
    if "cohort" not in df.columns:
        df["cohort"] = [
            classify_cohort(float(ip_a), int(gs), int(rel))
            for ip_a, gs, rel in zip(
                df["ip_per_app"],
                df["games_started"],
                df["relief_appearances"],
                strict=True,
            )
        ]

    eligible = df[df["total_ip"] >= min_pitcher_ip].copy()
    if len(eligible) < 13:
        eligible = df.copy()

    if target_payroll_usd is None:
        target_payroll_usd = estimate_league_median_pitching_payroll(eligible)

    starters_pool = eligible[eligible["cohort"] == COHORT_STARTER]
    relievers_pool = eligible[eligible["cohort"] == COHORT_RELIEVER]
    outgetters_pool = eligible[eligible["cohort"] == COHORT_OUTGETTER]

    # Fall back gracefully on small synthetic pools without losing cohort priority.
    if len(starters_pool) < 5:
        starters_pool = eligible.nlargest(min(10, len(eligible)), "games_started")
    if len(relievers_pool) < 8:
        relievers_pool = eligible[~eligible["player_id"].isin(starters_pool["player_id"].head(5))]
    if len(outgetters_pool) < 13:
        outgetters_pool = pd.concat(
            [
                outgetters_pool,
                eligible[
                    (eligible["cohort"] != COHORT_OUTGETTER)
                    & (eligible["ip_per_app"].between(1.3, 4.5, inclusive="neither"))
                ],
                eligible[~eligible["player_id"].isin(outgetters_pool["player_id"])],
            ],
            ignore_index=True,
        ).drop_duplicates(subset=["player_id"], keep="first")

    # Control: 5 Starters + 8 Relievers (1 Closer, 2 Setup, 5 Middle).
    ctrl_starters, ctrl_relievers = _match_multi_slot_payroll(
        starters_pool, 5, relievers_pool, 8, target_payroll_usd, rng, share_a_hint=0.68
    )
    control_staff = PitchingStaff(
        strategy="control",
        season=season,
        pitchers=_assign_control_roles(ctrl_starters, ctrl_relievers),
        target_payroll_usd=target_payroll_usd,
    )

    # Treatment A: 13 interchangeable multi-inning out-getters.
    # For pure out-getter pools, scale target match with up to 80 restarts.
    treat_a_df = _match_pool_to_target(
        outgetters_pool, 13, target_payroll_usd, rng, restarts=80, swaps_per_restart=80
    )
    treat_a_staff = PitchingStaff(
        strategy="treatment_a",
        season=season,
        pitchers=tuple(_row_to_profile(row, ROLE_OUTGETTER) for _, row in treat_a_df.iterrows()),
        target_payroll_usd=target_payroll_usd,
    )

    # Treatment B: (13 - k) out-getters + k dedicated high-leverage closers.
    og_count = 13 - hybrid_closer_count
    if hybrid_closer_count == 0:
        treat_b_staff = PitchingStaff(
            strategy="treatment_b",
            season=season,
            pitchers=treat_a_staff.pitchers,
            target_payroll_usd=target_payroll_usd,
        )
    else:
        closer_candidates = relievers_pool.sort_values(
            ["gm_li", "stuff_plus"], ascending=[False, False]
        ).head(max(hybrid_closer_count * 4, 20))
        tb_og, tb_closers = _match_multi_slot_payroll(
            outgetters_pool,
            og_count,
            closer_candidates,
            hybrid_closer_count,
            target_payroll_usd,
            rng,
            share_a_hint=og_count / 13.0,
        )
        tb_profiles = [_row_to_profile(row, ROLE_OUTGETTER) for _, row in tb_og.iterrows()]
        tb_profiles.extend(_row_to_profile(row, ROLE_CLOSER) for _, row in tb_closers.iterrows())
        treat_b_staff = PitchingStaff(
            strategy="treatment_b",
            season=season,
            pitchers=tuple(tb_profiles),
            target_payroll_usd=target_payroll_usd,
        )

    return StaffSuite(
        season=season,
        target_payroll_usd=target_payroll_usd,
        hybrid_closer_count=hybrid_closer_count,
        control=control_staff,
        treatment_a=treat_a_staff,
        treatment_b=treat_b_staff,
        is_talent_neutral=False,
    )


def build_talent_neutral_suite(suite: StaffSuite) -> StaffSuite:
    """Hold FIP, xFIP, and pitches/IP constant across all three staffs.

    Equalizes underlying run-prevention talent to the Control staff's exact
    mean so differences isolate deployment, rest, and TTO effects from MLB
    swingman selection bias.
    """
    ctrl = suite.control.pitchers
    mean_fip = float(np.mean([p.fip for p in ctrl]))
    mean_xfip = float(np.mean([p.xfip for p in ctrl]))
    mean_ppi = float(np.mean([p.pitches_per_ip for p in ctrl]))
    mean_stuff = float(np.mean([p.stuff_plus for p in ctrl]))

    def _equalize(staff: PitchingStaff) -> PitchingStaff:
        eq_pitchers = tuple(
            replace(
                p,
                fip=mean_fip,
                xfip=mean_xfip,
                pitches_per_ip=mean_ppi,
                stuff_plus=mean_stuff,
            )
            for p in staff.pitchers
        )
        return replace(staff, pitchers=eq_pitchers, is_talent_neutral=True)

    return StaffSuite(
        season=suite.season,
        target_payroll_usd=suite.target_payroll_usd,
        hybrid_closer_count=suite.hybrid_closer_count,
        control=_equalize(suite.control),
        treatment_a=_equalize(suite.treatment_a),
        treatment_b=_equalize(suite.treatment_b),
        is_talent_neutral=True,
    )
