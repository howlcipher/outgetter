# AI Adoption Guide — Tapping Into `outgetter`

`outgetter` (`v0.4.0`) exposes a single offline analytical core across four interfaces: the shareable mobile-first GitHub Pages demo (with public read-only HTTPS JSON), the 4-tab Streamlit dashboard for human viewers, the `outgetter-ai` CLI for coding agents, and the zero-dependency `outgetter-api` localhost HTTP server (with OpenAPI 3.1.0 discovery) for HTTP-capable tools.

## 0. Public Read-Only HTTPS Endpoints (Zero Install)

Any web-capable AI agent can read the latest committed `data/demo/` evidence directly:

- `https://howlcipher.github.io/outgetter/api/v1/capabilities.json` (`outgetter.capabilities/v1`)
- `https://howlcipher.github.io/outgetter/api/v1/brief.json` (Talent-Neutral `outgetter.summary/v1`)
- `https://howlcipher.github.io/outgetter/api/v1/brief-empirical.json` (Empirical `outgetter.summary/v1`)
- `https://howlcipher.github.io/outgetter/api/v1/review.json` (`outgetter.review/v1`)
- `https://howlcipher.github.io/outgetter/api/v1/teams.json` (`outgetter.teams/v1`)
- `https://howlcipher.github.io/outgetter/openapi.json` (OpenAPI 3.1.0)

## 1. CLI Workflow (`outgetter-ai`)

All diagnostic logging routes to `stderr` so `stdout` remains pure, parseable JSON when `--json` is passed.

```bash
# 1. Inspect capabilities, schemas, parameter bounds, and glossary
outgetter-ai describe --json

# 2. Retrieve summary briefs and deterministic 5-check evidence scorecard
outgetter-ai summary --season all --mode talent_neutral --json
outgetter-ai summary --season 2025 --mode empirical_cohorts --json
outgetter-ai review --season all --json

# 3. Inspect 30-team MLB same-roster replay or run one club live
outgetter-ai teams --season 2025 --json
outgetter-ai team --team DET --season 2025 --n-seasons 150 --note "Check DET rotation flexibility" --json

# 4. Execute a bounded equal-payroll CRN simulation (requires data/processed/)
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

# 5. Record a structured AI analyst opinion and read back the journal
outgetter-ai note \
  --actor my-agent \
  --verdict APPROVE_WITH_CAVEATS \
  --summary "Talent-Neutral edge holds across bootstrap; Empirical FIP gap requires starter conversion." \
  --caveat "Spotrac covers ~76% of 2025 arms" \
  --next-experiment "Evaluate converting top-3 starters on contending clubs" \
  --json
outgetter-ai journal --limit 10 --json
```

## 2. Localhost HTTP API (`outgetter-api` / `outgetter-ai serve`)

Start the server bound strictly to loopback:

```bash
outgetter-api --host 127.0.0.1 --port 8765
```

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/health` | Readiness, version, `data_source` (`processed`/`demo`), and cached seasons |
| `GET` | `/openapi.json` | Machine-readable OpenAPI 3.1.0 specification |
| `GET` | `/api/v1/capabilities` | Versioned schemas, parameter bounds, glossary, and guardrails |
| `GET` | `/api/v1/brief?season=all&mode=talent_neutral` | Full brief with paired CIs, realism audit, bootstrap, and payroll elasticity |
| `GET` | `/api/v1/review?season=all` | Deterministic 5-check evidence scorecard (`outgetter.review/v1`) |
| `GET` | `/api/v1/teams?season=2025` | 30 canonical MLB clubs and cached same-roster replay summary |
| `GET` | `/api/v1/journal?limit=20` | Newest JSONL run-journal & AI opinion records (`1 <= limit <= 200`) |
| `POST` | `/api/v1/journal` | Append structured AI analyst opinion (`<= 16 KB`, returns `201`) |
| `POST` | `/api/v1/simulate` | Bounded equal-payroll CRN simulation (`<= 64 KB` JSON body) |
| `POST` | `/api/v1/team-simulate` | Same-roster simulation for one MLB club (`<= 64 KB` JSON body) |

Example team simulation + opinion writeback:

```bash
curl -s http://127.0.0.1:8765/api/v1/team-simulate \
  -H 'Content-Type: application/json' \
  -d '{"team":"DET","season":2025,"n_seasons":100,"notes":"API team check"}'

curl -s http://127.0.0.1:8765/api/v1/journal \
  -H 'Content-Type: application/json' \
  -d '{"actor":"local-llm","verdict":"APPROVE_WITH_CAVEATS","summary":"Verified DET same-roster gain."}'
```

## 3. Versioned JSON Schemas

- `outgetter.capabilities/v1` — discovery metadata, CLI/HTTP routes, parameter bounds, shared `glossary`, and `ai_opinion_guardrails`.
- `outgetter.summary/v1` — `strategies`, `paired_comparisons` (95% CI + `prob_treatment_wins`), `mlb_realism_audit`, `roster_bootstrap_summary`, `payroll_elasticity`, `sensitivity_bounds`, `empirical_calibration`, `plain_english_summary`, `caveats`, and `ai_opinion_questions`.
- `outgetter.review/v1` — `verdict` (`SUPPORTED`, `SUPPORTED_CONDITIONALLY`, `INCONCLUSIVE`, `FALSIFIED`), 5 quantitative `checks`, `supporting_evidence`, `counter_evidence_and_risks`, and `recommended_next_experiments`.
- `outgetter.teams/v1` — 30 canonical MLB clubs (`team_id`, `team_abbr`, `team_name`) plus cached same-roster replay rows and summary stats.
- `outgetter.simulation/v1` & `outgetter.team_simulation/v1` — validated inputs, strategy summaries, paired CRN comparisons, club roster (for team runs), `elapsed_seconds`, and journal write confirmation.
- `outgetter.journal_entry/v1` & `outgetter.journal_write/v1` — append-only structured records separating `event_type="ai_opinion"` from simulation logs (`baseline_run`, `ai_simulation`, `team_simulation`).

## 4. Opinion & Reasoning Guide for AI Agents

1. **Run `/api/v1/review` or `outgetter-ai review --json` first:** Report the verdict and any `WARN` checks transparently.
2. **Always contrast `empirical_cohorts` vs. `talent_neutral` (and `team_replay`):** Real MLB swingmen trail starters on FIP; same-roster 30-team replay holds the exact 13 players constant.
3. **Cite uncertainty, not just point estimates:** Include `win_delta_ci95_low` / `win_delta_ci95_high`, `prob_treatment_wins`, and `roster_bootstrap_summary`.
4. **Stay inside supported claims:** Avoid claiming guaranteed MLB wins, biomechanical injury causation, or exact Spotrac valuations for rows tagged `estimated_market_model`.
5. **Close the loop:** Record concise, honest opinions via `outgetter-ai note` or `POST /api/v1/journal` (valid verdicts: `SUPPORT_HYPOTHESIS`, `APPROVE_WITH_CAVEATS`, `SKEPTICAL`, `REJECT`, `NEEDS_MORE_DATA`).

## 5. Security & Operational Guardrails

- Binds only to `127.0.0.1`, `localhost`, or `::1` unless `--allow-remote` is explicitly passed.
- Zero credentials, zero external network calls at runtime, zero subprocess/shell execution from request fields.
- Request bodies capped (`64 KB` simulation, `16 KB` journal opinion -> `413`), strict numeric/verdict bounds (`400`), and missing caches fail closed (`503`).
