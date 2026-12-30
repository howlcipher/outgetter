# AI Adoption Guide — Tapping Into `outgetter`

`outgetter` exposes a single offline analytical core across three interfaces: the Streamlit dashboard for human viewers, the `outgetter-ai` CLI for coding agents, and the zero-dependency `outgetter-api` localhost HTTP server for HTTP-capable tools.

## 1. CLI Workflow (`outgetter-ai`)

All diagnostic logging routes to `stderr` so `stdout` remains pure, parseable JSON when `--json` is passed.

```bash
# 1. Inspect capabilities, schemas, parameter bounds, and glossary
outgetter-ai describe --json

# 2. Retrieve a summary brief (falls back cleanly to data/demo/ when uncached)
outgetter-ai summary --season all --mode talent_neutral --json
outgetter-ai summary --season 2025 --mode empirical_cohorts --json

# 3. Execute a bounded Common-Random-Numbers simulation (requires data/processed/)
outgetter-ai simulate \
  --season 2025 \
  --budget-5d 85 \
  --budget-3d 45 \
  --side-session-cap 22 \
  --hybrid-closers 2 \
  --payroll-mult 1.0 \
  --n-seasons 150 \
  --note "Test tighter 5-day budget with live side-sessions enabled" \
  --json

# 4. Read the local JSONL run journal
outgetter-ai journal --limit 10 --json
```

## 2. Localhost HTTP API (`outgetter-api` / `outgetter-ai serve`)

Start the server bound strictly to loopback:

```bash
outgetter-api --host 127.0.0.1 --port 8765
```

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/health` | Readiness, `data_source` (`processed`/`demo`), and cached seasons |
| `GET` | `/api/v1/capabilities` | Versioned schemas, parameter bounds, glossary, and guardrails |
| `GET` | `/api/v1/brief?season=all&mode=talent_neutral` | Full brief with paired CIs, realism audit, bootstrap, and caveats |
| `GET` | `/api/v1/journal?limit=20` | Newest JSONL run-journal records (`1 <= limit <= 200`) |
| `POST` | `/api/v1/simulate` | Bounded offline CRN simulation (`<= 64 KB` JSON body) |

Example request:

```bash
curl -s http://127.0.0.1:8765/api/v1/simulate \
  -H 'Content-Type: application/json' \
  -d '{"season":2025,"rolling_5day_max_pitches":85,"live_side_session_max_pitches":22,"n_seasons":100,"notes":"API smoke"}'
```

## 3. Versioned JSON Schemas

- `outgetter.capabilities/v1` — discovery metadata, CLI/HTTP routes, parameter bounds, shared `glossary`, and `ai_opinion_guardrails`.
- `outgetter.summary/v1` — `strategies`, `paired_comparisons` (95% CI + `prob_treatment_wins`), `mlb_realism_audit`, `roster_bootstrap_summary`, `sensitivity_bounds`, `empirical_calibration`, `plain_english_summary`, `caveats`, and `ai_opinion_questions`.
- `outgetter.simulation/v1` — `inputs`, `summaries`, `paired_comparisons`, `plain_english_summary`, `caveats`, `elapsed_seconds`, `journal_logged`, and `journal_path`.
- `outgetter.journal_entry/v1` — `timestamp_utc`, `event_type`, `actor`, `season`, `mode`, `data_source`, `params`, `metrics`, `notes`, and `elapsed_seconds`.

## 4. Opinion & Reasoning Guide for AI Agents

When asked to deliver an opinion on `outgetter` outputs:

1. **Check `data_source` and `mlb_realism_audit` first:** Explicitly state whether you read `processed` or `demo`, and check `ra_diff_vs_mlb` and `extra_inn_diff_vs_mlb` before drawing strategic conclusions.
2. **Always contrast `empirical_cohorts` vs. `talent_neutral`:** Real MLB swingmen carry weaker baseline FIP than starters; conflating Empirical rosters with pure deployment strategy produces misleading advice.
3. **Cite uncertainty, not just point estimates:** Report `win_delta_ci95_low` / `win_delta_ci95_high`, `prob_treatment_wins`, and `roster_bootstrap_summary` (`share_rosters_favoring_a`).
4. **Stay inside supported claims:** Avoid claiming guaranteed MLB wins, biomechanical injury causation, or exact Spotrac contract truth for rows marked `estimated_market_model`.
5. **Log simulation notes:** Pass `--note` (CLI) or `"notes"` (HTTP) explaining *why* a run was executed so subsequent human or AI reviewers can trace the experiment in `logs/run_journal.jsonl`.

## 5. Security & Operational Guardrails

- Binds only to `127.0.0.1`, `localhost`, or `::1` unless `--allow-remote` is explicitly passed.
- Zero credentials, zero external network calls at runtime, zero subprocess/shell execution from request fields.
- Request body capped at `65,536` bytes (`413`), strict numeric parameter bounds (`400`), and missing caches fail closed (`503`).
