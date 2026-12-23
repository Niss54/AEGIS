"""
AEGIS -> Stellar / Soroban FastAPI Router
Mounts under `/stellar/*` (and `/api/v1/stellar/*` for versioned consistency).
Enforces fail-closed validation before any settlement transaction is broadcast.
"""
from __future__ import annotations

from typing import Any, Dict, Optional, Union
from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from backend.app.blockchain.stellar_client import (
    StellarClientError,
    normalize_origin,
    stellar_client,
)
from backend.app.evidence.canonicalize import (
    compute_claim_key,
    compute_v2_digest_hex,
)

router = APIRouter(prefix="/stellar", tags=["Stellar Soroban Settlement Layer"])


class CanonicalDigestRequest(BaseModel):
    asset_id: str = Field(..., min_length=1, examples=["mumbai-mithi"])
    geometry_hash: str = Field(..., min_length=1, examples=["geom-v1-mithi-core"])
    period_start: str = Field(..., min_length=1, examples=["2026-12-23T00:00:00Z"])
    period_end: str = Field(..., min_length=1, examples=["2026-12-24T00:00:00Z"])
    method_version: str = Field(default="v2.0.0")
    data_origin: Union[int, str] = Field(default="observed")
    depth_cm: int = Field(..., ge=0, examples=[72])
    contract_id: str = Field(default="")
    network: str = Field(default="stellar-testnet")
    extra: Dict[str, Any] = Field(default_factory=dict)


class AnchorEvidenceRequest(BaseModel):
    digest: str = Field(..., description="64-char SHA-256 hex digest of canonical v2 bundle")
    report_ref: str = Field(..., description="64-char SHA-256 hex reference ID")
    claim_key: str = Field(..., description="64-char SHA-256 period-deduplication claim key")
    schema_version: int = Field(default=2, ge=1)
    data_origin: Union[int, str] = Field(
        default="observed", description="0/observed, 1/modeled, or 2/synthetic"
    )
    simulate_only: bool = Field(default=False)


class SettleReliefRequest(BaseModel):
    evidence_digest: str = Field(..., description="64-char SHA-256 hex digest")
    depth_cm: int = Field(..., ge=0, description="Observed flood depth in cm")
    beneficiary: str = Field(..., min_length=5, description="Stellar G... beneficiary address")
    data_origin: Optional[Union[int, str]] = Field(
        default=None,
        description="Optional client-declared origin checked fail-closed before broadcast",
    )
    simulate_only: bool = Field(
        default=False,
        description="When true, runs live Soroban simulation without submitting a tx",
    )


def _error_response(exc: StellarClientError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content=exc.to_dict())


@router.get("/status")
async def stellar_status():
    """Live Soroban Testnet RPC health, latest ledger sequence, and contract IDs."""
    return stellar_client.get_status()


@router.get("/deployments")
async def stellar_deployments():
    """Returns the public `stellar/deployments/testnet.json` manifest (zero secrets)."""
    manifest = stellar_client.load_deployments()
    if not manifest:
        raise HTTPException(
            status_code=404,
            detail="No stellar/deployments/testnet.json manifest found yet.",
        )
    return manifest


@router.post("/canonicalize")
async def stellar_canonicalize(req: CanonicalDigestRequest):
    """Computes deterministic canonical v2 SHA-256 digest and claim_key."""
    try:
        origin_code = normalize_origin(req.data_origin)
        claim_key = compute_claim_key(
            asset_id=req.asset_id,
            geometry_hash=req.geometry_hash,
            period_start=req.period_start,
            period_end=req.period_end,
            method_version=req.method_version,
        )
        payload = {
            "asset_id": req.asset_id,
            "claim_key": claim_key,
            "data_origin": origin_code,
            "depth_cm": req.depth_cm,
            "geometry_hash": req.geometry_hash,
            "method_version": req.method_version,
            "period_end": req.period_end,
            "period_start": req.period_start,
            **req.extra,
        }
        digest = compute_v2_digest_hex(
            payload,
            network=req.network,
            contract_id=req.contract_id,
            schema_version="2.0.0",
        )
        return {
            "schema_version": "2.0.0",
            "network": req.network,
            "contract_id": req.contract_id,
            "claim_key": claim_key,
            "digest_sha256": digest,
            "data_origin_code": origin_code,
            "eligible_for_settlement": origin_code != 2,
        }
    except (ValueError, StellarClientError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/anchor")
async def stellar_anchor(req: AnchorEvidenceRequest):
    """Anchors a canonical v2 evidence record on `aegis_evidence_registry`."""
    try:
        return stellar_client.anchor_evidence(
            digest_hex=req.digest,
            report_ref_hex=req.report_ref,
            claim_key_hex=req.claim_key,
            schema_version=req.schema_version,
            data_origin=req.data_origin,
            simulate_only=req.simulate_only,
        )
    except StellarClientError as exc:
        return _error_response(exc)


@router.post("/settle")
async def stellar_settle(req: SettleReliefRequest):
    """
    Executes or simulates evidence-gated parametric flood relief settlement.
    Backend strictly rejects client-declared `synthetic` evidence with HTTP 403
    when `simulate_only=False`; on-chain contract independently enforces the same
    gate regardless of backend callers.
    """
    try:
        return stellar_client.settle_relief(
            evidence_digest_hex=req.evidence_digest,
            depth_cm=req.depth_cm,
            beneficiary=req.beneficiary,
            data_origin=req.data_origin,
            simulate_only=req.simulate_only,
        )
    except StellarClientError as exc:
        return _error_response(exc)


@router.get("/evidence/{digest}")
async def stellar_get_evidence(digest: str):
    """Read-only lookup of an anchored `EvidenceRecord` on Stellar Testnet."""
    try:
        return stellar_client.get_evidence_record(digest)
    except StellarClientError as exc:
        return _error_response(exc)


@router.get("/claim/{claim_key}/status")
async def stellar_claim_status(claim_key: str):
    """Checks whether a `claim_key` period has already been settled on-chain."""
    try:
        return stellar_client.is_claim_settled(claim_key)
    except StellarClientError as exc:
        return _error_response(exc)


@router.get("/pool-balance")
async def stellar_pool_balance():
    """Returns real SAC token balance held by `aegis_settlement_pool`."""
    try:
        return stellar_client.get_pool_balance()
    except StellarClientError as exc:
        return _error_response(exc)
