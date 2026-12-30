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
