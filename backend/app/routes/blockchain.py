"""AEGIS-CHAIN v2.0 Blockchain, IPFS, and Evidence Verification Router."""
from fastapi import APIRouter, HTTPException, Query, Depends
from backend.app.action_gate import reject_legacy_action
from pydantic import BaseModel, Field
from typing import Dict, Any, Optional, List
import time

from backend.app.blockchain.chain_client import chain_client
from backend.app.blockchain.risk_anchor import risk_anchor_service
from backend.app.blockchain.bond_manager import bond_manager
from backend.app.blockchain.cfmc_manager import cfmc_manager
from backend.app.blockchain.evidence_verifier import evidence_verifier
from backend.app.ipfs.storage import ipfs_client

router = APIRouter(tags=["AEGIS-CHAIN Blockchain & Evidence Gateway"])


# ─── MODELS ─────────────────────────────────────────────────────────────────

class AnchorRequest(BaseModel):
    lat: float = Field(..., example=19.0728)
    lon: float = Field(..., example=72.8797)
    risk_score: float = Field(..., ge=0.0, le=1.0, example=0.78)
    ipfs_cid: str = Field(..., example="bafybeigdyrzt5sfp7udm7hu76uh7y26nf3efuylqabf3oclgtqy55fbzdi")
    location_name: str = Field(..., example="Mumbai — Mithi River Basin")


class VerifyEvidenceRequest(BaseModel):
    payload: Dict[str, Any]
    expected_digest: str


class CFMCRetireRequest(BaseModel):
    amount: int = Field(..., gt=0, example=50)
    reason: str = Field("Corporate ESG Climate Neutrality", example="Offset Scope 1 Emissions")


class SettleReliefRequest(BaseModel):
    evidence_digest: str = Field(..., example="0x1234567890abcdef1234567890abcdef1234567890abcdef1234567890abcdef")
    flood_depth_cm: int = Field(..., ge=1, example=65)
    municipal_beneficiary: str = Field(..., example="0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266")
    zk_proof: Optional[str] = Field("0x", example="0x")


class CFMCRetireResilienceRequest(BaseModel):
    amount: int = Field(..., gt=0, example=50)
    evidence_digest: str = Field(..., example="0x1234567890abcdef1234567890abcdef1234567890abcdef1234567890abcdef")
    memo: Optional[str] = Field("Toucan / KlimaDAO programmatic offset retirement", example="Toucan / KlimaDAO programmatic offset retirement")


# ─── BLOCKCHAIN ENDPOINTS ───────────────────────────────────────────────────

@router.get("/blockchain/status")
@router.get("/blockchain/stats")
async def get_blockchain_stats():
    """Returns chain health, smart contract addresses, and activity statistics."""
    return chain_client.get_stats()


@router.get("/blockchain/network-status")
async def get_blockchain_network_status():
    """
    Returns legacy EVM RPC connection status without fabricated block heights
    or mislabeled Hardhat fallback addresses. For live Stellar Testnet status,
    use GET /stellar/status.
    """
    connected = bool(chain_client.w3.is_connected()) if chain_client.w3 else False
    chain_id = getattr(chain_client, "chain_id", None)
    if chain_id == 31337:
        network_label = "Hardhat Local EVM (Legacy Reference)"
    elif chain_id == 80002:
        network_label = "Polygon Amoy Testnet (Legacy EVM Reference)"
    else:
        network_label = f"EVM Chain {chain_id} (Legacy Reference)"

    block_height = None
    if connected and chain_client.w3 is not None:
        try:
            block_height = int(chain_client.w3.eth.block_number)
        except Exception:
            block_height = None

    return {
        "network": network_label,
        "legacy_evm_status": "archived_reference",
        "chain_id": chain_id,
        "rpc_url": getattr(chain_client, "rpc_url", None),
        "connected": connected,
        "current_block_height": block_height,
        "contracts": {
            "AEGISRiskLedger": getattr(chain_client, "ledger_address", getattr(chain_client, "risk_anchor_address", None)),
            "DisasterBond": getattr(chain_client, "bond_address", None),
            "CarbonFloodCredit": getattr(chain_client, "cfmc_address", None),
            "EvidenceRegistry": getattr(chain_client, "evidence_registry_address", None),
        },
        "stats": chain_client.get_stats(),
    }


@router.post("/blockchain/anchor", dependencies=[Depends(reject_legacy_action)])
async def anchor_risk(req: AnchorRequest):
    """Manually anchor a climate assessment to the on-chain ledger."""
    res = await chain_client.anchor_assessment(
        lat=req.lat,
        lon=req.lon,
        risk_score=req.risk_score,
        ipfs_cid=req.ipfs_cid,
        location_name=req.location_name
    )
    if req.risk_score >= 0.65:
        await chain_client.notify_bond(
            lat=req.lat,
            lon=req.lon,
            risk_score_bps=int(req.risk_score * 10000),
            assessment_id=res["assessment_id"]
        )
    return res


@router.get("/blockchain/assessment/{assessment_id}")
async def get_assessment(assessment_id: str):
    """Fetch on-chain assessment by ID."""
    assessment = chain_client.get_assessment(assessment_id)
    if not assessment:
        raise HTTPException(status_code=404, detail="Assessment not found on-chain")
    return assessment


@router.get("/blockchain/location-history")
async def get_location_history(lat: float = Query(...), lon: float = Query(...)):
    """Fetch all immutable assessments recorded for a coordinate."""
    return {"history": chain_client.get_location_history(lat, lon)}


@router.get("/blockchain/bonds")
async def get_bonds(lat: Optional[float] = None, lon: Optional[float] = None):
    """List registered parametric disaster bonds and current consecutive breach counters."""
    return {"bonds": await bond_manager.list_bonds(lat, lon)}


@router.get("/blockchain/cfmc/balance")
async def get_cfmc_balance(address: str = Query(...)):
    """Fetch Carbon Flood Mitigation Credit (CFMC) ERC-20 token balance."""
    return {
        "address": address,
        "symbol": "CFMC",
        "balance": cfmc_manager.get_balance(address),
        "name": "Carbon Flood Mitigation Credit"
    }


@router.post("/blockchain/cfmc/retire", dependencies=[Depends(reject_legacy_action)])
async def retire_cfmc(req: CFMCRetireRequest):
    """Retire CFMC tokens as an ESG flood-avoidance climate offset."""
    return {
        "status": "retired",
        "amount": req.amount,
        "reason": req.reason,
        "tx_hash": chain_client._generate_tx_hash(),
        "timestamp": int(time.time())
    }


@router.post("/blockchain/settle-relief", dependencies=[Depends(reject_legacy_action)])
async def settle_relief(req: SettleReliefRequest):
    """
    Autonomous stablecoin emergency relief settlement for AI agents.
    Enforces ClimateEvidenceRegistry verification and UNDP Double-Counting Defense.
    """
    try:
        res = chain_client.settle_emergency_relief(
            evidence_digest=req.evidence_digest,
            depth_cm=req.flood_depth_cm,
            municipal_beneficiary=req.municipal_beneficiary,
            zk_proof=req.zk_proof or "0x"
        )
        return res
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/blockchain/cfmc/retire-resilience", dependencies=[Depends(reject_legacy_action)])
async def retire_cfmc_resilience(req: CFMCRetireResilienceRequest):
    """
    Retire CFMC carbon offset tokens tied to a verified flood resilience evidence digest.
    """
    try:
        res = chain_client.retire_offset_for_flood_resilience(
            amount=req.amount,
            evidence_digest=req.evidence_digest,
            memo=req.memo or "Flood resilience offset retirement"
        )
        return res
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


# ─── EVIDENCE TAMPER VERIFICATION ENDPOINTS ─────────────────────────────────

@router.post("/evidence/verify")
async def verify_evidence(req: VerifyEvidenceRequest):
    """
    Independently verify report payload integrity against an anchored cryptographic digest.
    Demonstrates tamper-evidence for independent auditors and reviewers.
    """
    return evidence_verifier.verify(req.payload, req.expected_digest)


@router.post("/evidence/compute-digest")
async def compute_digest(payload: Dict[str, Any]):
    """Compute canonical cryptographic digests for a report."""
    sha_digest, keccak_digest = evidence_verifier.compute_digests(payload)
    return {
        "canonical_json": evidence_verifier.canonicalize(payload),
        "sha256": sha_digest,
        "keccak256": keccak_digest
    }


# ─── IPFS ENDPOINTS ─────────────────────────────────────────────────────────

@router.post("/ipfs/store", dependencies=[Depends(reject_legacy_action)])
async def store_ipfs(payload: Dict[str, Any], filename: str = "aegis_climate_report.json"):
    """Pin a report payload to IPFS/Filecoin via Pinata and return CIDv1."""
    return await ipfs_client.pin_json(payload, filename=filename)


@router.get("/ipfs/retrieve/{cid}")
async def retrieve_ipfs(cid: str):
    """Retrieve pinned content by CID."""
    cached = ipfs_client.retrieve(cid)
    if cached is not None:
        return {"cid": cid, "payload": cached}
    return {"cid": cid, "gateway_url": f"https://gateway.pinata.cloud/ipfs/{cid}"}


# ─── V2 FULL PIPELINE (AI + IPFS + BLOCKCHAIN + BONDS) ─────────────────────

from backend.app.schemas import AnalyzeRequest
from backend.app.routes.analyze import analyze_location

@router.post("/analyze")
async def analyze_v2(req: AnalyzeRequest):
    """
    Compute modeled risk and local evidence digests without publishing or settlement.
    """
    base_response = await analyze_location(req)
    base_dict = base_response.model_dump()
    sha_digest, keccak_digest = evidence_verifier.compute_digests(base_dict)
    return {**base_dict, "data_mode": "modeled", "settlement_eligible": False,
        "blockchain": {"status": "NOT_SUBMITTED", "transaction_confirmed": False,
            "tx_hash": None, "block_number": None, "ipfs_cid": None, "ipfs_url": None,
            "explorer_url": None, "assessment_id": None,
            "evidence_digest": sha_digest, "keccak256_digest": keccak_digest,
            "bond_status": {"notified": False, "triggered_bonds": []},
            "cfmc_status": {"eligible": False},
            "reason": "Risk analysis is modeled. No reviewed evidence-to-action adapter is installed."}}


# ─── PHASE 14 SMART CONTRACT INFRASTRUCTURE & INVARIANT PIPELINE ─────────────

from backend.app.contract_ledger import contract_ledger_controller, BlockchainAnchorModel
from backend.app.parametric_insurance import (
    parametric_bond_controller,
    DisasterBondModel,
    TriggerEvaluationRequest,
    BondSettlementRequest,
    CFMCMitigationRewardRequest,
    evaluate_parametric_trigger
)


class KeccakHashRequest(BaseModel):
    hotspot: str = Field(..., example="Mumbai Mithi River Basin")
    var_amount: float = Field(..., example=250.0)
    ipfs_cid: str = Field(..., example="bafybeigterra_sentinel_phase14_mock_cid_v1")


@router.post("/blockchain/hash/compute")
async def compute_keccak_invariant(req: KeccakHashRequest):
    """
    Computes mathematical governing invariant:
    Hash_onchain = keccak256(Hotspot || VaR || IPFS_CID)
    Returns full cryptographic commitment specifications and Solidity encoding schemes.
    """
    return contract_ledger_controller.get_onchain_hash_details(
        hotspot=req.hotspot,
        var_amount=req.var_amount,
        ipfs_cid=req.ipfs_cid
    )


@router.get("/blockchain/phase14/health")
async def get_contract_ledger_health():
    """
    Returns Phase 14 Smart Contract & IPFS Pinning health and circuit breaker state.
    """
    return contract_ledger_controller.get_health()


@router.post("/blockchain/phase14/pipeline", dependencies=[Depends(reject_legacy_action)], response_model=BlockchainAnchorModel)
async def execute_phase14_pipeline(payload: Dict[str, Any]):
    """
    Executes PRD Phase 14 Operational Pipeline and returns BlockchainAnchorModel.
    """
    try:
        return await contract_ledger_controller.execute_phase_pipeline(payload)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


# ─── PHASE 15 PARAMETRIC DISASTER INSURANCE & SMART BOND SETTLEMENT ─────────

@router.post("/blockchain/parametric/evaluate")
async def evaluate_parametric_bond_trigger(req: TriggerEvaluationRequest):
    """
    Evaluates Phase 15 mathematical governing invariant:
    Trigger(D) = I_{D >= D_threshold} => Payout(Beneficiary)
    """
    return evaluate_parametric_trigger(
        depth_cm=req.waterlogging_depth_cm,
        threshold_cm=req.threshold_depth_cm,
        risk_score_bps=req.risk_score_bps,
        threshold_risk_bps=req.threshold_risk_bps,
        principal_usd=req.notional_principal_usd,
        coverage_limit_usd=req.coverage_limit_usd
    )


@router.post("/blockchain/parametric/settle", dependencies=[Depends(reject_legacy_action)])
async def settle_parametric_disaster_bond(req: BondSettlementRequest):
    """
    Executes automated parametric smart bond settlement with circuit breaker failover.
    """
    return await parametric_bond_controller.settle_parametric_bond(
        bond_id=req.bond_id,
        assessment_id=req.assessment_id,
        depth_cm=req.waterlogging_depth_cm,
        risk_score_bps=req.risk_score_bps,
        beneficiary=req.beneficiary,
        payout_amount_usd=req.payout_amount_usd,
        force_fallback=req.force_fallback
    )


@router.post("/blockchain/parametric/cfmc/evaluate", dependencies=[Depends(reject_legacy_action)])
async def evaluate_cfmc_reward(req: CFMCMitigationRewardRequest):
    """
    Evaluates and issues Carbon Flood Mitigation Credit (CFMC) rewards.
    """
    return await parametric_bond_controller.evaluate_cfmc_mitigation_reward(
        beneficiary=req.beneficiary,
        assessment_id=req.assessment_id,
        risk_score_bps=req.risk_score_bps,
        dem_depth_cm=req.dem_depth_cm,
        lat=req.lat,
        lon=req.lon
    )


@router.get("/blockchain/phase15/health")
async def get_parametric_insurance_health():
    """
    Returns Phase 15 Parametric Insurance & Smart Bond health and circuit breaker status.
    """
    return parametric_bond_controller.get_health()


@router.post("/blockchain/phase15/pipeline", dependencies=[Depends(reject_legacy_action)], response_model=DisasterBondModel)
async def execute_phase15_pipeline(payload: Dict[str, Any]):
    """
    Executes PRD Phase 15 Operational Pipeline and returns DisasterBondModel.
    """
    try:
        return await parametric_bond_controller.execute_phase_pipeline(payload)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))

