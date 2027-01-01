"""Render a traceable Markdown study and print-ready PDF from expanded aggregate evidence.

Requires matplotlib. Run with the Outgetter environment, after reproduce_expanded_study.py.
"""

from __future__ import annotations

import argparse
import json
import textwrap
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages

ROOT = Path(__file__).resolve().parents[2]
NAVY = "#12334b"
TEAL = "#006d66"
RUST = "#ae4e2d"
MUTED = "#49616d"
PAYROLLS = (0.5, 0.75, 1.0, 1.25, 1.75)
DIVISIONS = ("AL East", "AL Central", "AL West", "NL East", "NL Central", "NL West")
LABELS = {"neutral": "Equal talent", "empirical": "Historical cohorts"}
REPORT_DATE = datetime(2026, 12, 31, tzinfo=UTC)


def pair(result: dict[str, Any], treatment: str = "a") -> dict[str, Any]:
    return result["paired_comparisons"][f"treatment_{treatment}_vs_control"]


def interval(result: dict[str, Any], treatment: str = "a") -> str:
    p = pair(result, treatment)
    return (
        f"{p['win_delta_mean']:+.2f} "
        f"[{p['win_delta_ci95_low']:+.2f}, {p['win_delta_ci95_high']:+.2f}]"
    )


def classification(result: dict[str, Any], treatment: str = "a") -> str:
    p = pair(result, treatment)
    if p["win_delta_ci95_low"] > 0:
        return "positive"
    if p["win_delta_ci95_high"] < 0:
        return "negative"
    return "uncertain"


def payroll_results(study: dict[str, Any], mode: str) -> list[dict[str, Any]]:
    return [study["cases"][f"payroll_{multiplier:g}_{mode}"] for multiplier in PAYROLLS]


def team_results(study: dict[str, Any]) -> list[tuple[str, str, dict[str, Any]]]:
    return [
        (
            division,
            study["division_selection"][division],
            study["cases"]["team_" + study["division_selection"][division]],
        )
        for division in DIVISIONS
    ]


def maximum_payroll_deviation(result: dict[str, Any]) -> float:
    return max(
        abs(row["actual_payroll_usd"] / row["target_payroll_usd"] - 1) * 100
        for row in result["summaries"].values()
    )


def payroll_table(study: dict[str, Any], mode: str) -> list[list[str]]:
    rows = []
    for multiplier, case in zip(PAYROLLS, payroll_results(study, mode), strict=True):
        primary = case["primary"]
        alt = case["alternate_seed"]
        control = primary["summaries"]["control"]
        rows.append(
            [
                f"{multiplier:.0%}",
                f"${control['target_payroll_usd'] / 1e6:.2f}M",
                f"{control['pythag_wins_mean']:.2f}",
                interval(primary, "a"),
                interval(primary, "b"),
                f"{maximum_payroll_deviation(primary):.2f}%",
                f"{pair(alt)['win_delta_mean']:+.2f}",
            ]
        )
    return rows


def quality_table(study: dict[str, Any]) -> list[list[str]]:
    rows = []
    for multiplier, case in zip(PAYROLLS, payroll_results(study, "empirical"), strict=True):
        result = case["primary"]
        metrics = result["summaries"]
        rows.append(
            [
                f"{multiplier:.0%}",
                *[
                    f"{metrics[name]['mean_fip']:.2f}"
                    for name in ("control", "treatment_a", "treatment_b")
                ],
                f"{pair(result)['aaa_ip_delta_mean']:+.1f}",
                f"{pair(result)['il_days_delta_mean']:+.1f}",
            ]
        )
    return rows


def division_table(study: dict[str, Any]) -> list[list[str]]:
    rows = []
    for division, team, case in team_results(study):
        p = case["primary"]
        a = pair(p)
        rows.append(
            [
                division,
                team,
                f"${p['roster_payroll_usd'] / 1e6:.2f}M",
                interval(p),
                interval(p, "b"),
                f"{a['aaa_ip_delta_mean']:+.1f}",
                f"{a['il_days_delta_mean']:+.1f}",
                f"{pair(case['alternate_seed'])['win_delta_mean']:+.2f}",
            ]
        )
    return rows


PAYROLL_HEADERS = [
    "Budget",
    "Target",
    "Control wins",
    "A: mean [95% CI]",
    "B: mean [95% CI]",
    "Max cost error",
    "A: seed 2026",
]
QUALITY_HEADERS = ["Budget", "Control FIP", "A FIP", "B FIP", "A: AAA IP", "A: IL days"]
TEAM_HEADERS = [
    "Division",
    "Club",
    "Staff cost",
    "A: mean [95% CI]",
    "B: mean [95% CI]",
    "A: AAA IP",
    "A: IL days",
    "A: seed 2026",
]


def narratives(study: dict[str, Any]) -> dict[str, str]:
    neutral = payroll_results(study, "neutral")
    empirical = payroll_results(study, "empirical")
    teams = team_results(study)
    n_values = [pair(c["primary"])["win_delta_mean"] for c in neutral]
    e_values = [pair(c["primary"])["win_delta_mean"] for c in empirical]
    t_values = [pair(c["primary"])["win_delta_mean"] for _, _, c in teams]
    n_positive = sum(classification(c["primary"]) == "positive" for c in neutral)
    e_positive = sum(classification(c["primary"]) == "positive" for c in empirical)
    team_positive = sum(classification(c["primary"]) == "positive" for _, _, c in teams)
    max_deviation = max(maximum_payroll_deviation(c["primary"]) for c in neutral + empirical)
    flags = sum(maximum_payroll_deviation(c["primary"]) > 5 for c in neutral + empirical)
    changed_cases = [
        f"{name.replace('team_', '').replace('payroll_', 'budget ')} {t.upper()}"
        for name, c in study["cases"].items()
        for t in ("a", "b")
        if classification(c["primary"], t) != classification(c["alternate_seed"], t)
    ]
    changes = len(changed_cases)
    stable_team_positive = sum(
        classification(c["primary"]) == classification(c["alternate_seed"]) == "positive"
        for _, _, c in teams
    )
    il_positive = sum(pair(c["primary"])["il_days_delta_mean"] > 0 for _, _, c in teams)
    aaa_reduced = sum(pair(c["primary"])["aaa_ip_delta_mean"] < 0 for _, _, c in teams)
    largest = max(teams, key=lambda item: pair(item[2]["primary"])["win_delta_mean"])
    smallest = min(teams, key=lambda item: pair(item[2]["primary"])["win_delta_mean"])
    worst = min(empirical, key=lambda case: pair(case["primary"])["win_delta_mean"])["primary"]
    worst_budget = worst["inputs"]["payroll_multiplier"]
    worst_fip = worst["summaries"]
    return {
        "quality_note": (
            f"The largest negative historical-cohort mean for A occurred at {worst_budget:.0%} "
            f"of median payroll ({pair(worst)['win_delta_mean']:+.2f} wins), where A had "
            f"average FIP {worst_fip['treatment_a']['mean_fip']:.2f} versus "
            f"{worst_fip['control']['mean_fip']:.2f} for Control. Lower FIP indicates "
            "better modeled pitcher quality. Equal-talent scenarios suppress this average-FIP "
            "difference. The historical results combine deployment with roster selection, so "
            "they cannot isolate the effect of changing deployment. The table also shows "
            "A’s emergency innings and injured-list day changes versus control; both must "
            "be tracked when judging feasibility."
        ),
        "summary": (
            f"Across five payroll levels, the all-flexible staff (A) changed modeled wins "
            f"by {min(n_values):+.2f} to {max(n_values):+.2f} with equal talent, and "
            f"{min(e_values):+.2f} to {max(e_values):+.2f} with historical pitcher cohorts. "
            f"Positive mean differences with confidence intervals above zero occurred "
            f"at {n_positive} of five equal-talent budgets and {e_positive} of five "
            f"historical-cohort budgets. The six division winners' same-roster "
            f"differences ranged from {min(t_values):+.2f} to {max(t_values):+.2f}; "
            f"{team_positive} of six had intervals entirely above zero at seed 777, and "
            f"{stable_team_positive} of six did so at both seeds. These are "
            "modeled expectations, not actual season standings or predictions."
        ),
        "method": (
            "Compare three thirteen-pitcher staffs: traditional control (five starters "
            "and eight relievers), Treatment A (all flexible pitchers), and Treatment B "
            "(eleven flexible pitchers and two dedicated closers). A flexible pitcher "
            "can cover shorter outings on rolling workload limits. Outgetter v0.4.0 "
            "loads a processed 2025 cache offline. The five-day limit is 85 pitches, "
            "three-day limit 45 pitches, live side-session cap 22 pitches, with "
            "platoon matching and extra innings enabled. Each case runs 200 paired "
            "seasons using seed 777, repeats that exact run, then uses independent "
            "random seed 2026. Each paired trial compares all three strategies. "
            "The second seed changes simulated randomness, not roster construction. "
            "The same-seed repeat checks reproducibility; it adds no independent "
            "statistical evidence. Payroll levels are preselected at 50%, 75%, "
            "100%, 125% and 175% of the simulator's median staff-cost estimate. "
            "Teams are the 2025 division winners, chosen from MLB standings before "
            "running the simulations [1, 2]."
        ),
        "metrics": (
            "Pythagorean wins estimate wins from runs scored and runs allowed "
            "[3]; the model holds offense at league average. FIP is an estimate of "
            "pitcher quality from strikeouts, walks, hit batters and home runs [4]. "
            "Equal-talent mode equalizes average FIP; historical cohorts use observed "
            "pitcher-type skill. The two modes therefore address different questions. "
            "The paired 95% intervals estimate sampling uncertainty in the mean "
            "difference using the simulator's normal approximation. They exclude "
            "uncertainty in model assumptions. AAA IP means emergency minor-league "
            "pitching innings; IL days means modeled injured-list days. Negative "
            "AAA or IL changes are reductions."
        ),
        "payroll_note": (
            f"Target costs refer to pitching staffs, not full club payroll. The largest "
            f"absolute deviation of a realized staff cost from its target was "
            f"{max_deviation:.2f}%. Using an illustrative 5% screening threshold, "
            f"{flags} of ten scenario budgets exceeded that threshold for at least "
            "one staff. Such rows warrant caution as equal-cost comparisons. Different "
            "budget levels select different rosters, so payroll effects need not be monotonic. "
            "The alternative-seed column reports the A mean only; all B intervals "
            "and alternate-seed results are retained in the public evidence JSON."
        ),
        "team_note": (
            f"The largest A difference was {largest[1]} at "
            f"{pair(largest[2]['primary'])['win_delta_mean']:+.2f} wins; the smallest "
            f"was {smallest[1]} at {pair(smallest[2]['primary'])['win_delta_mean']:+.2f}. "
            f"A reduced emergency innings in {aaa_reduced} of six clubs and "
            f"increased modeled injured-list days in {il_positive} of six. "
            "The sample comprises the Toronto Blue Jays, Cleveland Guardians, Seattle Mariners, "
            "Philadelphia Phillies, Milwaukee Brewers and Los Angeles Dodgers. Each club uses "
            "its same top-thirteen pitcher roster "
            "across strategies "
            "with identical payroll. Division winners are a purposive sample, "
            "not a representative league-wide sample. Their estimated wins are "
            "calculated with average offense, not their observed team scoring."
        ),
        "audit": (
            f"Original study audit: {study['audit']['prior_matches']} of three original "
            "aggregate results reproduced exactly using the earlier 150-trial inputs. "
            f"All {study['audit']['identical_primary_replays']} expanded primary "
            "scenarios matched their seed-777 replays exactly. "
            f"{study['audit']['arithmetic_audits']} runs passed independent arithmetic, "
            "trial-count and payroll/FIP consistency checks. Input file SHA-256 "
            "hashes were unchanged throughout. Across 32 strategy comparisons, "
            f"{changes} confidence-interval classifications (positive, negative or "
            f"uncertain) changed under seed 2026: {', '.join(changed_cases) or 'none'}. "
            f"A separate audit reran {study['raw_trial_audit']['cases']} primary scenarios "
            f"and recalculated {study['raw_trial_audit']['paired_comparisons']} paired "
            "comparisons from individual trial outcomes using Python statistics. "
            "All numeric paired fields matched. The second seed is a stability check, "
            "not a cure for model misspecification or multiple comparisons."
        ),
        "recommendations": (
            "A measured pilot should recruit starter-caliber arms rather than "
            "assume existing swingmen are interchangeable with starters. Track "
            "run prevention, pitcher availability, recovery time and costs in "
            "parallel; predefine pause rules and investigate any injury signal. "
            "A follow-up study should sample the full league, vary workload limits, "
            "use holdout seasons and compare against observed injury/workload data. "
            "The simulator approximates fatigue and injured-list hazard, and does "
            "not model biomechanics, pitch-shape wear or trades. Some salaries "
            "are market-model proxies. Equalizing average FIP does not equalize "
            "every pitcher trait or establish a causal effect. The original "
            "cached review was SUPPORTED_CONDITIONALLY; the fresh results are "
            "separate evidence. No real-world medical or staffing decision should "
            "rest solely on these simulations."
        ),
    }


def page(num: int, title: str) -> Any:
    fig = plt.figure(figsize=(8.5, 11), facecolor="white")
    fig.text(0.08, 0.96, "OUTGETTER  /  EXPANDED 2025 STUDY", fontsize=9, color=TEAL, weight="bold")
    fig.text(0.08, 0.91, title, fontsize=23, color=NAVY, weight="bold")
    fig.add_artist(plt.Line2D([0.08, 0.92], [0.88, 0.88], color=TEAL, lw=1.5))
    fig.text(
        0.08,
        0.042,
        "2025 MLB data  |  Offline simulation  |  Two random seeds",
        fontsize=8.5,
        color=MUTED,
    )
    fig.text(0.92, 0.042, str(num), fontsize=9, color=MUTED, ha="right")
    return fig


def block(fig: Any, text: str, y: float, size: float = 11.5, width: int = 86) -> float:
    for paragraph in text.split("\n\n"):
        for line in textwrap.wrap(paragraph.replace("\n", " "), width=width):
            fig.text(0.08, y, line, fontsize=size, color=NAVY, va="top")
            y -= 0.023
        y -= 0.014
    if y < 0.065:
        raise ValueError("Report text overflows page")
    return y


def table(fig: Any, headers: list[str], rows: list[list[str]], box: list[float]) -> None:
    ax = fig.add_axes(box)
    ax.axis("off")
    widths = (
        [0.10, 0.12, 0.11, 0.20, 0.20, 0.13, 0.14]
        if len(headers) == 7
        else [0.12, 0.07, 0.12, 0.19, 0.19, 0.10, 0.10, 0.11]
    )
    if len(headers) == 9:
        widths = [0.10, 0.06, 0.11, 0.09, 0.18, 0.18, 0.09, 0.09, 0.10]
    if len(headers) == 6:
        widths = [0.15, 0.17, 0.17, 0.17, 0.17, 0.17]
    grid = ax.table(
        colWidths=widths,
        cellText=rows,
        colLabels=headers,
        cellLoc="center",
        loc="center",
        bbox=[0, 0, 1, 1],
    )
    grid.auto_set_font_size(False)
    grid.set_fontsize(8.1)
    for (r, _), cell in grid.get_celld().items():
        cell.set_edgecolor("white")
        cell.set_facecolor(NAVY if r == 0 else ("#eaf3f2" if r % 2 else "#f4f7f8"))
        cell.set_text_props(
            color="white" if r == 0 else NAVY, weight="bold" if r == 0 else "normal"
        )


def forest(ax: Any, entries: list[tuple[str, dict[str, Any]]]) -> None:
    labels = []
    for i, (label, result) in enumerate(entries):
        labels.append(label)
        for treatment, offset, color in (("a", -0.12, TEAL), ("b", 0.12, RUST)):
            p = pair(result, treatment)
            mean = p["win_delta_mean"]
            ax.errorbar(
                mean,
                i + offset,
                xerr=[[mean - p["win_delta_ci95_low"]], [p["win_delta_ci95_high"] - mean]],
                fmt="o" if treatment == "a" else "s",
                color=color,
                capsize=3,
                lw=1.7,
            )
    ax.axvline(0, color=MUTED, lw=1)
    ax.set_yticks(range(len(labels)), labels)
    ax.set_ylim(len(labels) - 0.5, -0.5)
    ax.set_xlabel("Modeled wins relative to control (95% CI)", fontsize=9)
    ax.grid(axis="x", alpha=0.22)
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.tick_params(labelsize=9)


def markdown_table(headers: list[str], rows: list[list[str]]) -> str:
    return "\n".join(
        [
            "| " + " | ".join(headers) + " |",
            "|" + "|".join("---" for _ in headers) + "|",
            *["| " + " | ".join(row) + " |" for row in rows],
        ]
    )


REFERENCES = """[1] Outgetter project, implementation revision {revision}.
https://github.com/howlcipher/outgetter/tree/{revision}

[2] Major League Baseball. 2025 division standings.
https://www.mlb.com/standings/2025

[3] Major League Baseball. Pythagorean winning percentage.
https://www.mlb.com/glossary/advanced-stats/pythagorean-winning-percentage

[4] Major League Baseball. Fielding independent pitching (FIP).
https://www.mlb.com/glossary/advanced-stats/fielding-independent-pitching

[5] Major League Baseball, Baseball Savant. Statcast search.
https://baseballsavant.mlb.com/en/statcast_search

Reproduce with: python docs/reports/reproduce_expanded_study.py --output study.json
Run in the Outgetter environment with the processed 2025 cache matching the input hashes.
Audit: python docs/reports/audit_expanded_study.py --evidence study.json --output audited.json
Render: python docs/reports/render_expanded_study.py --evidence audited.json
The public aggregate evidence JSON includes source, inputs, versions and result digests."""


def render(study: dict[str, Any], output: Path, markdown: Path) -> None:
    if study.get("raw_trial_audit", {}).get("status") != "PASS":
        raise ValueError("Complete the raw-trial audit before rendering the report")
    n = narratives(study)
    refs = REFERENCES.format(revision=study["source_revision"])
    text = [
        "# Can flexible pitchers win more games?\n\nExpanded 2025 payroll and division study\n"
        "\nDecember 31, 2026 | AI-assisted analysis for the Outgetter project",
        "## Executive summary\n\n" + n["summary"],
        "## Methodology\n\n" + n["method"] + "\n\n" + n["metrics"],
        "## Payroll sensitivity\n\n" + n["payroll_note"],
        "### Equal talent\n\n" + markdown_table(PAYROLL_HEADERS, payroll_table(study, "neutral")),
        "### Historical cohorts\n\n"
        + markdown_table(PAYROLL_HEADERS, payroll_table(study, "empirical")),
        "## Historical roster quality and workload\n\n"
        + n["quality_note"]
        + "\n\n"
        + markdown_table(QUALITY_HEADERS, quality_table(study)),
        "## Six division winners\n\n"
        + n["team_note"]
        + "\n\n"
        + markdown_table(TEAM_HEADERS, division_table(study)),
        "## Reproduction and sensitivity audit\n\n" + n["audit"],
        "## Recommendations and limitations\n\n" + n["recommendations"],
        "## References and reproducibility\n\n" + refs,
    ]
    markdown.write_text("\n\n".join(text) + "\n")
    plt.rcParams.update({"font.family": "DejaVu Sans", "pdf.fonttype": 42})
    with PdfPages(
        output,
        metadata={
            "Title": "Can flexible pitchers win more games? Expanded 2025 study",
            "Author": "Outgetter project - AI-assisted analysis",
            "CreationDate": REPORT_DATE,
            "ModDate": REPORT_DATE,
            "Subject": "Payroll sensitivity and six MLB division winners",
        },
    ) as pdf:
        fig = plt.figure(figsize=(8.5, 11), facecolor=NAVY)
        fig.text(
            0.08, 0.91, "OUTGETTER  /  RESEARCH REPORT", color="#7fddd4", fontsize=12, weight="bold"
        )
        fig.text(
            0.08,
            0.78,
            "Can flexible pitchers\nwin more games?",
            color="white",
            fontsize=34,
            weight="bold",
            linespacing=1.3,
        )
        fig.text(
            0.08,
            0.57,
            "Expanded 2025 payroll\nand division study",
            color="#d0e5e6",
            fontsize=22,
            linespacing=1.5,
        )
        for x, value, label in (
            (0.08, "5", "Payroll levels"),
            (0.40, "6", "Division winners"),
            (0.70, "16", "Scenarios"),
        ):
            fig.text(x, 0.36, value, color="#7fddd4", fontsize=34, weight="bold")
            fig.text(x, 0.31, label, color="white", fontsize=12)
        fig.text(
            0.08,
            0.23,
            "200 paired season trials per scenario and seed\n"
            "Exact reproduction and second-seed sensitivity audit",
            color="white",
            fontsize=12,
        )
        fig.text(
            0.08,
            0.10,
            "December 31, 2026\nAI-assisted analysis for the Outgetter project",
            color="#d0e5e6",
            fontsize=11,
        )
        pdf.savefig(fig)
        plt.close(fig)
        fig = page(2, "Executive summary and method")
        y = block(fig, n["summary"], 0.85)
        fig.text(0.08, y - 0.004, "How the study works", color=TEAL, fontsize=16, weight="bold")
        block(fig, n["method"], y - 0.045, size=11, width=90)
        pdf.savefig(fig)
        plt.close(fig)
        fig = page(3, "Payroll sensitivity")
        block(
            fig,
            "A = thirteen flexible pitchers; B = hybrid. "
            "Values show mean estimated win change and paired 95% confidence interval.",
            0.85,
        )
        for y, mode in ((0.51, "neutral"), (0.25, "empirical")):
            fig.text(0.08, y + 0.22, LABELS[mode], color=TEAL, fontsize=15, weight="bold")
            table(fig, PAYROLL_HEADERS, payroll_table(study, mode), [0.08, y, 0.84, 0.20])
        block(fig, n["payroll_note"], 0.215, size=9, width=110)
        pdf.savefig(fig)
        plt.close(fig)
        fig = page(4, "Payroll changes the answer")
        for y, mode in ((0.52, "neutral"), (0.17, "empirical")):
            ax = fig.add_axes([0.20, y, 0.69, 0.25])
            ax.set_title(LABELS[mode], fontsize=12, color=TEAL, loc="left", weight="bold")
            entries = [
                (f"{m:.0%}", c["primary"])
                for m, c in zip(PAYROLLS, payroll_results(study, mode), strict=True)
            ]
            forest(ax, entries)
            all_pairs = [
                pair(c["primary"], t)
                for cohort in ("neutral", "empirical")
                for c in payroll_results(study, cohort)
                for t in ("a", "b")
            ]
            lower = min(0.0, *(p["win_delta_ci95_low"] for p in all_pairs))
            upper = max(0.0, *(p["win_delta_ci95_high"] for p in all_pairs))
            ax.set_xlim(lower - 0.5, upper + 0.5)
        fig.text(
            0.08,
            0.10,
            "Circle = A (all flexible); square = B (hybrid). Same horizontal scale.",
            fontsize=10,
            color=NAVY,
        )
        pdf.savefig(fig)
        plt.close(fig)
        fig = page(5, "Pitcher quality and workload")
        block(fig, n["quality_note"], 0.85, size=11, width=90)
        table(fig, QUALITY_HEADERS, quality_table(study), [0.08, 0.36, 0.84, 0.25])
        block(
            fig,
            "Historical-cohort data, seed 777. FIP is a rate estimate; AAA innings and IL days "
            "are differences from control. These are modeled workload outcomes.",
            0.31,
            size=10.5,
            width=95,
        )
        pdf.savefig(fig)
        plt.close(fig)
        fig = page(6, "Six division winners")
        block(
            fig,
            "Each row is a fresh replay using the same club pitchers across all strategies. "
            "Costs are modeled pitching staff costs.",
            0.85,
        )
        table(fig, TEAM_HEADERS, division_table(study), [0.04, 0.48, 0.92, 0.29])
        fig.text(
            0.08,
            0.44,
            "AAA IP = emergency minor-league innings; IL days = injured-list days.",
            fontsize=9,
            color=MUTED,
        )
        block(fig, n["team_note"], 0.40, size=11, width=90)
        pdf.savefig(fig)
        plt.close(fig)
        fig = page(7, "Roster-specific uncertainty")
        ax = fig.add_axes([0.23, 0.39, 0.66, 0.43])
        forest(
            ax, [(f"{division} {team}", c["primary"]) for division, team, c in team_results(study)]
        )
        fig.text(
            0.08,
            0.32,
            "Circle = A; square = B. Retain uncertainty when an interval crosses zero.",
            fontsize=10,
            color=NAVY,
        )
        block(fig, n["metrics"], 0.28, size=10, width=98)
        pdf.savefig(fig)
        plt.close(fig)
        fig = page(8, "Audit and recommendations")
        y = block(fig, n["audit"], 0.85, size=11, width=90)
        fig.text(
            0.08, y - 0.006, "What to do with the findings", fontsize=16, weight="bold", color=TEAL
        )
        block(fig, n["recommendations"], y - 0.045, size=11, width=90)
        pdf.savefig(fig)
        plt.close(fig)
        fig = page(9, "References and reproducibility")
        block(fig, refs, 0.85, size=10.5, width=92)
        pdf.savefig(fig)
        plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument(
        "--pdf", type=Path, default=ROOT / "src/outgetter/web/outgetter_2025_season_report.pdf"
    )
    parser.add_argument(
        "--markdown", type=Path, default=ROOT / "docs/reports/2025-expanded-season-study.md"
    )
    args = parser.parse_args()
    render(json.loads(args.evidence.read_text()), args.pdf, args.markdown)


if __name__ == "__main__":
    main()
