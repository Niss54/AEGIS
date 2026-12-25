# Zyrelyx Global AI Hackathon — Devpost Submission Copy (`AEGIS-X`)

Use this exact copy when filling out the Devpost submission form for **Zyrelyx Global AI Hackathon** (Deadline: **December 31, 2026 @ 8:45 PM IST**).

---

## 1. Project Name & Tagline
- **Project Name:** `AEGIS-X` *(AEGIS-CLIMATE)*
- **Tagline (Short Pitch):** Fail-closed multi-agent climate intelligence, Split-CQR conformal calibration, and MCP verification SaaS that never trusts unverified AI output.

---

## 2. Inspiration
Across South Asia and global coastal corridors, urban flooding causes billions of dollars in annual economic losses, yet municipal relief and climate adaptation programs stall for months because damage audits, spatial plans, and carbon/resilience claims cannot be independently verified.

Meanwhile, most AI agent applications suffer from a fatal engineering gap: when an LLM or ML model emits a confident-looking number, downstream workflows execute blindly on top of unverified or hallucinated outputs. We built **AEGIS-X** around a strict fail-closed principle: **AI proposes, physics and geometry constrain, and cryptographic provenance gates every reviewable claim.**

---

## 3. What It Does
**AEGIS-X** is an end-to-end autonomous multi-agent climate verification and planning SaaS combining:
1. **3-Agent Autonomous Cascade (`Agent 1 → Agent 2 → Agent 3`):**
   - **Agent 1 (Acute Physical Risk):** Ingests live Open-Meteo ERA5 telemetry and runs a `scikit-learn` `GradientBoostingClassifier` for flash-flood screening (`> 0.65` autonomously triggers Agent 2).
   - **Agent 2 (Chronic Vulnerability):** Evaluates 30m/90m DEM topography, drainage overflow, and FEMA HAZUS depth-damage exposure.
   - **Agent 3 (Regulatory & Financial VaR):** Queries a ChromaDB policy corpus (SEBI BRSR, NDMA, RBI guidelines) and synthesizes bilingual executive & civil alerts via **Google Gemini 3 Flash / 3.5 Flash-Lite** with automatic **Groq (`Qwen 3.8` / `GPT-OSS-120B`)** failover and **ElevenLabs / MeitY Bhashini** voice/translation.
2. **Fail-Closed Spatial Intervention Planner:** Queries live OpenStreetMap Overpass mirrors and Copernicus 90m DEM slopes, compiles natural-language constraints via guarded hybrid LLMs, enforces strict USD budget caps/exclusions, and topologically subtracts protected buildings and roads (`422` on invalid geometry).
3. **Conformal Uncertainty Screening:** Replaces raw black-box ML scores with SHA-256 pinned **Split-CQR** quantile models trained on **31,482 ERA5 + GloFAS hydrology rows** and **52,869 Climate TRACE + Ember emissions rows**.
4. **Grounded OCR & Tamper-Evident Selective Disclosure:** Extracts quantities from CSV, PDF (`pdfplumber`), and images (Gemini Vision / Tesseract) with verbatim grounding, human reviewer approval gates, persistent SQLite duplicate-claim blocking, Ed25519 signing, and AES-256-GCM portable bundles.
5. **Sentinel-2 Difference-in-Differences Verification & Constrained Water Accounting:** Verifies canopy recovery against control rings/placebos and enforces hourly physical water-conservation balances.
6. **Official Model Context Protocol (`MCP JSON-RPC 2.0` + `stdio`) Gateway:** Exposes climate risk, offline satellite evidence audit, portable review verification, and water schedule comparison directly to Claude Desktop, Cursor, and autonomous external agents.

---

## 4. How We Built It
- **Backend & Agentic Core:** Python 3.12, FastAPI, WebSockets, Pydantic v2, `scikit-learn` (Split-CQR + GradientBoosting), ChromaDB, `pdfplumber`, `pytesseract`, SQLite WAL persistence, Ed25519 + Keccak-256 cryptographic commitments.
- **MCP Gateway & CLI:** Zero-dependency Node.js (`>=20`) CLI & `stdio` MCP server (`bin/aegis.js`) paired with FastAPI HTTP JSON-RPC 2.0 (`mcp_hub/hub.py`).
- **Frontend Mission-Control Cockpit:** React 18, TypeScript, Vite, Leaflet GIS overlays, HTML5 Canvas radar, live Thought Trace & Tamper Simulator.
- **Smart Contract Testbed:** Solidity + Hardhat deterministic EVM testbed (`40/40` tests passing; `settlement_eligible: false` fails closed until an authorized external settlement adapter is connected).

---

## 5. Challenges We Ran Into
- Keeping simulated/demo paths strictly isolated from observed data so offline fallbacks can never impersonate verified satellite or sensor measurements (`LIVE_OSM_UNAVAILABLE`, `CALIBRATION_UNAVAILABLE`, `ACTION_NOT_AUTHORIZED`).
- Upgrading legacy LLM model endpoints (`gemini-2.5-flash` / `llama-3.3-70b-versatile`) to live-verified high-speed models (`gemini-3-flash-preview`, `gemini-3.5-flash-lite`, `qwen/qwen3.8-27b`, `openai/gpt-oss-120b`) and aligning MeitY Bhashini inference headers (`BHASHINI_INFERENCE_KEY`).
- Eliminating external checkout dependencies so the entire verification pipeline, conformal retraining, and test suite execute completely standalone.

---

## 6. Accomplishments That We're Proud Of
- **643 Python tests**, **40 Hardhat contract tests**, and **5 Node CLI/MCP tests** passing deterministically.
- **100% honest truth boundaries:** Single-byte tamper detection in satellite evidence (`node bin/aegis.js demo`), topological no-demolition guarantees, persistent cross-restart duplicate-claim prevention, and fail-closed unreviewed settlement rejection.
- **Sub-2s live hybrid LLM + sub-second Groq failover** verified against live provider endpoints.

---

## 7. Datasets & Open-Source Frameworks (Per Zyrelyx Rules)
As documented in [`NOTICES.md`](../NOTICES.md) and [`docs/THIRD_PARTY_INTEGRATIONS.md`](../docs/THIRD_PARTY_INTEGRATIONS.md), **AEGIS-X** (`Apache-2.0`) uses public datasets and standard open-source libraries:
- Public datasets: Copernicus Sentinel-2 L2A (AWS Open Data), Open-Meteo ERA5 & GloFAS, OpenStreetMap Overpass (`ODbL`), Climate TRACE v5.10.0 (`CC BY 4.0`), Ember Electricity Data (`CC BY 4.0`).

---

## 8. Pre-Submission Checklist on Devpost
- [ ] GitHub Repository `https://github.com/Niss54/Aegis-X` is **Public** and pushed cleanly (**without `.env`!**).
- [ ] Live Backend deployed on Render (`render.yaml`) / Railway, and `frontend/vercel.json` + `vercel.json` + `frontend/src/App.tsx` updated with the live backend URL (confirm `/health` returns `200`, NOT `429`!).
- [ ] Live Frontend URL tested in an **Incognito Browser** (no auth blocks, no CORS errors, WebSocket/Analyze works).
- [ ] 2–4 min Walkthrough Video recorded from [`ZYRELYX_VIDEO_SCRIPT.md`](./ZYRELYX_VIDEO_SCRIPT.md) and uploaded as **Public or Unlisted** on YouTube/Vimeo.
- [ ] **Optional Cinematic Overview Film (`9:51`):** [https://youtu.be/-wn2r-MDeMk](https://youtu.be/-wn2r-MDeMk) (*`AEGIS CINEMATIC FILM`* — full 14-subsystem narrated film with on-screen simulated/dramatized/verified labels; keep separate from the required 2–4 min live walkthrough).
- [ ] All team members registered on Devpost before **December 31, 2026 at 8:45 PM IST**.
