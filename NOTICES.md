# 🛡️ AEGIS-CLIMATE: Open Source & Donor Software Notices

Updated: 2026-11-24

This project (AEGIS-CLIMATE) is licensed under the Apache License, Version 2.0 (see `LICENSE`).
It synthesizes research methodologies, algorithms, and architectural patterns from five open-source donor projects.
Attributions, licensing compatibility reviews, and reuse boundaries are documented below in compliance with Phase 0 requirements.

---

## 1. Summary of Project Licences

| Project | Original Repository / Origin | Original Licence | Integration Route & Compatibility Boundary |
|---|---|---|---|
| **AEGIS-CLIMATE** | Primary Repository | **Apache-2.0** | Main orchestration engine, weather adapter, verification contracts, API routes, and frontend cockpit. |
| **Proof of Forest** | `proof-of-forest-main` / POF Engine | **MIT** | Direct code adaptation of Sentinel-2 multi-spectral NDVI difference-in-differences (`forest_engine/`). Original MIT copyright notice preserved. |
| **Tomorrow's Reserve** | `tomorrows-reserve-main` / PumpProof | **MIT** | Direct code adaptation of integer conservation rules, pump feasibility constraints, and storage restoration (`constrained_water_accounting.py`). Original MIT copyright notice preserved. |
| **Ingot** | `Ingot-main` | **MIT** | Direct code adaptation of calculation DAG provenance, salted selective disclosure, and duplicate claim registry (`traceable_accounting.py`). Original MIT copyright notice preserved. |
| **EmbedProof** | `embedproof-main` | **MIT** | Direct code adaptation of uncertainty-aware percentile screening (P10/P50/P90) and versioned evidence bundles (`evidence_bundle.py`). Original MIT copyright notice preserved. |
| **Eco-Planner** | `Eco-Planner` | **GNU AGPL-3.0** | **Independent implementation**: No Eco-Planner source code is included in this integration. Conceptual planning models (spatial suitability screening and multi-objective budget scenarios) were implemented independently from scratch in Python (`backend/app/intervention_planner.py`). |

---

## 2. Donor Attributions & Copyright Statements

### Proof of Forest
- **Licence:** MIT License
- **Copyright:** (c) 2026 Aryan Mashalkar
- **Extracted / Adapted Components:**
  - Sentinel-2 Level-2A band reading with scale/offset correction (`raster.py`)
  - Cloud, cloud-shadow, and cirrus masking using Scene Classification Layer (SCL)
  - Same-season Difference-in-Differences (DiD) with spatial control ring
  - Statistical robustness checks (P10 pair distribution, spatial boundary jitter, seeded placebos)
- **Deliberate AEGIS Differences:**
  - Mandatory separate, later dry-season window to separate woody canopy from ephemeral crop/grass greening.
  - Pinned scene replay from archive manifests to eliminate re-discovery variance.
  - Strict rejection of missing dry-season or insufficient control coverage.

### Tomorrow's Reserve / PumpProof
- **Licence:** MIT License
- **Copyright:** (c) 2026 Andrea Jane Williams
- **Extracted / Adapted Components:**
  - 24-hour discrete hourly pumping conservation balance
  - Strict integer (milli-unit / litre) arithmetic preventing floating-point rounding arbitrage
  - Invariants: `PUMP_LIMIT`, `BASELINE_INFEASIBLE`, `INVALID_INTENSITY`, `RESERVE_BREACH`, `TANK_OVERFLOW`, `WATER_DEBT`, `TERMINAL_SURPLUS`, `NO_CARBON_BENEFIT`
- **Deliberate AEGIS Differences:**
  - Clear domain boundary: Retrospective supply-tank pumping accounting is explicitly decoupled from urban hydraulic flood models.
  - Replay API endpoint binds operating day and asset identity.

### Ingot
- **Licence:** MIT License
- **Copyright:** (c) 2026 ZNLong2203
- **Extracted / Adapted Components:**
  - Traceable calculation DAG linking mathematical terms to source document SHA-256 hashes
  - Salted field-level commitments allowing selective disclosure without leaking contractor rates or private PII
  - Duplicate claim prevention registry
- **Deliberate AEGIS Differences:**
  - Claims are bound to stable semantic identities `(asset_id, period_start, period_end, claim_type, units)` rather than arbitrary caller UUIDs, preventing replay or double-spending via newly generated UUIDs.
  - Claim registry persists across system restarts.

### EmbedProof
- **Licence:** MIT License
- **Copyright:** (c) 2026 Bhavya Dhoot
- **Extracted / Adapted Components:**
  - Uncertainty-aware screening evaluating P10, P50, and P90 distribution percentiles
  - Portable self-contained evidence bundles with version history and reviewer sign-off gate
- **Deliberate AEGIS Differences:**
  - Serialization is explicitly labeled as AEGIS Canonical Sorted JSON, avoiding misleading claims of full RFC 8785 compliance.
  - Reviewer approval is cryptographically distinct from automated simulation completion.

### Eco-Planner
- **Licence:** GNU Affero General Public License v3.0 (AGPL-3.0)
- **Copyright:** (c) 2024 Eco-Planner Contributors
- **Licence Policy & Compliance Decision:**
  - The AGPL-3.0 license imposes strict copyleft obligations on network-deployed applications.
  - AEGIS-CLIMATE is an Apache-2.0 licensed platform. To maintain compatibility and prevent license conflicts:
    - **No code was copied, adapted, or mechanically converted from Eco-Planner.**
    - The concepts of spatial suitability scoring, multi-scenario budget allocation (Flood-First, Eco-First, Balanced), and natural-language constraint compilation were independently specified and authored in `backend/app/intervention_planner.py`.
    - Attribution to the original Eco-Planner research and planning concepts is retained here as scientific acknowledgement.

---

## 3. Third-Party Data & Source Notices

- **Copernicus Sentinel-2**: Satellite vegetation evidence contains modified Copernicus Sentinel-2 data; exported reports and packages retain scene identifiers, acquisition timestamps, and archive provenance.
- **Climate TRACE Iron & Steel v5.10.0 (`embedproof_conformal`)**: Derived from Climate TRACE Emissions Inventory v5.10.0 (**CC BY 4.0**), Credit: Climate TRACE (2026) and TransitionZero (2025). Modelled estimates, not direct facility stack measurements.
- **Ember Yearly Electricity Data**: Annual national electricity carbon intensity (**CC BY 4.0**, Ember).
- **Open-Meteo ERA5 Archive, Copernicus GloFAS Flood API & Copernicus DEM Elevation**: Historical meteorological reanalysis and river discharge series used to train and conformally calibrate `conformal_hydrology_cqr_v1`.
- **OpenStreetMap Overpass (`geo_providers.py`)**: Live protected buildings/highways retrieved from public Overpass API mirrors (**ODbL** — OpenStreetMap contributors).
- **Tomorrow's Reserve / PumpProof** supplied the reference cases stored in the AEGIS repository under `tests/fixtures/water_accounting/`. The upstream data credits follow.
  - Measured hourly water demand: Weyrauch et al. (2024), *"Hourly Water Demand of a Mixed District Recorded by Supplier"*, Zenodo, DOI `10.5281/zenodo.11045013` (**CC BY 4.0**).
  - GB grid carbon intensity: National Energy System Operator (NESO), Carbon Intensity API (**CC BY 4.0**).
  - Tomorrow's Reserve credits the EPA Net3 hydraulic network model in its upstream `pumpproof/data/hydraulics/LICENCE-WNTR.txt`.
