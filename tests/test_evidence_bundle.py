"""
Unit tests for AEGIS EmbedProof Engine (evidence bundling & screening).
Verifies:
1. Uncertainty screening correctly categorizes auto-approved distributions
2. Borderline distributions with wide uncertainty trigger mandatory reviewer sign-off
3. Sub-target distributions are rejected
4. Versioned assessment history retains immutable version hashes and diffs
5. Reviewer sign-off gate seals the bundle with verifiable cryptographic digest
6. Any tampering with bundle content is caught by digest verification
"""
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from backend.app.evidence_bundle import (
    EmbedProofEngine,
    PortableEvidenceBundle
)


def test_uncertainty_screening_auto_approves_tight_distribution():
    # 100 simulation runs of flood reduction % (target = 25%)
    # Tight distribution around 35%: 30% - 40%
    samples = [30.0 + (i * 0.1) for i in range(101)]
    result = EmbedProofEngine.screen_uncertainty(
        metric_name="flood_volume_reduction_pct",
        samples=samples,
        target_threshold=25.0,
        max_uncertainty_ratio=0.40
    )
    assert result.screening_verdict == "SCREEN_PASSED"
    assert result.p10 >= 25.0
    assert result.uncertainty_ratio <= 0.40


def test_uncertainty_screening_flags_borderline_wide_variance():
    # Median is 30% (above target 25%), but wide variance (5% to 55%)
    # P10 is ~10% (fails target), triggering BORDERLINE_NEEDS_REVIEW
    samples = [5.0 + (i * 0.5) for i in range(101)]
    result = EmbedProofEngine.screen_uncertainty(
        metric_name="flood_volume_reduction_pct",
        samples=samples,
        target_threshold=25.0,
        max_uncertainty_ratio=0.40
    )
    assert result.screening_verdict == "BORDERLINE_NEEDS_REVIEW"
    assert result.p50 >= 25.0
    assert result.p10 < 25.0


def test_uncertainty_screening_rejects_sub_target():
    # Distribution centered at 15% (fails target 25%)
    samples = [10.0 + (i * 0.1) for i in range(101)]
    result = EmbedProofEngine.screen_uncertainty(
        metric_name="flood_volume_reduction_pct",
        samples=samples,
        target_threshold=25.0
    )
    assert result.screening_verdict == "REJECTED"


def test_versioned_bundle_lifecycle_and_tamper_proofing():
    samples = [32.0 + (i * 0.08) for i in range(101)]
    screening = EmbedProofEngine.screen_uncertainty("flood_reduction_pct", samples, target_threshold=25.0)
    
    bundle = EmbedProofEngine.create_versioned_bundle(
        bundle_id="bnd_mithi_2026_01",
        project_id="prj_mithi_resilience",
        location_name="Mithi River Basin, Mumbai",
        coordinates={"lat": 19.0728, "lon": 72.8797},
        screening=screening,
        initial_metrics={"waterlogging_depth_cm": 65.0, "var_99_loss_usd": 1250000.0},
        author="AEGIS_MODEL_AGENT_1"
    )
    
    assert bundle.active_version.version_id == 1
    assert len(bundle.version_history) == 1
    assert EmbedProofEngine.verify_bundle_digest(bundle) is True

    # Append Version 2 after hydraulic upgrade
    bundle = EmbedProofEngine.append_version(
        bundle,
        updated_metrics={"waterlogging_depth_cm": 28.0, "var_99_loss_usd": 420000.0},
        author="CHIEF_HYDROLOGIST_OFFICER",
        changes_summary="Incorporated Phase 6 automated sluice gates"
    )
    assert bundle.active_version.version_id == 2
    assert len(bundle.version_history) == 2
    assert EmbedProofEngine.verify_bundle_digest(bundle) is True

    # Reviewer sign-off
    bundle = EmbedProofEngine.sign_off_bundle(
        bundle,
        reviewer_id="rev_dr_sen_hydrology",
        role="INDEPENDENT_AUDITOR",
        decision="APPROVED",
        rationale="Hydraulic calculations verified against ISRO NRSC catchment terrain model.", private_key=Ed25519PrivateKey.generate(), key_id="test-key"
    )
    assert bundle.reviewer_approval is not None
    assert bundle.reviewer_approval.decision == "APPROVED"
    assert EmbedProofEngine.verify_bundle_digest(bundle) is True

    # Tampering test: tamper with one metric in active version
    bundle.active_version.metrics["waterlogging_depth_cm"] = 5.0 # fraudulent edit
    assert EmbedProofEngine.verify_bundle_digest(bundle) is False
