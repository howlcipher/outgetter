"""Reproduce the full 2025 league study with fresh paired simulations."""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from reproduce_expanded_study import ROOT, SEEDS, TRIALS, digest, input_hashes, run_case

from outgetter.teams import MLB_TEAMS

DIVISIONS = {
    "AL East": ["TOR", "NYY", "BOS", "TB", "BAL"],
    "AL Central": ["CLE", "DET", "KC", "MIN", "CWS"],
    "AL West": ["SEA", "HOU", "TEX", "ATH", "LAA"],
    "NL East": ["PHI", "NYM", "MIA", "ATL", "WSH"],
    "NL Central": ["MIL", "CHC", "CIN", "STL", "PIT"],
    "NL West": ["LAD", "SD", "SF", "AZ", "COL"],
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--processed-dir", type=Path, default=ROOT / "data/processed")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--prior-evidence", type=Path, default=ROOT / "docs/reports/2025-expanded-evidence.json"
    )
    options = parser.parse_args()
    processed = options.processed_dir.resolve()
    prior_bytes = options.prior_evidence.read_bytes()
    prior = json.loads(prior_bytes)
    hashes = input_hashes(processed)
    if hashes != prior["input_sha256"]:
        raise ValueError("Prior payroll evidence uses different input files")
    versions = {name: importlib.metadata.version(name) for name in prior["versions"]}
    if versions != prior["versions"] or sys.version.split()[0] != prior["python"]:
        raise ValueError("Runtime versions differ from retained payroll evidence")
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    changes = subprocess.check_output(
        [
            "git",
            "diff",
            prior["source_revision"],
            "--",
            "src/outgetter",
            ":!src/outgetter/web",
            ":!src/outgetter/site_builder.py",
        ],
        cwd=ROOT,
        text=True,
    )
    if changes:
        raise ValueError("Simulation source changed since payroll study")
    teams = [team for members in DIVISIONS.values() for team in members]
    if len(teams) != 30 or set(teams) != {abbr for abbr, _ in MLB_TEAMS.values()}:
        raise ValueError("Division map does not cover the canonical MLB registry")
    fresh = {}

    def simulate(team: str, scratch: Path):
        args = ["team", "--team", team]
        journal = scratch / f"{team}.jsonl"
        primary = run_case(args, TRIALS, SEEDS[0], processed, journal)
        replay = run_case(args, TRIALS, SEEDS[0], processed, journal)
        if primary != replay:
            raise ValueError(f"Replay mismatch: {team}")
        alternate = run_case(args, TRIALS, SEEDS[1], processed, journal)
        return {
            "arguments": args,
            "primary": primary,
            "primary_sha256": digest(primary),
            "reproduction_sha256": digest(replay),
            "alternate_seed": alternate,
            "audit": "PASS",
        }

    with tempfile.TemporaryDirectory(prefix="outgetter-league-") as tmp:
        scratch = Path(tmp)
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = {pool.submit(simulate, team, scratch): team for team in teams}
            for job in as_completed(jobs):
                key = f"team_{jobs[job]}"
                try:
                    fresh[key] = job.result()
                except Exception as exc:
                    for pending in jobs:
                        pending.cancel()
                    raise RuntimeError(f"League simulation failed for {key}") from exc
                print(f"{len(fresh)}/30 {key}: exact replay and arithmetic PASS", flush=True)
                options.output.with_suffix(".partial.json").write_text(
                    json.dumps(fresh, indent=2, sort_keys=True) + "\n"
                )
        team_evidence = scratch / "teams.json"
        team_audited = scratch / "audited.json"
        team_evidence.write_text(
            json.dumps({"input_sha256": hashes, "cases": fresh}, sort_keys=True)
        )
        subprocess.run(
            [
                sys.executable,
                str(ROOT / "docs/reports/audit_expanded_study.py"),
                "--evidence",
                str(team_evidence),
                "--output",
                str(team_audited),
                "--processed-dir",
                str(processed),
            ],
            cwd=ROOT,
            check=True,
        )
        raw = json.loads(team_audited.read_text())["raw_trial_audit"]
    retained = {k: v for k, v in prior["cases"].items() if k.startswith("payroll_")}
    matches = sum(fresh[k] == v for k, v in prior["cases"].items() if k.startswith("team_"))
    if matches != 6 or len(retained) != 10 or hashes != input_hashes(processed):
        raise ValueError("Prior evidence or current inputs do not reconcile")
    raw["recomputed"].update(
        {k: v for k, v in prior["raw_trial_audit"]["recomputed"].items() if k in retained}
    )
    raw.update(cases=40, paired_comparisons=80, fresh_cases=30, retained_cases=10)
    study = {
        **prior,
        "schema": "outgetter.league_season_study/v1",
        "source_revision": revision,
        "versions": versions,
        "python": sys.version.split()[0],
        "division_members": DIVISIONS,
        "retained_payroll": {
            "source_revision": prior["source_revision"],
            "evidence_sha256": hashlib.sha256(prior_bytes).hexdigest(),
        },
        "cases": {**retained, **fresh},
        "raw_trial_audit": raw,
        "audit": {
            "fresh_team_cases": 30,
            "identical_team_primary_replays": 30,
            "team_cli_arithmetic_audits": 90,
            "retained_payroll_cases": 10,
            "prior_six_matches": matches,
            "input_hashes_unchanged": True,
        },
    }
    del study["division_selection"]
    options.output.write_text(json.dumps(study, indent=2, sort_keys=True) + "\n")
    print("Complete: 30 fresh teams, 10 retained payroll cases, 80 paired audits", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
