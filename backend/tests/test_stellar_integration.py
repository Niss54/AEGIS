"""
Unit & Integration Tests for AEGIS Stellar / Soroban Layer and P0 Honesty Fixes.
Run offline by default; opt in to live Testnet smoke checks with: pytest -m testnet
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.evidence.canonicalize import (
    canonicalize_v2_sha256,
    compute_v2_digest_hex,
    compute_claim_key,
)
from backend.app.evidence.service import evidence_service
from backend.app.blockchain.stellar_client import (
    StellarClientError,
    normalize_origin,
    parse_hex32,
    parse_soroban_contract_error,
    stellar_client,
)
from backend.app.hydromt_engine import hydromt_engine, DelineateRequest
from backend.app.satellite import earth_observation_engine

client = TestClient(app)


# ─── CANONICAL v2 & CLAIM KEY DETERMINISM ────────────────────────────────────

def test_canonical_v2_preserves_float_precision_and_domain():
    p1 = {"metric": 1.0000001, "chain_id": "stellar-testnet"}
    p2 = {"metric": 1.0000002, "chain_id": "stellar-testnet"}
    # v1 rounded to 6 decimals and collided; v2 MUST distinguish them
    assert compute_v2_digest_hex(p1) != compute_v2_digest_hex(p2)

    # Domain separation: different network or contract_id MUST yield distinct digests
    d_net_a = compute_v2_digest_hex(p1, network="stellar-testnet", contract_id="CAAA")
    d_net_b = compute_v2_digest_hex(p1, network="stellar-mainnet", contract_id="CAAA")
    d_ctr_b = compute_v2_digest_hex(p1, network="stellar-testnet", contract_id="CBBB")
    assert d_net_a != d_net_b
    assert d_net_a != d_ctr_b


def test_canonical_v2_rejects_nan_and_inf():
    with pytest.raises(ValueError):
        canonicalize_v2_sha256({"val": float("nan")})
    with pytest.raises(ValueError):
        canonicalize_v2_sha256({"val": float("inf")})


def test_claim_key_determinism_and_validation():
    k1 = compute_claim_key("mumbai-mithi", "geom1", "2026-12-23T00:00:00Z", "2026-12-24T00:00:00Z", "v2.0.0")
    k2 = compute_claim_key("mumbai-mithi", "geom1", "2026-12-23T00:00:00Z", "2026-12-24T00:00:00Z", "v2.0.0")
    k3 = compute_claim_key("mumbai-mithi", "geom1", "2026-12-24T00:00:00Z", "2026-12-25T00:00:00Z", "v2.0.0")
    assert k1 == k2
    assert len(k1) == 64
    assert k1 != k3

    with pytest.raises(ValueError):
        compute_claim_key("", "geom1", "2026-12-23", "2026-12-24", "v2.0.0")


def test_v2_bundle_missing_stages_and_synthetic_fail_closed():
    b_missing = evidence_service.create_v2_bundle(
        analysis_id="a-1",
        asset_id="mumbai-mithi",
        geometry_hash="geom1",
        period_start="2026-12-23T00:00:00Z",
        period_end="2026-12-24T00:00:00Z",
        location_label="Mumbai",
        latitude=19.07,
        longitude=72.88,
        weather_vector={"precipitation_24h_mm": 90.0},
        agent1_result={"risk_score": 0.85},
        data_origin="observed",
    )
    assert b_missing["missing_stages"] == ["agent2_exposure", "agent3_policy"]
    assert b_missing["eligible_for_settlement"] is False

    b_syn = evidence_service.create_v2_bundle(
        analysis_id="a-2",
        asset_id="mumbai-mithi",
        geometry_hash="geom1",
        period_start="2026-12-23T00:00:00Z",
        period_end="2026-12-24T00:00:00Z",
        location_label="Mumbai",
        latitude=19.07,
        longitude=72.88,
        weather_vector={"precipitation_24h_mm": 90.0},
        agent1_result={"risk_score": 0.85},
        agent2_result={"waterlogging_depth_cm": 72},
        agent3_result={"var_estimate_inr": 1000},
        data_origin="synthetic",
    )
    assert b_syn["missing_stages"] == []
    assert b_syn["eligible_for_settlement"] is False

    b_obs = evidence_service.create_v2_bundle(
        analysis_id="a-3",
        asset_id="mumbai-mithi",
        geometry_hash="geom1",
        period_start="2026-12-23T00:00:00Z",
        period_end="2026-12-24T00:00:00Z",
        location_label="Mumbai",
        latitude=19.07,
        longitude=72.88,
        weather_vector={"precipitation_24h_mm": 90.0},
        agent1_result={"risk_score": 0.85},
        agent2_result={"waterlogging_depth_cm": 72},
        agent3_result={"var_estimate_inr": 1000},
        data_origin="observed",
    )
    assert b_obs["eligible_for_settlement"] is True
    assert len(b_obs["digest_sha256"]) == 64


# ─── SOROBAN ERROR PARSING & INPUT GUARDS ────────────────────────────────────

@pytest.mark.parametrize(
    "raw,contract,expected_name,expected_status",
    [
        ("HostError: Error(Contract, #5)", "pool", "EvidenceNotAnchored", 400),
        ("HostError: Error(Contract, #6)", "pool", "SyntheticEvidenceRejected", 403),
        ("HostError: Error(Contract, #10)", "pool", "ClaimPeriodAlreadySettled", 409),
        ("HostError: Error(Contract, #11)", "pool", "DepthBelowThreshold", 400),
        ("HostError: Error(Contract, #6)", "registry", "DigestAlreadyAnchored", 409),
        ("HostError: Error(Contract, #3)", "registry", "UnauthorizedIssuer", 403),
    ],
)
def test_soroban_error_mapping(raw, contract, expected_name, expected_status):
    parsed = parse_soroban_contract_error(raw, contract=contract)
    assert parsed["error_name"] == expected_name
    assert parsed["http_status"] == expected_status


def test_parse_hex32_and_origin():
    assert len(parse_hex32("0x" + "ab" * 32, "digest")) == 32
    assert normalize_origin("observed") == 0
    assert normalize_origin("modeled") == 1
    assert normalize_origin("synthetic") == 2
    with pytest.raises(StellarClientError):
        parse_hex32("not-hex", "digest")
    with pytest.raises(StellarClientError):
        normalize_origin("fake_origin")


# ─── REST API FAIL-CLOSED & P0 HONESTY CHECKS ────────────────────────────────

def test_stellar_settle_rejects_synthetic_before_broadcast():
    resp = client.post(
        "/stellar/settle",
        json={
            "evidence_digest": "aa" * 32,
            "depth_cm": 80,
            "beneficiary": "GAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAWHF",
            "data_origin": "synthetic",
            "simulate_only": False,
        },
    )
    assert resp.status_code == 403
    assert resp.json()["error"] == "SyntheticEvidenceRejected"


def test_stellar_canonicalize_endpoint():
    resp = client.post(
        "/stellar/canonicalize",
        json={
            "asset_id": "mumbai-mithi",
            "geometry_hash": "geom-v1-mithi-core",
            "period_start": "2026-12-23T00:00:00Z",
            "period_end": "2026-12-24T00:00:00Z",
            "data_origin": "synthetic",
            "depth_cm": 72,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["digest_sha256"]) == 64
    assert len(body["claim_key"]) == 64
    assert body["eligible_for_settlement"] is False


def test_p0_honesty_labels_satellite_hydromt_and_legacy_evm():
    sat = earth_observation_engine.get_sentinel2_metadata(19.07, 72.88)
    assert sat["data_origin"] == "synthetic"
    assert sat["is_live_download"] is False

    dem_res = hydromt_engine.delineate_catchment(DelineateRequest(basin_id="mumbai_mithi", grid_size=6))
    assert dem_res.data_origin == "synthetic"
    assert dem_res.settlement_eligible is False

    net = client.get("/api/v2/blockchain/network-status")
    assert net.status_code == 200
    data = net.json()
    assert data["legacy_evm_status"] == "archived_reference"
    assert data["current_block_height"] != 1234567


@pytest.mark.testnet
def test_live_testnet_status_smoke():
    status = stellar_client.get_status()
    assert status["network"] == "testnet"
    assert status["sdk_installed"] is True
    assert status["connected"] is True
    assert isinstance(status["latest_ledger"], int)
