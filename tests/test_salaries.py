"""Offline unit tests for salary CSV ingestion and empirical IL rate calculation."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from outgetter.data.salaries import (
    attach_salaries,
    compute_empirical_il_rates,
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


def test_attach_salaries_csv_precedence_and_market_fallback(tmp_path: Path) -> None:
    csv_path = tmp_path / "sal.csv"
    csv_path.write_text(
        "season,player_id,player_name,salary_usd\n2025,1,Alpha Ace,$18.2M\n2025,,Beta Arm,2.5M\n",
        encoding="utf-8",
    )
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
    out = attach_salaries(metrics, 2025, salary_csv=csv_path)
    by_id = out.set_index("player_id")
    assert by_id.loc[1, "salary_usd"] == 18_200_000.0
    assert by_id.loc[1, "salary_source"] == "csv"
    assert by_id.loc[2, "salary_usd"] == 2_500_000.0
    assert by_id.loc[2, "salary_source"] == "csv"
    assert by_id.loc[3, "salary_source"] == "estimated_market_model"
    assert by_id.loc[3, "salary_usd"] >= 760_000.0


def test_compute_empirical_il_rates_merges_transfers_and_filters_non_pitchers() -> None:
    metrics = pd.DataFrame(
        [
            {
                "player_id": 10,
                "total_ip": 100.0,
                "ip_per_app": 5.0,
                "games_started": 20,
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
            # Placed Apr 1, transferred to 60-day Apr 20, activated May 1 -> 30 days (1 stint).
            {
                "transaction_id": 1,
                "player_id": 10,
                "effective_date": "2025-04-01",
                "il_action": "placed",
            },
            {
                "transaction_id": 2,
                "player_id": 10,
                "effective_date": "2025-04-20",
                "il_action": "transferred",
            },
            {
                "transaction_id": 3,
                "player_id": 10,
                "effective_date": "2025-05-01",
                "il_action": "activated",
            },
            # Position player (id 999) must be ignored.
            {
                "transaction_id": 4,
                "player_id": 999,
                "effective_date": "2025-04-01",
                "il_action": "placed",
            },
        ]
    )
    enriched, rates = compute_empirical_il_rates(il_df, metrics, 2025)
    p10 = enriched[enriched["player_id"] == 10].iloc[0]
    assert p10["il_days"] == 30
    assert p10["il_stints"] == 1
    starter_rate = rates[rates["cohort"] == "traditional_starter"].iloc[0]
    assert starter_rate["il_days_per_100_ip"] == pytest.approx(30.0)
    assert starter_rate["il_stints_per_100_ip"] == pytest.approx(1.0)
