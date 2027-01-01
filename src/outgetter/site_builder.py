"""Static GitHub Pages site builder and public read-only AI JSON endpoint exporter.

Compiles the compact committed ``data/demo/`` artifacts into a mobile-first,
shareable static web app (with an in-browser paired Monte Carlo mini-simulator)
plus static HTTPS JSON files (``/api/v1/*.json`` and ``/openapi.json``) that
AI agents can fetch directly without installing Python.
"""

from __future__ import annotations

import argparse
import json
import math
import shutil
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from outgetter.ai_interface import (
    DEFAULT_DEMO_DIR,
    VERSION,
    build_capabilities_payload,
    build_evidence_review,
    build_summary_brief,
    build_teams_payload,
)
from outgetter.api import build_openapi_spec
from outgetter.glossary import CHART_EXPLAINERS, COLUMN_TOOLTIPS, GLOSSARY

DEFAULT_SITE_URL = "https://howlcipher.github.io/outgetter/"
REPO_URL = "https://github.com/howlcipher/outgetter"
WEB_ASSETS_DIR = Path(__file__).resolve().parent / "web"


def _sanitize_value(value: Any) -> Any:
    """Convert numpy/pandas scalars and non-finite floats into strict JSON values."""
    if isinstance(value, dict):
        return {str(k): _sanitize_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_sanitize_value(v) for v in value]
    if isinstance(value, bool):
        return value
    if isinstance(value, (int,)):
        return int(value)
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return None
        return round(value, 4)
    if hasattr(value, "item"):
        return _sanitize_value(value.item())
    if value is None or isinstance(value, str):
        return value
    return str(value)


def _read_parquet_records(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    df = pd.read_parquet(path)
    return [_sanitize_value(rec) for rec in df.to_dict(orient="records")]


def _write_json(path: Path, payload: object, compact: bool = True) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    clean = _sanitize_value(payload)
    if compact:
        text = json.dumps(clean, separators=(",", ":"), sort_keys=True, allow_nan=False)
    else:
        text = json.dumps(clean, indent=2, sort_keys=True, allow_nan=False) + "\n"
    path.write_text(text, encoding="utf-8")
    return path.stat().st_size


def _build_memo_markdown(
    tn_brief: dict[str, object],
    emp_brief: dict[str, object],
    review: dict[str, object],
    teams_payload: dict[str, object],
) -> str:
    lines = [
        "# outgetter Front-Office Memo (2022-2026)",
        "",
        f"**Version:** {VERSION} | **Verdict:** `{review.get('verdict', 'UNKNOWN')}` "
        f"| **Demo:** {DEFAULT_SITE_URL}",
        "",
        "## Talent-Neutral Strategy Comparison (5-Year Mean)",
        "",
        "| Strategy | Payroll ($M) | FIP | RA | Pythag W | p10-p90 | AAA IP | IL Days | TTO3+ % |",
        "| --- | ---: | ---: | ---: | ---: | :---: | ---: | ---: | ---: |",
    ]
    labels = {
        "control": "Control (5 SP + 8 RP)",
        "treatment_a": "Treatment A (13 Out-Getters)",
        "treatment_b": "Treatment B (Hybrid)",
    }
    tn_strats = tn_brief.get("strategies", {})
    if isinstance(tn_strats, dict):
        for code in ("control", "treatment_a", "treatment_b"):
            row = tn_strats.get(code)
            if not isinstance(row, dict):
                continue
            pay_m = float(row["payroll_usd_mean"]) / 1_000_000.0
            lines.append(
                f"| {labels[code]} | {pay_m:.2f} | {float(row['mean_fip']):.2f} "
                f"| {float(row['runs_allowed_mean']):.1f} | {float(row['pythag_wins_mean']):.2f} "
                f"| {float(row['pythag_wins_p10']):.1f}-{float(row['pythag_wins_p90']):.1f} "
                f"| {float(row['aaa_innings_mean']):.1f} | {float(row['il_days_mean']):.1f} "
                f"| {float(row['tto3_plus_pct']):.2f}% |"
            )

    lines.extend(["", "## Empirical Cohorts (Real MLB Talent Selection Bias)", ""])
    emp_strats = emp_brief.get("strategies", {})
    if isinstance(emp_strats, dict) and "control" in emp_strats and "treatment_a" in emp_strats:
        ec = emp_strats["control"]
        ea = emp_strats["treatment_a"]
        if isinstance(ec, dict) and isinstance(ea, dict):
            lines.append(
                f"- Control averages **{float(ec['pythag_wins_mean']):.2f} W** "
                f"(FIP {float(ec['mean_fip']):.2f}) vs. Treatment A "
                f"**{float(ea['pythag_wins_mean']):.2f} W** (FIP {float(ea['mean_fip']):.2f})."
            )

    rsum = teams_payload.get("replay_summary", {})
    if isinstance(rsum, dict) and rsum:
        lines.extend(
            [
                "",
                "## 2025 30-Team Same-Roster Replay",
                "",
                f"- **{rsum.get('teams_gaining_wins', 0)} / {rsum.get('teams_evaluated', 0)}** "
                f"MLB clubs gain wins (mean **{float(rsum.get('mean_win_delta', 0.0)):+.2f} W**).",
            ]
        )

    lines.extend(["", "## Automated Evidence Checks", ""])
    checks = review.get("checks", [])
    if isinstance(checks, list):
        for chk in checks:
            if isinstance(chk, dict):
                lines.append(f"- **{chk.get('status')}** `{chk.get('name')}`: {chk.get('detail')}")

    lines.extend(
        [
            "",
            "## Caveats",
            "",
            "- Pythagorean wins hold offense constant at league average.",
            "- Public Spotrac contract AAVs cover most arms; remaining pitchers use a "
            "labeled deterministic market-model proxy.",
        ]
    )
    return "\n".join(lines) + "\n"


def build_site_bundle(
    data_dir: Path = DEFAULT_DEMO_DIR,
    base_url: str = DEFAULT_SITE_URL,
) -> dict[str, object]:
    """Assemble the compact JSON payload powering the static interactive web app."""
    if not (data_dir / "sim_summary_all_seasons.parquet").is_file():
        raise FileNotFoundError(f"missing sim_summary_all_seasons.parquet in {data_dir}")

    cal_path = data_dir / "empirical_calibration_2025.json"
    empirical_cal = json.loads(cal_path.read_text(encoding="utf-8")) if cal_path.is_file() else {}
    tn_brief = build_summary_brief(
        season="all", mode="talent_neutral", data_dir=data_dir, demo_dir=data_dir
    )
    emp_brief = build_summary_brief(
        season="all", mode="empirical_cohorts", data_dir=data_dir, demo_dir=data_dir
    )
    review = build_evidence_review(season="all", data_dir=data_dir, demo_dir=data_dir)
    teams_payload = build_teams_payload(season=2025, data_dir=data_dir, demo_dir=data_dir)

    outcomes_raw = _read_parquet_records(data_dir / "sim_outcomes_sample.parquet")
    outcomes_slim = [
        {
            "strategy": r["strategy"],
            "is_talent_neutral": r["is_talent_neutral"],
            "pythagorean_wins": round(float(r["pythagorean_wins"]), 2),
        }
        for r in outcomes_raw
    ]
    trace_raw = _read_parquet_records(data_dir / "sim_daily_trace_2025.parquet")
    trace_slim = [
        {
            "game_num": r["game_num"],
            "strategy": r["strategy"],
            "cumulative_aaa_innings": r["cumulative_aaa_innings"],
        }
        for r in trace_raw
    ]

    raw_bundle: dict[str, object] = {
        "schema": "outgetter.site_bundle/v1",
        "meta": {
            "version": VERSION,
            "site_url": base_url.rstrip("/") + "/",
            "repo_url": REPO_URL,
            "generated_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
            "data_source": "demo",
        },
        "summaries": _read_parquet_records(data_dir / "sim_summary_all_seasons.parquet"),
        "outcomes_sample": outcomes_slim,
        "daily_trace": trace_slim,
        "sensitivity": _read_parquet_records(data_dir / "sim_sensitivity_2025.parquet"),
        "payroll_elasticity": _read_parquet_records(data_dir / "payroll_elasticity_2025.parquet"),
        "team_replay": _read_parquet_records(data_dir / "team_replay_2025.parquet"),
        "calibration_audit": _read_parquet_records(
            data_dir / "calibration_audit_all_seasons.parquet"
        ),
        "roster_bootstrap": _read_parquet_records(data_dir / "roster_bootstrap_2025.parquet"),
        "il_compare": _read_parquet_records(data_dir / "il_rates_compare_2025.parquet"),
        "salary_coverage": _read_parquet_records(data_dir / "salary_coverage_all_seasons.parquet"),
        "empirical_calibration": empirical_cal,
        "brief_talent_neutral": tn_brief,
        "brief_empirical": emp_brief,
        "review": review,
        "teams": teams_payload,
        "glossary": GLOSSARY,
        "column_tooltips": COLUMN_TOOLTIPS,
        "chart_explainers": CHART_EXPLAINERS,
    }
    return _sanitize_value(raw_bundle)


def build_static_site(
    output_dir: Path = Path("site"),
    data_dir: Path = DEFAULT_DEMO_DIR,
    base_url: str = DEFAULT_SITE_URL,
) -> dict[str, object]:
    """Generate the complete static GitHub Pages site and public JSON endpoints."""
    norm_url = base_url.rstrip("/") + "/"
    if output_dir.exists():
        shutil.rmtree(output_dir)
    assets_dir = output_dir / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)

    shutil.copy2(WEB_ASSETS_DIR / "index.html", output_dir / "index.html")
    for name in ("styles.css", "app.js", "social-card.svg"):
        shutil.copy2(WEB_ASSETS_DIR / name, assets_dir / name)
    (output_dir / ".nojekyll").write_text("", encoding="utf-8")

    bundle = build_site_bundle(data_dir=data_dir, base_url=norm_url)
    bundle_bytes = _write_json(output_dir / "data/site_bundle.json", bundle, compact=True)

    caps = build_capabilities_payload(data_dir=data_dir, demo_dir=data_dir)
    caps["public_static_endpoints"] = {
        "site": norm_url,
        "capabilities": f"{norm_url}api/v1/capabilities.json",
        "brief_talent_neutral": f"{norm_url}api/v1/brief.json",
        "brief_empirical": f"{norm_url}api/v1/brief-empirical.json",
        "review": f"{norm_url}api/v1/review.json",
        "teams": f"{norm_url}api/v1/teams.json",
        "openapi": f"{norm_url}openapi.json",
        "executive_memo": f"{norm_url}downloads/outgetter_executive_memo.md",
        "season_report": f"{norm_url}downloads/outgetter_2025_season_report.pdf",
        "season_report_evidence": f"{norm_url}downloads/outgetter_2025_season_evidence.json",
        "sim_vs_reality_report": (
            f"{norm_url}downloads/outgetter_sim_vs_reality_2022_2026_report.pdf"
        ),
        "sim_vs_reality_evidence": (
            f"{norm_url}downloads/outgetter_sim_vs_reality_2022_2026_evidence.json"
        ),
    }

    openapi_spec = build_openapi_spec()
    openapi_spec["servers"] = [
        {"url": norm_url, "description": "Public read-only GitHub Pages static JSON"},
        {"url": "http://127.0.0.1:8765", "description": "Local interactive outgetter-api server"},
    ]

    _write_json(output_dir / "api/v1/capabilities.json", caps, compact=False)
    _write_json(output_dir / "api/v1/brief.json", bundle["brief_talent_neutral"], compact=False)
    _write_json(
        output_dir / "api/v1/brief-empirical.json", bundle["brief_empirical"], compact=False
    )
    _write_json(output_dir / "api/v1/review.json", bundle["review"], compact=False)
    _write_json(output_dir / "api/v1/teams.json", bundle["teams"], compact=False)
    _write_json(output_dir / "openapi.json", openapi_spec, compact=False)

    memo_md = _build_memo_markdown(
        bundle["brief_talent_neutral"],  # type: ignore[arg-type]
        bundle["brief_empirical"],  # type: ignore[arg-type]
        bundle["review"],  # type: ignore[arg-type]
        bundle["teams"],  # type: ignore[arg-type]
    )
    memo_path = output_dir / "downloads/outgetter_executive_memo.md"
    memo_path.parent.mkdir(parents=True, exist_ok=True)
    memo_path.write_text(memo_md, encoding="utf-8")
    shutil.copy2(
        WEB_ASSETS_DIR / "outgetter_2025_season_report.pdf",
        memo_path.parent / "outgetter_2025_season_report.pdf",
    )
    shutil.copy2(
        WEB_ASSETS_DIR / "outgetter_2025_season_evidence.json",
        memo_path.parent / "outgetter_2025_season_evidence.json",
    )
    shutil.copy2(
        WEB_ASSETS_DIR / "outgetter_sim_vs_reality_2022_2026_report.pdf",
        memo_path.parent / "outgetter_sim_vs_reality_2022_2026_report.pdf",
    )
    shutil.copy2(
        WEB_ASSETS_DIR / "outgetter_sim_vs_reality_2022_2026_evidence.json",
        memo_path.parent / "outgetter_sim_vs_reality_2022_2026_evidence.json",
    )

    files = [p for p in output_dir.rglob("*") if p.is_file()]
    total_bytes = sum(p.stat().st_size for p in files)
    return {
        "output_dir": str(output_dir),
        "base_url": norm_url,
        "files_written": len(files),
        "bundle_bytes": bundle_bytes,
        "total_bytes": total_bytes,
    }


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for ``outgetter-site``."""
    parser = argparse.ArgumentParser(
        prog="outgetter-site",
        description="Build the shareable mobile-first GitHub Pages demo site for outgetter.",
    )
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DEMO_DIR)
    parser.add_argument("--output-dir", type=Path, default=Path("site"))
    parser.add_argument("--base-url", default=DEFAULT_SITE_URL)
    args = parser.parse_args(argv)
    summary = build_static_site(
        output_dir=args.output_dir,
        data_dir=args.data_dir,
        base_url=args.base_url,
    )
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
