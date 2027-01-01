"""Render the full-league study from audited aggregate evidence."""

from __future__ import annotations

import argparse
import json
import statistics
from datetime import UTC, datetime
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.patches import Arc, Circle, Polygon
from render_expanded_study import (
    LABELS,
    MUTED,
    NAVY,
    PAYROLL_HEADERS,
    PAYROLLS,
    QUALITY_HEADERS,
    RUST,
    TEAL,
    block,
    classification,
    forest,
    interval,
    markdown_table,
    maximum_payroll_deviation,
    pair,
    payroll_results,
    payroll_table,
    quality_table,
    table,
)

REFERENCES = [
    ("Outgetter simulation source", "https://github.com/howlcipher/outgetter/tree/{revision}"),
    ("MLB. 2025 division standings.", "https://www.mlb.com/standings/2025"),
    (
        "MLB. Pythagorean winning percentage.",
        "https://www.mlb.com/glossary/advanced-stats/pythagorean-winning-percentage",
    ),
    (
        "MLB. Fielding independent pitching.",
        "https://www.mlb.com/glossary/advanced-stats/fielding-independent-pitching",
    ),
    (
        "MLB / Baseball Savant. Statcast search.",
        "https://baseballsavant.mlb.com/en/statcast_search",
    ),
    ("MLB. 26-man roster rules.", "https://www.mlb.com/glossary/transactions/26-man-roster"),
    (
        "Brill, Deshpande & Wyner (2023). A Bayesian analysis of the time through the "
        "order penalty in baseball. Preprint.",
        "https://arxiv.org/abs/2210.06724",
    ),
    (
        "MLB (2024). Report on injuries to pitchers.",
        "https://www.mlb.com/news/mlb-releases-report-on-pitcher-injuries-2024",
    ),
    (
        "Finigan, Mills & Stone (2020). Pulling starters. Journal of Behavioral "
        "and Experimental Economics.",
        "https://www.sciencedirect.com/science/article/abs/pii/S2214804320300409",
    ),
    (
        "Chalmers et al. (2021). Workload and UCL tears in professional baseball. "
        "OJSM conference abstract.",
        "https://doi.org/10.1177/2325967121S00269",
    ),
    (
        "Saltzman et al. (2018). How many innings can we throw? Journal of Shoulder "
        "and Elbow Surgery.",
        "https://doi.org/10.1016/j.jse.2018.04.007",
    ),
    (
        "MLB (2019). How has a year of the opener changed baseball?",
        "https://www.mlb.com/news/how-has-a-year-of-the-opener-changed-baseball",
    ),
]


REPORT_DATE = datetime(2027, 1, 1, tzinfo=UTC)
FIELD_GREEN = "#174b35"
PAPER = "#faf7ef"

RESEARCH = [
    (
        "When to pull the starter",
        "Finigan, Mills and Stone [9] studied MLB games from 2008–2017. "
        "Replacing a starter reduced runs in the immediate inning, yet estimated "
        "game-win probability "
        "did not improve. A fresh arm helps in the moment, but using the bullpen now can cost "
        "options later. Their observational analysis cannot reproduce an entire new staff system.",
    ),
    (
        "How batters learn",
        "Brill, Deshpande and Wyner [7] found little evidence for a sharp drop "
        "in pitcher performance exactly when the batting order turns over. Fatigue can change "
        "gradually. Test smaller, smoother fatigue penalties before trusting a fixed cutoff.",
    ),
    (
        "Workload and elbow injury",
        "Chalmers and colleagues [10] linked longer outings and "
        "recent workload increases with subsequent elbow ligament tears. This supports examining "
        "workload, although the study does not test thirteen flexible pitchers "
        "or establish causation.",
    ),
    (
        "A contrasting injury finding",
        "Saltzman and colleagues [11] examined MLB starting pitchers "
        "from 2010–2015. Most measures of accumulated seasonal workload showed no significant "
        "relationship with later injured-list placement. Different injury definitions and time "
        "windows matter; daily limits alone cannot establish safety.",
    ),
    (
        "The opener in practice",
        "MLB's account of the Rays' opener experiment [12] describes "
        "short opening appearances followed by longer outings or several relievers. The approach "
        "is a practical precedent for flexible roles, although pitcher quality and game selection "
        "make its effect difficult to isolate.",
    ),
]


def page(number, title):
    fig = plt.figure(figsize=(8.5, 11), facecolor=PAPER)
    fig.text(
        0.08,
        0.96,
        "OUTGETTER   /   2025 FULL-LEAGUE STUDY",
        fontsize=10,
        color=FIELD_GREEN,
        weight="bold",
    )
    fig.text(0.08, 0.905, title, fontsize=23, color=NAVY, weight="bold")
    fig.add_artist(plt.Line2D([0.08, 0.92], [0.88, 0.88], color=FIELD_GREEN, lw=2))
    fig.text(0.08, 0.04, "2025 MLB data  |  Offline paired simulations", fontsize=9, color=MUTED)
    fig.add_artist(
        Polygon(
            [[0.88, 0.945], [0.90, 0.96], [0.92, 0.945], [0.90, 0.93]],
            closed=True,
            transform=fig.transFigure,
            facecolor=FIELD_GREEN,
            edgecolor="none",
        )
    )
    fig.text(0.92, 0.04, str(number), fontsize=9, color=MUTED, ha="right")
    return fig


def render(study, pdf_path, md_path):
    assert study["schema"] == "outgetter.league_season_study/v1"
    assert study["raw_trial_audit"]["status"] == "PASS"
    divisions = study["division_members"]
    teams = {
        code: study["cases"]["team_" + code] for members in divisions.values() for code in members
    }
    assert len(teams) == 30
    primary = {code: case["primary"] for code, case in teams.items()}
    a = {code: pair(result) for code, result in primary.items()}
    b = {code: pair(result, "b") for code, result in primary.items()}
    mean = statistics.mean(v["win_delta_mean"] for v in a.values())
    high = max(a, key=lambda c: a[c]["win_delta_mean"])
    low = min(a, key=lambda c: a[c]["win_delta_mean"])
    positive = sum(classification(r) == "positive" for r in primary.values())
    stable = sum(
        classification(c["primary"]) == classification(c["alternate_seed"]) == "positive"
        for c in teams.values()
    )
    decreased = sum(v["aaa_ip_delta_mean"] < 0 for v in a.values())
    increased = sum(v["il_days_delta_mean"] > 0 for v in a.values())
    changed = [
        f"{code} {t.upper()}"
        for code, c in teams.items()
        for t in ("a", "b")
        if classification(c["primary"], t) != classification(c["alternate_seed"], t)
    ]
    hybrid_mean = statistics.mean(v["win_delta_mean"] for v in b.values())
    max_deviation = max(
        maximum_payroll_deviation(c["primary"])
        for mode in LABELS
        for c in payroll_results(study, mode)
    )
    summary = (
        f"Across all 30 clubs, the all-flexible staff (A) averaged {mean:+.2f} modeled wins "
        "relative to a traditional staff. "
        f"Results ranged from {primary[low]['team']['team_name']} "
        f"({a[low]['win_delta_mean']:+.2f}) to {primary[high]['team']['team_name']} "
        f"({a[high]['win_delta_mean']:+.2f}). "
        f"{positive} clubs had a primary 95% interval wholly above zero; "
        f"{stable} did so at both seeds. "
        f"The hybrid staff (B) averaged {hybrid_mean:+.2f}. "
        f"A reduced emergency minor-league innings for {decreased} clubs and "
        f"increased modeled injured-list days for {increased}. "
        "The league-wide averages describe these simulated clubs equally; they are not a "
        "pooled confidence interval or actual standings."
    )
    method = (
        "Each club uses its top 13 pitchers by 2025 innings at identical staff payroll across "
        "three strategies: "
        "Control (five starters and eight relievers), A (13 flexible pitchers), B (11 "
        "flexible pitchers and two closers). "
        "MLB generally limits active rosters to 13 pitchers before September [6]. "
        "Flexible pitchers work shorter outings within rolling limits. "
        "The model uses a five-day pitch cap of 85, three-day cap of 45 and live "
        "side-session cap of 22. "
        "It uses the club schedule and historical pitcher inputs, with league-average offense. "
        "Each club has 200 paired simulated seasons at seed 777, an exact repeat, and 200"
        " at seed 2026. "
        "A seed is the starting point for random draws. "
        "The exact repeat adds no independent samples. "
        "All divisions and clubs follow the"
        " MLB 2025 standings [2]. "
        "Historical calibration inputs are drawn from the local processed cache [1, 5]."
    )
    metrics = (
        "A modeled win is a run-based Pythagorean estimate [3]. A change of +2 means two "
        "additional expected wins over a season. "
        "FIP summarizes pitching effectiveness using strikeouts, walks, hit batters and "
        "home runs [4]. Lower is better. "
        "The horizontal bars show approximate paired 95% confidence intervals for "
        "simulation means; crossing zero means that the simulated direction is uncertain."
        " "
        "AAA IP counts innings thrown by emergency minor-league replacements. "
        "IL days counts modeled "
        "injured-list days. Negative changes indicate reductions. "
        "Intervals exclude uncertainty about real-world assumptions and are not adjusted "
        "for multiple comparisons."
    )
    neutral_means = [
        pair(c["primary"])["win_delta_mean"] for c in payroll_results(study, "neutral")
    ]
    empirical_means = [
        pair(c["primary"])["win_delta_mean"] for c in payroll_results(study, "empirical")
    ]
    payroll_finding = (
        f"With equal talent, A gained {min(neutral_means):+.2f} to {max(neutral_means):+.2f} wins. "
        f"With historical cohorts, A ranged from {min(empirical_means):+.2f} to "
        f"{max(empirical_means):+.2f}. Roster quality matters to the interpretation."
    )
    payroll_note = (
        "Ten previously reproduced and raw-audited payroll cases are retained from the "
        "preceding study, with matching input hashes and unchanged simulation source. "
        "The five budgets are percentages of the estimated median pitching-staff cost. "
        "Equal-talent mode matches mean FIP across strategies; historical cohorts select "
        "different pitcher groups. "
        f"The largest realized cost difference from target is {max_deviation:.2f}%. "
        "Some salaries use market proxies. Budgets describe pitcher costs only."
    )
    limitations = (
        "The simulator evaluates a hypothetical deployment strategy using historical "
        "inputs. It does not validate future performance, clinical injury outcomes or "
        "actual team wins. "
        "Brill, Deshpande and Wyner found limited evidence for sharp performance "
        "discontinuities between trips through the batting order after adjustment [7]. "
        "This motivates testing the model's fatigue assumptions rather than treating the "
        "third trip as a universal threshold. "
        "MLB's 2024 injury report identifies several potential contributors to pitcher "
        "injury, including emphasis on velocity and effort [8]. "
        "The model cannot capture all of these mechanisms. "
        "A real pilot should predefine workload and availability monitoring, involve "
        "medical and coaching staff, and test workload limits on holdout seasons. "
        "Historical cohort comparisons combine changes in selection and deployment; "
        "matching average FIP alone does not identify a causal effect. "
        "No spending or recruitment decision should rely solely on these estimates."
    )
    audit = (
        "All 30 clubs were freshly executed at both seeds, with exact seed-777 replays "
        "and 90 arithmetic checks. "
        "The six previous division winners matched both prior seeds exactly. Input "
        "SHA-256 hashes were unchanged. "
        "An additional primary run for each club independently recalculated both paired "
        "comparisons from raw trial outcomes using Python statistics. "
        "Together with 20 previously audited payroll comparisons, 80 primary paired "
        "comparisons passed. "
        f"Across 60 club comparisons, {len(changed)} confidence-interval classifications "
        f"changed at seed 2026 ({', '.join(changed) or 'none'}). "
        "This verifies the recorded computations and reproducibility within the same "
        "engine; model accuracy remains a separate question."
    )
    refs = [(label, url.format(revision=study["source_revision"])) for label, url in REFERENCES]
    header = [
        "Division",
        "Club",
        "Staff cost",
        "Control W",
        "A: mean [95% CI]",
        "B: mean [95% CI]",
        "A: AAA IP",
        "A: IL days",
        "A: seed 2",
    ]
    rows = {}
    for league in ("AL", "NL"):
        rows[league] = [
            [
                division,
                code,
                f"${primary[code]['roster_payroll_usd'] / 1e6:.2f}M",
                f"{primary[code]['summaries']['control']['pythag_wins_mean']:.2f}",
                interval(primary[code]),
                interval(primary[code], "b"),
                f"{a[code]['aaa_ip_delta_mean']:+.1f}",
                f"{a[code]['il_days_delta_mean']:+.1f}",
                f"{pair(teams[code]['alternate_seed'])['win_delta_mean']:+.2f}",
            ]
            for division, members in divisions.items()
            if division.startswith(league)
            for code in members
        ]
    report = [
        "# Can flexible pitchers win more games?\n\n"
        "2025 full-league payroll and deployment study\n\n"
        "AI-assisted research for Outgetter | January 1, 2027 (revised edition)",
        "## Executive summary\n\n" + summary,
        "## Study design\n\n" + method + "\n\n" + metrics,
        "## Payroll sensitivity\n\n" + payroll_finding + "\n\n" + payroll_note,
    ]
    for mode in LABELS:
        report.append(
            "### "
            + LABELS[mode]
            + "\n\n"
            + markdown_table(PAYROLL_HEADERS, payroll_table(study, mode))
        )
    report.append(
        "### Historical cohort quality\n\n" + markdown_table(QUALITY_HEADERS, quality_table(study))
    )
    for league in rows:
        report.append("## " + league + " team results\n\n" + markdown_table(header, rows[league]))
    report.extend(
        [
            "## What other research says\n\n"
            + "\n\n".join(f"### {title}\n\n{text}" for title, text in RESEARCH),
            "## Limitations and next steps\n\n" + limitations,
            "## Reproduction and audit\n\n" + audit,
            "## References\n\n"
            + "\n\n".join(f"[{i}] {label}\n{url}" for i, (label, url) in enumerate(refs, 1)),
        ]
    )
    md_path.write_text("\n\n".join(report) + "\n")
    plt.rcParams.update({"font.family": "DejaVu Sans", "pdf.fonttype": 42})
    with PdfPages(
        pdf_path,
        metadata={
            "Title": "Can flexible pitchers win more games? 2025 full-league study",
            "Author": "Outgetter project - AI-assisted analysis",
            "CreationDate": REPORT_DATE,
            "ModDate": REPORT_DATE,
        },
    ) as pdf:

        def save(fig):
            pdf.savefig(fig)
            plt.close(fig)

        fig = plt.figure(figsize=(8.5, 11), facecolor=FIELD_GREEN)
        # Scorecard-inspired field illustration, kept clear of text.
        ax = fig.add_axes([0.60, 0.47, 0.33, 0.25], aspect="equal")
        ax.set_axis_off()
        ax.set_xlim(-1.2, 1.2)
        ax.set_ylim(-1.2, 1.2)
        ax.add_patch(
            Polygon(
                [(0, -1), (1, 0), (0, 1), (-1, 0)],
                closed=True,
                facecolor="#32694b",
                edgecolor="#d9c6a1",
                lw=2,
            )
        )
        for x, y in ((0, -1), (1, 0), (0, 1), (-1, 0)):
            ax.add_patch(
                Polygon(
                    [(x, y + 0.10), (x + 0.10, y), (x, y - 0.10), (x - 0.10, y)],
                    closed=True,
                    facecolor=PAPER,
                    edgecolor="none",
                )
            )
        ax.add_patch(Circle((0, 0), 0.16, facecolor="#c4a379", edgecolor="none"))
        ax.add_patch(Arc((0, -1), 3.5, 3.5, theta1=45, theta2=135, color="#d9c6a1", lw=1.5))
        fig.text(
            0.08,
            0.91,
            "OUTGETTER   /   RESEARCH REPORT",
            color="#e6d4ac",
            fontsize=12,
            weight="bold",
        )
        fig.text(
            0.08,
            0.76,
            "Can flexible pitchers\nwin more games?",
            color="white",
            fontsize=35,
            weight="bold",
            linespacing=1.25,
        )
        fig.text(
            0.08,
            0.59,
            "2025 full-league payroll\nand deployment study",
            color="#f2e7cf",
            fontsize=23,
            linespacing=1.4,
        )
        for x, value, label in (
            (0.08, "30", "MLB clubs"),
            (0.39, "5", "Payroll levels"),
            (0.70, "40", "Scenarios"),
        ):
            fig.text(x, 0.37, value, color="#e6d4ac", fontsize=38, weight="bold")
            fig.text(x, 0.32, label, color="white", fontsize=12)
        fig.text(
            0.08,
            0.22,
            "200 paired seasons per scenario and seed\nTwo seeds • Exact replay • Raw-trial audit",
            fontsize=13,
            color="white",
        )
        fig.text(
            0.08,
            0.10,
            "January 1, 2027 | Revised edition\nAI-assisted research for the Outgetter project",
            color="#f2e7cf",
            fontsize=11,
        )
        save(fig)
        fig = page(2, "What did the simulations find?")
        for x, val, label in (
            (0.08, f"{mean:+.2f}", "Extra wins per club (A)"),
            (0.43, f"{stable}/30", "Clear gain in both runs"),
            (0.73, f"{increased}/30", "More injury-list days"),
        ):
            fig.text(x, 0.79, val, fontsize=27, color=TEAL, weight="bold")
            fig.text(x, 0.755, label, fontsize=8.5, color=MUTED)
        block(fig, summary, 0.69, width=86)
        ax = fig.add_axes([0.12, 0.16, 0.76, 0.25])
        names = list(divisions)
        values = [statistics.mean(a[c]["win_delta_mean"] for c in divisions[d]) for d in names]
        ax.barh(names, values, color=[TEAL if v >= 0 else RUST for v in values])
        ax.axvline(0, color=MUTED)
        ax.invert_yaxis()
        ax.set_xlabel("Average modeled win change (A), five clubs per division")
        ax.grid(axis="x", alpha=0.2)
        ax.spines[["top", "right"]].set_visible(False)
        save(fig)
        fig = page(3, "How to read the study")
        y = block(fig, method, 0.85, width=86)
        y = block(fig, metrics, y - 0.015, width=86)
        ax = fig.add_axes([0.18, 0.16, 0.70, 0.18])
        labels = ["Control", "A: flexible", "B: hybrid"]
        left = [0, 0, 0]
        for counts, color, label in (
            ([5, 0, 0], NAVY, "Starters"),
            ([8, 0, 0], "#8498a2", "Relievers"),
            ([0, 13, 11], TEAL, "Flexible"),
            ([0, 0, 2], RUST, "Closers"),
        ):
            ax.barh(labels, counts, left=left, color=color, label=label)
            left = [start + count for start, count in zip(left, counts, strict=True)]
        ax.invert_yaxis()
        ax.set(xlim=(0, 13), xlabel="Pitchers on the modeled staff")
        ax.set_xticks([0, 5, 10, 13])
        ax.legend(
            loc="upper center", bbox_to_anchor=(0.5, -0.43), ncol=4, fontsize=8, frameon=False
        )
        ax.spines[["top", "right"]].set_visible(False)
        save(fig)
        fig = page(4, "Five budgets, two talent models")
        block(fig, payroll_finding, 0.85, size=10, width=98)
        all_pairs = [
            pair(c["primary"], t)
            for mode in LABELS
            for c in payroll_results(study, mode)
            for t in ("a", "b")
        ]
        for y, mode in ((0.54, "neutral"), (0.27, "empirical")):
            ax = fig.add_axes([0.19, y, 0.70, 0.21])
            ax.set_title(LABELS[mode], loc="left", color=TEAL, weight="bold")
            forest(
                ax,
                [
                    (f"{m:.0%}", c["primary"])
                    for m, c in zip(PAYROLLS, payroll_results(study, mode), strict=True)
                ],
            )
            ax.set_xlim(
                min(p["win_delta_ci95_low"] for p in all_pairs) - 0.5,
                max(p["win_delta_ci95_high"] for p in all_pairs) + 0.5,
            )
        block(fig, "Circle = A, square = B. " + payroll_note, 0.20, size=9, width=107)
        save(fig)
        fig = page(5, "Payroll results and roster quality")
        for y, mode in ((0.65, "neutral"), (0.40, "empirical")):
            fig.text(0.08, y + 0.195, LABELS[mode], color=TEAL, fontsize=14, weight="bold")
            table(fig, PAYROLL_HEADERS, payroll_table(study, mode), [0.04, y, 0.92, 0.18])
        fig.text(
            0.08, 0.35, "Historical cohort FIP and workload", color=TEAL, fontsize=14, weight="bold"
        )
        table(fig, QUALITY_HEADERS, quality_table(study), [0.08, 0.12, 0.84, 0.20])
        save(fig)
        x_min = min(0, *(p["win_delta_ci95_low"] for p in [*a.values(), *b.values()])) - 0.5
        x_max = max(0, *(p["win_delta_ci95_high"] for p in [*a.values(), *b.values()])) + 0.5
        for number, league in ((6, "AL"), (8, "NL")):
            fig = page(number, ("American" if league == "AL" else "National") + " League results")
            entries = [
                (primary[c]["team"]["team_name"], primary[c])
                for d, codes in divisions.items()
                if d.startswith(league)
                for c in codes
            ]
            ax = fig.add_axes([0.31, 0.20, 0.58, 0.61])
            forest(ax, entries)
            ax.set_xlim(x_min, x_max)
            block(
                fig,
                "Circle = A; square = B. Both league charts share the same scale. Lines "
                "show 95% intervals. A result crossing zero is uncertain.",
                0.135,
                size=10,
                width=98,
            )
            save(fig)
            fig = page(
                number + 1, ("American" if league == "AL" else "National") + " League detail"
            )
            table(fig, header, rows[league], [0.035, 0.25, 0.93, 0.59])
            block(
                fig,
                "Staff cost is identical across strategies. Control W is estimated baseline wins. "
                "A and B columns show mean win"
                " change and confidence interval. AAA IP and IL days are changes from "
                "Control. The final column shows A at the second seed.",
                0.19,
                size=10,
                width=100,
            )
            save(fig)
        fig = page(10, "Cost, wins and workload")
        ax = fig.add_axes([0.15, 0.55, 0.73, 0.27])
        for code, result in primary.items():
            ax.scatter(
                result["roster_payroll_usd"] / 1e6, a[code]["win_delta_mean"], color=TEAL, s=25
            )
        for code in (high, low):
            ax.annotate(
                code,
                (primary[code]["roster_payroll_usd"] / 1e6, a[code]["win_delta_mean"]),
                xytext=(4, 4),
                textcoords="offset points",
                fontsize=9,
            )
        ax.axhline(0, color=MUTED, lw=1)
        ax.set(xlabel="Modeled pitching staff cost ($ millions)", ylabel="A: modeled win change")
        ax.grid(alpha=0.2)
        ax = fig.add_axes([0.15, 0.19, 0.73, 0.25])
        ax.scatter(
            [v["aaa_ip_delta_mean"] for v in a.values()],
            [v["il_days_delta_mean"] for v in a.values()],
            color=RUST,
            s=25,
        )
        ax.axhline(0, color=MUTED, lw=1)
        ax.axvline(0, color=MUTED, lw=1)
        ax.set(xlabel="A: change in emergency AAA innings", ylabel="A: change in IL days")
        ax.grid(alpha=0.2)
        block(
            fig,
            "Each dot is one club; associations are descriptive and do not establish causation.",
            0.105,
            size=10,
            width=98,
        )
        save(fig)
        fig = page(11, "What other research says")
        y = 0.85
        for title, paragraph in RESEARCH[:3]:
            fig.text(0.08, y, title, fontsize=15, color=FIELD_GREEN, weight="bold", va="top")
            y = block(fig, paragraph, y - 0.043, size=11, width=87) - 0.027
        save(fig)
        fig = page(12, "Evidence from the real game")
        y = 0.85
        for title, paragraph in RESEARCH[3:]:
            fig.text(0.08, y, title, fontsize=15, color=FIELD_GREEN, weight="bold", va="top")
            y = block(fig, paragraph, y - 0.043, size=11, width=87) - 0.027
        fig.text(
            0.08,
            y,
            "What this means for Outgetter",
            fontsize=15,
            color=FIELD_GREEN,
            weight="bold",
            va="top",
        )
        block(
            fig,
            "The simulation suggests a possible advantage from changing pitcher roles. "
            "The studies above show why the advantage might be smaller in practice and why "
            "workload safety needs separate testing. Compare a traditional staff with a "
            "limited opener pilot and the full flexible system using the same pitchers, "
            "then measure runs, wins, days of rest and injury outcomes over time.",
            y - 0.043,
            size=11,
            width=87,
        )
        save(fig)
        fig = page(13, "Audit, limits and next steps")
        y = block(fig, audit, 0.85, size=10.5, width=96)
        block(fig, limitations, y - 0.01, size=10.5, width=96)
        save(fig)
        fig = page(14, "References and reproducibility")
        y = 0.85
        for i, (label, url) in enumerate(refs, 1):
            if i == 9:
                save(fig)
                fig = page(15, "Further research and reproduction")
                y = 0.85
            y = block(fig, f"[{i}] {label}", y, size=10, width=100)
            fig.text(0.08, y + 0.008, url, fontsize=7.5, color=TEAL, url=url)
            y -= 0.032
        block(
            fig,
            "Reproduce: python docs/reports/reproduce_league_study.py --output "
            "study.json. Render: python docs/reports/render_league_study.py --evidence "
            "study.json --pdf report.pdf --markdown report.md. Requires matching local "
            "processed inputs. Public evidence records source revisions, input hashes and"
            " paired statistics.",
            y,
            size=9,
            width=106,
        )
        save(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--pdf", type=Path, required=True)
    parser.add_argument("--markdown", type=Path, required=True)
    args = parser.parse_args()
    render(json.loads(args.evidence.read_text()), args.pdf, args.markdown)


if __name__ == "__main__":
    main()
