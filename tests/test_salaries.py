"""Offline unit tests for salary ingestion, Spotrac expansion, and lagged IL rates."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from outgetter.data.salaries import (
    _is_pitcher_position,
    _norm_name,
    attach_salaries,
    compute_empirical_il_rates,
    compute_lagged_il_rates,
    expand_spotrac_contracts,
    parse_salary_usd,
)


def test_parse_salary_usd_formats_and_validation() -> None:
    assert parse_salary_usd("$14.5M") == 14_500_000.0
    assert parse_salary_usd("$3,200,000") == 3_200_000.0
    assert parse_salary_usd("760K") == 760_000.0
    assert parse_salary_usd(1_500_000) == 1_500_000.0
    with pytest.raises(ValueError, match="negative"):
        parse_salary_usd(-100)
    with pytest.raises(ValueError, match="invalid"):
        parse_salary_usd("TBD")


def test_expand_spotrac_and_salary_source_precedence(tmp_path: Path) -> None:
    contracts = pd.DataFrame(
        [
            {
                "contract_id": "Ace_1_2024",
                "player_id": "Ace_1",
                "age": 29,
                "service_time": 6.0,
                "year": 2024,
                "duration": 2,
                "value": 30.0,
                "type": "fa",
            },
            {
                "contract_id": "Beta_2_2025",
                "player_id": "Beta_2",
                "age": 26,
                "service_time": 3.0,
                "year": 2025,
                "duration": 1,
                "value": 4.2,
                "type": "arb",
            },
        ]
    )
    players = pd.DataFrame(
        [
            {
                "player_id": "Ace_1",
                "fangraphs_id": "111",
                "first_name": "Alpha",
                "last_name": "Ace",
                "position": "SP",
            },
            {
                "player_id": "Beta_2",
                "fangraphs_id": "222",
                "first_name": "Beta",
                "last_name": "Arm",
                "position": "RP",
            },
        ]
    )
    expanded = expand_spotrac_contracts(contracts, players)
    ace_2025 = expanded[(expanded["name_key"] == "alpha ace") & (expanded["season"] == 2025)]
    assert float(ace_2025["salary_usd"].iloc[0]) == pytest.approx(15_000_000.0)

    csv_path = tmp_path / "sal.csv"
    csv_path.write_text("season,player_id,player_name,salary_usd\n2025,1,Alpha Ace,$18.2M\n")
    metrics = pd.DataFrame(
        [
            {
                "player_id": 1,
                "player_name": "Alpha Ace",
                "total_ip": 180.0,
                "ip_per_app": 6.0,
                "games_started": 30,
                "relief_appearances": 0,
                "games_finished": 0,
                "fip": 3.10,
            },
            {
                "player_id": 2,
                "player_name": "Beta Arm",
                "total_ip": 65.0,
                "ip_per_app": 1.0,
                "games_started": 0,
                "relief_appearances": 65,
                "games_finished": 20,
                "fip": 3.40,
            },
            {
                "player_id": 3,
                "player_name": "Gamma Swing",
                "total_ip": 90.0,
                "ip_per_app": 3.0,
                "games_started": 5,
                "relief_appearances": 25,
                "games_finished": 4,
                "fip": 3.90,
            },
        ]
    )
    out = attach_salaries(metrics, 2025, salary_csv=csv_path, spotrac_df=expanded)
    by_id = out.set_index("player_id")
    assert by_id.loc[1, "salary_source"] == "csv"
    assert by_id.loc[1, "salary_usd"] == 18_200_000.0
    assert by_id.loc[2, "salary_source"] == "spotrac_public"
    assert by_id.loc[2, "salary_usd"] == pytest.approx(4_200_000.0)
    assert by_id.loc[3, "salary_source"] == "estimated_market_model"


def test_compute_empirical_and_lagged_il_rates_fix_april_starter_bias() -> None:
    # Pitcher 10 was a starter in 2024 (28 GS), but injured in April 2025 after 10 IP (2 GS).
    prior_2024 = pd.DataFrame(
        [
            {
                "player_id": 10,
                "total_ip": 165.0,
                "ip_per_app": 5.9,
                "games_started": 28,
                "relief_appearances": 0,
            }
        ]
    )
    current_2025 = pd.DataFrame(
        [
            {
                "player_id": 10,
                "total_ip": 10.0,
                "ip_per_app": 5.0,
                "games_started": 2,
                "relief_appearances": 0,
            },
            {
                "player_id": 20,
                "total_ip": 50.0,
                "ip_per_app": 2.5,
                "games_started": 0,
                "relief_appearances": 20,
            },
        ]
    )
    il_df = pd.DataFrame(
        [
            {
                "transaction_id": 1,
                "player_id": 10,
                "effective_date": "2025-04-10",
                "il_action": "placed",
            },
            {
                "transaction_id": 2,
                "player_id": 10,
                "effective_date": "2025-04-25",
                "il_action": "transferred",
            },
            {
                "transaction_id": 3,
                "player_id": 10,
                "effective_date": "2025-05-10",
                "il_action": "activated",
            },
            {
                "transaction_id": 4,
                "player_id": 999,
                "effective_date": "2025-04-01",
                "il_action": "placed",
            },
        ]
    )
    enriched, same = compute_empirical_il_rates(il_df, current_2025, 2025)
    assert int(enriched[enriched["player_id"] == 10]["il_days"].iloc[0]) == 30
    # Same-season puts pitcher 10 in other_depth (only 2 GS < 15)!
    assert "traditional_starter" not in set(same["cohort"])

    # Prior-season lagged correctly attributes pitcher 10's IL stint to traditional_starter!
    lagged = compute_lagged_il_rates(il_df, current_2025, prior_2024, 2025)
    sp = lagged[lagged["cohort"] == "traditional_starter"].iloc[0]
    assert sp["rate_method"] == "prior_season_lagged"
    assert sp["total_il_days"] == 30
    assert sp["total_il_stints"] == 1


def test_norm_name_pitcher_filter_and_regular_season_il_clamping() -> None:
    assert _norm_name("Cristopher Sánchez") == "cristopher sanchez"
    assert _norm_name("Lance McCullers Jr.") == "lance mccullers"
    assert _norm_name("Daniel Lynch IV") == "daniel lynch"

    assert _is_pitcher_position("SP/SP2") is True
    assert _is_pitcher_position("RP") is True
    assert _is_pitcher_position("C") is False
    assert _is_pitcher_position("SS") is False
    assert _is_pitcher_position("OF") is False

    contracts = pd.DataFrame(
        [
            {
                "contract_id": "WS_RP",
                "player_id": "ws_rp",
                "year": 2025,
                "duration": 1,
                "value": 5.0,
                "type": "fa",
            },
            {
                "contract_id": "WS_C",
                "player_id": "ws_c",
                "year": 2025,
                "duration": 1,
                "value": 14.0,
                "type": "ext",
            },
            {
                "contract_id": "YD_SP",
                "player_id": "yd_sp",
                "year": 2025,
                "duration": 1,
                "value": 18.0,
                "type": "fa",
            },
        ]
    )
    players = pd.DataFrame(
        [
            {
                "player_id": "ws_rp",
                "fangraphs_id": "1",
                "first_name": "Will",
                "last_name": "Smith",
                "position": "RP",
            },
            {
                "player_id": "ws_c",
                "fangraphs_id": "2",
                "first_name": "Will",
                "last_name": "Smith",
                "position": "C",
            },
            {
                "player_id": "yd_sp",
                "fangraphs_id": "3",
                "first_name": "Yu",
                "last_name": "Darvish",
                "position": "SP/SP2",
            },
        ]
    )
    exp = expand_spotrac_contracts(contracts, players)
    ws = exp[exp["name_key"] == "will smith"]
    assert len(ws) == 1
    assert float(ws["salary_usd"].iloc[0]) == pytest.approx(5_000_000.0)
    assert "yu darvish" in set(exp["name_key"])

    # Pre-Opening-Day placement clamps to season_start; pre-Opening-Day activation is dropped.
    metrics = pd.DataFrame(
        [
            {
                "player_id": 1,
                "total_ip": 50.0,
                "ip_per_app": 5.0,
                "games_started": 10,
                "relief_appearances": 0,
            },
            {
                "player_id": 2,
                "total_ip": 120.0,
                "ip_per_app": 5.5,
                "games_started": 22,
                "relief_appearances": 0,
            },
        ]
    )
    il_df = pd.DataFrame(
        [
            {
                "transaction_id": 1,
                "player_id": 1,
                "effective_date": "2025-02-20",
                "il_action": "placed",
            },
            {
                "transaction_id": 2,
                "player_id": 1,
                "effective_date": "2025-04-10",
                "il_action": "activated",
            },
            {
                "transaction_id": 3,
                "player_id": 2,
                "effective_date": "2025-02-15",
                "il_action": "placed",
            },
            {
                "transaction_id": 4,
                "player_id": 2,
                "effective_date": "2025-03-10",
                "il_action": "activated",
            },
        ]
    )
    enriched, _ = compute_empirical_il_rates(
        il_df,
        metrics,
        2025,
        season_start=date(2025, 3, 27),
        season_end=date(2025, 9, 28),
    )
    by_id = enriched.set_index("player_id")
    assert int(by_id.loc[1, "il_days"]) == 14
    assert int(by_id.loc[1, "il_stints"]) == 1
    assert int(by_id.loc[2, "il_days"]) == 0
    assert int(by_id.loc[2, "il_stints"]) == 0
