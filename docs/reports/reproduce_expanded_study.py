"""Run and audit the published expanded 2025 study using a local processed cache."""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
SEASON = 2025
TRIALS = 200
SEEDS = (777, 2026)
PAYROLLS = (0.5, 0.75, 1.0, 1.25, 1.75)
TEAMS = {
    "AL East": "TOR",
    "AL Central": "CLE",
    "AL West": "SEA",
    "NL East": "PHI",
    "NL Central": "MIL",
    "NL West": "LAD",
}
METRICS = (
    "schema",
    "mode",
    "team",
    "roster_payroll_usd",
    "roster_mean_fip",
    "inputs",
    "summaries",
    "paired_comparisons",
    "caveats",
)


def canonical(result: dict[str, Any]) -> dict[str, Any]:
    """Exclude elapsed time, local journal path and individual roster records."""
    return {key: result[key] for key in METRICS if key in result}


def digest(payload: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, allow_nan=False).encode()).hexdigest()


def run_case(
    args: list[str], trials: int, seed: int, processed: Path, journal: Path
) -> dict[str, Any]:
    command = [
        sys.executable,
        "-m",
        "outgetter.ai_interface",
        *args,
        "--season",
        str(SEASON),
        "--budget-5d",
        "85",
        "--budget-3d",
        "45",
        "--side-session-cap",
        "22",
        "--hybrid-closers",
        "2",
        "--n-seasons",
        str(trials),
        "--seed",
        str(seed),
        "--processed-dir",
        str(processed),
        "--journal-path",
        str(journal),
        "--json",
    ]
    completed = subprocess.run(command, cwd=ROOT, check=True, capture_output=True, text=True)
    result = canonical(json.loads(completed.stdout))
    audit_case(result, trials)
    return result


def audit_case(result: dict[str, Any], trials: int) -> None:
    """Independently cross-check summary arithmetic and paired interval calculations."""
    summaries = result["summaries"]
    control = summaries["control"]
    assert set(summaries) == {"control", "treatment_a", "treatment_b"}
    for row in summaries.values():
        assert row["n_seasons"] == trials
        assert 0 <= row["pythag_wins_mean"] <= 162
        assert row["actual_payroll_usd"] > 0
        assert 0 <= row["tto3_plus_pct"] <= 100
        for value in row.values():
            if isinstance(value, (int, float)):
                assert math.isfinite(value)
        if "team" in result:
            assert math.isclose(
                row["actual_payroll_usd"],
                control["actual_payroll_usd"],
                rel_tol=0,
                abs_tol=0.005,
            )
        if result.get("mode") == "talent_neutral":
            assert math.isclose(row["mean_fip"], control["mean_fip"], abs_tol=1e-8)
    for strategy in ("treatment_a", "treatment_b"):
        row = summaries[strategy]
        pair = result["paired_comparisons"][strategy + "_vs_control"]
        assert pair["n_trials"] == trials
        assert (
            abs(pair["win_delta_mean"] - (row["pythag_wins_mean"] - control["pythag_wins_mean"]))
            < 0.00011
        )
        margin = 1.96 * pair["win_delta_std"] / math.sqrt(trials)
        assert abs(pair["win_delta_ci95_low"] - (pair["win_delta_mean"] - margin)) < 0.0002
        assert abs(pair["win_delta_ci95_high"] - (pair["win_delta_mean"] + margin)) < 0.0002
        assert 0 <= pair["prob_treatment_wins"] <= 1
        for metric, summary in (
            ("ra_delta_mean", "runs_allowed_mean"),
            ("aaa_ip_delta_mean", "aaa_innings_mean"),
            ("il_days_delta_mean", "il_days_mean"),
        ):
            assert abs(pair[metric] - (row[summary] - control[summary])) < 0.00011


def input_hashes(processed: Path) -> dict[str, str]:
    il_name = "il_rates_lagged_2025.parquet"
    if not (processed / il_name).is_file():
        il_name = "il_rates_2025.parquet"
    files = (
        "schedules_2025.parquet",
        "pitcher_enriched_2025.parquet",
        il_name,
        "empirical_calibration_2025.json",
    )
    return {name: hashlib.sha256((processed / name).read_bytes()).hexdigest() for name in files}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--processed-dir", type=Path, default=ROOT / "data/processed")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--prior-evidence", type=Path, default=ROOT / "docs/reports/2025-season-evidence.json"
    )
    options = parser.parse_args()
    processed = options.processed_dir.resolve()
    input_before = input_hashes(processed)
    prior = json.loads(options.prior_evidence.read_text())
    cases = [
        (
            f"payroll_{multiplier:g}_{mode}",
            ["simulate", "--payroll-mult", str(multiplier)]
            + (["--empirical"] if mode == "empirical" else []),
        )
        for multiplier in PAYROLLS
        for mode in ("neutral", "empirical")
    ] + [(f"team_{team}", ["team", "--team", team]) for team in TEAMS.values()]
    study: dict[str, Any] = {
        "schema": "outgetter.expanded_season_study/v1",
        "source_revision": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip(),
        "season": SEASON,
        "trials_per_case": TRIALS,
        "seeds": list(SEEDS),
        "division_selection": TEAMS,
        "selection_source": "https://www.mlb.com/standings/2025",
        "input_sha256": input_before,
        "versions": {
            name: importlib.metadata.version(name)
            for name in ("outgetter", "numpy", "pandas", "pyarrow")
        },
        "python": sys.version.split()[0],
        "cases": {},
        "original_report_reproduction": {},
    }
    with tempfile.TemporaryDirectory(prefix="outgetter-study-") as tmp:
        journal = Path(tmp) / "journal.jsonl"
        for name, args in (
            ("talent_neutral", ["simulate", "--payroll-mult", "1.0"]),
            ("empirical_cohorts", ["simulate", "--payroll-mult", "1.0", "--empirical"]),
            ("detroit_same_roster", ["team", "--team", "DET"]),
        ):
            result = run_case(args, 150, 777, processed, journal)
            # The earlier public evidence intentionally omitted individual team metadata.
            expected = {key: result[key] for key in prior[name]}
            matched = expected == prior[name]
            study["original_report_reproduction"][name] = {
                "matched": matched,
                "result_sha256": digest(result),
                "previous_aggregate_sha256": digest(prior[name]),
                "result": result,
            }
            print(f"Original {name}: {'MATCH' if matched else 'DIFFERENT'}", flush=True)
        for name, args in cases:
            print(f"Running {name}", flush=True)
            primary = run_case(args, TRIALS, SEEDS[0], processed, journal)
            repeated = run_case(args, TRIALS, SEEDS[0], processed, journal)
            if primary != repeated:
                raise RuntimeError(f"Reproduction failed for {name}")
            alternate = run_case(args, TRIALS, SEEDS[1], processed, journal)
            study["cases"][name] = {
                "arguments": args,
                "primary": primary,
                "reproduction_sha256": digest(repeated),
                "primary_sha256": digest(primary),
                "alternate_seed": alternate,
                "audit": "PASS",
            }
            print(f"  exact replay and arithmetic audit PASS: {name}", flush=True)
            options.output.write_text(json.dumps(study, indent=2, sort_keys=True) + "\n")
    if input_before != input_hashes(processed):
        raise RuntimeError("Processed inputs changed during the study")
    study["audit"] = {
        "identical_primary_replays": len(cases),
        "arithmetic_audits": len(cases) * 3 + 3,
        "input_hashes_unchanged": True,
        "prior_matches": sum(r["matched"] for r in study["original_report_reproduction"].values()),
    }
    options.output.write_text(json.dumps(study, indent=2, sort_keys=True) + "\n")
    print("Study complete", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
