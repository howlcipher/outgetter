"""Offline unit tests for run journal, AI CLI interface, and loopback HTTP API."""

from __future__ import annotations

import json
import threading
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pandas as pd
import pytest

from outgetter.ai_interface import (
    build_capabilities_payload,
    build_evidence_review,
    build_summary_brief,
    build_teams_payload,
    run_ai_simulation,
    run_team_simulation,
)
from outgetter.ai_interface import main as ai_main
from outgetter.api import build_openapi_spec, create_api_server
from outgetter.cohorts import build_equal_payroll_staffs, build_talent_neutral_suite
from outgetter.journal import (
    JournalEntry,
    append_ai_opinion,
    append_journal_entry,
    read_journal_entries,
)
from outgetter.sim.engine import (
    SimulationConfig,
    outcomes_dataframe,
    simulate_suite,
    summarize_dataframe,
    synthetic_mlb_schedule,
)
from tests.test_cohorts import _synthetic_pool


def _seed_processed_fixture(tmp_path: Path) -> tuple[Path, Path]:
    proc = tmp_path / "processed"
    demo = tmp_path / "demo"
    proc.mkdir()
    demo.mkdir()

    pool = _synthetic_pool()
    dates = synthetic_mlb_schedule(2025)
    sched_df = pd.DataFrame(
        [
            {
                "season": 2025,
                "game_pk": i + 1,
                "game_date": d.isoformat(),
                "away_team_id": 2,
                "home_team_id": 1,
                "away_score": 4,
                "home_score": 4,
            }
            for i, d in enumerate(dates)
        ]
    )
    il_df = pd.DataFrame(
        [
            {
                "cohort": "traditional_starter",
                "sample_ip": 1000.0,
                "total_il_stints": 5,
                "total_il_days": 150,
                "il_stints_per_100_ip": 0.5,
                "mean_stint_days": 30.0,
            }
        ]
    )
    sched_df.to_parquet(proc / "schedules_2025.parquet", index=False)
    pool.to_parquet(proc / "pitcher_enriched_2025.parquet", index=False)
    il_df.to_parquet(proc / "il_rates_lagged_2025.parquet", index=False)

    emp = build_equal_payroll_staffs(pool, 2025, target_payroll_usd=75_000_000.0, seed=42)
    tn = build_talent_neutral_suite(emp)
    cfg = SimulationConfig(seed=42, n_seasons=15)
    e_outs, e_sums = simulate_suite(emp, dates, cfg, il_rates_df=il_df)
    t_outs, t_sums = simulate_suite(tn, dates, cfg, il_rates_df=il_df)

    outcomes_dataframe(e_outs + t_outs).to_parquet(proc / "sim_outcomes_2025.parquet", index=False)
    all_sums = summarize_dataframe(e_sums + t_sums)
    all_sums.to_parquet(proc / "sim_summary_all_seasons.parquet", index=False)
    all_sums.to_parquet(demo / "sim_summary_all_seasons.parquet", index=False)
    outcomes_dataframe(e_outs + t_outs).to_parquet(
        demo / "sim_outcomes_sample.parquet", index=False
    )
    return proc, demo


def test_journal_append_read_and_malformed_skip(tmp_path: Path) -> None:
    jpath = tmp_path / "run_journal.jsonl"
    assert read_journal_entries(path=jpath) == []

    append_journal_entry(
        JournalEntry(
            event_type="ai_simulation",
            actor="unit_test",
            season="2025",
            mode="talent_neutral",
            data_source="processed",
            params={"n_seasons": 10},
            metrics={"win_delta": 1.2},
            notes="first note",
        ),
        path=jpath,
    )
    with jpath.open("a", encoding="utf-8") as fh:
        fh.write("{not valid json\n")
    append_journal_entry(
        JournalEntry(
            event_type="ai_simulation",
            actor="unit_test",
            season="2025",
            mode="empirical_cohorts",
            data_source="processed",
            notes="second note",
        ),
        path=jpath,
    )
    entries = read_journal_entries(path=jpath, limit=5)
    assert len(entries) == 2
    assert entries[0]["notes"] == "second note"
    assert entries[1]["notes"] == "first note"


def test_ai_interface_capabilities_brief_simulate_and_cli(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    proc, demo = _seed_processed_fixture(tmp_path)
    jpath = tmp_path / "journal.jsonl"

    caps = build_capabilities_payload(processed_dir=proc, demo_dir=demo)
    assert caps["schema"] == "outgetter.capabilities/v1"
    assert caps["live_simulation_available"] is True
    assert "FIP" in caps["glossary"]  # type: ignore[operator]

    brief = build_summary_brief(
        season=2025, mode="talent_neutral", processed_dir=proc, demo_dir=demo
    )
    assert brief["schema"] == "outgetter.summary/v1"
    assert "treatment_a_vs_control" in brief["paired_comparisons"]  # type: ignore[operator]

    brief_demo = build_summary_brief(
        season="all", mode="empirical", data_dir=demo, processed_dir=proc, demo_dir=demo
    )
    assert brief_demo["data_source"] == "demo"
    assert brief_demo["mode"] == "empirical_cohorts"

    sim_res = run_ai_simulation(
        {"season": 2025, "n_seasons": 15, "rolling_5day_max_pitches": 85, "notes": "cli test"},
        processed_dir=proc,
        journal_path=jpath,
    )
    assert sim_res["schema"] == "outgetter.simulation/v1"
    assert sim_res["journal_logged"] is True
    assert len(read_journal_entries(path=jpath)) == 1

    with pytest.raises(ValueError, match="out of bounds"):
        run_ai_simulation(
            {"season": 2025, "n_seasons": 999}, processed_dir=proc, journal_path=jpath
        )

    assert (
        ai_main(["describe", "--processed-dir", str(proc), "--demo-dir", str(demo), "--json"]) == 0
    )
    parsed = json.loads(capsys.readouterr().out)
    assert parsed["schema"] == "outgetter.capabilities/v1"

    assert ai_main(["journal", "--limit", "5", "--journal-path", str(jpath), "--json"]) == 0
    jparsed = json.loads(capsys.readouterr().out)
    assert len(jparsed["entries"]) == 1


def test_http_api_loopback_and_endpoints(tmp_path: Path) -> None:
    proc, demo = _seed_processed_fixture(tmp_path)
    jpath = tmp_path / "api_journal.jsonl"

    with pytest.raises(ValueError, match="non-loopback"):
        create_api_server(host="0.0.0.0", port=0, processed_dir=proc, demo_dir=demo)

    server = create_api_server(
        host="127.0.0.1", port=0, processed_dir=proc, demo_dir=demo, journal_path=jpath
    )
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{port}"
        with urlopen(f"{base}/health", timeout=5) as resp:
            assert resp.status == 200
            assert json.loads(resp.read())["status"] == "ok"

        with urlopen(f"{base}/api/v1/capabilities", timeout=5) as resp:
            assert json.loads(resp.read())["schema"] == "outgetter.capabilities/v1"

        with urlopen(f"{base}/api/v1/brief?season=2025&mode=talent_neutral", timeout=5) as resp:
            assert json.loads(resp.read())["schema"] == "outgetter.summary/v1"

        req = Request(
            f"{base}/api/v1/simulate",
            data=json.dumps({"season": 2025, "n_seasons": 12, "notes": "http test"}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(req, timeout=10) as resp:
            assert resp.status == 200
            assert json.loads(resp.read())["schema"] == "outgetter.simulation/v1"

        with urlopen(f"{base}/api/v1/journal?limit=5", timeout=5) as resp:
            jdata = json.loads(resp.read())
            assert len(jdata["entries"]) == 1
            assert jdata["entries"][0]["actor"] == "ai_http_api"

        bad_req = Request(
            f"{base}/api/v1/simulate",
            data=json.dumps({"season": 2025, "n_seasons": 5000}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(HTTPError) as exc_info:
            urlopen(bad_req, timeout=5)
        assert exc_info.value.code == 400

        big_req = Request(
            f"{base}/api/v1/simulate",
            data=b"x" * 70_000,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(HTTPError) as big_exc:
            urlopen(big_req, timeout=5)
        assert big_exc.value.code == 413

        with pytest.raises(HTTPError) as nf_exc:
            urlopen(f"{base}/api/v1/missing", timeout=5)
        assert nf_exc.value.code == 404

        with urlopen(f"{base}/openapi.json", timeout=5) as resp:
            spec = json.loads(resp.read())
            assert spec["openapi"] == "3.1.0"
            assert "/api/v1/review" in spec["paths"]

        with urlopen(f"{base}/api/v1/review?season=2025", timeout=5) as resp:
            rev = json.loads(resp.read())
            assert rev["schema"] == "outgetter.review/v1"
            assert rev["verdict"] in (
                "SUPPORTED",
                "SUPPORTED_CONDITIONALLY",
                "INCONCLUSIVE",
                "FALSIFIED",
            )

        with urlopen(f"{base}/api/v1/teams?season=2025", timeout=5) as resp:
            tms = json.loads(resp.read())
            assert tms["schema"] == "outgetter.teams/v1"
            assert len(tms["teams"]) == 30

        note_req = Request(
            f"{base}/api/v1/journal",
            data=json.dumps(
                {
                    "actor": "test-reviewer",
                    "verdict": "APPROVE_WITH_CAVEATS",
                    "summary": "Evidence checks behave as documented.",
                    "caveats_noted": ["Synthetic test data"],
                }
            ).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(note_req, timeout=5) as resp:
            assert resp.status == 201
            written = json.loads(resp.read())
            assert written["schema"] == "outgetter.journal_write/v1"
            assert written["entry"]["event_type"] == "ai_opinion"

        bad_note_req = Request(
            f"{base}/api/v1/journal",
            data=json.dumps({"actor": "x", "verdict": "INVALID", "summary": "bad"}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(HTTPError) as bn_exc:
            urlopen(bad_note_req, timeout=5)
        assert bn_exc.value.code == 400
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_opinion_review_teams_and_team_simulation(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    proc, demo = _seed_processed_fixture(tmp_path)
    jpath = tmp_path / "op_journal.jsonl"
    # Give 13+ rows to Detroit Tigers (team_id=116) for same-roster replay.
    club_rows = _synthetic_pool().head(14).copy()
    club_rows["team_id"] = 116
    club_rows["appearances"] = 30
    club_rows["salary_source"] = "spotrac_public"
    club_rows.to_parquet(proc / "pitcher_enriched_2025.parquet", index=False)

    entry, _ = append_ai_opinion(
        actor="claude",
        verdict="SUPPORT_HYPOTHESIS",
        summary="Consistent gain in unit fixture.",
        caveats_noted=["small synthetic pool"],
        recommended_next_experiment="Test 2025 DET live replay",
        path=jpath,
    )
    assert entry.event_type == "ai_opinion"
    with pytest.raises(ValueError, match="invalid verdict"):
        append_ai_opinion("a", "NOPE", "bad", path=jpath)

    rev = build_evidence_review(season=2025, processed_dir=proc, demo_dir=demo)
    assert rev["schema"] == "outgetter.review/v1"
    assert len(rev["checks"]) == 5  # type: ignore[arg-type]

    tms = build_teams_payload(season=2025, processed_dir=proc, demo_dir=demo)
    assert len(tms["teams"]) == 30  # type: ignore[arg-type]

    tm_res = run_team_simulation(
        {"team": "DET", "season": 2025, "n_seasons": 12, "notes": "det test"},
        processed_dir=proc,
        journal_path=jpath,
    )
    assert tm_res["schema"] == "outgetter.team_simulation/v1"
    assert tm_res["team"]["team_abbr"] == "DET"  # type: ignore[index]

    assert build_openapi_spec()["openapi"] == "3.1.0"
    assert ai_main(["review", "--processed-dir", str(proc), "--demo-dir", str(demo), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["schema"] == "outgetter.review/v1"
    assert ai_main(["teams", "--processed-dir", str(proc), "--demo-dir", str(demo), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["schema"] == "outgetter.teams/v1"
    assert (
        ai_main(
            [
                "team",
                "--team",
                "DET",
                "--n-seasons",
                "12",
                "--processed-dir",
                str(proc),
                "--journal-path",
                str(jpath),
                "--json",
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["schema"] == "outgetter.team_simulation/v1"
    assert (
        ai_main(
            [
                "note",
                "--actor",
                "cli-agent",
                "--verdict",
                "NEEDS_MORE_DATA",
                "--summary",
                "Checking CLI note.",
                "--journal-path",
                str(jpath),
                "--json",
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["schema"] == "outgetter.journal_write/v1"
