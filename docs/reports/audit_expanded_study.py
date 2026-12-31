"""Recalculate primary paired statistics from fresh per-trial simulator outcomes."""

from __future__ import annotations

import argparse
import json
import math
import statistics
from pathlib import Path
from typing import Any

from reproduce_expanded_study import ROOT, SEASON, input_hashes

from outgetter.cohorts import (
    build_equal_payroll_staffs,
    build_talent_neutral_suite,
    estimate_league_median_pitching_payroll,
)
from outgetter.data.statcast_calibration import load_calibration
from outgetter.sim.engine import (
    SimulationConfig,
    extract_team_schedule_dates,
    load_season_inputs,
    simulate_suite,
)
from outgetter.teams import build_team_staff_suite, resolve_team


def paired_formulas(control: dict[int, Any], treatment: dict[int, Any]) -> dict[str, float]:
    if control.keys() != treatment.keys():
        raise ValueError("Mismatched trial identities")
    trials = sorted(control)
    difference = [treatment[i].pythagorean_wins - control[i].pythagorean_wins for i in trials]
    mean = statistics.mean(difference)
    deviation = statistics.stdev(difference)
    margin = 1.96 * deviation / math.sqrt(len(trials))

    def tto(row: Any) -> float:
        return row.tto3_plus_innings * 100 / max(row.total_innings, 1)

    return {
        "n_trials": len(trials),
        "win_delta_mean": mean,
        "win_delta_std": deviation,
        "win_delta_ci95_low": mean - margin,
        "win_delta_ci95_high": mean + margin,
        "prob_treatment_wins": sum(delta > 0 for delta in difference) / len(trials),
        "ra_delta_mean": statistics.mean(
            treatment[i].total_runs_allowed - control[i].total_runs_allowed for i in trials
        ),
        "aaa_ip_delta_mean": statistics.mean(
            treatment[i].aaa_innings - control[i].aaa_innings for i in trials
        ),
        "il_days_delta_mean": statistics.mean(
            treatment[i].il_days_lost - control[i].il_days_lost for i in trials
        ),
        "tto3_delta_pp": statistics.mean(tto(treatment[i]) - tto(control[i]) for i in trials),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--processed-dir", type=Path, default=ROOT / "data/processed")
    options = parser.parse_args()
    study = json.loads(options.evidence.read_text())
    processed = options.processed_dir.resolve()
    if input_hashes(processed) != study["input_sha256"]:
        raise ValueError("Processed input hashes do not match the study")
    sched, enriched, il_rates = load_season_inputs(SEASON, processed)
    cal = load_calibration(processed / "empirical_calibration_2025.json", SEASON)
    audited = {}
    for key, case in study["cases"].items():
        primary = case["primary"]
        inputs = primary["inputs"]
        if key.startswith("team_"):
            team_id, _, _ = resolve_team(primary["team"]["team_abbr"])
            suite, _ = build_team_staff_suite(
                enriched,
                team_id=team_id,
                season=SEASON,
                hybrid_closer_count=inputs["hybrid_closer_count"],
            )
            dates = extract_team_schedule_dates(sched, team_id=team_id)
        else:
            suite = build_equal_payroll_staffs(
                enriched,
                season=SEASON,
                target_payroll_usd=estimate_league_median_pitching_payroll(enriched)
                * inputs["payroll_multiplier"],
                hybrid_closer_count=inputs["hybrid_closer_count"],
                seed=42 + SEASON,
            )
            if inputs["talent_neutral"]:
                suite = build_talent_neutral_suite(suite)
            dates = extract_team_schedule_dates(sched)
        cap = inputs["live_side_session_max_pitches"]
        config = SimulationConfig.from_calibration(
            cal,
            seed=inputs["seed"],
            n_seasons=inputs["n_seasons"],
            rolling_3day_max_pitches=inputs["rolling_3day_max_pitches"],
            rolling_5day_max_pitches=inputs["rolling_5day_max_pitches"],
            enable_live_side_sessions=cap > 0,
            live_side_session_max_pitches=cap,
            live_side_session_next_day_max_pitches=cap,
            hybrid_closer_count=inputs["hybrid_closer_count"],
            run_dispersion_vm=inputs["run_dispersion_vm"],
            enable_platoon_matching=inputs["enable_platoon_matching"],
            enable_extra_innings=inputs["enable_extra_innings"],
        )
        outcomes, _ = simulate_suite(suite, dates, config, il_rates_df=il_rates)
        indexed = {
            strategy: {o.trial: o for o in outcomes if o.strategy == strategy}
            for strategy in ("control", "treatment_a", "treatment_b")
        }
        checks = {}
        for strategy in ("treatment_a", "treatment_b"):
            formula = paired_formulas(indexed["control"], indexed[strategy])
            expected = primary["paired_comparisons"][strategy + "_vs_control"]
            for field, value in formula.items():
                if abs(value - expected[field]) > 0.000051:
                    raise ValueError(
                        f"{key} {strategy} {field}: {value} differs from {expected[field]}"
                    )
            checks[strategy] = {field: round(value, 4) for field, value in formula.items()}
        audited[key] = checks
        print(f"Raw-trial paired recomputation PASS: {key}", flush=True)
    if input_hashes(processed) != study["input_sha256"]:
        raise ValueError("Processed inputs changed during audit")
    study["raw_trial_audit"] = {
        "status": "PASS",
        "cases": len(audited),
        "paired_comparisons": len(audited) * 2,
        "method": (
            "Fresh primary engine outcomes indexed by trial; Python statistics "
            "independently recomputed all numeric paired fields."
        ),
        "recomputed": audited,
    }
    options.output.write_text(json.dumps(study, indent=2, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
