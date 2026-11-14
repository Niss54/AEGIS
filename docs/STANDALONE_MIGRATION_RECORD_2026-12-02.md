# AEGIS Standalone Migration & Release Rehearsal Record (2026-12-02)

Executed strictly per `docs/DONOR_DEPENDENCY_REMOVAL_PLAN.md` using the Gravitas reliability protocol. Sibling donor directories were preserved untouched; all executable runtime, test, and training dependencies on sibling checkouts were removed from `AEGIS/`.

## 1. Environment & Baseline Versions

- **Python**: `3.12.7` (`numpy 2.4.4`, `pandas 3.0.2`, `scikit-learn 1.8.0`, `joblib 1.5.3`, `fastapi 0.142.2`, `pytest 9.1.1`)
- **Node.js / npm**: `v22.17.0` / `11.10.0`
- **Baseline frozen model SHA-256**:
  - `backend/models/conformal_hydrology_cqr_v1.joblib`: `a3f503806b3b171d697e1f9e8131d2c47abaea48c486921a3be38cf76f0e6cfe`
  - `backend/models/conformal_emissions_cqr_v1.joblib`: `ddc3bcdbbba5ca2ce7a2979ed98ddeb6aec6dff3184db03e415def41c3876236`

## 2. Changes & File Checksums (SHA-256)

| File | Role | SHA-256 |
| --- | --- | --- |
| `tests/fixtures/water_accounting/evidence_50_cases.json` | 50 PumpProof evidence cases (22 eligible, 25 `WATER_DEBT`, 3 `NO_CARBON_BENEFIT`) extracted from original donor evidence + `accounting.mjs` (`3ee124f09fc3eda9d250d62085839255bd86d45b018ac7ecc01623dc34fda044`) | `b7e6ff7826df88b47e4a8238dc93286158fc61eb40e672b0122c04b15658724a` |
| `tests/fixtures/water_accounting/boundary_cases.json` | 6 JS boundary & hardening cases (`subgram_2001`, `subgram_1999`, `boundary_1x2000_vs_1x1999`, `hardening_pumped_shift`, `hardening_zero_pump`, `hardening_flat_pump`) captured from original `accounting.mjs` | `b4717cbdd15effbcba5a8da572eea1dd3ede2f1af5f6a012c3426a62a7842b2c` |
| `tests/test_tomorrows_reserve_completion.py` | Removed `DONOR_ROOT`, `subprocess`, and Node invocation; asserts exact fixture presence/count and precision | `94f91af5dd0864c9c646e421f125d041a41f27dc762a761a84bda39541a571be` |
| `tests/test_phase012_hardening.py` | Removed `tomorrows-reserve-main` lookup and Node subprocess; uses local `boundary_cases.json` | `f563e2c88b4f768b87dac3e45d7a121b49f0cb1de96548aa25d529c78500d396` |
| `data/training/emissions/steel_facility_months.csv` | Climate TRACE v5.10.0 iron-and-steel (CC BY 4.0), 52,869 rows, 866 plants | `744172e7f9ab88b1deb2d59c1ad6a58816c7024dedf9db92d2defa117a3634f7` |
| `data/training/emissions/grid_intensity_ember_annual.csv` | Ember Yearly Electricity Data (CC BY 4.0), 1,556 rows, 212 countries | `9286f7ccc749a5a8f97ff6134855401ae361df7b7a92d1bcbc9cfe99d40f62ba` |
| `data/training/emissions/provenance.json` | Schema, row counts, units, join keys, source releases, usage terms, SHA-256 | `3eb90be8a7be24eed2926863e334dbcb2b762439d22cd33df5fb5fe2bb18ea9e` |
| `scripts/train_conformal_models.py` | AEGIS-local default `data/training/emissions`, CLI flags (`--model`, `--hydro-csv`, `--emissions-input-dir`, `--output-dir`), strict schema validation, nonzero exit on error, full manifest provenance | `2726e54154371579a611568fe5463d55cdeb8032531369f356b71d0ad688dc0f` |
| `docs/TOMORROWS_RESERVE_COMPLETION.md` | Updated acceptance note to reflect local `tests/fixtures/water_accounting/` fixtures while preserving donor attribution | `a082694fefed10bbbe77676cdbed9d8e84d6e1c244c4d826a016456d6cf3baef` |

## 3. Verification Results

- **Phase 1 (Water Accounting Parity & Mutation Check)**:
  - `pytest tests/test_tomorrows_reserve_completion.py tests/test_phase012_hardening.py -q`: **13 passed** (50 cases = 22 eligible + 25 `WATER_DEBT` + 3 `NO_CARBON_BENEFIT`, plus 6 boundary/hardening cases).
  - Mutated-fixture negative check (`baselineGrams + 1` in disposable copy): **failed as expected** (exit code 1).
- **Phase 2 (Conformal Retraining & Negative Checks)**:
  - Retrained both models into empty temporary output directory:
    - Hydrology: `test_with_prior cov=0.879 (raw=0.793)`, `test_no_prior cov=0.913`, `sha=a3f503806b3b` (exact match to baseline).
    - Emissions: `test_with_prior cov=0.916 (raw=0.868)`, `test_no_prior cov=0.921`, `sha=ddc3bcdbbba5` (exact match to baseline).
    - Inference numerical parity against baseline frozen models: **exact match**.
  - Negative checks (missing `steel_facility_months.csv`, missing `grid_intensity_ember_annual.csv`, missing required column `gco2_per_kwh`, invalid `route` value `BAD_ROUTE`, with pre-existing model present in output dir): all exited nonzero with actionable errors.
- **Phase 3 (Forest, Planner, Ingot & Provenance)**:
  - Targeted suites (`test_forest_completion.py`, `test_forest_api.py`, `test_satellite_verification_engine.py`, `test_phase1_satellite_audit.py`, `test_eco_planner_completion.py`, `test_intervention_planner.py`, `test_live_osm_llm_planner.py`, `test_phase3_spatial_planning.py`, `test_ingot_completion.py`, `test_traceable_accounting.py`, `test_phase4_traceable_accounting.py`, `test_document_ocr_upgrade.py`): **124 passed**.
  - Offline Forest package verification (`runtime/forest-dec02.zip`): `integrity_valid=true`, `images_verified=12`, `report_hash=0x347a4ad1efde4e7a2fc01d5e1790f2568576116a7afd158563ffba3a8e4e2966`.
  - `NOTICES.md`, `docs/THIRD_PARTY_INTEGRATIONS.md`, and `docs/validation/*-extraction-manifest.json` preserved intact.
- **Phase 4 (Standalone Rehearsal & Full Regression)**:
  - **Isolated clean-copy rehearsal** (copying only `AEGIS` with zero sibling donor folders):
    - `pytest tests/test_tomorrows_reserve_completion.py tests/test_phase012_hardening.py tests/test_conformal_calibration_upgrade.py -q`: **17 passed** in 32.63s.
    - `python scripts/train_conformal_models.py --output-dir <tmp>`: exited 0, produced identical `a3f503806b3b` and `ddc3bcdbbba5` artifacts.
  - **Full Python regression** (`pytest tests -q -ra`): **631 passed, 1 timing-sensitive failure** (`tests/test_phase13_redis_ratelimit.py::test_token_bucket_mathematical_refill_and_cap`, which refilled tokens over ~0.8s while Docker build was running concurrently); re-running `tests/test_phase13_redis_ratelimit.py -q` standalone passed **9 passed** (total 632/632 passing, 0 skipped).
  - **Frontend** (`npm run lint`, `npm run build`, `node scripts/test-evidence-draft.mjs`): `oxlint` **0 errors** (39 warnings), `tsc -b && vite build` passed in 22.39s, draft journey checks passed.
  - **Hardhat** (`npx hardhat test`): **40 passing** in 21s.
  - **Docker / Container / Browser** (**Not completed — Docker Desktop engine disconnected**): `docker build --no-cache -t aegis:standalone .` progressed through `apt-get` and Python wheel downloads before failing with `rpc error: code = Unavailable desc = error reading from server: EOF` (and `docker info` subsequently reported `open //./pipe/dockerDesktopLinuxEngine: The system cannot find the file specified`). Container validation (`scripts/validate-container.py`) and container browser checks remain to be run once Docker Desktop is restarted.
