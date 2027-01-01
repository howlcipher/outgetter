# Full-league 2025 study verification

The source revision (`132c359b7132af73019c8e93620d9dff47897fa0`) and local processed-input SHA-256 hashes are recorded in `src/outgetter/web/outgetter_2025_season_evidence.json`. The earlier 150-trial and expanded 16-case reports remain in `docs/reports/` for historical comparison.

## Reproduction and statistical audit

- Executed all 30 MLB clubs freshly with 200 paired seasons at seed 777, one identical seed-777 replay, and one independent seed-2026 run per club.
- All 30 fresh club primary payloads matched their same-seed replays exactly (`30/30`), and all 90 club CLI arithmetic audits passed (`90/90`).
- All 6 prior division winners matched both prior seeds exactly (`6/6`), and all 10 retained payroll scenarios matched `docs/reports/2025-expanded-evidence.json` with identical processed-input SHA-256 hashes.
- Independent raw-trial paired recomputation passed across all 40 scenarios (`80` paired comparisons: `30` fresh clubs + `10` retained payroll cases) using Python `statistics` over trial-indexed `SeasonSimOutcome` objects.
- `render_league_study.py` regenerated both deliverables byte-for-byte across independent runs:
  - PDF (`src/outgetter/web/outgetter_2025_season_report.pdf`): `sha256:00079c9146f0e7650a826b2d692fae4c4d16e0887e802eec9f3cb494ec7680d1` (12 pages, Letter `612 x 792 pts`, `13,703` bytes searchable extracted text).
  - Markdown (`docs/reports/2025-league-season-study.md`): `sha256:feaef397e9c6bf0d69615ee6bbd3b325c2cf018ccee827df96e7869e0b88fba7`.
- Visually inspected rendered PNG pages (pages 1, 2, 5, 6, 7, 9, 10, 11, and 12) at 110 DPI: clean layout, legible charts and tables, zero clipping or overlapping labels. Extracted PDF text passed privacy scanning with zero local paths or email addresses.

## Howl workflow checks

- **HowlWriter lint (`--workflow-leakage --json`):** `0` findings (`[]`).
- **HowlWriter numeric fact-check (`--material`):** Scanned `541` detected figures against a compact evidence extract; flagged `118` (`117` `not_in_material`, `1` `said_of_something_else`), principally year labels, citation bracket numbers, derived division/league aggregates, and compact-format differences rather than contradictions with the underlying 40-case raw-trial audit. The numeric-context heuristic is advisory, not a scientific proof.
- **HowlProof publication evaluation (`hp-20270101-180312-1e2f67873601`, profile `publication`):** Verdict **`PROVEN`** (`2/2` checks `VERIFIED`: `publication.package.integrity` over 10 files and `publication.manifest.consistency` over all 9 manifest SHA-256 entries, `0` findings, target tree digest unchanged). **Scope limitation:** HowlProof proves package layout completeness and SHA-256 manifest consistency only; it does not prove MLB model validity, causal injury claims, or real-world staffing suitability.

## Test impact

`tests/test_site_builder.py` validates the updated report links, PDF signature, `outgetter.league_season_study/v1` schema, all 40 cases, 30 club primary replay digests, `10` retained payroll scenarios matched to `docs/reports/2025-expanded-evidence.json`, `90` CLI arithmetic checks, `80` raw-trial paired recomputations, division completeness across all 30 MLB clubs, and sub-cent (`$0.005`) equal-payroll equality across strategies.

## January 1, 2027 research and design revision

The audited 40-case evidence JSON is unchanged. The revised report adds four references and five research perspectives, including evidence that earlier starter removal can reduce immediate runs without improving game-win probability, contrasting observational workload studies, and MLB's opener experience. The baseball-field cover, cream scorecard pages and clearer explanations were rendered from the same evidence. All 15 pages were visually inspected, with additional full-size checks of the summary and methodology.

- Revised PDF SHA-256: `62ad5f78a365e61aa00936d255813eaaaafe2dbd4e8ae8c3b79de172bf92b540`.
- Revised Markdown SHA-256: `bfa83ae7d9132132e3a086f163e68a595d0dd084b71bf7e2d4036fd6eb0ba629`.
- Both outputs reproduced byte-for-byte. HowlWriter lint returned zero findings.
- HowlProof publication integrity/manifest evaluation `hp-20270101-205337-5be59d9940d7` returned PROVEN for the package checks.
- Ruff formatting and lint, mypy, and all 42 pytest tests passed. Existing site-builder coverage verifies delivery of the PDF and unchanged audited aggregate evidence. No runtime or simulator behavior was changed.
