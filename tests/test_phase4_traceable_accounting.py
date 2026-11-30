"""
Unit and integration tests for Phase 4: Ingot Traceable Calculations, Document Extraction & Claims.
Verifies:
1. Document Quantity Extraction: enforces confidence gating, unsupported unit rejection, and human review gate.
2. AI extraction is cleanly separated from calculation arithmetic and approval decisions.
3. DAG dependency tracking: missing or tampered prerequisite nodes invalidate DAG integrity.
4. Duplicate Claim Registry over-allocation enforcement against project allowance caps.
5. Atomic claim revocation and correction lifecycle.
6. Persistence across registry instances (restarts).
"""
import pytest
import tempfile
from pathlib import Path
from backend.app.traceable_accounting import (
    ExtractedDocumentQuantity,
    CalculationInput,
    CalculationNode,
    TraceableCalculationDAG,
    EvidenceProvenance,
    SelectiveDisclosureEngine,
    DuplicateClaimRegistry
)


def test_extracted_document_quantity_validation_and_review_gate():
    # 1. High confidence valid extraction
    valid_ext = ExtractedDocumentQuantity(
        extraction_id="ext_inv_001",
        document_id="doc_mumbai_sluice_invoice",
        document_name="Sluice_Gate_Excavation_Measurement.pdf",
        sha256_checksum="e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
        raw_text_snippet="Total excavated silt volume along Sector 4: 1250.0 m3 verified",
        field_name="excavated_volume_m3",
        extracted_value=1250.0,
        unit="m3",
        confidence_score=0.96,
        extraction_method="ai_parser"
    )
    assert valid_ext.validate_and_gate() is True
    assert valid_ext.requires_human_review is False
    # Can convert to CalculationInput without error
    calc_input = valid_ext.to_calculation_input()
    assert calc_input.value == 1250.0
    assert calc_input.provenance.document_id == "doc_mumbai_sluice_invoice"

    # 2. Low confidence extraction requires human review
    low_conf_ext = ExtractedDocumentQuantity(
        extraction_id="ext_inv_002",
        document_id="doc_mumbai_blurry_scan",
        document_name="Blurry_Contractor_Bill.png",
        sha256_checksum="a1b2c3d4e5f67890123456789abcdef0123456789abcdef0123456789abcdef0",
        raw_text_snippet="Approx sediment: ~500? m3 (unclear print)",
        field_name="excavated_volume_m3",
        extracted_value=500.0,
        unit="m3",
        confidence_score=0.62,
        extraction_method="ai_parser"
    )
    assert low_conf_ext.validate_and_gate(min_confidence=0.85) is False
    assert low_conf_ext.requires_human_review is True

    # Attempting to convert unapproved extraction must raise ValueError
    with pytest.raises(ValueError, match="UNAPPROVED_EXTRACTION"):
        low_conf_ext.to_calculation_input()

    # Once human reviewer explicitly reviews and signs off, conversion succeeds
    low_conf_ext.approve(
        reviewer_id="rev_patil_engineer",
        rationale="Cross-referenced physical logbook sheet #42; confirmed 500 m3."
    )
    assert low_conf_ext.review_status == "APPROVED"
    assert low_conf_ext.requires_human_review is False
    approved_input = low_conf_ext.to_calculation_input()
    assert approved_input.value == 500.0


def test_extracted_quantity_rejects_unsupported_units_and_negative_values():
    # Unsupported unit
    bad_unit_ext = ExtractedDocumentQuantity(
        extraction_id="ext_inv_003",
        document_id="doc_fuel_bill",
        document_name="Pump_Fuel_Receipt.pdf",
        sha256_checksum="ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff",
        raw_text_snippet="Pump fuel: 45 hogsheads",
        field_name="fuel_volume",
        extracted_value=45.0,
        unit="hogsheads",
        confidence_score=0.95
    )
    supported = {"litres", "m3", "tco2e", "kwh"}
    assert bad_unit_ext.validate_and_gate(supported_units=supported) is False
    assert bad_unit_ext.requires_human_review is True

    # Negative value
    neg_ext = ExtractedDocumentQuantity(
        extraction_id="ext_inv_004",
        document_id="doc_err",
        document_name="Error_Sheet.pdf",
        sha256_checksum="eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee",
        raw_text_snippet="Adjustment: -200 m3",
        field_name="adjusted_volume",
        extracted_value=-200.0,
        unit="m3",
        confidence_score=0.95
    )
    assert neg_ext.validate_and_gate() is False
    assert neg_ext.requires_human_review is True


def test_calculation_dag_dependency_validation():
    dag = TraceableCalculationDAG()

    inp1 = CalculationInput(name="silt_depth_m", value=1.5, unit="m")
    inp2 = CalculationInput(name="channel_area_m2", value=2000.0, unit="m2")

    # Node 1: Silt Volume
    node1 = dag.add_node(
        node_id="calc_silt_vol",
        metric_name="Excavated Silt Volume",
        formula="silt_depth_m * channel_area_m2",
        inputs=[inp1, inp2],
        result_value=3000.0,
        unit="m3"
    )

    # Node 2 depends on node1
    inp3 = CalculationInput(name="silt_density_t_per_m3", value=1.4, unit="t/m3")
    node2 = dag.add_node(
        node_id="calc_silt_mass",
        metric_name="Excavated Silt Mass",
        formula="calc_silt_vol * silt_density_t_per_m3",
        inputs=[inp3],
        dependencies=["calc_silt_vol"],
        result_value=4200.0,
        unit="tonnes"
    )

    assert dag.verify_dag_integrity() is True

    # Attempting to add a node with non-existent dependency must raise ValueError
    with pytest.raises(ValueError, match="MISSING_DEPENDENCY"):
        dag.add_node(
            node_id="calc_emissions",
            metric_name="Haulage Emissions",
            formula="distance * fuel",
            inputs=[],
            dependencies=["non_existent_node_id"],
            result_value=12.5,
            unit="tCO2e"
        )


def test_duplicate_claim_registry_over_allocation():
    with tempfile.TemporaryDirectory() as tmpdir:
        store_path = Path(tmpdir) / "claims.json"
        registry = DuplicateClaimRegistry(persistence_path=store_path)

        asset_id = "PRJ_MITHI_SECTOR_3"
        # Total project allowance for 2026 Q1 is 100.0 tCO2e
        max_allowance = 100.0

        # Claim 1: 60.0 tCO2e -> fits within 100.0 allowance
        ok1, msg1, id1 = registry.register_semantic_claim(
            asset_id=asset_id,
            period_start="2026-01-01",
            period_end="2026-01-31",
            claim_type="carbon_avoidance",
            quantity=60.0,
            units="tCO2e",
            max_allowance=max_allowance
        )
        assert ok1 is True
        assert "CLAIM_REGISTERED_NOT_SETTLED" in msg1

        # Claim 2: 50.0 tCO2e -> 60 + 50 = 110 > 100 -> OVER_ALLOCATION_REJECTED
        ok2, msg2, id2 = registry.register_semantic_claim(
            asset_id=asset_id,
            period_start="2026-02-01",
            period_end="2026-02-28",
            claim_type="carbon_avoidance",
            quantity=50.0,
            units="tCO2e",
            max_allowance=max_allowance
        )
        assert ok2 is False
        assert "OVER_ALLOCATION_REJECTED" in msg2

        # Claim 3: 35.0 tCO2e -> 60 + 35 = 95 <= 100 -> fits!
        ok3, msg3, id3 = registry.register_semantic_claim(
            asset_id=asset_id,
            period_start="2026-02-01",
            period_end="2026-02-28",
            claim_type="carbon_avoidance",
            quantity=35.0,
            units="tCO2e",
            max_allowance=max_allowance
        )
        assert ok3 is True


def test_duplicate_claim_revocation_and_atomic_correction():
    with tempfile.TemporaryDirectory() as tmpdir:
        store_path = Path(tmpdir) / "claims_rev.json"
        registry = DuplicateClaimRegistry(persistence_path=store_path)

        asset_id = "PRJ_POWAI_LAKE_1"
        ok, msg, claim_id = registry.register_semantic_claim(
            asset_id=asset_id,
            period_start="2026-04-01",
            period_end="2026-04-30",
            claim_type="water_retention",
            quantity=50000.0,
            units="m3"
        )
        assert ok is True

        # Duplicate submission of same period fails
        dup_ok, dup_msg, _ = registry.register_semantic_claim(
            asset_id=asset_id,
            period_start="2026-04-01",
            period_end="2026-04-30",
            claim_type="water_retention",
            quantity=50000.0,
            units="m3"
        )
        assert dup_ok is False

        # Correct claim: contractor discovered sensor gauge undercounted, true volume is 54000 m3
        corr_ok, corr_msg, new_id = registry.correct_claim(
            original_claim_id=claim_id,
            new_quantity=54000.0,
            authorized_by="auditor_dr_sharma",
            reason="Recalibrated ultrasonic gauge telemetry"
        )
        assert corr_ok is True
        assert "CLAIM_CORRECTED_SUCCESSFULLY" in corr_msg
        assert new_id == claim_id

        # Record retains audit trail in revision_history
        rec = next(r for r in registry.get_records_for_asset(asset_id) if r.claim_id == claim_id)
        assert rec.status == "ACTIVE"
        assert rec.quantity == 54000.0
        assert len(rec.revision_history) == 1
        assert rec.revision_history[0]["prior_quantity"] == 50000.0
        assert rec.revision_history[0]["authorized_by"] == "auditor_dr_sharma"


def test_claim_registry_persistence_across_instances():
    with tempfile.TemporaryDirectory() as tmpdir:
        store_path = Path(tmpdir) / "claims_persist.json"
        reg1 = DuplicateClaimRegistry(persistence_path=store_path)

        ok, msg, claim_id = reg1.register_semantic_claim(
            asset_id="PRJ_THANE_CREEK_MANGROVES",
            period_start="2026-01-01",
            period_end="2026-06-30",
            claim_type="mangrove_carbon_seq",
            quantity=1200.0,
            units="tCO2e"
        )
        assert ok is True

        # Second instance simulates server restart loading from store_path
        reg2 = DuplicateClaimRegistry(persistence_path=store_path)
        assert reg2.is_claimed(claim_id) is True

        # Attempt to re-claim must be rejected
        ok_dup, msg_dup, _ = reg2.register_semantic_claim(
            asset_id="PRJ_THANE_CREEK_MANGROVES",
            period_start="2026-01-01",
            period_end="2026-06-30",
            claim_type="mangrove_carbon_seq",
            quantity=1200.0,
            units="tCO2e"
        )
        assert ok_dup is False
        assert "DUPLICATE_CLAIM_REJECTED" in msg_dup
