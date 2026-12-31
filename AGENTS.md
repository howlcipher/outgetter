# AGENTS.md — AI Agent Guide for `outgetter`

`outgetter` (`v0.4.0`) is a reproducible, offline-first MLB pitching-staff Monte Carlo simulator, 30-team same-roster explorer, shareable GitHub Pages demo (<https://howlcipher.github.io/outgetter/>), and Streamlit dashboard. Any AI coding agent (Claude Code, Codex, Antigravity, OpenCode, Gemini CLI, or a local model) can fetch the public HTTPS JSON endpoints directly or run deterministic evidence checks locally without external API calls or credentials.

## Quickstart Commands

```bash
# Public zero-install HTTPS JSON endpoints (GitHub Pages)
curl -sSf https://howlcipher.github.io/outgetter/api/v1/review.json
curl -sSf https://howlcipher.github.io/outgetter/api/v1/brief.json
curl -sSf https://howlcipher.github.io/outgetter/api/v1/teams.json

# Build the static GitHub Pages bundle locally
.venv/bin/outgetter-site --data-dir data/demo --output-dir site

# Discover capabilities, schemas, OpenAPI, and glossary
.venv/bin/outgetter-ai describe --json

# Pull structured + plain-English briefs and automated 5-check evidence review
.venv/bin/outgetter-ai summary --season all --mode talent_neutral --json
.venv/bin/outgetter-ai review --season all --json

# Explore all 30 MLB teams or replay one real club's exact top-13 pitchers
.venv/bin/outgetter-ai teams --season 2025 --json
.venv/bin/outgetter-ai team --team DET --season 2025 --n-seasons 150 --json

# Run a bounded offline equal-payroll simulation (appends logs/run_journal.jsonl)
.venv/bin/outgetter-ai simulate --season 2025 --budget-5d 85 --side-session-cap 22 --n-seasons 150 --json

# Append a structured AI analyst opinion (kept separate from simulation logs)
.venv/bin/outgetter-ai note --actor my-agent --verdict APPROVE_WITH_CAVEATS --summary "..." --json

# Inspect recent structured run-journal entries
.venv/bin/outgetter-ai journal --limit 20 --json

# Start the loopback-only HTTP JSON API (+ GET /openapi.json)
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
- **Data fallback:** `data/processed/` holds full local 2021–2026 caches (gitignored). Fresh clones fall back automatically to the compact committed `data/demo/` bundle (`data_source: "demo"`), where read endpoints work and live simulations return `503` / `FileNotFoundError` cleanly.
- **Two-way journal convention:** Diagnostic logs write to `stderr`; pure JSON writes to `stdout`. Simulation runs (`baseline_run`, `ai_simulation`, `team_simulation`) and AI opinions (`ai_opinion`) append versioned `outgetter.journal_entry/v1` JSONL rows to `logs/run_journal.jsonl` (gitignored, override via `OUTGETTER_JOURNAL_PATH`).
- **Interpretation guardrails:** Always inspect `outgetter-ai review --json`, `mlb_realism_audit`, `empirical_cohorts` vs. `talent_neutral`, and `roster_bootstrap_summary` before offering opinions. See `docs/AI_ADOPTION.md`.
- **Public-repo hygiene:** Never commit local filesystem paths, private planning URLs, tokens, or `data/raw/`, `data/processed/`, or `logs/`.
