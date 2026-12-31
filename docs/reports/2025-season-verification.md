# Season report verification

The study used the Outgetter CLI against the local processed 2025 cache, at the source revision recorded in the aggregate evidence JSON. Three fresh deterministic-seed simulations were run. The public evidence contains aggregate results only.

- Howl status was queried for ecosystem readiness. HowlCreate completed deterministic advisory exploration (no model inference); it was used to consider report framing, not to produce scientific evidence.
- HowlWriter normalized the report source and returned no style lint findings. Its numeric comparison against a rounded, labeled extraction of the aggregate evidence returned three review flags concerning the 2025 source-provenance statement and citation markers [1] and [3]. These were checked against the source revision, actual run inputs, and cited MLB glossary. No numeric simulation result remained flagged.
- HowlProof's publication integrity and manifest consistency checks returned PROVEN for the scratch publication package; all six declared files matched their SHA-256 digests. This verdict concerns package integrity, not scientific validity or live deployment.
- The five-page PDF was rendered locally from the report source and aggregate results, inspected visually and checked with PDF metadata tools.
- Outgetter's offline regression returned 42 passing tests, Ruff format and lint passed, and mypy passed.

The study remains a conditional simulation finding. It does not establish an actual MLB causal effect or clinical safety.
