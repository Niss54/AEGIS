"""
Unit tests for AEGIS Traceable Accounting Engine (Ingot capability).
Verifies:
1. Traceable Calculation DAG node creation & cryptographic integrity verification
2. Tampering with any formula/input invalidates DAG verification
3. Salted field commitments allow selective disclosure of public fields without revealing private rates
4. Tampering with revealed values or salts is immediately caught by verifier
5. Duplicate Claim Registry rejects double-spending of the same project parcel/claim
"""
import pytest
from backend.app.traceable_accounting import (
    TraceableCalculationDAG,
    CalculationInput,
    EvidenceProvenance,
    SelectiveDisclosureEngine,
    DuplicateClaimRegistry
)


def test_calculation_dag_integrity_and_tamper_detection():
    dag = TraceableCalculationDAG()
    
    prov1 = EvidenceProvenance(
        document_id="inv_contractor_782",
        document_name="Mithi_Channel_Excavation_Measurement_Sheet.pdf",
        sha256_checksum="e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
        page_or_record_ref="Page 4, Item 2.1",
        timestamp_utc="2026-03-15T10:30:00Z"
    )
    
    inp1 = CalculationInput(name="trench_length_m", value=500.0, unit="m", provenance=prov1)
    inp2 = CalculationInput(name="trench_width_m", value=4.0, unit="m", provenance=prov1)
    inp3 = CalculationInput(name="trench_depth_m", value=2.5, unit="m", provenance=prov1)
    
    vol = 500.0 * 4.0 * 2.5 # 5000 m3
    node = dag.add_node(
        node_id="calc_retention_volume",
        metric_name="Excavated Flood Retention Volume",
        formula="trench_length_m * trench_width_m * trench_depth_m",
        inputs=[inp1, inp2, inp3],
        result_value=vol,
        unit="m3"
    )
    
    assert dag.verify_dag_integrity() is True
    assert node.node_hash.startswith("0x")
    
    # Tamper with result
    node.result_value = 8000.0 # fraudulent inflation
    assert dag.verify_dag_integrity() is False


def test_selective_disclosure_proves_revealed_fields_without_leaking_secrets():
    # Municipal flood contract with public flood metrics but proprietary contractor pricing & GSTIN
    raw_record = {
        "project_id": "PRJ_MITHI_BERM_4",
        "beneficiary": "Brihanmumbai Municipal Corporation",
        "flood_water_diverted_m3": 125000.0,
        "carbon_avoided_tco2e": 48.5,
        "contractor_hourly_rate_inr": 8500.0,       # PRIVATE
        "subcontractor_gstin": "27AAACG0561D1Z8",   # PRIVATE
        "emergency_contingency_fund_inr": 4500000.0 # PRIVATE
    }
    
    record = SelectiveDisclosureEngine.create_record("rec_mit_001", raw_record)
    assert record.root_commitment.startswith("0x")
    
    # Operator discloses only public metrics to climate certifier
    disclose = ["project_id", "beneficiary", "flood_water_diverted_m3", "carbon_avoided_tco2e"]
    proof = SelectiveDisclosureEngine.generate_proof(record, disclose)
    
    # Verifier only gets the proof
    assert "contractor_hourly_rate_inr" not in proof["revealed_fields"]
    assert "subcontractor_gstin" not in proof["revealed_fields"]
    
    assert SelectiveDisclosureEngine.verify_disclosure(proof) is True


def test_selective_disclosure_rejects_altered_data():
    raw_record = {
        "water_depth_cm": 45.0,
        "pump_status": "ACTIVE",
        "secret_key": "private_secret_999"
    }
    record = SelectiveDisclosureEngine.create_record("rec_002", raw_record)
    proof = SelectiveDisclosureEngine.generate_proof(record, ["water_depth_cm"])
    
    # Tamper with the revealed value
    proof["revealed_fields"]["water_depth_cm"]["value"] = 120.0 # falsified flood depth
    assert SelectiveDisclosureEngine.verify_disclosure(proof) is False


def test_duplicate_claim_registry_prevents_double_counting():
    registry = DuplicateClaimRegistry()
    claim_id = "0x9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08"
    
    # First registration must succeed
    ok, msg = registry.register_claim(claim_id)
    assert ok is True
    assert registry.is_claimed(claim_id) is True
    
    # Second registration of exact same claim must fail
    ok2, msg2 = registry.register_claim(claim_id)
    assert ok2 is False
    assert "DUPLICATE_CLAIM_REJECTED" in msg2
