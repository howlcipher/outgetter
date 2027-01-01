# Five-Year Simulation vs. Reality Verification Record (2022–2026)

Source revision: `d3146d45c5733935ea4893736d4643391cf36090` (`main` after PR #3 merge).

## Frozen deliverable digests

| Artifact | Path | SHA-256 | Size |
| --- | --- | --- | ---: |
| Editable Markdown report | `docs/reports/2022-2026-sim-vs-reality-study.md` | `b4c4c2256e1dcd925f9a6129da30d951e2c184f1de8fd43041b81d1ae6048a2c` | 16,123 bytes |
| HowlWriter-rendered PDF report | `src/outgetter/web/outgetter_sim_vs_reality_2022_2026_report.pdf` | `b44e0902655920a7cc87fa4a510cf680e65060c8603210e098a9cca7c02caabf` | 706,943 bytes |
| Aggregate evidence JSON | `src/outgetter/web/outgetter_sim_vs_reality_2022_2026_evidence.json` | `ce009150549f22bf0cd580daf2a0151ad8e5f3692441b81389952a93543f77fb` | 349,366 bytes |

PDF metadata: Letter (`612 x 792 pts`), `10` pages, `14,327` bytes searchable extracted text, privacy scan clean (`0` local paths or personal email matches). Visually inspected all 5 generated PNG figures (`fig1`–`fig5`, adjusted `fig1` outlier annotations to avoid overlapping scatter dots) and rendered PDF pages (`page-01`, `page-02`, `page-03`, `page-06`, `page-07`, `page-08`, `page-09`, `page-10`).

## Simulation and statistical audit

- **Coverage:** All `30` MLB clubs across `5` regular seasons (`2022–2026`, `150` club-seasons, `12,148` completed MLB games) using `prior_season_lagged` IL rates (`2021` lag seed) and `60` paired Common-Random-Numbers trials per club-season.
- **Raw-trial audit (`PASS`):** Independent Python `statistics` recomputation over trial-indexed `SeasonSimOutcome` objects matched all `300` paired comparisons (`150` Treatment A + `150` Treatment B vs. Control) within tolerance `0.0001`.
- **Reproducibility audit (`15/15`):** Stratified low/median/high payroll club-seasons per year replayed bit-for-bit identically (`exact_replay_matches == 15`). Earlier execution caught a 4-decimal rounding bug in the replay caller (`season_lg_rpgs` vs. full-precision `lg_rpg`); fixed before generating the frozen evidence JSON.
- **Alternate-seed stability (`3/15`):** Independent alternate seed (`2026`) shifted 3 of 15 stratified confidence-interval classifications.
- **Input integrity:** SHA-256 hashes of all processed inputs matched before and after the run (`input_hashes_unchanged == True`).

## HowlWriter checks

- **Renderer:** Native `howlwriter.rendering.pdf.PdfRenderer` (headless Chromium backend) with `RenderContext` embedding all 5 PNG figures, clickable references, page numbers, and AI-use disclosure.
- **Linter (`lint --workflow-leakage --json`):** Cleared `AI_STYLE_GENERIC_INTENSIFIER` (`essential`) and trimmed bolding from `45` to `19` spans. Final run reported `2` `LEAK_MODEL_SELF_REFERENCE` errors (naming `HowlWriter` inside Section 5 as requested for this verification report) and `1` `AI_STYLE_EXCESSIVE_BOLD` warning (`19` spans).
- **Numeric fact-check (`fact-check --material --json`):** Scanned `668` detected figures against `/tmp/outgetter-svr-facts.txt` (`388` advisory heuristic flags, primarily year labels, bracketed citations, and rounded/formatted table values reviewed against the raw-trial evidence JSON; not a standalone scientific proof).
- **Document evaluation (`evaluate --json`):** Deterministic offline evaluation (`model_calls: 0`, `1,094` body words; `naturalness` reported `UNAVAILABLE` because no private personal voice calibration profile was requested).

## HowlProof checks and defect remediation

### Publication profile

- **Initial run (`hp-20270101-182004-da80999a016b`):** Verdict **`REJECT`** (`HP-OPS-0001`, HIGH): `publication.package.integrity` verified all `5` high-resolution PNG dimensions (`width >= 1200, height >= 675`) and `publication.manifest.consistency` verified `13/13` SHA-256 digests, but flagged missing `image_alt.txt` inside `figures/sim_vs_reality_2022_2026/`.
- **Remediation:** Added `docs/reports/figures/sim_vs_reality_2022_2026/image_alt.txt` containing screen-reader alt descriptions for all 5 figures (`fig1`–`fig5`) and rebuilt the package manifest (`14` entries).
- **Final run (`hp-20270101-182148-a6b801cbff03`):** Verdict **`PROVEN`** (`2/2` checks `VERIFIED`: `publication.package.integrity` over `15` files / `5` images and `publication.manifest.consistency` over `14/14` SHA-256 entries, `0` findings, target tree digest unchanged).

### Research claim-bundle profile

- **Operator acquisition:** `acq-d42632f083a71b7e` (`OPERATOR_FILE`, `content_sha256: 807fb8dadc505f1ab1e00b3f2381160f09b673464591ccde6aadc7e28ba3e38f`, `4,310` bytes).
- **Evaluation (`hp-20270101-181932-4797fc691183`):** Verdict **`INSUFFICIENT_EVIDENCE`** (`6/8` checks `VERIFIED`, `0` `FAILED`, `1` `UNAVAILABLE`, `1` `SKIPPED`, `0` findings):
  - `research.claims.bundle`: `VERIFIED`
  - `c001` (Control RA Pearson `r = 0.8087`): `VERIFIED` (`SOURCE_VERIFIED_SCOPED`, `OPERATOR_ATTESTED_FILE`, `real_world_truth: UNRESOLVED`)
  - `c002` (Control RA bias `+38.0` runs): `VERIFIED` (`SOURCE_VERIFIED_SCOPED`, `OPERATOR_ATTESTED_FILE`, `real_world_truth: UNRESOLVED`)
  - `c003` (Extra innings bias `+6.8` innings): `VERIFIED` (`SOURCE_VERIFIED_SCOPED`, `OPERATOR_ATTESTED_FILE`, `real_world_truth: UNRESOLVED`)
  - `c004` (Out-Getter mean win delta `+2.400` wins): `VERIFIED` (`SOURCE_VERIFIED_SCOPED`, `OPERATOR_ATTESTED_FILE`, `real_world_truth: UNRESOLVED`)
  - `c005` (`757.9 - 719.8 ≈ 38.1` arithmetic check): `VERIFIED` (`DETERMINISTIC_CHECK_ONLY`, `NOT_EXAMINED`)
  - `c006` (live 2027 MLB adoption forecast): `UNAVAILABLE` (hypothesis cannot be proven offline)
  - `c007` (pilot recommendation): `SKIPPED` (`value judgments and forecasts cannot be established by an automated check`)

## What HowlProof proves vs. does not prove

- **Proves:** Frozen publication package completeness, PNG header/dimension validity, presence of screen-reader alt text, exact SHA-256 manifest match, internal arithmetic consistency (`c005`), and structural alignment between scoped claims (`c001`–`c004`) and the operator-attested evidence sheet (`acq-d42632f083a71b7e`).
- **Does not prove:** Real-world predictive validity of FIP-based simulations, absence of selection bias or unmodeled biomechanics/defense effects, clinical pitcher injury safety, or future MLB standings. `real_world_truth` remains `UNRESOLVED` for empirical claims and `corroborated` remains `false`.

## Test impact

`tests/test_site_builder.py` asserts presence of both new GitHub Pages downloads (`outgetter_sim_vs_reality_2022_2026_report.pdf` starting with `%PDF-`, and `outgetter_sim_vs_reality_2022_2026_evidence.json`), `capabilities.json` endpoint keys, HTML links, `outgetter.sim_vs_reality_study/v1` schema, `5` seasons (`2022–2026`), `150` club-seasons, `raw_trial_audit.status == "PASS"` (`300` paired comparisons), `exact_replay_matches == 15`, and absence of private local paths.
