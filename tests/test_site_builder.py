"""Offline unit tests for the static GitHub Pages site builder and public JSON API."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from outgetter.site_builder import build_static_site
from outgetter.site_builder import main as site_main
from outgetter.teams import MLB_TEAMS


def test_build_static_site_outputs_valid_html_bundle_and_public_api(tmp_path: Path) -> None:
    out_dir = tmp_path / "site"
    summary = build_static_site(output_dir=out_dir, data_dir=Path("data/demo"))
    files_written = summary["files_written"]
    bundle_bytes = summary["bundle_bytes"]
    assert isinstance(files_written, int) and files_written >= 13
    assert isinstance(bundle_bytes, int) and bundle_bytes < 400_000

    expected_files = (
        "index.html",
        ".nojekyll",
        "assets/styles.css",
        "assets/app.js",
        "assets/social-card.svg",
        "data/site_bundle.json",
        "api/v1/capabilities.json",
        "api/v1/brief.json",
        "api/v1/brief-empirical.json",
        "api/v1/review.json",
        "api/v1/teams.json",
        "openapi.json",
        "downloads/outgetter_executive_memo.md",
        "downloads/outgetter_2025_season_report.pdf",
        "downloads/outgetter_2025_season_evidence.json",
        "downloads/outgetter_sim_vs_reality_2022_2026_report.pdf",
        "downloads/outgetter_sim_vs_reality_2022_2026_evidence.json",
    )
    for rel in expected_files:
        assert (out_dir / rel).is_file(), f"missing {rel}"

    html = (out_dir / "index.html").read_text(encoding="utf-8")
    for token in ("<header", "<nav", "<main", "<footer", 'name="viewport"', 'property="og:title"'):
        assert token in html
    assert ("/run" + "/media") not in html and ("/home" + "/") not in html

    css = (out_dir / "assets/styles.css").read_text(encoding="utf-8")
    assert "display: none !important" in css
    assert "minmax(0, 1fr)" in css

    bundle = json.loads((out_dir / "data/site_bundle.json").read_text(encoding="utf-8"))
    assert bundle["schema"] == "outgetter.site_bundle/v1"
    assert len(bundle["team_replay"]) == 30
    assert len(bundle["glossary"]) == 19
    assert len({row["season"] for row in bundle["summaries"]}) == 5

    caps = json.loads((out_dir / "api/v1/capabilities.json").read_text(encoding="utf-8"))
    assert caps["schema"] == "outgetter.capabilities/v1"
    assert "public_static_endpoints" in caps

    brief = json.loads((out_dir / "api/v1/brief.json").read_text(encoding="utf-8"))
    assert brief["schema"] == "outgetter.summary/v1"
    assert brief["mode"] == "talent_neutral"

    emp_brief = json.loads((out_dir / "api/v1/brief-empirical.json").read_text(encoding="utf-8"))
    assert emp_brief["schema"] == "outgetter.summary/v1"
    assert emp_brief["mode"] == "empirical_cohorts"

    review = json.loads((out_dir / "api/v1/review.json").read_text(encoding="utf-8"))
    assert review["schema"] == "outgetter.review/v1"
    assert len(review["checks"]) == 5

    teams = json.loads((out_dir / "api/v1/teams.json").read_text(encoding="utf-8"))
    assert teams["schema"] == "outgetter.teams/v1"
    assert len(teams["teams"]) == 30

    spec = json.loads((out_dir / "openapi.json").read_text(encoding="utf-8"))
    assert spec["openapi"] == "3.1.0"
    assert len(spec["servers"]) == 2

    memo = (out_dir / "downloads/outgetter_executive_memo.md").read_text(encoding="utf-8")
    assert "# outgetter Front-Office Memo" in memo
    report = out_dir / "downloads/outgetter_2025_season_report.pdf"
    assert report.read_bytes().startswith(b"%PDF-")
    assert "./downloads/outgetter_2025_season_report.pdf" in html
    assert "./downloads/outgetter_2025_season_evidence.json" in html
    evidence = json.loads(
        (out_dir / "downloads/outgetter_2025_season_evidence.json").read_text(encoding="utf-8")
    )
    assert evidence["schema"] == "outgetter.league_season_study/v1"
    assert len(evidence["cases"]) == 40
    assert evidence["audit"]["identical_team_primary_replays"] == 30
    assert evidence["audit"]["prior_six_matches"] == 6
    assert evidence["audit"]["retained_payroll_cases"] == 10
    previous_bytes = Path("docs/reports/2025-expanded-evidence.json").read_bytes()
    assert (
        hashlib.sha256(previous_bytes).hexdigest()
        == evidence["retained_payroll"]["evidence_sha256"]
    )
    previous = json.loads(previous_bytes)
    for name, case in previous["cases"].items():
        assert evidence["cases"][name] == case
    assert evidence["audit"]["team_cli_arithmetic_audits"] == 90
    assert evidence["raw_trial_audit"]["status"] == "PASS"
    assert evidence["raw_trial_audit"]["paired_comparisons"] == 80
    for name, case in evidence["cases"].items():
        encoded = json.dumps(case["primary"], sort_keys=True, allow_nan=False).encode()
        assert hashlib.sha256(encoded).hexdigest() == case["primary_sha256"]
        assert case["primary_sha256"] == case["reproduction_sha256"]
        assert case["audit"] == "PASS"
        raw = evidence["raw_trial_audit"]["recomputed"][name]
        assert set(raw) == {"treatment_a", "treatment_b"}
        for strategy, recomputed in raw.items():
            reported = case["primary"]["paired_comparisons"][strategy + "_vs_control"]
            for metric, value in recomputed.items():
                assert reported[metric] == pytest.approx(value, abs=0.0001)
    divisions = evidence["division_members"]
    assert len(divisions) == 6
    assert all(len(members) == 5 for members in divisions.values())
    codes = {code for members in divisions.values() for code in members}
    assert codes == {code for code, _ in MLB_TEAMS.values()}
    assert evidence["audit"]["input_hashes_unchanged"] is True
    for code in codes:
        case = evidence["cases"]["team_" + code]
        for result, seed in ((case["primary"], 777), (case["alternate_seed"], 2026)):
            assert result["team"]["team_abbr"] == code
            assert result["inputs"]["seed"] == seed
            assert result["inputs"]["n_seasons"] == 200
            cost = result["summaries"]["control"]["actual_payroll_usd"]
            for summary in result["summaries"].values():
                assert summary["actual_payroll_usd"] == pytest.approx(cost, rel=0, abs=0.005)
    assert {"team_" + code for code in codes} == {
        name for name in evidence["cases"] if name.startswith("team_")
    }

    assert "sim_vs_reality_report" in caps["public_static_endpoints"]
    assert "sim_vs_reality_evidence" in caps["public_static_endpoints"]
    assert "./downloads/outgetter_sim_vs_reality_2022_2026_report.pdf" in html
    assert "./downloads/outgetter_sim_vs_reality_2022_2026_evidence.json" in html
    svr_pdf = out_dir / "downloads/outgetter_sim_vs_reality_2022_2026_report.pdf"
    assert svr_pdf.read_bytes().startswith(b"%PDF-")
    svr_raw = (out_dir / "downloads/outgetter_sim_vs_reality_2022_2026_evidence.json").read_text(
        encoding="utf-8"
    )
    assert ("/run" + "/media") not in svr_raw and ("/home" + "/") not in svr_raw
    svr = json.loads(svr_raw)
    assert svr["schema"] == "outgetter.sim_vs_reality_study/v1"
    assert svr["seasons"] == [2022, 2023, 2024, 2025, 2026]
    assert len(svr["club_seasons"]) == 150
    assert svr["raw_trial_audit"]["status"] == "PASS"
    assert svr["raw_trial_audit"]["paired_comparisons"] == 300
    assert svr["reproducibility_audit"]["exact_replay_matches"] == 15


def test_site_builder_cli_entrypoint(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out_dir = tmp_path / "cli_site"
    rc = site_main(["--data-dir", "data/demo", "--output-dir", str(out_dir)])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["output_dir"] == str(out_dir)
    assert (out_dir / "index.html").is_file()
