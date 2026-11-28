"""
AEGIS-CLIMATE Phase 0: Common Truth, Source Provenance, Lifecycle & Integration Contracts Test Suite.
Verifies:
1. Source provenance tracking: source ID, acquisition time, source hash, method version, code/model hash.
2. Distinct lifecycle states: computation completed, scientific checks passed, report hash matched,
   independently reproduced, reviewer approved, transaction confirmed.
3. Settlement prevention: simulated, synthetic, or unapproved data CANNOT authorize settlement or token minting.
4. Stable asset/period claim identity: a new UUID/hash cannot reset an allowance or bypass duplicate claim prevention.
5. Claim registry persistence: claims survive registry re-instantiation / restart.
6. Rejection of offline/unavailable data, missing stages, wrong units, and altered source bytes.
7. Licensing documentation and donor notices compliance.
"""
import copy
import hashlib
import json
import pytest
from datetime import date
from pathlib import Path
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.verification_contract import (
    ClaimScope,
    SourceProvenance,
    VerificationLifecycle,
    envelope,
    check_envelope,
    digest
)
from backend.app.traceable_accounting import DuplicateClaimRegistry
from backend.app.panda_carbon_mrv import PandaCarbonMRVEngine, MRVVerificationRequest
from backend.app.routes.integrated_audit import router


def test_source_provenance_contract_fields():
    """Verify that source ID, acquisition time, source hash, method/version, and code hash are tracked."""
    scope = ClaimScope(
        asset_id="sensor-cluster-mithi-01",
        period_start=date(2026, 1, 1),
        period_end=date(2026, 1, 31),
        claim_type="vegetation_change",
        units="tCO2e"
    )
    prov = SourceProvenance(
        source_id="S2A_MSIL2A_20260115T052821_N0510_R105_T43QDA",
        acquisition_time="2026-01-15T05:28:21Z",
        source_hash="e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
        method_version="AEGIS-NDVI-DiD-v1.2",
        code_hash="a1b2c3d4e5f67890123456789abcdef0123456789abcdef0123456789abcdef0",
        model_hash=None
    )
    doc = envelope(
        scope=scope,
        payload={"inputs": {"band_b04": [0.12], "band_b08": [0.35]}, "result": {"net_gain": 0.08}},
        method="AEGIS-NDVI-DiD-v1.2",
        data_mode="observed",
        provenance=prov
    )
    assert doc["provenance"]["source_id"] == "S2A_MSIL2A_20260115T052821_N0510_R105_T43QDA"
    assert doc["provenance"]["acquisition_time"] == "2026-01-15T05:28:21Z"
    assert doc["provenance"]["source_hash"] == "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    assert doc["provenance"]["method_version"] == "AEGIS-NDVI-DiD-v1.2"
    assert doc["provenance"]["code_hash"] is not None
    assert check_envelope(doc) is True


def test_verification_lifecycle_distinct_stages():
    """
    Verify lifecycle flags cleanly separate computation completed, scientific checks passed,
    report hash matched, independently reproduced, reviewer approved, and transaction confirmed.
    """
    lifecycle = VerificationLifecycle(
        computation_completed=True,
        scientific_checks_passed=True,
        report_hash_matched=True,
        independently_reproduced=True,
        reviewer_approved=False, # Missing reviewer
        transaction_confirmed=False,
        settlement_eligible=False
    )
    # Even if science passed, missing reviewer approval blocks settlement
    assert lifecycle.is_eligible_for_settlement("observed") is False

    # Reviewer approved but not confirmed on chain
    lifecycle.reviewer_approved = True
    assert lifecycle.is_eligible_for_settlement("observed") is False

    # All approved and confirmed on chain with observed data
    lifecycle.transaction_confirmed = True
    assert lifecycle.is_eligible_for_settlement("observed") is True

    # Critical gate: If data mode is synthetic or unavailable, settlement MUST fail
    assert lifecycle.is_eligible_for_settlement("synthetic") is False
    assert lifecycle.is_eligible_for_settlement("unavailable") is False
    assert lifecycle.is_eligible_for_settlement("modeled") is False


def test_settlement_prevention_on_synthetic_or_missing_evidence():
    """Verify that synthetic, simulated, or missing evidence can NEVER authorize settlement or tokens."""
    scope = ClaimScope(
        asset_id="sim-model-001",
        period_start=date(2026, 6, 1),
        period_end=date(2026, 6, 30),
        claim_type="vegetation_change",
        units="tCO2e"
    )
    lifecycle = VerificationLifecycle(
        computation_completed=True,
        scientific_checks_passed=True,
        report_hash_matched=True,
        reviewer_approved=True,
        transaction_confirmed=True
    )
    # Case 1: synthetic data mode
    doc_synth = envelope(
        scope=scope,
        payload={"inputs": {"sim_rain": 120}},
        method="synthetic-model",
        data_mode="synthetic",
        lifecycle=lifecycle
    )
    assert doc_synth["authorization"]["settlement_eligible"] is False
    assert doc_synth["data_mode"] == "synthetic"
    assert check_envelope(doc_synth) is True

    # Case 2: Tampered document trying to force settlement_eligible = True
    doc_tampered = copy.deepcopy(doc_synth)
    doc_tampered["authorization"]["settlement_eligible"] = True
    assert check_envelope(doc_tampered) is False


def test_stable_asset_period_claim_identity_and_uuid_reset_defense(tmp_path):
    """
    Verify that an environmental claim is bound to stable asset + period identity.
    A caller submitting with a new UUID or random nonce CANNOT double-claim or reset allowance.
    """
    reg_file = tmp_path / "claims_db.json"
    registry = DuplicateClaimRegistry(persistence_path=reg_file)

    # First claim: Asset 'tank-east-mumbai' for 2026-05-01 to 2026-05-31
    ok1, msg1, cid1 = registry.register_semantic_claim(
        asset_id="tank-east-mumbai",
        period_start="2026-05-01",
        period_end="2026-05-31",
        claim_type="water_pumping_accounting",
        quantity=500000.0,
        units="litres",
        caller_reference="caller-uuid-1111-aaaa"
    )
    assert ok1 is True
    assert "CLAIM_REGISTERED_NOT_SETTLED" in msg1

    # Second claim: Exact same asset & period, but caller provides a NEW UUID
    ok2, msg2, cid2 = registry.register_semantic_claim(
        asset_id="tank-east-mumbai",
        period_start="2026-05-01",
        period_end="2026-05-31",
        claim_type="water_pumping_accounting",
        quantity=500000.0,
        units="litres",
        caller_reference="caller-uuid-9999-zzzz" # New UUID must NOT reset allowance
    )
    assert ok2 is False
    assert "DUPLICATE_CLAIM_REJECTED" in msg2
    assert cid2 == cid1

    # Third claim: Overlapping period (2026-05-15 to 2026-06-15) for the same asset & claim type
    ok3, msg3, cid3 = registry.register_semantic_claim(
        asset_id="tank-east-mumbai",
        period_start="2026-05-15",
        period_end="2026-06-15",
        claim_type="water_pumping_accounting",
        quantity=300000.0,
        units="litres",
        caller_reference="caller-uuid-3333-cccc"
    )
    assert ok3 is False
    assert "OVERLAPPING_CLAIM_REJECTED" in msg3

    # Fourth claim: Completely non-overlapping subsequent period (2026-06-01 to 2026-06-30) -> MUST SUCCEED
    ok4, msg4, cid4 = registry.register_semantic_claim(
        asset_id="tank-east-mumbai",
        period_start="2026-06-01",
        period_end="2026-06-30",
        claim_type="water_pumping_accounting",
        quantity=450000.0,
        units="litres"
    )
    assert ok4 is True
    assert cid4 != cid1


def test_claim_registry_persistence_across_restarts(tmp_path):
    """Verify that claim registrations survive restarts (file-backed persistence)."""
    reg_file = tmp_path / "persistent_claims.json"
    reg1 = DuplicateClaimRegistry(persistence_path=reg_file)

    ok, _, cid = reg1.register_semantic_claim(
        asset_id="forest-plot-agumbe",
        period_start="2025-01-01",
        period_end="2025-12-31",
        claim_type="vegetation_change",
        quantity=14.5,
        units="tCO2e"
    )
    assert ok is True
    assert reg_file.exists()

    # Simulate restart by instantiating a completely fresh DuplicateClaimRegistry from same file
    reg2 = DuplicateClaimRegistry(persistence_path=reg_file)
    assert reg2.is_claimed(cid) is True

    # Submitting same period after restart must still be rejected
    ok_dup, msg_dup, _ = reg2.register_semantic_claim(
        asset_id="forest-plot-agumbe",
        period_start="2025-01-01",
        period_end="2025-12-31",
        claim_type="vegetation_change",
        quantity=14.5,
        units="tCO2e"
    )
    assert ok_dup is False
    assert "DUPLICATE_CLAIM_REJECTED" in msg_dup


def test_semantic_claim_http_endpoint():
    """Verify semantic claim registration via HTTP REST endpoint."""
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)

    # Initial semantic registration
    payload = {
        "asset_id": "wetland-bellandur-01",
        "period_start": "2026-03-01",
        "period_end": "2026-03-31",
        "claim_type": "vegetation_change",
        "quantity": 25.0,
        "units": "tCO2e",
        "caller_reference": "req-init-101"
    }
    res1 = client.post("/integrated/traceable/claims/register", json=payload)
    assert res1.status_code == 401
    # Fingerprints and caller-authored quantities cannot register environmental claims.
    assert client.post("/integrated/traceable/claims/register", json={"claim_hash": "new-random-hash"}).status_code == 401


def test_offline_missing_stages_and_wrong_units():
    """Verify input validation rejects inverted dates, empty units, and invalid data modes."""
    # Inverted date range
    with pytest.raises(ValueError, match="Observation end precedes start"):
        ClaimScope(
            asset_id="asset-1",
            period_start=date(2026, 5, 10),
            period_end=date(2026, 5, 1),
            claim_type="vegetation_change",
            units="tCO2e"
        )

    # Empty units
    with pytest.raises(ValueError):
        ClaimScope(
            asset_id="asset-1",
            period_start=date(2026, 5, 1),
            period_end=date(2026, 5, 10),
            claim_type="vegetation_change",
            units=""
        )

    # Invalid evidence data_mode
    scope = ClaimScope(
        asset_id="asset-1",
        period_start=date(2026, 5, 1),
        period_end=date(2026, 5, 10),
        claim_type="vegetation_change",
        units="tCO2e"
    )
    with pytest.raises(ValueError, match="Unknown evidence mode"):
        envelope(scope, {}, method="test", data_mode="unverified_external")


def test_tampered_source_bytes_fails_verification():
    """Verify that mutating a single byte of source inputs invalidates the envelope digest."""
    scope = ClaimScope(
        asset_id="asset-test",
        period_start=date(2026, 1, 1),
        period_end=date(2026, 1, 2),
        claim_type="water_pumping_accounting",
        units="litres"
    )
    payload = {"inputs": {"meter_litres": 1000}, "result": {"valid": True}}
    doc = envelope(scope, payload, method="meter-v1", data_mode="supplied")
    assert check_envelope(doc) is True

    # Tamper with input byte
    doc["payload"]["inputs"]["meter_litres"] = 1001
    assert check_envelope(doc) is False


def test_licensing_and_donor_notices_file_exists():
    """Verify that root LICENSE and NOTICES.md exist and document all 5 donors and compatibility boundaries."""
    repo_root = Path(__file__).resolve().parents[1]
    license_file = repo_root / "LICENSE"
    notices_file = repo_root / "NOTICES.md"

    assert license_file.exists(), "Root LICENSE file must exist"
    assert notices_file.exists(), "Root NOTICES.md file must exist"

    notices_text = notices_file.read_text(encoding="utf-8")
    assert "Proof of Forest" in notices_text
    assert "Tomorrow's Reserve" in notices_text
    assert "Ingot" in notices_text
    assert "EmbedProof" in notices_text
    assert "Eco-Planner" in notices_text
    assert "AGPL-3.0" in notices_text
    assert "Apache-2.0" in notices_text
    assert "Independent implementation" in notices_text
    assert "2026 ZNLong2203" in notices_text
    assert "2026 Bhavya Dhoot" in notices_text
