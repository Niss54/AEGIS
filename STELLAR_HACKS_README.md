# AEGIS on Stellar: Evidence-Gated Parametric Flood Relief & Settlement

**Demo Video:** [https://youtu.be/I55F1-Dmryo](https://youtu.be/I55F1-Dmryo)  
**Live Hosted App (Vercel → Render → Stellar Testnet):** [https://aegis-eight-delta.vercel.app](https://aegis-eight-delta.vercel.app) *(open **Stellar Testnet `LIVE`** tab)*  
**Live Backend API:** [https://aegis-climate-api.onrender.com/stellar/status](https://aegis-climate-api.onrender.com/stellar/status)  
**Cinematic Film (Optional):** [https://youtu.be/-wn2r-MDeMk](https://youtu.be/-wn2r-MDeMk) — *`AEGIS CINEMATIC FILM` (`9:51` full-system narrative overview, not a live terminal recording; Act VII at `7:35–9:15` covers the Stellar Soroban gates, `5.00 XLM` payout, MCP, and test counts, with dramatized/simulated/verified labels on screen).*  
**Submission Track:** [Stellar Hacks: Full Orbit (DoraHacks)](https://dorahacks.io/hackathon/stellar-hacks-full-orbit)  
**Author:** Nishant Maurya (`Niss54`)  
**Submission Branch:** `feat/stellar-soroban` (baseline tag: `pre-stellar-baseline` → commit `9bc8fd9`, 03 Dec 2026)  
**Network:** Stellar Testnet (`Test SDF Network ; September 2015`)  
**RPC:** `https://soroban-testnet.stellar.org`

> **Disclosure of Pre-Existing Work vs. Hackathon Work (Dec 14–29, 2026):**  
> AEGIS existed prior to this hackathon as a climate-risk orchestration prototype with legacy Solidity/Hardhat (Polygon Amoy / local) contracts (baseline commit: `9bc8fd9`, Dec 3, 2026; see git tag `pre-stellar-baseline`).  
>
> ALL Stellar/Soroban integration and evidence-integrity hardening submitted for Stellar Hacks: Full Orbit was built during Dec 23–29, 2026:
> - Two new Soroban Rust contracts (`aegis_evidence_registry`, `aegis_settlement_pool`) deployed to Stellar Testnet with cross-contract verification, native XLM SAC token payouts, synthetic-evidence gating, and `claim_key` period double-counting prevention.
> - New Python `stellar-sdk` adapter (`backend/app/blockchain/stellar_client.py`), FastAPI `/stellar/*` routes, React `StellarSettlementPanel`, and domain-separated canonical v2 SHA-256 evidence hashing.
> - Remediation of simulated/synthetic labeling (`panda_carbon_mrv.py`, `satellite.py`, `hydromt_engine.py`, `routes/blockchain.py`).
>
> No mainnet funds or live municipal deployments are claimed; satellite demo bands and DEM grids are explicitly marked synthetic/demo where applicable.

---

## Live Deployed Stellar Testnet Contracts

| Contract | Contract ID | WASM SHA-256 | Explorer |
| --- | --- | --- | --- |
| `aegis_evidence_registry` | `CAGOIG67AYS7V552SEIVSG4SD5Y464PQZOQNT6PGGJ7MQMCT26SEPP7F` | `d32630bee6400af373d00e0f4d55bdb31afbb1638d2e3703c176c39d279bda08` | [View on Stellar Expert](https://stellar.expert/explorer/testnet/contract/CAGOIG67AYS7V552SEIVSG4SD5Y464PQZOQNT6PGGJ7MQMCT26SEPP7F) |
| `aegis_settlement_pool` | `CCO25JK5DPHP4D2EMGQQQCSHCT7FV25MKECRN7O5MUIOBMOAM2L6W3LV` | `c79ea8dd753c317722b860d2b2b47ae3aa3195b27e323a71eb85e4eb78989956` | [View on Stellar Expert](https://stellar.expert/explorer/testnet/contract/CCO25JK5DPHP4D2EMGQQQCSHCT7FV25MKECRN7O5MUIOBMOAM2L6W3LV) |
| Native XLM SAC Wrapper | `CDLZFC3SYJYDZT7K67VZ75HPJVIEUVNIXF47ZG2FB2RMQQVU2HHGCYSC` | Built-in Testnet SAC | [View on Stellar Expert](https://stellar.expert/explorer/testnet/contract/CDLZFC3SYJYDZT7K67VZ75HPJVIEUVNIXF47ZG2FB2RMQQVU2HHGCYSC) |

Public Testnet Role Accounts (zero private keys in repository; stored in local `stellar-cli` keystore):
- Admin / Donor: `GDFQ3KHZMVY7Q4T5AQR3LOKBLJRTKPAW2SF4CBGYNIL57JONQXLW7WLQ`
- Authorized Issuer: `GAQDI724YAPUBEV652PDLGLBUMA2GLHTU4J6QBZW36K6QB2QIQLU7W7V`
- Authorized Agent: `GAQKCILLXRI2RYONOV3EODMQ2AYH3GNGSEOWBQL3ARSLIVW6T65SMR65`
- Beneficiary: `GDQDMDAV7FNSSQ37P3MU6TCTTUW2C2KVFK5CHSW46SZQACA7U6KLZSBD`

Pool parameters: `threshold_depth_cm = 50`, `standard_tranche = 50,000,000 stroops (5 XLM)`, `allow_modeled = false`.

---

## Verified On-Chain Proof Sequence (`stellar/deployments/testnet.json`)

| Step | Action | Expected / Observed Result | Transaction Hash / Explorer Link |
| --- | --- | --- | --- |
| TX #1 | `fund_pool(admin, 20 XLM)` | Deposited `200000000` stroops via native XLM SAC (`PoolFundedEvent`) | [`bf28a021c4ee...`](https://stellar.expert/explorer/testnet/tx/bf28a021c4ee2cdff27b2f6dbdab1c9750faf799ac996d34ddf2214d92e7e142) |
| TX #2 | `anchor_evidence(origin=0 Observed)` | Anchored digest `dd534d3c...` with `claim_key` `2c1e3178...` | [`67a23b790397...`](https://stellar.expert/explorer/testnet/tx/67a23b790397f17ac3255a8a6964a29a3133f2a07ae8c6ac962a62010f256eed) |
| Proof #3 | `settle_relief(unanchored digest)` | **Reverted** `Error(Contract, #5)` (`EvidenceNotAnchored`) via cross-contract lookup | [Inspect Pool Contract](https://stellar.expert/explorer/testnet/contract/CCO25JK5DPHP4D2EMGQQQCSHCT7FV25MKECRN7O5MUIOBMOAM2L6W3LV) |
| TX #4a | `anchor_evidence(origin=2 Synthetic)` | Anchored synthetic-tagged digest `0aec3062...` (`data_origin=2`) | [`cab803bbb5dc...`](https://stellar.expert/explorer/testnet/tx/cab803bbb5dce8482ba9956e01d6f6f67f7d996ff2efc8eb00c2fe7992ae9b5d) |
| Proof #4b | `settle_relief(synthetic digest)` | **Reverted** `Error(Contract, #6)` (`SyntheticEvidenceRejected`) | [Inspect Pool Contract](https://stellar.expert/explorer/testnet/contract/CCO25JK5DPHP4D2EMGQQQCSHCT7FV25MKECRN7O5MUIOBMOAM2L6W3LV) |
| TX #5 | `settle_relief(observed digest, 72 cm)` | **SUCCESS** — Paid **5 XLM** (`50000000` stroops) SAC to beneficiary; pool balance now **15.00 XLM** | [`8620fc51566b...`](https://stellar.expert/explorer/testnet/tx/8620fc51566b2d35010430f6e53e6da31b8ec70db0b7067af4cc670f13315f23) |
| TX #6a | `anchor_evidence(second digest, SAME claim_key)` | Anchored distinct digest `d189a535...` sharing `claim_key` `2c1e3178...` | [`a4e2a986c43c...`](https://stellar.expert/explorer/testnet/tx/a4e2a986c43cb9e5fd8e6a01bb118068cf7ba613b5a5df5e10489218ac637844) |
| Proof #6b | `settle_relief(second digest, SAME claim_key)` | **Reverted** `Error(Contract, #10)` (`ClaimPeriodAlreadySettled`) — stops period double-counting | [Inspect Pool Contract](https://stellar.expert/explorer/testnet/contract/CCO25JK5DPHP4D2EMGQQQCSHCT7FV25MKECRN7O5MUIOBMOAM2L6W3LV) |

---

## Judge Quickstart (Reproducible Commands)

### 1. Run Soroban contract unit tests & build WASM
```bash
# Linux / macOS:
cd stellar && cargo test --workspace && stellar contract build

# Windows PowerShell (with x86_64-pc-windows-gnu toolchain):
.\stellar\scripts\test_contracts.ps1
cd stellar && stellar contract build
```
Expected result: `9/9` unit tests passing in `aegis_evidence_registry`, `9/9` unit tests passing in `aegis_settlement_pool`, and optimized WASM artifacts (`6,254` bytes and `10,543` bytes).

### 2. Inspect live contracts via Stellar CLI
```bash
stellar contract invoke \
  --id CCO25JK5DPHP4D2EMGQQQCSHCT7FV25MKECRN7O5MUIOBMOAM2L6W3LV \
  --network testnet --send=no -- get_pool_balance
# Returns: "150000000" (15.00 XLM)
```

### 3. Run Python backend tests (offline + live Testnet smoke)
```bash
pip install -r requirements.txt
pytest backend/tests/test_stellar_integration.py -m "not testnet" -v
pytest backend/tests/test_stellar_integration.py -m testnet -v
```

### 4. Start backend + React cockpit
```bash
uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
# In a second terminal:
cd frontend && npm install && npm run dev
```
Open the **Stellar Testnet (`LIVE`)** tab in the left sidebar to inspect live ledger sequence, contract links, pool balance, and run simulated or live anchor/settlement flows. (The pre-existing Polygon/Hardhat panel is archived under **Legacy EVM**.)

---

## Architecture & Soroban Features Used

- **Cross-contract verification (`env.try_invoke_contract`)**: `aegis_settlement_pool` queries `aegis_evidence_registry::get_record` before any state mutation or token transfer.
- **Native Stellar Asset Contract (`token::Client`)**: Real Testnet XLM SAC deposits (`fund_pool`) and payouts (`settle_relief`).
- **Checks-effects-interactions**: Both `SettledDigest` and `SettledClaimKey` are persisted before calling `token::Client::transfer`.
- **Persistent storage with TTL extension**: `extend_ttl` protects issuer flags, agent flags, evidence records, and settled keys against archival.
- **Typed contract events (`#[contractevent]`)**: `IssuerUpdatedEvent`, `EvidenceAnchoredEvent`, `AgentUpdatedEvent`, `PoolFundedEvent`, and `ReliefSettledEvent`.
- **Native SHA-256 helper**: `hash_sha256` exposes `env.crypto().sha256`.
- **Domain-separated canonical v2 JSON**: `backend/app/evidence/canonicalize.py` preserves exact float precision, rejects `NaN`/`Infinity`, binds `schema_version`, `network`, and `contract_id`, and computes deterministic `claim_key = sha256(asset_id|geometry_hash|period_start|period_end|method_version)`.

---

## Environment Variables (`.env` — never commit!)

See `.env.example`:
```
STELLAR_NETWORK=testnet
STELLAR_RPC_URL=https://soroban-testnet.stellar.org
STELLAR_NETWORK_PASSPHRASE="Test SDF Network ; September 2015"
STELLAR_EVIDENCE_CONTRACT_ID=CAGOIG67AYS7V552SEIVSG4SD5Y464PQZOQNT6PGGJ7MQMCT26SEPP7F
STELLAR_POOL_CONTRACT_ID=CCO25JK5DPHP4D2EMGQQQCSHCT7FV25MKECRN7O5MUIOBMOAM2L6W3LV
STELLAR_TOKEN_CONTRACT_ID=CDLZFC3SYJYDZT7K67VZ75HPJVIEUVNIXF47ZG2FB2RMQQVU2HHGCYSC
# Optional server-side Testnet signing keys (omit for read-only + simulation mode):
STELLAR_ISSUER_SECRET=
STELLAR_AGENT_SECRET=
```

---

## Honest Scope & Known Limitations

- Testnet only: no mainnet assets, real disaster-relief pools, or institutional custody.
- Satellite band lookups (`backend/app/satellite.py`), HydroMT parabolic DEM grids (`backend/app/hydromt_engine.py`), and Panda carbon MRV calculations (`backend/app/panda_carbon_mrv.py`) are explicitly labeled `synthetic` / `algorithm_demo` with `settlement_eligible: false`.
- Legacy EVM contracts under `blockchain/` remain untouched as archived reference material and are not mixed with Stellar Testnet proof claims.
- `agent1_ml.py` uses scikit-learn `GradientBoostingClassifier` (not XGBoost).
