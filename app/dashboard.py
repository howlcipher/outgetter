"""Interactive Streamlit dashboard for the outgetter MLB pitching-staff simulator.

Runs completely offline against cached Parquet artifacts in ``data/processed/``
and automatically falls back to the compact committed ``data/demo/`` snapshot
so fresh clones and Streamlit Community Cloud launch immediately. Includes
plain-English explainers, widget/column tooltips, payroll elasticity, a
30-team MLB same-roster explorer, an automated evidence scorecard, a Baseball
Glossary, and separated AI analyst opinion vs. simulation run logs.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from outgetter.ai_interface import (
    build_evidence_review,
    build_summary_brief,
    build_teams_payload,
)
from outgetter.cohorts import (
    build_equal_payroll_staffs,
    build_talent_neutral_suite,
    estimate_league_median_pitching_payroll,
)
from outgetter.data.statcast_calibration import load_calibration
from outgetter.glossary import (
    CHART_EXPLAINERS,
    COLUMN_TOOLTIPS,
    GLOSSARY,
    WIDGET_TOOLTIPS,
)
from outgetter.journal import read_journal_entries
from outgetter.sim.engine import (
    DEFAULT_TTO_MULTIPLIERS,
    SimulationConfig,
    compute_paired_comparison,
    extract_team_schedule_dates,
    load_season_inputs,
    outcomes_dataframe,
    simulate_suite,
    summarize_dataframe,
)
from outgetter.teams import build_team_staff_suite, list_mlb_teams

STRATEGY_LABELS = {
    "control": "Control (5 SP + 8 RP)",
    "treatment_a": "Treatment A (13 Out-Getters)",
    "treatment_b": "Treatment B (Hybrid)",
}

PROCESSED_DIR = Path("data/processed")
DEMO_DIR = Path("data/demo")


def resolve_data_dir(
    processed_dir: Path = PROCESSED_DIR,
    demo_dir: Path = DEMO_DIR,
) -> tuple[Path, bool]:
    """Return ``(data_dir, is_demo)`` preferring full local cache over committed demo."""
    if (processed_dir / "sim_summary_all_seasons.parquet").is_file():
        return processed_dir, False
    if (demo_dir / "sim_summary_all_seasons.parquet").is_file():
        return demo_dir, True
    return processed_dir, False


def label_strategy(code: str) -> str:
    """Return human-readable label for a simulation strategy code."""
    return STRATEGY_LABELS.get(code, code)


def build_comparison_table(summary_df: pd.DataFrame) -> pd.DataFrame:
    """Aggregate selected simulation summary rows into a front-office table."""
    if summary_df.empty:
        return pd.DataFrame()
    grouped = summary_df.groupby("strategy", as_index=False).agg(
        payroll_m=("actual_payroll_usd", lambda s: float(s.mean()) / 1_000_000.0),
        mean_fip=("mean_fip", "mean"),
        runs_allowed=("runs_allowed_mean", "mean"),
        pythag_wins=("pythag_wins_mean", "mean"),
        wins_p10=("pythag_wins_p10", "mean"),
        wins_p50=("pythag_wins_p50", "mean"),
        wins_p90=("pythag_wins_p90", "mean"),
        il_days=("il_days_mean", "mean"),
        aaa_ip=("aaa_innings_mean", "mean"),
        hl_ra9=("hl_ra9_7_9", "mean"),
        live_ss=("live_side_sessions_mean", "mean"),
        tto3_pct=("tto3_plus_pct", "mean"),
        extra_inns=("extra_innings_mean", "mean")
        if "extra_innings_mean" in summary_df.columns
        else ("runs_allowed_mean", lambda _s: 0.0),
    )
    grouped["Strategy"] = grouped["strategy"].map(label_strategy)
    cols = {
        "Strategy": "Strategy",
        "payroll_m": "Payroll ($M)",
        "mean_fip": "Staff FIP",
        "runs_allowed": "Runs Allowed",
        "pythag_wins": "Pythag Wins",
        "wins_p10": "Wins p10",
        "wins_p50": "Wins p50",
        "wins_p90": "Wins p90",
        "il_days": "IL Days",
        "aaa_ip": "AAA IP",
        "hl_ra9": "HL 7-9 RA/9",
        "live_ss": "Live Side-Sessions",
        "tto3_pct": "TTO3+ %",
        "extra_inns": "Extra Innings",
    }
    return grouped[list(cols.keys())].rename(columns=cols).round(2)


def build_table_column_config(table: pd.DataFrame) -> dict[str, Any]:
    """Attach plain-English hover tooltips to every table header."""
    cfg: dict[str, Any] = {}
    for col in table.columns:
        tip = COLUMN_TOOLTIPS.get(str(col), "")
        if col == "Strategy":
            cfg[col] = st.column_config.TextColumn(col, help=tip)
        else:
            cfg[col] = st.column_config.NumberColumn(col, help=tip)
    return cfg


def build_plain_english_takeaway(
    table: pd.DataFrame,
    mode_choice: str,
    season_choice: str,
    paired_stats: dict[str, dict[str, object]] | None = None,
) -> str:
    """Summarize the visible comparison in 2-3 clear sentences for any viewer."""
    if table.empty:
        return "No simulation results are available for the selected filter."
    ctrl = table[table["Strategy"] == label_strategy("control")]
    ta = table[table["Strategy"] == label_strategy("treatment_a")]
    if ctrl.empty or ta.empty:
        return "Select a scope containing both Control and Treatment A to see a direct takeaway."

    w_c = float(ctrl["Pythag Wins"].iloc[0])
    w_a = float(ta["Pythag Wins"].iloc[0])
    dw = w_a - w_c
    aaa_c = float(ctrl["AAA IP"].iloc[0])
    aaa_a = float(ta["AAA IP"].iloc[0])
    tto_c = float(ctrl["TTO3+ %"].iloc[0])
    tto_a = float(ta["TTO3+ %"].iloc[0])

    if dw >= 0:
        lead = (
            f"**Bottom line ({season_choice}, {mode_choice}):** The 13-arm Out-Getter pool "
            f"averages **{dw:+.2f} wins** ahead of the traditional 5-starter + 8-reliever staff "
            f"at the same payroll ({w_a:.1f} vs. {w_c:.1f} wins)."
        )
    else:
        lead = (
            f"**Bottom line ({season_choice}, {mode_choice}):** The traditional staff leads by "
            f"**{abs(dw):.2f} wins** ({w_c:.1f} vs. {w_a:.1f} wins) because real MLB starters "
            f"bring stronger baseline FIP than existing MLB swingmen — switch to "
            f"*Talent-Neutral Counterfactual* to isolate pure strategy."
        )

    mech = (
        f" The pool trims 3rd-time-through-the-order innings from **{tto_c:.1f}%** to "
        f"**{tto_a:.1f}%** and shifts emergency Triple-A innings from **{aaa_c:.0f}** to "
        f"**{aaa_a:.0f} IP**."
    )
    pa = paired_stats.get("treatment_a_vs_control") if paired_stats else None
    if pa:
        prob_pct = float(pa["prob_treatment_wins"]) * 100.0  # type: ignore[arg-type]
        lo = float(pa["win_delta_ci95_low"])  # type: ignore[arg-type]
        hi = float(pa["win_delta_ci95_high"])  # type: ignore[arg-type]
        ci_text = (
            f" Across **{pa['n_trials']}** paired trials, Treatment A beats Control in "
            f"**{prob_pct:.1f}%** of seasons (95% CI: **{lo:+.2f}** to **{hi:+.2f}** wins)."
        )
    else:
        ci_text = ""
    return lead + mech + ci_text


def make_win_distribution_figure(outcomes_df: pd.DataFrame, title: str) -> go.Figure:
    """Build a Plotly violin/box chart of simulated Pythagorean win distributions."""
    plot_df = outcomes_df.copy()
    plot_df["Strategy"] = plot_df["strategy"].map(label_strategy)
    fig = px.violin(
        plot_df,
        x="Strategy",
        y="pythagorean_wins",
        color="Strategy",
        box=True,
        points=False,
        title=title,
        labels={"pythagorean_wins": "Simulated Pythagorean Wins (162 Games)"},
    )
    fig.update_layout(showlegend=False, height=420)
    return fig


def make_season_trend_figure(summary_df: pd.DataFrame) -> go.Figure:
    """Build a multi-season Pythagorean wins trend chart across 2022–2026."""
    plot_df = summary_df.copy()
    plot_df["Strategy"] = plot_df["strategy"].map(label_strategy)
    fig = px.line(
        plot_df.sort_values("season"),
        x="season",
        y="pythag_wins_mean",
        color="Strategy",
        markers=True,
        title="Mean Pythagorean Wins by Season",
        labels={"season": "MLB Season", "pythag_wins_mean": "Mean Pythagorean Wins"},
    )
    fig.update_xaxes(dtick=1)
    fig.update_layout(height=360)
    return fig


def make_daily_trace_figure(trace_df: pd.DataFrame) -> go.Figure:
    """Build a 162-game roster-stress chart tracking cumulative emergency AAA innings."""
    plot_df = trace_df.copy()
    plot_df["Strategy"] = plot_df["strategy"].map(label_strategy)
    fig = px.line(
        plot_df.sort_values(["strategy", "game_num"]),
        x="game_num",
        y="cumulative_aaa_innings",
        color="Strategy",
        title="162-Game Emergency AAA Innings Accumulation (Representative Season)",
        labels={
            "game_num": "Game Number",
            "cumulative_aaa_innings": "Cumulative AAA Replacement IP",
        },
    )
    fig.update_layout(height=360)
    return fig


def make_payroll_elasticity_figure(elast_df: pd.DataFrame) -> go.Figure:
    """Build a payroll-tier chart comparing Treatment A minus Control win deltas."""
    plot_df = elast_df.copy()
    plot_df["Mode"] = plot_df["is_talent_neutral"].map(
        {True: "Talent-Neutral (Equal Skill)", False: "Empirical (Real MLB Talent)"}
    )
    plot_df["Tier (%)"] = (plot_df["payroll_multiplier"] * 100.0).round(0).astype(int)
    fig = px.line(
        plot_df.sort_values("Tier (%)"),
        x="Tier (%)",
        y="win_delta_a_vs_control",
        color="Mode",
        markers=True,
        title="Payroll Elasticity: Treatment A vs. Control Across Budgets (2025)",
        labels={
            "Tier (%)": "Payroll Tier (% of MLB Median)",
            "win_delta_a_vs_control": "Win Delta (Treatment A - Control)",
        },
    )
    fig.add_hline(y=0.0, line_dash="dash", line_color="gray")
    fig.update_layout(height=360)
    return fig


def make_team_replay_figure(team_df: pd.DataFrame) -> go.Figure:
    """Build a horizontal bar chart ranking all 30 MLB clubs in same-roster replay."""
    plot_df = team_df.sort_values("win_delta_a_vs_control", ascending=True).copy()
    plot_df["Direction"] = plot_df["win_delta_a_vs_control"].map(
        lambda v: "Out-Getter Gains" if float(v) >= 0 else "Traditional Leads"
    )
    fig = px.bar(
        plot_df,
        x="win_delta_a_vs_control",
        y="team_abbr",
        color="Direction",
        orientation="h",
        color_discrete_map={"Out-Getter Gains": "#1f77b4", "Traditional Leads": "#d62728"},
        hover_data=["team_name", "roster_payroll_m", "roster_mean_fip", "prob_a_beats_control"],
        title="2025 30-Team Same-Roster Replay (Treatment A - Control Wins)",
        labels={
            "win_delta_a_vs_control": "Win Delta (Same 13 Pitchers)",
            "team_abbr": "MLB Club",
        },
    )
    fig.add_vline(x=0.0, line_dash="dash", line_color="gray")
    fig.update_layout(height=680)
    return fig


def make_sensitivity_heatmap(
    sens_df: pd.DataFrame,
    grid_name: str,
    title: str,
    x_label: str,
    y_label: str,
) -> go.Figure:
    """Build a 2D heatmap of Treatment A minus Control Pythagorean wins."""
    sub = sens_df[sens_df["grid_name"] == grid_name].copy()
    pivot = sub.pivot(index="param_y", columns="param_x", values="win_delta_a_vs_control")
    fig = px.imshow(
        pivot,
        text_auto=".2f",
        aspect="auto",
        color_continuous_scale="RdBu",
        color_continuous_midpoint=0.0,
        title=title,
        labels={"x": x_label, "y": y_label, "color": "Win Delta (A - Ctrl)"},
    )
    fig.update_yaxes(autorange="reversed")
    fig.update_layout(height=360)
    return fig


def build_executive_memo(
    table: pd.DataFrame,
    season_choice: str,
    mode_choice: str,
    sens_df: pd.DataFrame | None = None,
) -> str:
    """Render a concise Markdown front-office executive memo from visible results."""
    lines = [
        "# outgetter Front-Office Memo",
        "",
        f"**Scope:** {season_choice} | **Mode:** {mode_choice}",
        "",
        "## Strategy Comparison",
        "",
    ]
    if not table.empty:
        headers = list(table.columns)
        lines.append("| " + " | ".join(str(h) for h in headers) + " |")
        lines.append("| " + " | ".join("---" for _ in headers) + " |")
        for _, row in table.iterrows():
            lines.append("| " + " | ".join(str(row[h]) for h in headers) + " |")
    else:
        lines.append("No simulation rows available.")

    if sens_df is not None and not sens_df.empty:
        bt = sens_df[sens_df["grid_name"] == "budget_vs_tto"]
        if not bt.empty:
            min_d = float(bt["win_delta_a_vs_control"].min())
            max_d = float(bt["win_delta_a_vs_control"].max())
            lines.extend(
                [
                    "",
                    "## Falsification Sweep Summary",
                    "",
                    f"- Across the 5-day pitch budget vs. TTO3+ grid, Treatment A minus Control "
                    f"spans **{min_d:+.2f}** to **{max_d:+.2f}** Pythagorean wins.",
                ]
            )
    lines.extend(
        [
            "",
            "## Caveats",
            "",
            "- Pythagorean wins hold run scoring constant to isolate pitching variance.",
            "- Public Spotrac contract data and empirical Statcast windows carry explicit "
            "provenance columns in the processed Parquet artifacts.",
        ]
    )
    return "\n".join(lines) + "\n"


def _load_summary_and_outcomes(data_dir: Path, is_demo: bool) -> tuple[pd.DataFrame, pd.DataFrame]:
    summary_path = data_dir / "sim_summary_all_seasons.parquet"
    if not summary_path.is_file():
        return pd.DataFrame(), pd.DataFrame()
    summary_df = pd.read_parquet(summary_path)
    if is_demo:
        sample_path = data_dir / "sim_outcomes_sample.parquet"
        return summary_df, pd.read_parquet(sample_path) if sample_path.is_file() else pd.DataFrame()
    con = duckdb.connect()
    outcome_files = sorted(data_dir.glob("sim_outcomes_*.parquet"))
    if not outcome_files:
        return summary_df, pd.DataFrame()
    paths_sql = ", ".join(f"'{p.as_posix()}'" for p in outcome_files)
    outcomes_df = con.execute(f"SELECT * FROM read_parquet([{paths_sql}])").df()
    return summary_df, outcomes_df


def _parquet_audit_table(data_dir: Path) -> pd.DataFrame:
    con = duckdb.connect()
    rows: list[dict[str, object]] = []
    for path in sorted(data_dir.glob("*.parquet")):
        row = con.execute("SELECT COUNT(*) FROM read_parquet(?)", [str(path)]).fetchone()
        count = int(row[0]) if row is not None else 0
        rows.append(
            {
                "artifact": path.name,
                "rows": count,
                "size_kb": round(path.stat().st_size / 1024.0, 1),
            }
        )
    return pd.DataFrame(rows)


def _render_start_here_expander() -> None:
    with st.expander("New to Baseball Analytics? Start Here", expanded=False):
        st.markdown(
            """
This simulator asks one question: **For the exact same pitching payroll, is it better to use a
traditional 5-starter rotation + 8 relievers, or 13 flexible multi-inning pitchers?**

- **Control (5 SP + 8 RP):** Classic MLB setup. Five starters throw 5-6 innings every 5th day;
  eight specialists cover 1 inning at a time.
- **Treatment A (13 Out-Getters):** Every pitcher can work 1-4 innings on a rolling 5-day pitch
  budget. Rested arms also throw **short 15-22 pitch live game outings ("live side-sessions")**
  in place of unpaid practice bullpen throws.
- **Treatment B (Hybrid):** 11 flexible Out-Getters plus 2 dedicated late-inning closers.
- **Talent-Neutral vs. Empirical:** In real MLB, elite arms become starters and weaker arms
  become swingmen. *Talent-Neutral* gives all three staffs the same skill and base injury risk
  to test pure strategy; *Empirical* uses real MLB players' actual historical numbers.
- **30-Team Explorer:** Replays every real MLB club's own top-13 pitchers so zero player swaps
  are needed to compare deployment choices.

Hover over any **`?`** icon or table header below for a plain-English explanation.
            """
        )


def _render_ai_connect_expander() -> None:
    with st.expander("Connect an AI Agent (CLI, OpenAPI & Local API)", expanded=False):
        st.markdown(
            """
Any AI coding agent (Claude Code, Codex, Antigravity, OpenCode, Gemini CLI, or a local model)
can inspect results, run deterministic evidence checks, simulate any of the 30 MLB teams, and
log its opinion directly into the journal. See `AGENTS.md` and `docs/AI_ADOPTION.md`.

```bash
# Discover capabilities, OpenAPI schema, and glossary
outgetter-ai describe --json
outgetter-ai review --season all --json
outgetter-ai teams --season 2025 --json

# Simulate one real MLB club (same 13 pitchers, same payroll)
outgetter-ai team --team DET --season 2025 --n-seasons 150 --json

# Log a structured AI analyst opinion into logs/run_journal.jsonl
outgetter-ai note --actor my-agent --verdict APPROVE_WITH_CAVEATS --summary "..." --json

# Start the loopback-only HTTP API (OpenAPI 3.1, team replay, journal write)
outgetter-api --host 127.0.0.1 --port 8765
```
            """
        )


def main() -> None:
    st.set_page_config(page_title="outgetter MLB Pitching-Staff Simulator", layout="wide")
    data_dir, is_demo = resolve_data_dir()
    st.title("outgetter — MLB Pitching-Staff Simulation Engine")
    st.caption(
        "Comparing a 13-arm positionless out-getter pool (with live side-sessions) "
        "against a traditional 5-starter + 8-reliever staff at equal payroll."
    )
    _render_start_here_expander()

    if is_demo:
        st.info(
            "Loaded compact committed demo snapshot (`data/demo/`). Run "
            "`outgetter-sim --lag-seed-season 2021 --seasons 2022 2023 2024 2025 2026` locally "
            "for full trial archives and live sandbox/team reruns."
        )

    summary_df, outcomes_df = _load_summary_and_outcomes(data_dir, is_demo)
    if summary_df.empty:
        st.warning(
            "No cached simulations found in `data/processed/` or `data/demo/`. "
            "Run `outgetter-sim --seasons 2022 2023 2024 2025 2026` first."
        )
        return

    seasons = sorted(int(s) for s in summary_df["season"].unique())
    trace_path = data_dir / "sim_daily_trace_2025.parquet"
    trace_df = pd.read_parquet(trace_path) if trace_path.is_file() else pd.DataFrame()
    sens_path = data_dir / "sim_sensitivity_2025.parquet"
    sens_df = pd.read_parquet(sens_path) if sens_path.is_file() else pd.DataFrame()
    elast_path = data_dir / "payroll_elasticity_2025.parquet"
    elast_df = pd.read_parquet(elast_path) if elast_path.is_file() else pd.DataFrame()
    teams_payload = build_teams_payload(season=2025, data_dir=data_dir)
    replay_rows = teams_payload.get("replay_rows", [])
    replay_df = (
        pd.DataFrame(replay_rows)
        if isinstance(replay_rows, list) and replay_rows
        else pd.DataFrame()
    )

    tab_exec, tab_sandbox, tab_teams, tab_method = st.tabs(
        [
            "Executive Brief",
            "Interactive What-If Sandbox",
            "30-Team MLB Explorer",
            "Methodology, Audit & AI Opinions",
        ]
    )

    with tab_exec:
        col_a, col_b = st.columns([1, 1])
        season_choice = col_a.selectbox(
            "Season Scope",
            options=["All Cached Seasons"] + [str(s) for s in seasons],
            index=0,
            help=WIDGET_TOOLTIPS["season_scope"],
        )
        mode_choice = col_b.radio(
            "Comparison Mode",
            options=["Talent-Neutral Counterfactual", "Empirical Cohorts"],
            horizontal=True,
            help=WIDGET_TOOLTIPS["comparison_mode"],
        )
        is_tn = mode_choice == "Talent-Neutral Counterfactual"
        mode_code = "talent_neutral" if is_tn else "empirical_cohorts"
        season_arg: int | str = (
            "all" if season_choice == "All Cached Seasons" else int(season_choice)
        )

        filt_sum = summary_df[summary_df["is_talent_neutral"] == is_tn].copy()
        filt_out = (
            outcomes_df[outcomes_df["is_talent_neutral"] == is_tn].copy()
            if not outcomes_df.empty
            else pd.DataFrame()
        )
        if season_choice != "All Cached Seasons":
            yr = int(season_choice)
            filt_sum = filt_sum[filt_sum["season"] == yr]
            if not filt_out.empty and "season" in filt_out.columns:
                filt_out = filt_out[filt_out["season"] == yr]

        table = build_comparison_table(filt_sum)
        brief_payload: dict[str, object] = {}
        try:
            brief_payload = build_summary_brief(
                season=season_arg, mode=mode_code, data_dir=data_dir
            )
        except Exception:
            brief_payload = {}

        paired_stats = brief_payload.get("paired_comparisons")
        paired_map = paired_stats if isinstance(paired_stats, dict) else None

        st.subheader("Front-Office Strategy Comparison")
        if not table.empty:
            st.success(build_plain_english_takeaway(table, mode_choice, season_choice, paired_map))
            ctrl_row = table[table["Strategy"] == label_strategy("control")]
            ta_row = table[table["Strategy"] == label_strategy("treatment_a")]
            tb_row = table[table["Strategy"] == label_strategy("treatment_b")]
            m1, m2, m3, m4 = st.columns(4)
            if not ctrl_row.empty and not ta_row.empty:
                delta_w = float(ta_row["Pythag Wins"].iloc[0] - ctrl_row["Pythag Wins"].iloc[0])
                delta_il = float(ta_row["IL Days"].iloc[0] - ctrl_row["IL Days"].iloc[0])
                delta_tto = float(ta_row["TTO3+ %"].iloc[0] - ctrl_row["TTO3+ %"].iloc[0])
                m1.metric(
                    "Treatment A vs Control (Wins)",
                    f"{ta_row['Pythag Wins'].iloc[0]:.1f}",
                    f"{delta_w:+.1f} W",
                    help=WIDGET_TOOLTIPS["metric_win_delta"],
                )
                m2.metric(
                    "Treatment A vs Control (IL Days)",
                    f"{ta_row['IL Days'].iloc[0]:.1f}",
                    f"{delta_il:+.1f} d",
                    delta_color="inverse",
                    help=WIDGET_TOOLTIPS["metric_il_delta"],
                )
                m3.metric(
                    "TTO3+ Exposure Reduction",
                    f"{ta_row['TTO3+ %'].iloc[0]:.1f}%",
                    f"{delta_tto:+.1f} pp",
                    delta_color="inverse",
                    help=WIDGET_TOOLTIPS["metric_tto_delta"],
                )
            if not tb_row.empty:
                m4.metric(
                    "Treatment B Mean Wins",
                    f"{tb_row['Pythag Wins'].iloc[0]:.1f}",
                    f"p10-p90: {tb_row['Wins p10'].iloc[0]:.0f}-{tb_row['Wins p90'].iloc[0]:.0f}",
                    help=WIDGET_TOOLTIPS["metric_tb_wins"],
                )
            st.dataframe(
                table,
                width="stretch",
                hide_index=True,
                column_config=build_table_column_config(table),
            )
            dl1, dl2 = st.columns(2)
            dl1.download_button(
                "Download Front-Office Memo (.md)",
                data=build_executive_memo(table, season_choice, mode_choice, sens_df),
                file_name="outgetter_executive_memo.md",
                mime="text/markdown",
            )
            if brief_payload:
                dl2.download_button(
                    "Download AI-Readable Brief (.json)",
                    data=json.dumps(brief_payload, indent=2, sort_keys=True),
                    file_name="outgetter_ai_brief.json",
                    mime="application/json",
                )
            _render_ai_connect_expander()

        if not filt_out.empty:
            st.plotly_chart(
                make_win_distribution_figure(
                    filt_out,
                    f"Pythagorean Win Distribution — {mode_choice} ({season_choice})",
                ),
                width="stretch",
            )
            st.caption(CHART_EXPLAINERS["win_distribution"])

        if season_choice == "All Cached Seasons" and len(seasons) > 1:
            st.plotly_chart(make_season_trend_figure(filt_sum), width="stretch")
            st.caption(CHART_EXPLAINERS["season_trend"])

        if not trace_df.empty:
            st.plotly_chart(make_daily_trace_figure(trace_df), width="stretch")
            st.caption(CHART_EXPLAINERS["daily_trace"])

        if not elast_df.empty:
            st.plotly_chart(make_payroll_elasticity_figure(elast_df), width="stretch")
            st.caption(CHART_EXPLAINERS["payroll_elasticity"])

    with tab_sandbox:
        st.subheader("Falsification Sensitivity Heatmaps (Talent-Neutral 2025)")
        if not sens_df.empty:
            h1, h2 = st.columns(2)
            h1.plotly_chart(
                make_sensitivity_heatmap(
                    sens_df,
                    "budget_vs_tto",
                    "5-Day Budget vs. TTO3+ Penalty",
                    "5-Day Pitch Budget",
                    "TTO3+ Multiplier",
                ),
                width="stretch",
            )
            h1.caption(CHART_EXPLAINERS["heatmap_budget_tto"])
            h2.plotly_chart(
                make_sensitivity_heatmap(
                    sens_df,
                    "side_session_vs_stress",
                    "Live Side-Session Cap vs. High-Stress Threshold",
                    "Live Side-Session Cap (0 = Off)",
                    "High-Stress Inning Pitches",
                ),
                width="stretch",
            )
            h2.caption(CHART_EXPLAINERS["heatmap_ss_stress"])

        st.subheader("Live Policy Sandbox")
        if is_demo:
            st.info(
                "Interactive sandbox reruns require the local full cache generated by "
                "`outgetter-sim --seasons 2025` (or use `outgetter-ai simulate` locally)."
            )
        else:
            s_col1, s_col2, s_col3 = st.columns(3)
            sb_season = s_col1.selectbox(
                "Sandbox Season",
                options=seasons,
                index=len(seasons) - 1,
                help=WIDGET_TOOLTIPS["sandbox_season"],
            )
            budget_5d = s_col2.slider(
                "5-Day Pitch Budget",
                min_value=65,
                max_value=110,
                value=85,
                help=WIDGET_TOOLTIPS["budget_5d"],
            )
            budget_3d = s_col3.slider(
                "3-Day Pitch Budget",
                min_value=30,
                max_value=60,
                value=45,
                help=WIDGET_TOOLTIPS["budget_3d"],
            )

            s_col4, s_col5, s_col6 = st.columns(3)
            ss_thresh = s_col4.slider(
                "Live Side-Session Cap",
                min_value=0,
                max_value=26,
                value=22,
                help=WIDGET_TOOLTIPS["ss_cap"],
            )
            closer_cnt = s_col5.slider(
                "Hybrid Closers (Treatment B)",
                min_value=0,
                max_value=4,
                value=2,
                help=WIDGET_TOOLTIPS["closer_cnt"],
            )
            n_trials = s_col6.slider(
                "Simulated Seasons",
                min_value=100,
                max_value=250,
                value=150,
                step=25,
                help=WIDGET_TOOLTIPS["n_trials"],
            )

            opt1, opt2, opt3 = st.columns(3)
            payroll_tier = opt1.radio(
                "Payroll Tier",
                ["Low (75%)", "Median (100%)", "High (135%)"],
                index=1,
                horizontal=True,
                help=WIDGET_TOOLTIPS["payroll_tier"],
            )
            sb_tn = opt2.checkbox(
                "Talent-Neutral Counterfactual",
                value=True,
                help=WIDGET_TOOLTIPS["sb_tn"],
            )
            sb_platoon = opt3.checkbox(
                "L/R Platoon Matching",
                value=True,
                help=WIDGET_TOOLTIPS["sb_platoon"],
            )
            sb_extras = st.checkbox(
                "Extra Innings (Ghost Runner)",
                value=True,
                help=WIDGET_TOOLTIPS["sb_extras"],
            )

            if st.button("Run What-If Simulation", type="primary"):
                sched_df, enriched_df, il_rates_df = load_season_inputs(sb_season, data_dir)
                base_pay = estimate_league_median_pitching_payroll(enriched_df)
                mult = {"Low (75%)": 0.75, "Median (100%)": 1.0, "High (135%)": 1.35}[payroll_tier]
                suite = build_equal_payroll_staffs(
                    enriched_df,
                    season=sb_season,
                    target_payroll_usd=base_pay * mult,
                    hybrid_closer_count=closer_cnt,
                    seed=42 + sb_season,
                )
                if sb_tn:
                    suite = build_talent_neutral_suite(suite)
                cfg = SimulationConfig(
                    seed=777 + sb_season,
                    n_seasons=n_trials,
                    rolling_3day_max_pitches=min(budget_3d, budget_5d),
                    rolling_5day_max_pitches=budget_5d,
                    enable_live_side_sessions=ss_thresh > 0,
                    live_side_session_max_pitches=ss_thresh,
                    live_side_session_next_day_max_pitches=ss_thresh,
                    hybrid_closer_count=closer_cnt,
                    enable_platoon_matching=sb_platoon,
                    enable_extra_innings=sb_extras,
                )
                with st.spinner(f"Simulating {n_trials} paired seasons per strategy..."):
                    sb_outs, sb_sums = simulate_suite(
                        suite,
                        extract_team_schedule_dates(sched_df),
                        cfg,
                        il_rates_df=il_rates_df,
                    )
                sb_table = build_comparison_table(summarize_dataframe(sb_sums))
                ctrl_o = [o for o in sb_outs if o.strategy == "control"]
                ta_o = [o for o in sb_outs if o.strategy == "treatment_a"]
                sb_pair = compute_paired_comparison(ctrl_o, ta_o)
                st.success(
                    build_plain_english_takeaway(
                        sb_table,
                        "Talent-Neutral Counterfactual" if sb_tn else "Empirical Cohorts",
                        str(sb_season),
                        {
                            "treatment_a_vs_control": {
                                "n_trials": sb_pair.n_trials,
                                "prob_treatment_wins": sb_pair.prob_treatment_wins,
                                "win_delta_ci95_low": sb_pair.win_delta_ci95_low,
                                "win_delta_ci95_high": sb_pair.win_delta_ci95_high,
                            }
                        },
                    )
                )
                st.dataframe(
                    sb_table,
                    width="stretch",
                    hide_index=True,
                    column_config=build_table_column_config(sb_table),
                )
                st.plotly_chart(
                    make_win_distribution_figure(
                        outcomes_dataframe(sb_outs),
                        f"What-If Distribution ({sb_season}, {n_trials} paired seasons)",
                    ),
                    width="stretch",
                )
                st.caption(CHART_EXPLAINERS["win_distribution"])

    with tab_teams:
        st.subheader("30-Team MLB Same-Roster Replay (2025)")
        st.info(
            "**Zero player swaps, zero payroll difference.** Each bar below replays one real MLB "
            "team's own top-13 innings pitchers across its actual 162-game 2025 schedule, "
            "comparing traditional deployment vs. a flexible Out-Getter pool."
        )
        if not replay_df.empty:
            r_sum = teams_payload.get("replay_summary", {})
            if isinstance(r_sum, dict) and r_sum:
                c1, c2, c3 = st.columns(3)
                c1.metric(
                    "Clubs Gaining Wins",
                    f"{r_sum.get('teams_gaining_wins', 0)} / {r_sum.get('teams_evaluated', 0)}",
                )
                c2.metric(
                    "Mean Same-Roster ΔW", f"{float(r_sum.get('mean_win_delta', 0.0)):+.2f} W"
                )
                top_info = r_sum.get("max_gainer", {})
                if isinstance(top_info, dict) and top_info:
                    c3.metric(
                        "Biggest Gainer",
                        str(top_info.get("team_abbr", "")),
                        f"{float(top_info.get('win_delta', 0.0)):+.2f} W",
                    )
            st.plotly_chart(make_team_replay_figure(replay_df), width="stretch")
            st.caption(CHART_EXPLAINERS["team_replay"])
            st.dataframe(replay_df.round(3), width="stretch", hide_index=True)
        else:
            st.warning(
                "No pre-computed `team_replay_2025.parquet` found yet. Run `outgetter-sim` locally."
            )

        st.subheader("Single-Club Live Replay")
        if is_demo:
            st.info(
                "Live single-club replay requires local `data/processed/` caches "
                "(or use `outgetter-ai team --team DET --json` locally)."
            )
        else:
            all_teams = list_mlb_teams()
            labels = [f"{t['team_abbr']} — {t['team_name']}" for t in all_teams]
            id_by_label = {
                lbl: int(str(t["team_id"])) for lbl, t in zip(labels, all_teams, strict=True)
            }
            tc1, tc2 = st.columns([2, 1])
            chosen_lbl = tc1.selectbox(
                "MLB Club",
                options=labels,
                index=0,
                help=WIDGET_TOOLTIPS["team_select"],
            )
            tm_trials = tc2.slider(
                "Paired Seasons",
                min_value=50,
                max_value=250,
                value=100,
                step=25,
                help=WIDGET_TOOLTIPS["team_trials"],
            )
            if st.button("Simulate Selected Club", type="primary"):
                tid = id_by_label[chosen_lbl]
                sched_25, enr_25, il_25 = load_season_inputs(2025, data_dir)
                suite, meta = build_team_staff_suite(enr_25, team_id=tid, season=2025)
                tm_dates = extract_team_schedule_dates(sched_25, team_id=tid)
                cal_25 = load_calibration(data_dir / "empirical_calibration_2025.json", 2025)
                tm_cfg = SimulationConfig.from_calibration(
                    cal_25, seed=777 + tid, n_seasons=tm_trials
                )
                with st.spinner(f"Replaying {chosen_lbl} ({tm_trials} paired seasons)..."):
                    tm_outs, tm_sums = simulate_suite(suite, tm_dates, tm_cfg, il_rates_df=il_25)
                tm_table = build_comparison_table(summarize_dataframe(tm_sums))
                pair_a = compute_paired_comparison(
                    [o for o in tm_outs if o.strategy == "control"],
                    [o for o in tm_outs if o.strategy == "treatment_a"],
                )
                st.success(
                    build_plain_english_takeaway(
                        tm_table,
                        "Same-Roster Club Replay",
                        f"2025 {chosen_lbl}",
                        {"treatment_a_vs_control": asdict(pair_a)},
                    )
                )
                st.dataframe(
                    tm_table,
                    width="stretch",
                    hide_index=True,
                    column_config=build_table_column_config(tm_table),
                )
                roster_data = meta.get("roster", [])
                if isinstance(roster_data, list) and roster_data:
                    st.caption("Top-13 Pitchers Used (Identical Across All Three Strategies)")
                    st.dataframe(pd.DataFrame(roster_data), width="stretch", hide_index=True)

    with tab_method:
        st.subheader("Automated Evidence Review Scorecard")
        try:
            review = build_evidence_review(season="all", data_dir=data_dir)
            verdict = str(review["verdict"])
            if verdict in ("SUPPORTED", "SUPPORTED_CONDITIONALLY"):
                st.success(
                    f"**Overall Verdict: `{verdict}`** (`data_source: {review['data_source']}`)"
                )
            else:
                st.warning(
                    f"**Overall Verdict: `{verdict}`** (`data_source: {review['data_source']}`)"
                )
            checks = review.get("checks", [])
            if isinstance(checks, list) and checks:
                st.dataframe(pd.DataFrame(checks), width="stretch", hide_index=True)
            rc1, rc2 = st.columns(2)
            with rc1:
                st.markdown("**Supporting Evidence**")
                sup_items = review.get("supporting_evidence", [])
                if isinstance(sup_items, list):
                    for item in sup_items:
                        st.markdown(f"- {item}")
            with rc2:
                st.markdown("**Counter-Evidence & Risks**")
                risk_items = review.get("counter_evidence_and_risks", [])
                if isinstance(risk_items, list):
                    for item in risk_items:
                        st.markdown(f"- {item}")
        except Exception as exc:
            st.warning(f"Unable to compute automated evidence review: {exc}")

        st.subheader("Cohorts, TTO Math, Platoons, and Counterfactual Design")
        st.markdown(
            f"""
- **Cohort Classification:**
  - *Traditional Starter:* avg >= 4.5 IP/app and >= 15 GS
  - *1-Inning Reliever:* avg <= 1.3 IP/app
  - *Out-Getter / Swingman:* avg 1.8 to 4.2 IP/app
    (or >= 3 GS and >= 5 relief apps at >= 1.5 IP/app)
- **Times Through the Order (TTO) Default Multipliers:** `{DEFAULT_TTO_MULTIPLIERS}`
  (overridden by empirical stratified Statcast pitch calibration when cached).
- **Run Dispersion & Extra Innings:** Models inning scoring with an overdispersed Negative
  Binomial distribution (`var/mean = 2.25`, matching real MLB team game scoring variance)
  plus 10th-14th extra innings using MLB's RE24 automatic-runner multiplier (`2.15x`).
- **Replacement Depth:** Uses `replacement_fip = 4.65`, calibrated against observed 2022–2026
  MLB beyond-top-13 pitchers (`4.24–4.52` FIP).
- **Causal IL Hazard & Date Clamping:** Reconstructs non-overlapping stints clamped to the
  regular season and groups rates by prior-season (`t-1`) role (including 2021 lag seed for 2022).
- **Salaries & Provenance:** Precedence is `--salary-csv` > public Spotrac pitcher-only
  contracts (`spotrac_public`, Unicode-normalized) > labeled market proxy
  (`estimated_market_model`).
            """
        )

        audit_path = data_dir / "calibration_audit_all_seasons.parquet"
        if audit_path.is_file():
            st.subheader("MLB Realism Calibration Audit (2022–2026)")
            st.caption(
                "Compares simulated Control teams against real MLB regular-season team runs "
                "allowed, extra innings per 162 games, and innings pitched beyond the top 13 arms."
            )
            st.dataframe(pd.read_parquet(audit_path), width="stretch", hide_index=True)

        boot_path = data_dir / "roster_bootstrap_2025.parquet"
        if boot_path.is_file():
            st.subheader("Multi-Roster Bootstrap Robustness (2025)")
            st.caption(
                "Tests whether the Treatment A minus Control difference repeats across multiple "
                "random equal-payroll 13-man roster builds instead of one lucky draw."
            )
            st.dataframe(pd.read_parquet(boot_path), width="stretch", hide_index=True)

        cal = load_calibration(data_dir / "empirical_calibration_2025.json", 2025)
        st.subheader("Empirical Statcast Calibration (2025)")
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Source": cal.calibration_source,
                        "TTO Multipliers": str(cal.tto_multipliers),
                        "Same-Hand Mult": cal.platoon_same_hand_mult,
                        "Opp-Hand Mult": cal.platoon_opp_hand_mult,
                        "Inning Pitches Mean": cal.inning_pitches_mean,
                        "Inning Pitches Std": cal.inning_pitches_std,
                        "High-Stress Rate": cal.high_stress_inning_rate,
                        "Sample Pitches": cal.sample_pitches,
                        "Sample PA": cal.sample_pa,
                    }
                ]
            ),
            width="stretch",
            hide_index=True,
        )

        il_cmp_path = data_dir / "il_rates_compare_2025.parquet"
        if il_cmp_path.is_file():
            st.subheader("Same-Season vs. Prior-Season (t-1) Lagged IL Rates (2025)")
            st.dataframe(pd.read_parquet(il_cmp_path).round(2), width="stretch", hide_index=True)
        elif (data_dir / "il_rates_lagged_2025.parquet").is_file():
            st.subheader("Same-Season vs. Prior-Season (t-1) Lagged IL Rates (2025)")
            parts = [
                pd.read_parquet(p)
                for p in (
                    data_dir / "il_rates_2025.parquet",
                    data_dir / "il_rates_lagged_2025.parquet",
                )
                if p.is_file()
            ]
            st.dataframe(
                pd.concat(parts, ignore_index=True).round(2), width="stretch", hide_index=True
            )

        sal_cov_path = data_dir / "salary_coverage_all_seasons.parquet"
        if sal_cov_path.is_file():
            st.subheader("Salary Source Coverage (2022–2026)")
            st.dataframe(pd.read_parquet(sal_cov_path), width="stretch", hide_index=True)

        st.subheader("Baseball & Simulation Glossary")
        gloss_rows = [
            {
                "Term": entry["term"],
                "Plain-English Meaning": entry["plain_english"],
                "Why It Matters": entry["why_it_matters"],
            }
            for entry in GLOSSARY.values()
        ]
        st.dataframe(pd.DataFrame(gloss_rows), width="stretch", hide_index=True)

        j_entries = read_journal_entries(limit=25)
        opinion_rows = [e for e in j_entries if e.get("event_type") == "ai_opinion"]
        run_rows = [e for e in j_entries if e.get("event_type") != "ai_opinion"]

        st.subheader("AI Analyst Opinions")
        if opinion_rows:
            st.dataframe(pd.DataFrame(opinion_rows), width="stretch", hide_index=True)
        else:
            st.info(
                "No AI analyst opinions recorded locally yet. Log one via "
                "`outgetter-ai note --actor <name> --verdict APPROVE_WITH_CAVEATS --summary '...'` "
                "or `POST /api/v1/journal`."
            )

        st.subheader("Simulation Run Log")
        if run_rows:
            st.dataframe(pd.DataFrame(run_rows), width="stretch", hide_index=True)
        else:
            st.info(
                "No local simulation run entries found yet (`logs/run_journal.jsonl`). Runs "
                "invoked via `outgetter-sim`, `outgetter-ai simulate`, `outgetter-ai team`, or "
                "the local HTTP API append structured entries here automatically."
            )

        st.subheader("Offline Parquet Cache Audit (DuckDB)")
        st.dataframe(_parquet_audit_table(data_dir), width="stretch", hide_index=True)


if __name__ == "__main__":
    main()
