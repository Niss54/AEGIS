<p align="center">
  <img src="./public/readme%20first1.png" alt="AEGIS-X Hero Banner" width="100%" />
</p>

<div align="center">

# 🛡️ AEGIS (`AEGIS-CLIMATE`)
### *Fail-Closed Multi-Agent Climate Verification, Split-CQR Conformal ML & Stellar Soroban Settlement*

> **AI proposes. Physics, geometry, and cryptographic provenance constrain.**

[![GitHub Repo](https://img.shields.io/badge/GitHub-Niss54%2FAEGIS-181717?style=for-the-badge&logo=github&logoColor=white)](https://github.com/Niss54/AEGIS)
[![Demo Video](https://img.shields.io/badge/Demo_Video-Watch_on_YouTube-FF0000?style=for-the-badge&logo=youtube&logoColor=white)](https://youtu.be/I55F1-Dmryo)
[![Cinematic Film (Optional)](https://img.shields.io/badge/Cinematic_Film_(Optional)-9%3A51_Overview-0EA5E9?style=for-the-badge&logo=youtube&logoColor=white)](https://youtu.be/-wn2r-MDeMk)
[![Stellar Testnet](https://img.shields.io/badge/Stellar-Soroban_Testnet_Live-38BDF8?style=for-the-badge&logo=stellar&logoColor=white)](./STELLAR_HACKS_README.md)
[![Protocol MCP](https://img.shields.io/badge/Protocol-MCP_JSON--RPC_2.0_%26_stdio-FF6B35?style=for-the-badge&logo=anthropic&logoColor=white)](#-model-context-protocol-mcp-gateway)
[![Split-CQR](https://img.shields.io/badge/Conformal_ML-Split--CQR_Calibrated-059669?style=for-the-badge&logo=scikitlearn&logoColor=white)](#-trained-split-cqr-conformal-calibration)
[![License](https://img.shields.io/badge/License-Apache_2.0-3B82F6?style=for-the-badge)](./LICENSE)

<img src="https://raw.githubusercontent.com/andreasbm/readme/master/assets/lines/rainbow.png" width="100%" alt="divider"/>

[🎬 Watch Demo Video](https://youtu.be/I55F1-Dmryo) · [🎥 Cinematic Film (Optional)](https://youtu.be/-wn2r-MDeMk) · [🌐 Live Cockpit](https://aegis-eight-delta.vercel.app) · [🪐 Stellar Soroban Deployment & Disclosure](./STELLAR_HACKS_README.md) · [⚡ Developer Quickstart](./docs/DEVELOPER_QUICKSTART.md) · [🚀 Render Backend Guide](./docs/RENDER_DEPLOY.md) · [📜 Open-Source Notices](./NOTICES.md)

</div>

---

> [!TIP]
> **Live Stellar Testnet Settlement Layer & Demo:**  
> Watch the full walkthrough: **[https://youtu.be/I55F1-Dmryo](https://youtu.be/I55F1-Dmryo)**  
> **Optional Full-System Film (`9:51`):** **[https://youtu.be/-wn2r-MDeMk](https://youtu.be/-wn2r-MDeMk)** — English-narrated cinematic overview (*`AEGIS CINEMATIC FILM`*, with Hindi alert moment) covering all 14 subsystems, failure modes, LoRa mesh, A\* evacuation, spatial planner (`HTTP 422`), Split-CQR, Bhuj Sentinel-2 tamper test, Stellar Soroban settlement (`7:35–9:15`), and MCP test suite. Not a live IDE/terminal recording; dramatized, simulated, and archived-check scenes are labeled on screen.  
> Live Soroban contracts (`aegis_evidence_registry` & `aegis_settlement_pool`) enforce cross-contract evidence checks, reject `synthetic` data, and prevent `claim_key` period double-counting before releasing native XLM SAC tokens. See **[STELLAR_HACKS_README.md](./STELLAR_HACKS_README.md)** for full Contract IDs, clickable proof TX hashes, baseline commit disclosure (`9bc8fd9` / tag `pre-stellar-baseline`), and reproducible commands.
>
> - Live Hosted App: **[https://aegis-eight-delta.vercel.app](https://aegis-eight-delta.vercel.app)** *(open **Stellar Testnet `LIVE`** tab)*
> - Live Backend API: **[https://aegis-climate-api.onrender.com/stellar/status](https://aegis-climate-api.onrender.com/stellar/status)**
> - EvidenceRegistry: [`CAGOIG67AYS7V552SEIVSG4SD5Y464PQZOQNT6PGGJ7MQMCT26SEPP7F`](https://stellar.expert/explorer/testnet/contract/CAGOIG67AYS7V552SEIVSG4SD5Y464PQZOQNT6PGGJ7MQMCT26SEPP7F)
> - SettlementPool: [`CCO25JK5DPHP4D2EMGQQQCSHCT7FV25MKECRN7O5MUIOBMOAM2L6W3LV`](https://stellar.expert/explorer/testnet/contract/CCO25JK5DPHP4D2EMGQQQCSHCT7FV25MKECRN7O5MUIOBMOAM2L6W3LV)
> - Native XLM SAC: [`CDLZFC3SYJYDZT7K67VZ75HPJVIEUVNIXF47ZG2FB2RMQQVU2HHGCYSC`](https://stellar.expert/explorer/testnet/contract/CDLZFC3SYJYDZT7K67VZ75HPJVIEUVNIXF47ZG2FB2RMQQVU2HHGCYSC)
> - Verified 5 XLM Payout TX: [`8620fc51566b...`](https://stellar.expert/explorer/testnet/tx/8620fc51566b2d35010430f6e53e6da31b8ec70db0b7067af4cc670f13315f23)

---

> [!IMPORTANT]
> **Truth & Settlement Boundary (Zero Fabricated Claims):**  
> AEGIS-X strictly separates live observed telemetry, modeled estimates, and synthetic stress scenarios. Assessments are **not** settled automatically on-chain (`settlement_eligible: false` in the integrated evidence runtime). Unreviewed anchoring/payout routes fail closed with `ACTION_NOT_AUTHORIZED`, local Hardhat contracts (`blockchain/`) operate strictly as a deterministic EVM testbed (`40/40` tests passing), and live LLM/voice providers activate when keys are supplied in `.env`.

---

## ⚡ 60-Second Zero-Friction Verification for Judges

Judges and technical reviewers can verify the core cryptographic, satellite, and MCP pipeline directly in the terminal before running the full web stack:

```bash
# 1. Verify archived Bhuj Sentinel-2 satellite package (12/12 images) + 1-byte tamper detection
node bin/aegis.js demo

# 2. Generate ready-to-paste MCP client configuration (Claude Desktop / Cursor / Windsurf)
node bin/aegis.js mcp config

# 3. Audit live external AI & translation API credentials configured in .env
py -3.12 scripts/test_live_keys.py
```

---

## 🎯 Core Engineering Pillars

| Engineering Pillar | How AEGIS Delivers Verifiable Proof |
|---|---|
| **Technical Architecture & Depth** | Modular FastAPI + React/TypeScript + Node MCP JSON-RPC 2.0 + Soroban Rust contracts + legacy Hardhat EVM reference, backed by Rust unit tests, Python integration suites, and `1,907` compiled Vite modules. |
| **Fail-Closed Correctness** | Replaces naive prompt wrappers with **code-enforced invariants**: SHA-256 pinned **Split-CQR conformal calibration**, topological OpenStreetMap no-demolition subtraction, verbatim OCR grounding, canonical v2 SHA-256 domain binding, and `claim_key` replay defense. |
| **Real-World Utility** | Connects Open-Meteo ERA5 weather, Overpass OSM buildings/roads, Copernicus 90m DEM slopes, regulatory ChromaDB RAG, and live Stellar Testnet native XLM SAC relief settlement. |
| **Transparency & Auditability** | Explicit `observed` vs `modeled` vs `synthetic` labeling, zero fabricated transaction hashes, one-command CLI evidence verification (`node bin/aegis.js demo`), and honest dataset/baseline disclosures. |

---

## 🌊 The Crisis & Ground Truth: Why Fail-Closed Climate AI Matters

Across urban South Asia and vulnerable coastal corridors worldwide, extreme cloudbursts and unverified adaptation claims create a dual crisis of physical devastation and institutional distrust:

* **$4B+ Annual Urban Flood Losses (World Bank / GFDRR):** Pluvial urban flooding across India inflicts billions in recurring infrastructure damage, projected to scale dramatically along coastal corridors without proactive spatial planning.
* **80%+ Protection Gap (Swiss Re / Munich Re):** Over 80% of urban flood exposure remains uninsured because insurers and municipal treasuries lack tamper-evident, reproducible damage and mitigation proof.
* **The Agentic Trust Gap:** Conventional AI wrappers hallucinate flood depths, invent geometry over existing buildings, double-count carbon credits, or trigger downstream payouts from uncalibrated scores.

### ⚖️ Before vs. After AEGIS-X

| Dimension | Legacy Workflow / Naive AI Wrapper | AEGIS-X Fail-Closed Autonomous SaaS |
|---|---|---|
| **Spatial Planning** | LLM suggests interventions blindly; can overlap buildings or exceed budgets | **Live Overpass OSM + 90m DEM** with topological subtraction (`422` on building/road overlap) & deterministic USD caps |
| **Uncertainty Quantification** | Uncalibrated point predictions with false precision | **Split-CQR Quantile Intervals** trained on `31,482` ERA5/GloFAS rows & `52,869` Climate TRACE rows |
| **Document & Invoice MRV** | LLM extracts numbers silently with no audit trail | **Grounded OCR (`pdfplumber` / Gemini Vision / Tesseract)** + human `corrected_values` review + duplicate-claim blocking |
| **Privacy & Selective Disclosure** | Exposes entire raw vendor contract or hides unverified totals | **Salted Merkle Disclosure (`reviewed-document-disclosure-v1`)** + **Ed25519** + optional **Scrypt/AES-256-GCM** bundles |
| **LLM Outage / Rate Limits** | Pipeline crashes with `429` or `503` | **5-Tier Circuit Breaker** (`Gemini 3 Flash / 3.5 Flash-Lite` → `Groq Qwen 3.8 / GPT-OSS-120B` → Local Deterministic Fallback) |
| **Settlement & Anchoring** | Blindly executes or fakes on-chain transaction hashes | **Fail-Closed Gate (`ACTION_NOT_AUTHORIZED`)** — unreviewed outputs never settle (`settlement_eligible: false`) |

---

## 🎬 Live Mission-Control Cockpit

<p align="center">
  <img src="./public/dashboard.png" alt="AEGIS-X Mission-Control Dashboard" width="100%" />
</p>

<div align="center">

| 🛰️ Interactive GIS & Raster Replay | ⚡ Split-CQR & ML Hazard Gauges | 🧪 Live OSM + Spatial Sandbox | 🎙️ Bilingual Neural Broadcast |
|:---:|:---:|:---:|:---:|
| Leaflet flood corridors, Copernicus Sentinel-2 DiD & VEDA swipe comparator | `GradientBoostingClassifier` + calibrated P10/P50/P90 conformal screening | Overpass building/road subtraction + guarded hybrid LLM constraint compiler | ElevenLabs (`en`), MeitY Bhashini (`hi` NMT), & optional Sarvam AI TTS |

</div>

<details>
<summary>📸 View Additional Platform Screenshots (LoRa Mesh, Evacuation Fleet & Tamper Proof)</summary>

<p align="center">
  <img src="./public/screenshots/01_Planetary_Command_Radar.png" width="48%" alt="Planetary Command Radar" />
  <img src="./public/screenshots/04_Disaster_Evacuation_Routing_Fleet.png" width="48%" alt="Evacuation Routing" />
</p>
<p align="center">
  <img src="./public/screenshots/05_Cryptographic_Tamper_Proof_Verified.png" width="48%" alt="Tamper Proof Verified" />
  <img src="./public/screenshots/06_Cryptographic_Tamper_Defense_Alert.png" width="48%" alt="Tamper Defense Alert" />
</p>

</details>

---

## 📋 Table of Contents

- [Core Non-Negotiable Invariants](#-core-non-negotiable-invariants)
- [System Architecture & Causal Pipeline](#-system-architecture--causal-pipeline)
- [Multi-Agent Ecosystem & LLM Circuit Breaker](#-multi-agent-ecosystem--llm-circuit-breaker)
- [Model Context Protocol (MCP) Gateway](#-model-context-protocol-mcp-gateway)
- [Trained Split-CQR Conformal Calibration](#-trained-split-cqr-conformal-calibration)
- [Tech Stack](#-tech-stack)
- [Getting Started (Local, Docker & Render)](#-getting-started)
- [Environment Configuration Matrix](#️-environment-configuration-matrix)
- [REST API & MCP Reference](#-rest-api--mcp-reference)
- [Automated Testing & Live Verification](#-automated-testing--live-verification)
- [Open-Source Attributions & Disclosures](#-open-source-attributions--disclosures)

---

## 🛡️ Core Non-Negotiable Invariants

| Domain | Fail-Closed Rule Enforced in Runtime | Primary Modules |
|---|---|---|
| **Satellite Evidence** | No vegetation restoration claim passes without control-ring DiD comparison, boundary/placebo checks, separate dry-season check, and replay digest parity. | [`verify.py`](backend/app/forest_engine/verify.py), [`forest.py`](backend/app/routes/forest.py) |
| **Water Conservation** | No carbon benefit passes if pumping schedules create `WATER_DEBT` or reserve deficits (exact integer conservation across all 24 hourly steps). | [`constrained_water_accounting.py`](backend/app/constrained_water_accounting.py) |
| **Spatial Planning** | No flood/ecological intervention is placed on top of OpenStreetMap buildings or roads (`422` on invalid geometry); budgets enforce strict USD caps and exclusions. | [`intervention_planner.py`](backend/app/intervention_planner.py), [`geo_providers.py`](backend/app/geo_providers.py), [`planning_intent.py`](backend/app/planning_intent.py) |
| **Document Traceability** | No quantity arithmetic runs before human reviewer approval; selective disclosure requires reviewer-signed `reviewed-document-disclosure-v1` attestations; duplicate semantic claims abort atomically. | [`document_ocr.py`](backend/app/document_ocr.py), [`document_quantities.py`](backend/app/document_quantities.py), [`traceable_accounting.py`](backend/app/traceable_accounting.py), [`claim_registry.py`](backend/app/claim_registry.py) |
| **Uncertainty & Review** | Sample-only `screen_uncertainty` refuses calibrated labels (`CALIBRATION_UNAVAILABLE`); calibrated intervals come strictly from SHA-256 verified Split-CQR models, signed with Ed25519 + optional Scrypt/AES-256-GCM export. | [`evidence_bundle.py`](backend/app/evidence_bundle.py), [`conformal_calibrator.py`](backend/app/conformal_calibrator.py), [`portable_evidence.py`](backend/app/portable_evidence.py), [`evidence_cli.py`](backend/app/evidence_cli.py) |
| **Settlement Boundary** | Legacy automatic payout and on-chain anchoring endpoints fail closed (`ACTION_NOT_AUTHORIZED` / HTTP `409`); `settlement_eligible` remains `false`. | [`action_gate.py`](backend/app/action_gate.py), [`chain_client.py`](backend/app/blockchain/chain_client.py) |

---

## 🏛️ System Architecture & Causal Pipeline

```text
  [1] Satellite & Water Source Ingestion (Forest Engine · Water Accounting)
      • Sentinel-2 L2A / archive replay (forest_engine) + integer 24h water ledger
                     │
                     ▼
  [2] Live Spatial Intervention Planning (AEGIS Spatial Planner)
      • Live Overpass OSM mirrors + Open-Meteo Copernicus 90m DEM (fail-closed LIVE_OSM_UNAVAILABLE)
      • Guarded hybrid Gemini 3 Flash / Groq Qwen 3.8 constraint compiler + topological subtraction
                     │
                     ▼
  [3] Grounded Procurement & MRV Documents (AEGIS Traceable Ledger)
      • CSV, selectable PDF (pdfplumber), & image OCR (Gemini Vision / local Tesseract fallback)
      • Copy-watermark detection, reviewer overrides, AST unit DAG, salted selective disclosure
                     │
                     ▼
  [4] Split-CQR Conformal Screening & Signed Review (AEGIS Evidence Engine)
      • Pure scikit-learn HistGradientBoostingRegressor(loss="quantile") pinned by SHA-256
      • SQLite WAL optimistic version history, Ed25519 signatures, Scrypt/AES-256-GCM & CLI/Node audit
```

### Multi-Agent Execution Sequence

```mermaid
sequenceDiagram
    autonumber
    actor Reviewer as Operator / Judge
    participant UI as Mission-Control Cockpit
    participant API as FastAPI Core (Port 8000)
    participant MCP as MCP Hub Gateway
    participant A1 as Agent 1 (Acute ML)
    participant A2 as Agent 2 (DEM & Spatial)
    participant A3 as Agent 3 (RAG & Voice)

    Reviewer->>UI: Selects Hotspot + What-If Cloudburst (+mm)
    UI->>API: POST /api/v1/analyze
    API->>MCP: JSON-RPC 2.0 fetch_weather_vectors(lat, lon)
    MCP-->>API: Open-Meteo ERA5 live telemetry
    API->>MCP: JSON-RPC 2.0 run_flood_classifier(vectors)
    MCP-->>A1: GradientBoostingClassifier prediction
    A1-->>API: Risk score + tier

    alt Risk Score > 0.65 (Autonomous Cascade)
        API->>MCP: compute_dem_exposure(lat, lon, score)
        MCP-->>A2: Waterlogging depth + HAZUS exposed structures
        API->>MCP: query_policy_rag("SEBI BRSR & NDMA flood mandates")
        MCP-->>A3: ChromaDB RAG + Gemini 3 Flash / Groq Qwen 3.8
        A3-->>API: VaR estimate + bilingual English & Indic alerts
    end

    API-->>UI: Full Multi-Agent Dossier + Evidence Digest
```

---

## 🤖 Multi-Agent Ecosystem & LLM Circuit Breaker

| Component | Engine & Responsibility | Verification / Fail-Safe |
|---|---|---|
| **Agent 1: Acute Physical Risk** | Open-Meteo live telemetry + `GradientBoostingClassifier` (`aegis-flood-classifier-v1`) | Artifact SHA-256 pinned; separates live vs. What-If simulation inputs |
| **Agent 2: Chronic Vulnerability & Spatial Planner** | Live OSM Overpass + Copernicus 90m DEM + FEMA HAZUS curves | Rejects colliding interventions (`422`); enforces USD budget caps & exclusions |
| **Agent 3: Regulatory RAG & Bhasha Dispatch** | ChromaDB policy vector store + **5-Tier LLM Circuit Breaker** | `State(t) = OPEN if Failures_60s >= 3`; degrades cleanly to deterministic alerts |
| **Active Cloud LLM Routing** | **Primary:** `gemini-3-flash-preview` / `gemini-3.5-flash-lite` · **Failover:** `qwen/qwen3.8-27b` / `openai/gpt-oss-120b` | Sub-2s Gemini + sub-second Groq verified live; zero-key local fallback ready |

---

## 🔌 Model Context Protocol (MCP) Gateway

AEGIS-X exposes both a **Node.js `stdio` MCP server** (`bin/aegis.js mcp`) and an **HTTP JSON-RPC 2.0 Gateway** (`mcp_hub/hub.py`, mounted on `/mcp/invoke` and standalone port `8001`):

| Tool Method | Transport | Description |
|---|---|---|
| `audit_forest_evidence` | Node `stdio` | Audits Sentinel-2 Bhuj archive (`12/12` images) or workspace exports with 1-byte tamper detection |
| `verify_portable_review` | Node `stdio` | Verifies signed `AEGIS-PORTABLE-v2` bundles against an operator trust list |
| `compare_water_plans` | `stdio` → Hub | Compares 2–8 hourly pump schedules using integer water conservation rules |
| `fetch_weather_vectors` | HTTP JSON-RPC | Retrieves live Open-Meteo 24h/7d rainfall, soil moisture, humidity & elevation |
| `run_flood_classifier` | HTTP JSON-RPC | Executes Agent 1 acute flash-flood probability prediction |
| `compute_dem_exposure` | HTTP JSON-RPC | Models inundation depth, structural exposure, and HAZUS damage |
| `query_policy_rag` | HTTP JSON-RPC | Semantic search across SEBI BRSR, NDMA, RBI & NAPCC policy chunks |

---

## 📊 Trained Split-CQR Conformal Calibration

Runtime endpoints (`GET /api/v1/integrated/conformal/models`, `POST /api/v1/integrated/conformal/hydrology`, `POST /api/v1/integrated/conformal/emissions`) screen claims via frozen SHA-256 pinned `HistGradientBoostingRegressor(loss="quantile")` artifacts:

| Frozen Model (`SPLIT_CQR_HGBR_V1`) | Dataset & Split | `test_with_prior` Coverage (Raw → Calibrated) | `test_no_prior` Coverage (Raw → Calibrated) | MAE Improvement vs Baseline |
|---|---|---:|---:|---:|
| `conformal_hydrology_cqr_v1.joblib` | `31,482` daily ERA5 + GloFAS rows (2018–2025, 12 corridors; hydro-month block split `18,907 / 6,252 / 6,323`) | `0.7934 → 0.8789` | `0.8874 → 0.9133` | `0.4702` (`179.64` vs `339.06` m³/s) / `0.1357` |
| `conformal_emissions_cqr_v1.joblib` | `52,869` Climate TRACE v5.10.0 + `1,556` Ember rows (grouped-plant split `30,621 / 11,658 / 10,590`) | `0.8679 → 0.9162` | `0.8332 → 0.9213` | `0.7812` / `0.4924` |

*(Canonical serialization uses **AEGIS Canonical Sorted JSON**, `aegis-canonical-json-v1` / `Keccak256-AEGIS-SortedJSON-v1`.)*

---

## 🛠️ Tech Stack

| Layer | Technologies |
|---|---|
| **Backend & Orchestration** | Python 3.12 · FastAPI · Uvicorn · WebSockets · Pydantic v2 · SQLite WAL |
| **AI, ML & RAG** | Google Gemini 3 Flash Preview / 3.5 Flash-Lite · Groq (`qwen/qwen3.8-27b`, `openai/gpt-oss-120b`) · `scikit-learn` (Split-CQR & GradientBoosting) · ChromaDB |
| **Geospatial & OCR** | Leaflet · OpenStreetMap Overpass · Open-Meteo ERA5 & Copernicus 90m DEM · Sentinel-2 COGs · `pdfplumber` · Tesseract OCR |
| **Voice & Localization** | ElevenLabs Multilingual TTS · MeitY Bhashini NMT/TTS · Sarvam AI (optional) · Web Speech fallback |
| **MCP, CLI & Frontend** | Node.js ≥20 (`bin/aegis.js`) · HTTP JSON-RPC 2.0 + `stdio` · React 18 · TypeScript · Vite |
| **Cryptography & EVM Testbed** | Ed25519 · Keccak-256 · SHA-256 · Scrypt / AES-256-GCM · Solidity 0.8.24 · Hardhat (`blockchain/`) |

---

## 🚀 Getting Started

### Prerequisites
- **Python:** `3.12+`
- **Node.js:** `20+`
- **Optional:** Docker Desktop, Tesseract OCR (`tesseract-ocr`)

### Local Installation (Windows PowerShell / Bash)

```powershell
# 1. Clone the repository
git clone https://github.com/Niss54/Aegis-X.git
cd Aegis-X

# 2. Configure environment variables (see .env.example)
Copy-Item .env.example .env

# 3. Install Python & Frontend dependencies
py -3.12 -m pip install -r requirements.txt
npm --prefix frontend install

# 4. Run Backend (Port 8000)
$env:PYTHONPATH = "$PWD\.forest-deps;$PWD"
py -3.12 -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000

# 5. In a second terminal, run Frontend (Port 5173)
npm --prefix frontend run dev
```

### Docker & Render Blueprint Deployment
- **Docker:** `docker build -t aegis-x:local .` and `docker run --rm -p 8080:8080 --env-file .env aegis-x:local`
- **Render + Vercel:** See [`docs/RENDER_DEPLOY.md`](./docs/RENDER_DEPLOY.md) and [`render.yaml`](./render.yaml).

---

## ⚙️ Environment Configuration Matrix

| Variable | Status | Purpose |
|---|---|---|
| `GEMINI_API_KEY` | **Recommended (Live Verified)** | Gemini 3 Flash Preview / 3.5 Flash-Lite for OCR Vision, Spatial Compiler, and Agent 3 RAG |
| `GROQ_API_KEY` | **Recommended (Live Verified)** | Ultra-fast failover (`qwen/qwen3.8-27b`, `openai/gpt-oss-120b`) |
| `ELEVENLABS_API_KEY` | **Optional (Live Verified)** | Neural English audio dispatch (`audio/mpeg`) |
| `BHASHINI_USER_ID` + `BHASHINI_INFERENCE_KEY` + `BHASHINI_UDYAT_KEY` | **Optional (Live Verified)** | MeitY Bhashini Indic translation & TTS |
| `SARVAM_API_KEY` | Optional | Native Indic TTS (`bulbul:v3`) when configured |
| `OPENMETEO_API_KEY` / `PINATA_JWT` / `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` | Optional | Free Open-Meteo works without a key; fallbacks active by default |

---

## 📡 REST API & MCP Reference

```bash
# 1. Multi-Agent Flood & VaR Analysis
curl -X POST "http://127.0.0.1:8000/api/v1/analyze" \
  -H "Content-Type: application/json" \
  -d '{"lat": 19.0728, "lon": 72.8797, "location_name": "Mumbai — Mithi Basin", "simulated_additional_rain_mm": 185.0}'

# 2. Guarded Hybrid LLM Spatial Intent Compiler
curl -X POST "http://127.0.0.1:8000/api/v1/integrated/planning/parse-intent" \
  -H "Content-Type: application/json" \
  -d '{"query": "Maximize flood protection under $100,000 USD without sluice gates", "budget_usd": 100000, "mode": "auto"}'

# 3. Split-CQR Calibrated Hydrology Screening
curl -X POST "http://127.0.0.1:8000/api/v1/integrated/conformal/hydrology" \
  -H "Content-Type: application/json" \
  -d '{"coastal": 1, "elevation_m": 8, "precip_1d_mm": 85, "precip_3d_mm": 160, "precip_7d_mm": 280, "soil_moisture_pct": 44, "rel_humidity_pct": 91, "day_of_year": 205, "discharge_lag_mean_m3s": 2.1, "target_threshold_m3s": 15.0}'

# 4. Official MCP JSON-RPC 2.0 Tool Call
curl -X POST "http://127.0.0.1:8000/mcp/invoke" \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc": "2.0", "method": "tools/call", "params": {"name": "run_flood_classifier", "arguments": {"precipitation_24h_mm": 110.0, "precipitation_7d_mm": 250.0, "soil_saturation_pct": 88.0, "relative_humidity_pct": 90.0, "elevation_m": 8.0}}, "id": "aegis-1"}'
```

---

## 🧪 Automated Testing & Live Verification

Verified in this repository across Python, TypeScript/Node, Hardhat, and live external APIs:

| Suite / Gate | Command | Observed Result |
|---|---|---|
| **Python Regression Suite** | `py -3.12 -m pytest tests/ -q` | **643 passed** (`0` failed) |
| **Hardhat Smart Contract Testbed** | `cd blockchain && npx hardhat test` | **40 passing** (`7s`) |
| **Node CLI & MCP Test Suite** | `npm test` | **5/5 passing** |
| **Frontend TypeScript + Vite Build** | `npm --prefix frontend run build` | **1,905 modules built (`0` TS errors)** |
| **Evidence Draft & Preflight Gate** | `node frontend/scripts/test-evidence-draft.mjs` & `py -3.12 scripts/verify_deployment_preflight.py` | **Passed (`5/5` preflight)** |
| **E2E Pipeline & Fail-Closed Gate** | `py -3.12 scripts/e2e_evidence_smoke.py` | **9/9 steps passed** (including `ACTION_NOT_AUTHORIZED` gate) |
| **Live Credential Audit** | `py -3.12 scripts/test_live_keys.py` | **Gemini, Groq, ElevenLabs & Bhashini PASS** |

---

## 📜 Open-Source & Dataset Notices

Under `Apache-2.0` open-source licensing, complete dataset and framework notices are preserved in [`NOTICES.md`](./NOTICES.md) and [`docs/THIRD_PARTY_INTEGRATIONS.md`](./docs/THIRD_PARTY_INTEGRATIONS.md):

- **Datasets & APIs:** Copernicus Sentinel-2 L2A (AWS Open Data), Open-Meteo ERA5 & GloFAS, OpenStreetMap Overpass (`ODbL`), Climate TRACE v5.10.0 (`CC BY 4.0`), Ember Electricity Data (`CC BY 4.0`).

---

## 👤 Author & License

* **Author:** **Nishant Maurya** ([`@Niss54`](https://github.com/Niss54))
* **License:** Apache License 2.0 — see [`LICENSE`](./LICENSE) and [`NOTICES.md`](./NOTICES.md).
