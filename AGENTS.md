# AGENTS.md — AI Agent Guide for `outgetter`

`outgetter` is a reproducible, offline-first MLB pitching-staff Monte Carlo simulator and Streamlit dashboard. Any AI coding agent (Claude Code, Codex, Antigravity, OpenCode, Gemini CLI, or a local model) can read its results, run bounded simulations, and verify changes without external API calls or credentials.

## Quickstart Commands

```bash
# Discover capabilities, parameter bounds, schemas, and glossary
.venv/bin/outgetter-ai describe --json

# Pull a structured + plain-English brief matching the dashboard
.venv/bin/outgetter-ai summary --season all --mode talent_neutral --json
.venv/bin/outgetter-ai summary --season 2025 --mode empirical_cohorts --json

# Run a bounded offline Common-Random-Numbers simulation (appends logs/run_journal.jsonl)
.venv/bin/outgetter-ai simulate --season 2025 --budget-5d 85 --side-session-cap 22 --n-seasons 150 --json

# Inspect recent structured run-journal entries
.venv/bin/outgetter-ai journal --limit 20 --json

# Start the loopback-only HTTP JSON API (default 127.0.0.1:8765)
.venv/bin/outgetter-api --host 127.0.0.1 --port 8765
```

## Verification Gates

```bash
.venv/bin/ruff format --check .
.venv/bin/ruff check .
.venv/bin/mypy src tests app
.venv/bin/pytest -q
```

## Architecture & Data Rules

- **Offline runtime:** Runtime code (`app/dashboard.py`, `outgetter-ai`, `outgetter-api`, `pytest`) never hits MLB Stats API, Statcast, or Spotrac.
- **Data fallback:** `data/processed/` holds full local 2022–2026 caches (gitignored). Fresh clones fall back automatically to the compact committed `data/demo/` bundle (`data_source: "demo"`), where read endpoints work and live simulations return `503` / `FileNotFoundError` cleanly.
- **Journal convention:** Diagnostic logs write to `stderr`; pure JSON writes to `stdout`. Baseline and AI simulation runs append versioned `outgetter.journal_entry/v1` JSONL rows to `logs/run_journal.jsonl` (gitignored, override via `OUTGETTER_JOURNAL_PATH`).
- **Interpretation guardrails:** Always inspect `mlb_realism_audit`, compare `empirical_cohorts` vs. `talent_neutral`, and check `roster_bootstrap_summary` before offering strategic opinions. See `docs/AI_ADOPTION.md`.
- **Public-repo hygiene:** Never commit local filesystem paths, private planning URLs, tokens, or `data/raw/`, `data/processed/`, or `logs/`.
