"""Structured logging and append-only JSONL run journal for human and AI traceability.

Writes diagnostic logs strictly to ``sys.stderr`` so CLI ``--json`` payloads on
``sys.stdout`` stay machine-clean, and appends versioned run records to
``logs/run_journal.jsonl`` (overrideable via ``OUTGETTER_JOURNAL_PATH``).
"""

from __future__ import annotations

import json
import logging
import os
import sys
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

DEFAULT_JOURNAL_PATH = Path("logs/run_journal.jsonl")
JOURNAL_SCHEMA = "outgetter.journal_entry/v1"
VALID_OPINION_VERDICTS = frozenset(
    {
        "SUPPORT_HYPOTHESIS",
        "APPROVE_WITH_CAVEATS",
        "SKEPTICAL",
        "REJECT",
        "NEEDS_MORE_DATA",
    }
)


def resolve_journal_path(path: Path | None = None) -> Path:
    """Resolve the active JSONL run-journal path."""
    if path is not None:
        return path
    env_override = os.environ.get("OUTGETTER_JOURNAL_PATH", "").strip()
    return Path(env_override) if env_override else DEFAULT_JOURNAL_PATH


def configure_logging(level: int = logging.INFO) -> logging.Logger:
    """Configure the ``outgetter`` logger to emit structured lines to ``stderr``."""
    logger = logging.getLogger("outgetter")
    logger.setLevel(level)
    if not logger.handlers:
        handler = logging.StreamHandler(stream=sys.stderr)
        handler.setFormatter(
            logging.Formatter(
                "%(asctime)s %(levelname)s %(name)s: %(message)s", "%Y-%m-%dT%H:%M:%SZ"
            )
        )
        logger.addHandler(handler)
        logger.propagate = False
    return logger


@dataclass(frozen=True)
class JournalEntry:
    """Versioned record describing a baseline run, AI simulation, or audit note."""

    event_type: str
    actor: str
    season: str
    mode: str
    data_source: str
    params: dict[str, object] = field(default_factory=dict)
    metrics: dict[str, object] = field(default_factory=dict)
    notes: str = ""
    elapsed_seconds: float = 0.0
    schema: str = JOURNAL_SCHEMA
    timestamp_utc: str = field(
        default_factory=lambda: datetime.now(UTC).isoformat(timespec="seconds")
    )

    def to_json_line(self) -> str:
        return json.dumps(asdict(self), sort_keys=True)


def append_journal_entry(entry: JournalEntry, path: Path | None = None) -> Path:
    """Append one JSONL entry to the run journal, creating parent directories."""
    target = resolve_journal_path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", encoding="utf-8") as fh:
        fh.write(entry.to_json_line() + "\n")
    return target


def read_journal_entries(
    path: Path | None = None,
    limit: int = 20,
) -> list[dict[str, object]]:
    """Read up to the newest ``limit`` valid entries from the JSONL run journal."""
    target = resolve_journal_path(path)
    if limit <= 0 or not target.is_file():
        return []
    entries: list[dict[str, object]] = []
    for raw_line in target.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        try:
            parsed = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            entries.append(parsed)
    return list(reversed(entries[-limit:]))


def append_ai_opinion(
    actor: str,
    verdict: str,
    summary: str,
    season: str = "all",
    mode: str = "talent_neutral",
    data_source: str = "processed",
    caveats_noted: list[str] | None = None,
    recommended_next_experiment: str = "",
    path: Path | None = None,
) -> tuple[JournalEntry, Path]:
    """Validate and append a structured AI analyst opinion entry to the run journal."""
    clean_actor = str(actor).strip()
    if not clean_actor or len(clean_actor) > 80:
        raise ValueError("actor must be a non-empty string up to 80 characters")

    clean_verdict = str(verdict).strip().upper()
    if clean_verdict not in VALID_OPINION_VERDICTS:
        allowed = ", ".join(sorted(VALID_OPINION_VERDICTS))
        raise ValueError(f"invalid verdict {verdict!r}; expected one of: {allowed}")

    clean_summary = str(summary).strip()
    if not clean_summary or len(clean_summary) > 1500:
        raise ValueError("summary must be a non-empty string up to 1500 characters")

    clean_caveats: list[str] = []
    if caveats_noted is not None:
        if len(caveats_noted) > 8:
            raise ValueError("caveats_noted may contain at most 8 items")
        for item in caveats_noted:
            txt = str(item).strip()
            if len(txt) > 250:
                raise ValueError("each caveat must be at most 250 characters")
            if txt:
                clean_caveats.append(txt)

    clean_next = str(recommended_next_experiment).strip()
    if len(clean_next) > 400:
        raise ValueError("recommended_next_experiment must be at most 400 characters")

    entry = JournalEntry(
        event_type="ai_opinion",
        actor=clean_actor,
        season=str(season),
        mode=str(mode),
        data_source=str(data_source),
        params={
            "verdict": clean_verdict,
            "caveats_noted": clean_caveats,
            "recommended_next_experiment": clean_next,
        },
        metrics={},
        notes=clean_summary,
    )
    written_path = append_journal_entry(entry, path=path)
    return entry, written_path
