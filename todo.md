# AEGIS integration TODO

Latest local acceptance on 2026-12-02 supersedes the November host blockers. The Docker image built and served the integrated browser workflow. The public archive analysis passed 11 checks, all 12 exported images verified, and the empty-cache replay reported zero differences. See [release acceptance](docs/RELEASE_ACCEPTANCE_2026-12-02.md).

Current execution order and acceptance gates: [project-by-project completion plan](docs/PROJECT_COMPLETION_PLAN.md). The historical checklist below remains a requirements inventory; current project status is tracked in that plan.

Updated: 2026-11-26

Goal: bring the useful capabilities of Proof of Forest, Tomorrow's Reserve,
Eco-Planner, Ingot and EmbedProof into AEGIS with traceable inputs, honest
outputs and reproducible checks. A working demo or passing unit test alone
does not establish measured environmental impact or production readiness.

## How every phase must be completed

1. Analyse donor code and the corresponding AEGIS path.
2. Record what will be extracted, adapted or independently implemented.
3. Retain applicable code/data attribution and document assumptions.
4. Implement the engine, API and relevant user workflow.
5. Test both valid inputs and deliberate failures/tampering.
6. Analyse the actual outputs and compare them with donor behavior.
7. Fix discrepancies and rerun the affected tests.
8. Run an integration test and record its command, environment and result.
9. Check limitations shown in API/UI/docs against actual behavior.
10. Mark the phase complete only when its acceptance gates are evidenced.

Status vocabulary: NOT STARTED / IN PROGRESS / IMPLEMENTED, UNVERIFIED /
LOCALLY VERIFIED / EXTERNALLY VERIFIED. A dependency error is neither a
passing test nor an application assertion failure. Synthetic fixtures must
always be identified; network errors must never silently become observations.

## Current baseline

- [x] Inventory main AEGIS plus the five donor projects.
- [x] Write capability audit: `../PROJECT_CAPABILITY_AUDIT.md`.
- [x] Identify false-success risks in legacy satellite/Panda MRV paths.
- [x] Create this ordered implementation/test/review checklist.
- [x] Inventory current uncommitted modules against this plan; reconciled across completion records.
- [x] Record a reproducible dependency/environment setup and baseline test result.

Existing work is partial: `forest.py`, `forest_worker.py`, `forest_engine/`,
`routes/forest.py`, the Forest Evidence panel and tests exist. Additional
uncommitted water/planning/accounting/bundle modules and an integrated router
also exist. Their presence is not proof of completed donor integration.
There is also a `satellite_verification/` directory: establish one authoritative
satellite engine before declaring Phase 1 complete.

## Phase 0: common truth and integration contracts [LOCALLY VERIFIED]

- [x] Define shared asset ID, geometry hash, observation period, claim type and units.
- [x] Define source ID, acquisition time, source hash, method/version and code/model hash.
- [x] Keep observed, supplied, modeled, synthetic and unavailable data distinct.
- [x] Distinguish computation completed, scientific checks passed, report hash matched,
      independently reproduced, reviewer approved and transaction confirmed.
- [x] Prevent simulated or missing evidence from authorizing credit issuance/payout.
- [x] Remove or quarantine fabricated transaction/CID success identifiers in affected flows.
- [x] Preserve old report/digest versions when introducing new serialization rules.
- [x] Establish stable asset/period claim identity; a new UUID cannot reset an allowance.
- [x] Review licence files: AEGIS Apache-2.0, Eco-Planner AGPL-3.0, other four donors MIT.
- [x] Preserve donor notices. Clean-room independent Apache-2.0 implementation used for Eco-Planner concepts (`docs/ECO_PLANNER_COMPLETION.md`).
- [x] Test offline data, missing stages, wrong units and changed source bytes.
- [x] Review outputs, correct misleading labels, then retest.

Gate: every result explains what its evidence establishes, and what remains unverified.

## Phase 1: Proof of Forest satellite verification [LOCALLY COMPLETE - CHROME UI BLOCKED]

### Analyse and extract

- [x] Inspect catalog discovery, raster reads, NDVI/control comparison and reproduction.
- [x] Identify donor dry-season self-comparison and centroid-only tile limitations.
- [x] Retain MIT licence and original attribution alongside extracted files.
- [x] Consolidate duplicate satellite implementations and choose a versioned method ID.
- [x] Compare copied engine behavior against the donor, recording deliberate differences (`docs/PROOF_OF_FOREST_COMPLETION.md`, `docs/validation/forest-extraction-manifest.json`).

### Implement

- [x] Read actual Sentinel-2 red/NIR/SCL pixels with scale/offset correction.
- [x] Mask clouds, shadows and no-data; document why the vegetation mask excludes water.
- [x] Validate Polygon shape, bounds, area, vertex count and supported tile coverage.
- [x] Require same-season baseline/monitoring windows in chronological order.
- [x] Require a separate later, locally appropriate dry-season observation.
- [x] Calculate project change minus surrounding control change.
- [x] Enforce project AND control coverage plus sufficient independent scenes.
- [x] Implement scene-pair P10 robustness, boundary shifts and seeded placebo checks.
- [x] Enforce dry-season scene/coverage requirements; missing evidence must fail.
- [x] Produce rejected reports without crashes when results are non-finite/unavailable.
- [x] Retain source scene IDs, times, assets, scale/offset and methodology parameters.
- [x] Pin replay to the report's scene manifest; validate archive URLs before fetching.
- [x] Keep exact report hashing separate from attestation and image-integrity checks.
- [x] Implement bounded background jobs, timeouts, persistence and explicit failure states.
- [x] Complete Forest Evidence UI: request, polling, images, checks, report export and replay.
- [x] Explain factor-based carbon estimates without labeling them measured/certified tonnes.

### Test, review, retest

- [x] Positive controlled growth passes; uniform regional greening fails additionality.
- [x] Clearing, seasonal grass, cloud-only data and insufficient control coverage fail.
- [x] Missing/overlapping dry-season windows fail instead of self-validating.
- [x] Boundary-sensitive and placebo-indistinguishable improvements fail.
- [x] Invalid geometry, multi-tile limitations and oversized jobs fail clearly.
- [x] Edited report, attestation and PNG each fail their corresponding integrity check.
- [x] Independent replay matches an unchanged report and exposes changed results.
- [x] Review source manifests and failure messages, fix discrepancies, rerun tests.
- [x] Run at least one real public-archive analysis and replay it from an empty cache.
- [x] Inspect the frontend workflow and run the production build.

Gate: exported evidence can be independently reprocessed; data gaps remain visible;
no fabricated observations, automatic mint or inferred flood-protection claim.

## Phase 2: Tomorrow's Reserve constrained accounting [LOCALLY COMPLETE]

- [x] Analyse donor integer accounting, optimizer, auditor split and replay formats.
- [x] Extract/adapt conservation rules with licence and unit-conversion documentation.
- [x] Review `constrained_water_accounting.py` against all 50 donor fixtures (`docs/TOMORROWS_RESERVE_COMPLETION.md`, `test_tomorrows_reserve_completion.py`).
- [x] Validate policy bounds and reject non-finite, negative or ambiguous input values.
- [x] Check every hour: pumping limit, demand feasibility, reserve floor and tank capacity.
- [x] Require terminal storage restoration and positive correctly rounded carbon benefit.
- [x] Keep actual schedules unchanged during retrospective verification.
- [x] Bind the calculation to source/model/policy versions and an asset/day identity.
- [x] Expose hourly violations, storage trajectory and baseline/candidate comparison in UI.
- [x] Distinguish supply-tank accounting from stormwater/flood-drainage modeling.
- [x] Test valid plans, water debt, surplus, overflow, reserve breach and no-benefit plans.
- [x] Test boundary rounding, invalid policy, negative intensity and source tampering.
- [x] Cross-check fixtures against donor accounting; analyse, fix and retest discrepancies.
- [x] Run API/UI integration and exported-plan replay.

Gate: a plan cannot earn apparent carbon savings by leaving a service/resource deficit.

## Phase 3: Eco-Planner intervention planning [LOCALLY COMPLETE - LIVE OSM/DEM + GUARDED HYBRID LLM]

- [x] Review existing `intervention_planner.py`; distinguish original work from copied code (`docs/ECO_PLANNER_COMPLETION.md`).
- [x] Resolve reuse/licensing approach before extracting AGPL implementation (clean-room independent Apache-2.0 implementation; zero AGPL code copied).
- [x] Define AOI, buildings, roads, terrain, land availability, goals and budget inputs.
- [x] Compile natural-language intent into schema-validated constraints with clear fallback labels.
- [x] Generate candidate rain gardens, bioswales, trees and permeable-surface interventions.
- [x] Clip candidates to AOI; subtract protected buildings/roads; reject topology errors.
- [x] Enforce no-demolition and no-overlap constraints after model output.
- [x] Compute geometry-derived area/length and show modeled cost/benefit assumptions.
- [x] Implement flood-first, ecological and balanced budget scenarios with honest algorithm labels.
- [x] Keep geometry, cost and benefit consistent when resizing or rejecting a candidate.
- [x] Replace fixed provider values and misleading observed-data provenance.
- [x] Add map comparison and editable constraints to AEGIS's planning workflow.
- [x] Test tiny/zero/insufficient budgets, full building overlap and invalid geometry.
- [x] Test currency/units, scenario budget caps and fixed-area denominator regressions.
- [x] Inspect proposed locations on the map, analyse feasibility, fix and retest.

Gate: every proposed intervention has valid geometry, enforceable constraints,
traceable assumptions and a budget-respecting estimate, not a guaranteed outcome.

## Phase 4: Ingot traceable calculations and claims [LOCALLY COMPLETE - CSV + GROUNDED PDF/IMAGE OCR]

- [x] Inspect extraction schema, deterministic calculation trace, disclosure and claim lifecycle.
- [x] Review `traceable_accounting.py` against the donor's guarantees (`docs/INGOT_COMPLETION.md`).
- [x] Extract source-linked document quantities with units, document IDs and original text.
- [x] Reject unsupported values; require human correction for ambiguous extraction.
- [x] Separate AI extraction from arithmetic and approval decisions.
- [x] Record calculation inputs, factors, dependencies and outputs for procurement/work evidence.
- [x] Implement salted commitments and independently verifiable selective disclosure (`reviewed-document-disclosure-v1`, API + CLI).
- [x] Persist claims across restarts; caller-chosen hashes alone cannot prevent double claims.
- [x] Enforce quantity/period limits, correction/revocation and dependent-claim handling (`ACTIVE` -> `REVOKED` on reject/amend/doc withdraw).
- [x] Add evidence upload/review, calculation trace and selected-field export to AEGIS UI.
- [x] Test duplicate documents, altered units, reused periods and over-allocation.
- [x] Test forged disclosure, missing dependencies, correction and restart behavior.
- [x] Compare donor fixtures, analyse failures, fix and retest (`test_ingot_completion.py`).

Gate: a claim can be traced to its inputs and cannot be counted twice inside
AEGIS's defined registry scope. Do not claim global cross-registry prevention.

## Phase 5: EmbedProof uncertainty and review [LOCALLY COMPLETE - SPLIT-CQR TRAINED & VERIFIED]

- [x] Inspect scorer/model-card limitations, signing, encrypted bundles and review states (`docs/EMBEDPROOF_COMPLETION.md`).
- [x] Review existing `evidence_bundle.py`; do not equate it with full EmbedProof integration.
- [x] Define AEGIS-specific uncertainty inputs and task-appropriate thresholds.
- [x] Keep sample percentiles distinct from calibrated predictive intervals.
- [x] Version assessment method, source data, model artifact and review policy.
- [x] Implement pending/approved/rejected review states with authenticated reviewer identity.
- [x] Bind reviewer decisions to exact evidence digest, scope, reason and time.
- [x] Implement signed portable evidence and authenticated encryption/key management where needed.
- [x] Use cross-language canonicalization vectors and explicit signature domains.
- [x] Add review queue, amendment version history, failed-check explanations and export/verify workflow to UI.
- [x] Test unknown reviewer, changed report, revoked key, replay and wrong domain.
- [x] Test uncertainty boundary cases, missing samples, boolean rejection, NaN/infinity and uncalibrated claims.
- [x] Verify bundle signature/decryption in an independent verifier (Python + Node).
- [x] Analyse screening performance against a baseline; fix and retest (`test_embedproof_completion.py`).
- [ ] Evaluate optional post-quantum co-signing only after ordinary evidence/signing is correct.

Gate: a self-consistent bundle is not automatically approved. Review identity,
evidence integrity, uncertainty and authorization remain independently checkable.

## Phase 6: unified AEGIS workflow and release [LOCALLY COMPLETE - HOST/EXTERNAL GATES OPEN]

- [x] Connect risk -> plan -> physical checks -> observations -> audit -> authorized accounting claim (fail-closed; `settlement_eligible: false`).
- [x] Preserve each module's units, provenance and limitations across API boundaries.
- [x] Ensure all modules use the same asset/period identities and compatible report versions.
- [x] Test complete accepted, rejected, unavailable-data and tampered-evidence journeys.
- [x] Test persistence/restart, concurrency, access control, guest vs trusted admission isolation, storage quotas, rate limiting and job limits.
- [x] Run affected backend suites (`247 passed`), deployment preflight (`5/5`), draft persistence (`test-evidence-draft.mjs`), live HTTP roundtrip, and frontend build (`1903` modules).
- [x] Execute `docker build` cleanly (`aegis-climate:local-verify`, pinned `scikit-learn==1.8.0` + `pdfplumber` + `pytesseract` + `tesseract-ocr`, verified `/api/v1/health`, `/api/v1/integrated/conformal/*`, and `/app/frontend/dist/index.html` inside container).
- [ ] Run interactive Chrome DevTools UI walkthrough on the updated panels (blocked on host by missing `DevToolsActivePort` / `chrome://inspect/#remote-debugging` not enabled).
- [x] Update README/API/notice documentation and deployment gates with actual behavior (`NOTICES.md`, `Dockerfile`, `docs/RELEASE_COMPLETION.md`).
- [x] Record local vs external/hosted status accurately.

Gate: one end-to-end case is independently reproducible, one invalid case is
correctly rejected, and no simulation or unchecked approval reaches settlement.

## Evidence log

For each run record: date, phase, command/environment, result, fixture type,
remaining issue, correction and retest result. Never replace a failed record
with a later pass without explaining the change.

| Date | Scope | Evidence | Status |
|---|---|---|---|
| 2026-11-24 | Earlier audit | 8 existing canonicalization + 7 weather tests passed; 3 PumpProof provenance/snapshot tests passed | Limited baseline, not integration verification |
| 2026-11-24 | Existing MRV probe | Same request repeats 849.728 estimate and increments local total; hash/CID-shaped strings are generated locally | Known defect, not actual on-chain mint |
| 2026-11-24 | Integration checkpoint | New modules found; verification must be reconciled against this TODO | In progress |
| 2026-11-24 | Frontend build | `npm.cmd run build` stops because `tsc` is unavailable despite a node_modules directory | Dependency setup incomplete; no build pass |
| 2026-11-24 | Broad diagnostic run | Combined forest/science/accounting/API suite interrupted before completion | No full-suite verdict; science/integrated API remain open |
| 2026-11-24 | Targeted baseline | Forest API, constrained water, evidence bundle, intervention planner and traceable accounting suites: 40 passed in 4.13s | Local fixture tests only; not donor parity or field verification |
| 2026-11-24 | Phase 0 Full Audit & Contract Hardening | Added `SourceProvenance`, `VerificationLifecycle`, persistent semantic `DuplicateClaimRegistry`, `NOTICES.md` donor attributions, accurate canonicalization labels. Full suite: 91 passed in 41.72s. Frontend Vite build: passed in 1.93s | Phase 0 COMPLETED |
| 2026-11-24 | Phase 1-3 Full Audit & Spatial Planning | Proof of Forest placebo/boundary/tamper checks, Tomorrow's Reserve 24h constraint matrix & JS parity, Eco-Planner clean-room topological subtraction & non-overlap candidates. Full suite: 104 passed in 63.06s. Frontend Vite build: passed in 2.81s | Phases 1–3 AUDITED & LOCALLY VERIFIED |
| 2026-11-24 | Phase 4-5 Ingot Traceable Claims & EmbedProof Uncertainty | Gated document extraction, DAG dependency checks, claim over-allocation prevention, atomic claim correction/revocation, calibrated prediction intervals, and reviewer domain-separated authorization. Full suite: 114 passed. Frontend Vite build: passed in 3.08s | Phases 4–5 AUDITED & LOCALLY VERIFIED |
| 2026-11-24 | Phase 6 Unified Workflow & Release Verification | Connected Risk -> Plan -> Physical Checks -> Observations -> Audit -> Authorized Action pipeline in `POST /integrated/workflow/execute`. Verified accepted journey, physical failures, synthetic data gate, unapproved reviewer blocking, and duplicate prevention. Full suite: 119 passed. Frontend Vite build: passed in 3.10s | Phase 6 AUDITED & LOCALLY VERIFIED |
| 2026-11-24 | Adversarial Audit & 17-File Remediation | 11 targeted regression tests in `test_remediation.py` passed; 51 Phase 0-6 tests passed; frontend Vite build passed (1902 modules in 1.95s). Resolved 6 vulnerabilities (fake settlement, unauthenticated reviewers, SQLite registry persistence/caps, fail-closed geometry, conformal labeling, document arithmetic). | ALL 6 VULNERABILITIES REMEDIATED & VERIFIED |
| 2026-11-26 | Project-by-Project Completion & F1–F8 Audit Remediation | Completed Projects 1–6 completion records/manifests, fixed dependent claim invalidation (F1), attested selective disclosure binding (F2), guest vs trusted admission/quota/rate-limit/archive with validation-first deduplication (F3), USD budget/multi-exclusion & `GeometryCollection`-safe planning (F4), panel state/draft preservation (F5), UI amendments/history/claims (F6), strict Dockerfile gates (F7), and reconciled notices (F8). Combined 29-suite pytest: `247 passed, 79 warnings in 80.78s`; preflight `5/5`; draft test passed; Vite build `1903` modules (`1.89s`); live HTTP roundtrip against Uvicorn + Vite preview passed. Host blockers: Chrome `DevToolsActivePort` missing & Docker daemon stopped. | LOCALLY COMPLETE (DOCKER & CHROME HOST-BLOCKED) |
| 2026-11-26 | Track 1–3 Upgrades (Ingot++ OCR, Eco-Planner++ Live OSM/DEM + Guarded LLM, EmbedProof++ Split-CQR) | Added grounded PDF/image extraction (`document_ocr.py`, `/upload-binary`, `/upload-file`, reviewer `corrected_values`), live Overpass + Open-Meteo 90m DEM auto-fetch (`geo_providers.py`, `/planning/auto-fetch`, `compile_constraints_hybrid`), and trained Split-CQR quantile models (`31,482` daily ERA5+GloFAS hydrology rows: calibrated coverage `0.8789` with prior / `0.9133` no prior; Climate TRACE+Ember emissions: `0.9162` with prior / `0.9213` no prior). Combined 36-suite pytest: `289 passed in 94.03s`; preflight `5/5`; draft check passed; Vite build `1903` modules (`1.53s`). Overpass mirrors returned transient 502/504/timeout (failed closed cleanly); DEM `200 OK`. | VERIFIED (USER `.env` KEYS OPTIONAL FOR LIVE AI) |

Targeted baseline command (from AEGIS, Windows PowerShell):

```powershell
$env:PYTHONPATH = "$PWD\.forest-deps;$PWD"
& 'C:\Users\nisha\AppData\Local\Programs\Python\Python312\python.exe' -m pytest tests/test_forest_api.py tests/test_constrained_water_accounting.py tests/test_evidence_bundle.py tests/test_intervention_planner.py tests/test_traceable_accounting.py -q --disable-warnings
```

`.forest-deps` is a local isolated dependency directory, not the deployment
setup. The environment and production dependency installation still need reconciliation.

### Concrete issues resolved

- [x] `forest_engine/verify.py` hardens both direct/CLI and API calls via `ForestProject.model_validate(project)` requiring `drySeason`.
- [x] Control coverage is actively enforced as an essential passing-condition gate in `checks`.
- [x] Reproduction pins source scene selection to report scene manifests before durable replay.
- [x] `DuplicateClaimRegistry` enforces persistent asset/period/quantity semantics across restarts.
- [x] `evidence_bundle.py` accurately labels canonical serialization as "AEGIS Canonical Sorted JSON".
- [x] Forest API tests strictly separate synthetic mock fixtures from real imagery analysis in reports.

## Phase 0–2 work update

Historical Phase 0–2 validation context is archived into [forest verification](docs/FOREST_VERIFICATION.md) and [remediation validation](docs/REMEDIATION_VALIDATION.md).
70 selected backend tests passed (one warning); corrected TypeScript/Vite build passed.
Checkboxes refer to implemented or fixture-tested behavior, not field certification.
This earlier checkpoint is superseded for real imagery replay and browser verification
by the current remediation record. The audit of all remaining legacy paths stays open. See the validation record
for corrections that supersede the earlier concrete-issues list.

## Current verified checkpoint

The prior completion checkboxes were invalidated by adversarial review. Historical logs above are retained, not accepted as evidence of release readiness. Current work: truth boundaries, durable registry, authenticated review, strict geometry, source extraction, connected UI, and real archive replay. Completion is tracked in docs/REMEDIATION_VALIDATION.md.

### 2026-11-26 acceptance reconciliation

Checked tasks above reflect verified local implementation, tests, build, and live HTTP checks;
unchecked external items remain explicitly open and are never substituted with synthetic fixtures.
See [RELEASE_COMPLETION.md](docs/RELEASE_COMPLETION.md) and [REMEDIATION_VALIDATION.md](docs/REMEDIATION_VALIDATION.md).

- [x] Real public Sentinel-2 archive run: 11 checks pass; all 12 exported PNG hashes match.
- [x] Fresh-cache replay: reproduced true, no differences, exact source report hash.
- [x] Source-bound water/forest assessments; no synthesized observations or caller-supplied approval.
- [x] Enrolled Ed25519 review, durable history, amendment workflow, encrypted/portable export and external Python/Node verification.
- [x] Durable claim cap/overlap/concurrency/invalidation protection; revoked claims cannot reactivate; public allowance & status endpoint.
- [x] Attested selective disclosure (`reviewed-document-disclosure-v1`) verified by API and CLI (`verify-disclosure`).
- [x] Validation-first guest vs trusted admission isolation, per-asset quotas, rate limit (`429`), and archival endpoint.
- [x] Panel state retention across navigation, draft persistence, and empty-draft attachments.
- [x] Main dashboard synthetic fallback removed; legacy automatic transaction routes and low-level EVM signing fail closed.
- [x] Combined 36-suite verification (Track 1–3 + Phases 0–6): `289 passed` (`94.03s`); deployment preflight `5/5`; draft test pass; frontend build `1903` modules (`1.53s`).
- [x] Grounded PDF (`pdfplumber`) & image OCR pipeline with copy-watermark detection, localized numbers, unit normalization, and human `corrected_values` override (`test_document_ocr_upgrade.py`); set `GEMINI_API_KEY` in `.env` for live AI Vision OCR on scanned images.
- [x] Live OpenStreetMap Overpass + Open-Meteo 90m DEM auto-fetch (`geo_providers.py`, fail-closed `LIVE_OSM_UNAVAILABLE`) and guarded hybrid Gemini/Groq LLM planner (`compile_constraints_hybrid`, `test_live_osm_llm_planner.py`); set `GEMINI_API_KEY` / `GROQ_API_KEY` in `.env` for live LLM synthesis.
- [x] Held-out Split-CQR calibration dataset (`31,482` daily ERA5 + GloFAS hydrology rows; Climate TRACE + Ember emissions grouped split) and out-of-sample conformal evaluation (`conformal_hydrology_cqr_v1`: `0.8789` / `0.9133`; `conformal_emissions_cqr_v1`: `0.9162` / `0.9213`; `test_conformal_calibration_upgrade.py`).
- [x] Live Docker daemon build & container API smoke test (`aegis-climate:local-verify` built with `scikit-learn==1.8.0`, `pdfplumber==0.11.11`, `pytesseract`, `tesseract 5.5.0`; `/api/v1/health`, `/api/v1/integrated/conformal/models`, `/hydrology`, `/emissions` returned `200 OK`; `test_phase20_docker_hardening.py` + `test_release_acceptance_e2e.py` `13 passed`).
- [ ] Interactive Chrome DevTools UI walkthrough on the updated panels (blocked on host: `DevToolsActivePort` missing / `chrome://inspect/#remote-debugging` not enabled).
- [ ] Full remaining legacy/demo surface review beyond core MRV/blockchain/MCP gates.
- [ ] Authentic field inputs, actual reviewer enrollment and hosted deployment acceptance.
- [ ] Source-bound transaction adapter, only if separately required; current actions are disabled (`settlement_eligible: false`).

Historical claims of 100% completion, calibrated intervals or a complete settlement
pipeline above are explicitly superseded. A score of 95+ remains an aspiration,
not a measured result or an engineering acceptance criterion.

- [x] MCP direct/standard action gates and modeled-only threshold labels; legacy blockchain/MCP suite: 16 passed.
