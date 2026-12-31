"""Canonical 30-team MLB registry and same-roster counterfactual staff builder.

Constructs matched Control, Treatment A (13 Out-Getters), and Treatment B
(Hybrid) pitching staffs using a single club's actual top-13 innings leaders
so talent, handedness, and payroll remain 100% identical across deployment modes.
"""

from __future__ import annotations

import pandas as pd

from outgetter.cohorts import (
    ROLE_CLOSER,
    ROLE_MIDDLE,
    ROLE_OUTGETTER,
    ROLE_SETUP,
    ROLE_STARTER,
    PitchingStaff,
    StaffSuite,
    _row_to_profile,
    classify_cohort,
)

MLB_TEAMS: dict[int, tuple[str, str]] = {
    108: ("LAA", "Los Angeles Angels"),
    109: ("AZ", "Arizona Diamondbacks"),
    110: ("BAL", "Baltimore Orioles"),
    111: ("BOS", "Boston Red Sox"),
    112: ("CHC", "Chicago Cubs"),
    113: ("CIN", "Cincinnati Reds"),
    114: ("CLE", "Cleveland Guardians"),
    115: ("COL", "Colorado Rockies"),
    116: ("DET", "Detroit Tigers"),
    117: ("HOU", "Houston Astros"),
    118: ("KC", "Kansas City Royals"),
    119: ("LAD", "Los Angeles Dodgers"),
    120: ("WSH", "Washington Nationals"),
    121: ("NYM", "New York Mets"),
    133: ("ATH", "Athletics"),
    134: ("PIT", "Pittsburgh Pirates"),
    135: ("SD", "San Diego Padres"),
    136: ("SEA", "Seattle Mariners"),
    137: ("SF", "San Francisco Giants"),
    138: ("STL", "St. Louis Cardinals"),
    139: ("TB", "Tampa Bay Rays"),
    140: ("TEX", "Texas Rangers"),
    141: ("TOR", "Toronto Blue Jays"),
    142: ("MIN", "Minnesota Twins"),
    143: ("PHI", "Philadelphia Phillies"),
    144: ("ATL", "Atlanta Braves"),
    145: ("CWS", "Chicago White Sox"),
    146: ("MIA", "Miami Marlins"),
    147: ("NYY", "New York Yankees"),
    158: ("MIL", "Milwaukee Brewers"),
}

ABBR_ALIASES: dict[str, str] = {
    "TBR": "TB",
    "CHW": "CWS",
    "ARI": "AZ",
    "WSN": "WSH",
    "OAK": "ATH",
    "SDP": "SD",
    "SFG": "SF",
    "KCR": "KC",
}


def resolve_team(query: int | str) -> tuple[int, str, str]:
    """Resolve an MLB team by numeric ID, abbreviation/alias, or name substring."""
    text = str(query).strip()
    if not text:
        raise ValueError("team query must not be empty")
    if text.isdigit():
        tid = int(text)
        if tid in MLB_TEAMS:
            abbr, name = MLB_TEAMS[tid]
            return tid, abbr, name
        raise ValueError(f"unknown MLB team_id: {tid}")

    upper = text.upper()
    norm_abbr = ABBR_ALIASES.get(upper, upper)
    for tid, (abbr, name) in MLB_TEAMS.items():
        if abbr == norm_abbr:
            return tid, abbr, name

    lower = text.lower()
    matches = [
        (tid, abbr, name) for tid, (abbr, name) in MLB_TEAMS.items() if lower in name.lower()
    ]
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        opts = ", ".join(f"{m[1]} ({m[2]})" for m in matches)
        raise ValueError(f"ambiguous team query {query!r}: matches {opts}")
    raise ValueError(f"unknown MLB team: {query!r}")


def list_mlb_teams() -> list[dict[str, object]]:
    """Return all 30 canonical MLB clubs sorted by abbreviation."""
    return [
        {"team_id": tid, "team_abbr": abbr, "team_name": name}
        for tid, (abbr, name) in sorted(MLB_TEAMS.items(), key=lambda kv: kv[1][0])
    ]


def build_team_staff_suite(
    enriched_df: pd.DataFrame,
    team_id: int,
    season: int,
    hybrid_closer_count: int = 2,
) -> tuple[StaffSuite, dict[str, object]]:
    """Build same-roster Control, Treatment A, and Treatment B staffs for one MLB club."""
    if not 0 <= hybrid_closer_count <= 4:
        raise ValueError("hybrid_closer_count must be between 0 and 4")
    if team_id not in MLB_TEAMS:
        raise ValueError(f"unknown MLB team_id: {team_id}")
    if "team_id" not in enriched_df.columns:
        raise ValueError("enriched_df must contain a 'team_id' column")

    club_df = enriched_df[enriched_df["team_id"] == team_id].copy()
    if len(club_df) < 13:
        raise ValueError(f"team_id={team_id} has only {len(club_df)} pitchers (< 13 required)")
    if "cohort" not in club_df.columns:
        club_df["cohort"] = [
            classify_cohort(float(ip_a), int(gs), int(rel))
            for ip_a, gs, rel in zip(
                club_df["ip_per_app"],
                club_df["games_started"],
                club_df["relief_appearances"],
                strict=True,
            )
        ]

    top13 = club_df.sort_values(["total_ip", "appearances"], ascending=[False, False]).head(13)
    starters_df = top13.sort_values(["games_started", "total_ip"], ascending=[False, False]).head(5)
    starter_ids = set(int(pid) for pid in starters_df["player_id"])
    relievers_df = top13[~top13["player_id"].isin(starter_ids)].sort_values(
        ["gm_li", "stuff_plus", "fip"], ascending=[False, False, True]
    )

    control_profiles = [_row_to_profile(row, ROLE_STARTER) for _, row in starters_df.iterrows()]
    role_by_id: dict[int, str] = {pid: ROLE_STARTER for pid in starter_ids}
    for idx, (_, row) in enumerate(relievers_df.iterrows()):
        if idx == 0:
            role = ROLE_CLOSER
        elif idx in (1, 2):
            role = ROLE_SETUP
        else:
            role = ROLE_MIDDLE
        control_profiles.append(_row_to_profile(row, role))
        role_by_id[int(row["player_id"])] = role

    target_payroll = float(top13["salary_usd"].sum())
    control_staff = PitchingStaff(
        strategy="control",
        season=season,
        pitchers=tuple(control_profiles),
        target_payroll_usd=target_payroll,
        is_talent_neutral=False,
    )

    treat_a_staff = PitchingStaff(
        strategy="treatment_a",
        season=season,
        pitchers=tuple(_row_to_profile(row, ROLE_OUTGETTER) for _, row in top13.iterrows()),
        target_payroll_usd=target_payroll,
        is_talent_neutral=False,
    )

    closer_candidates = (
        relievers_df
        if len(relievers_df) >= hybrid_closer_count
        else top13.sort_values(["gm_li", "stuff_plus", "fip"], ascending=[False, False, True])
    )
    closer_ids = set(int(pid) for pid in closer_candidates.head(hybrid_closer_count)["player_id"])
    treat_b_profiles = [
        _row_to_profile(row, ROLE_CLOSER if int(row["player_id"]) in closer_ids else ROLE_OUTGETTER)
        for _, row in top13.iterrows()
    ]
    treat_b_staff = PitchingStaff(
        strategy="treatment_b",
        season=season,
        pitchers=tuple(treat_b_profiles),
        target_payroll_usd=target_payroll,
        is_talent_neutral=False,
    )

    suite = StaffSuite(
        season=season,
        target_payroll_usd=target_payroll,
        hybrid_closer_count=hybrid_closer_count,
        control=control_staff,
        treatment_a=treat_a_staff,
        treatment_b=treat_b_staff,
        is_talent_neutral=False,
    )

    abbr, name = MLB_TEAMS[team_id]
    roster_rows: list[dict[str, object]] = []
    for _, row in top13.iterrows():
        pid = int(row["player_id"])
        roster_rows.append(
            {
                "player_id": pid,
                "player_name": str(row.get("player_name", f"Pitcher {pid}")),
                "pitch_hand": str(row.get("pitch_hand", "R") or "R"),
                "control_role": role_by_id.get(pid, ROLE_MIDDLE),
                "fip": round(float(row["fip"]), 2),
                "salary_usd": round(float(row["salary_usd"]), 0),
                "salary_source": str(row.get("salary_source", "unknown")),
                "total_ip": round(float(row.get("total_ip", 0.0)), 1),
            }
        )

    metadata: dict[str, object] = {
        "team_id": team_id,
        "team_abbr": abbr,
        "team_name": name,
        "season": season,
        "roster_payroll_usd": round(target_payroll, 0),
        "roster_mean_fip": round(control_staff.mean_fip, 3),
        "roster": roster_rows,
    }
    return suite, metadata
