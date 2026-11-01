"""
AEGIS-CLIMATE Uncertainty-Aware Screening, Reviewer Approval & Portable Evidence Bundle
Ported and synthesized from EmbedProof architecture.

Provides:
1. Uncertainty-Aware Screening (P10, P50, P90 percentile evaluation & auto-approval gates)
2. Versioned Assessment Tracking (Audit trail of changes across iterations)
3. Cryptographic Reviewer Sign-Off Gate (Human-in-the-loop audit approvals)
4. Self-Contained Portable Verification Bundle (AEGIS Canonical export with standalone verifier)
"""
from __future__ import annotations

import json
import time
import math
import hashlib
import base64
from typing import Dict, List, Any, Optional, Literal
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.exceptions import InvalidSignature
from backend.app.verification_contract import canonical_v2
from pydantic import BaseModel, Field
from eth_hash.auto import keccak


def canonical_json(data: Any) -> bytes:
    """Deterministic AEGIS Canonical Sorted JSON representation (Python sort_keys serialization; not full RFC 8785 JCS)."""
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def keccak256_hex(data: bytes) -> str:
    return "0x" + keccak(data).hex()


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


AUTHORIZED_REVIEWER_ROLES = {
    "SENIOR_HYDROLOGIST",
    "RISK_AUDITOR",
    "MUNICIPAL_OFFICER",
    "CERTIFIED_MRV_AUDITOR",
    "LEAD_CLIMATE_AUDITOR",
    "INDEPENDENT_AUDITOR"
}
REVIEW_DOMAIN_PREFIX = "AEGIS_REVIEW_ED25519_V2"


class CalibratedPredictionInterval(BaseModel):
    """
    Calibrated predictive uncertainty interval (distinct from raw empirical sample percentiles).
    Populated ONLY from a SHA-256 verified split-conformal ML artifact when is_calibrated=True.
    """
    confidence_level: Optional[float] = None
    lower_bound: float
    upper_bound: float
    calibration_method: str = 'NOT_CALIBRATED'
    is_calibrated: bool = False
    model_id: str = ''
    model_version_hash: str = ''
    dataset_sha256: str = ''
    measured_test_coverage: Optional[float] = None


class UncertaintyScreeningResult(BaseModel):
    metric_name: str
    target_threshold: float
    sample_count: int
    p10: float
    p50: float
    p90: float
    mean: float
    std_dev: float
    uncertainty_ratio: float # (p90 - p10) / p50
    screening_verdict: str   # "SCREEN_PASSED", "BORDERLINE_NEEDS_REVIEW", "REJECTED"
    rationale: str
    calibrated_interval: Optional[CalibratedPredictionInterval] = None


class AssessmentVersion(BaseModel):
    version_id: int
    created_at_epoch: float
    author: str
    changes_summary: str
    metrics: Dict[str, Any]
    version_hash: str


class ReviewerSignOff(BaseModel):
    reviewer_id: str
    role: str # e.g. "SENIOR_HYDROLOGIST", "RISK_AUDITOR", "MUNICIPAL_OFFICER"
    decision: Literal["APPROVED", "REJECTED", "CHANGES_REQUESTED"]
    rationale: str
    signature: str # 0x-prefixed cryptographic signature
    timestamp_epoch: float = Field(default_factory=time.time)
    key_id: str = ""
    algorithm: str = "Ed25519"
    evidence_digest: str = ""


class PortableEvidenceBundle(BaseModel):
    bundle_id: str
    schema_version: str = "AEGIS-BUNDLE-v2.0"
    created_at_epoch: float
    project_id: str
    location_name: str
    coordinates: Dict[str, float]
    screening: Optional[UncertaintyScreeningResult] = None
    active_version: AssessmentVersion
    version_history: List[AssessmentVersion]
    reviewer_approval: Optional[ReviewerSignOff] = None
    artifact_manifest: Dict[str, str] # filename -> sha256
    bundle_digest: str = ""

    def compute_digest(self) -> str:
        body = self.model_dump(exclude={"bundle_digest"})
        return sha256_hex(canonical_v2(body)) if self.schema_version == 'AEGIS-BUNDLE-v2.0' else keccak256_hex(canonical_json(body))

    def evidence_digest(self) -> str:
        return sha256_hex(canonical_v2(self.model_dump(exclude={"bundle_digest", "reviewer_approval"})))


class EmbedProofEngine:
    """Assessment screener, audit ledger, and bundle generator."""

    @staticmethod
    def screen_uncertainty(
        metric_name: str,
        samples: List[float],
        target_threshold: float,
        max_uncertainty_ratio: float = 0.40,
        compute_calibrated_interval: bool = False
    ) -> UncertaintyScreeningResult:
        if not samples:
            raise ValueError("EMPTY_SAMPLES: Cannot screen empty samples")
        if not math.isfinite(target_threshold) or not math.isfinite(max_uncertainty_ratio) or max_uncertainty_ratio < 0:
            raise ValueError("INVALID_SCREENING_POLICY")
        if compute_calibrated_interval:
            raise ValueError("CALIBRATION_UNAVAILABLE: empirical samples do not establish calibrated prediction coverage")

        for idx, s in enumerate(samples):
            if s is None or isinstance(s, bool) or not isinstance(s, (int, float)) or math.isnan(s) or math.isinf(s):
                raise ValueError(f"INVALID_SAMPLE_DATA: NaN or infinite sample detected at index {idx} ({s})")

        sorted_s = sorted(samples)
        n = len(sorted_s)
        
        def pct(p: float) -> float:
            k = (n - 1) * p
            f = math.floor(k)
            c = math.ceil(k)
            if f == c:
                return sorted_s[int(k)]
            d0 = sorted_s[f] * (c - k)
            d1 = sorted_s[c] * (k - f)
            return d0 + d1

        p10 = round(pct(0.10), 4)
        p50 = round(pct(0.50), 4)
        p90 = round(pct(0.90), 4)
        mean_val = round(sum(sorted_s) / n, 4)
        variance = sum((x - mean_val) ** 2 for x in sorted_s) / n
        std_val = round(math.sqrt(variance), 4)

        uncertainty_ratio = round((p90 - p10) / max(0.001, abs(p50)), 4)

        if p10 >= target_threshold and uncertainty_ratio <= max_uncertainty_ratio:
            verdict = "SCREEN_PASSED"
            rationale = (
                f"P10 ({p10:.2f}) meets target ({target_threshold:.2f}) with bounded "
                f"uncertainty ratio ({uncertainty_ratio:.2f} <= {max_uncertainty_ratio:.2f})."
            )
        elif p50 >= target_threshold:
            verdict = "BORDERLINE_NEEDS_REVIEW"
            rationale = (
                f"Median P50 ({p50:.2f}) meets target ({target_threshold:.2f}), but pessimistic "
                f"P10 ({p10:.2f}) falls below target or uncertainty ({uncertainty_ratio:.2f}) is high. Human review mandatory."
            )
        else:
            verdict = "REJECTED"
            rationale = (
                f"Median P50 ({p50:.2f}) fails target ({target_threshold:.2f}). Insufficient mitigation."
            )

        calibrated = None

        return UncertaintyScreeningResult(
            metric_name=metric_name,
            target_threshold=target_threshold,
            sample_count=n,
            p10=p10,
            p50=p50,
            p90=p90,
            mean=mean_val,
            std_dev=std_val,
            uncertainty_ratio=uncertainty_ratio,
            screening_verdict=verdict,
            rationale=rationale,
            calibrated_interval=calibrated
        )

    @staticmethod
    def screen_calibrated_hydrology(req_data: Dict[str, Any]) -> UncertaintyScreeningResult:
        """Conformalized split-CQR interval screening using SHA-256 verified ERA5+GloFAS artifact."""
        from backend.app.conformal_calibrator import CalibratedHydrologyRequest, screen_hydrology_conformal
        req = CalibratedHydrologyRequest.model_validate(req_data)
        res = screen_hydrology_conformal(req)
        threshold = req.target_threshold_m3s if req.target_threshold_m3s is not None else res["upper_bound_m3s"]
        verdict = "REJECTED" if res["band"] == "red" else ("BORDERLINE_NEEDS_REVIEW" if res["band"] == "amber" else "SCREEN_PASSED")
        return UncertaintyScreeningResult(
            metric_name="conformal_river_discharge_m3s",
            target_threshold=threshold,
            sample_count=1,
            p10=res["lower_bound_m3s"],
            p50=res["median_m3s"],
            p90=res["upper_bound_m3s"],
            mean=res["median_m3s"],
            std_dev=round(res["interval_width_m3s"] / 3.29, 4),
            uncertainty_ratio=res["uncertainty_ratio"],
            screening_verdict=verdict,
            rationale=(
                f"Split-CQR 90% interval [{res['lower_bound_m3s']}, {res['upper_bound_m3s']}] m3/s "
                f"(median {res['median_m3s']} m3/s, empirical test coverage {res['measured_test_coverage']:.1%})."
            ),
            calibrated_interval=CalibratedPredictionInterval(
                confidence_level=0.90,
                lower_bound=res["lower_bound_m3s"],
                upper_bound=res["upper_bound_m3s"],
                calibration_method=res["calibration_method"],
                is_calibrated=True,
                model_id=res["model_id"],
                model_version_hash=res["model_version_hash"],
                dataset_sha256=res["dataset_sha256"],
                measured_test_coverage=res["measured_test_coverage"],
            ),
        )

    @staticmethod
    def screen_calibrated_emissions(req_data: Dict[str, Any]) -> UncertaintyScreeningResult:
        """EmbedProof-parity split-CQR steel emissions intensity screening using SHA-256 verified artifact."""
        from backend.app.conformal_calibrator import CalibratedEmissionsRequest, screen_emissions_conformal
        req = CalibratedEmissionsRequest.model_validate(req_data)
        res = screen_emissions_conformal(req)
        threshold = req.declared_see_tco2_per_t if req.declared_see_tco2_per_t is not None else res["q05_tco2_per_t"]
        verdict = "REJECTED" if res["band"] == "red" else ("BORDERLINE_NEEDS_REVIEW" if res["band"] == "amber" else "SCREEN_PASSED")
        width = max(0.0, res["q95_tco2_per_t"] - res["q05_tco2_per_t"])
        return UncertaintyScreeningResult(
            metric_name=f"conformal_emissions_{res['route']}_tco2_per_t",
            target_threshold=threshold,
            sample_count=1,
            p10=res["q05_tco2_per_t"],
            p50=res["q50_tco2_per_t"],
            p90=res["q95_tco2_per_t"],
            mean=res["q50_tco2_per_t"],
            std_dev=round(width / 3.29, 4),
            uncertainty_ratio=round(width / max(0.001, res["q50_tco2_per_t"]), 4),
            screening_verdict=verdict,
            rationale=(
                f"EmbedProof Split-CQR 90% interval [{res['q05_tco2_per_t']}, {res['q95_tco2_per_t']}] tCO2e/t "
                f"(risk_score={res['risk_score']}, band={res['band']}, test coverage={res['measured_test_coverage']:.1%})."
            ),
            calibrated_interval=CalibratedPredictionInterval(
                confidence_level=0.90,
                lower_bound=res["q05_tco2_per_t"],
                upper_bound=res["q95_tco2_per_t"],
                calibration_method=res["calibration_method"],
                is_calibrated=True,
                model_id=res["model_id"],
                model_version_hash=res["model_version_hash"],
                dataset_sha256=res["dataset_sha256"],
                measured_test_coverage=res["measured_test_coverage"],
            ),
        )

    @staticmethod
    def create_versioned_bundle(
        bundle_id: str,
        project_id: str,
        location_name: str,
        coordinates: Dict[str, float],
        screening: UncertaintyScreeningResult,
        initial_metrics: Dict[str, Any],
        author: str = "AEGIS_SYSTEM",
        artifact_manifest: Optional[Dict[str, str]] = None
    ) -> PortableEvidenceBundle:
        now = time.time()
        v1_payload = {
            "version_id": 1,
            "created_at_epoch": now,
            "author": author,
            "changes_summary": "Initial baseline assessment generation",
            "metrics": initial_metrics
        }
        v1_hash = keccak256_hex(canonical_json(v1_payload))
        v1 = AssessmentVersion(**v1_payload, version_hash=v1_hash)

        bundle = PortableEvidenceBundle(
            bundle_id=bundle_id,
            created_at_epoch=now,
            project_id=project_id,
            location_name=location_name,
            coordinates=coordinates,
            screening=screening,
            active_version=v1,
            version_history=[v1],
            artifact_manifest=artifact_manifest or {}
        )
        bundle.bundle_digest = bundle.compute_digest()
        return bundle

    @staticmethod
    def append_version(
        bundle: PortableEvidenceBundle,
        updated_metrics: Dict[str, Any],
        author: str,
        changes_summary: str
    ) -> PortableEvidenceBundle:
        now = time.time()
        next_ver = bundle.active_version.version_id + 1
        payload = {
            "version_id": next_ver,
            "created_at_epoch": now,
            "author": author,
            "changes_summary": changes_summary,
            "metrics": updated_metrics
        }
        v_hash = keccak256_hex(canonical_json(payload))
        new_v = AssessmentVersion(**payload, version_hash=v_hash)
        
        bundle.active_version = new_v
        bundle.version_history.append(new_v)
        bundle.reviewer_approval = None
        bundle.bundle_digest = bundle.compute_digest()
        return bundle

    @staticmethod
    def sign_off_bundle(
        bundle: PortableEvidenceBundle,
        reviewer_id: str,
        role: str,
        decision: str,
        rationale: str,
        private_key_dummy_sig: str = "",
        *, private_key: Optional[Ed25519PrivateKey] = None, key_id: str = ""
    ) -> PortableEvidenceBundle:
        """Records reviewer approval signature with domain separation and updates bundle digest."""
        if role not in AUTHORIZED_REVIEWER_ROLES:
            raise ValueError(f"UNAUTHORIZED_REVIEWER_ROLE: Role '{role}' is not authorized to sign off evidence bundles.")
        if private_key_dummy_sig or private_key is None or not key_id or not rationale.strip():
            raise ValueError("REGISTERED_SIGNING_KEY_AND_REASON_REQUIRED")
        bundle.reviewer_approval = ReviewerSignOff(
            reviewer_id=reviewer_id,
            role=role,
            decision=decision,
            rationale=rationale,
            signature="",
            timestamp_epoch=time.time(), key_id=key_id, evidence_digest=bundle.evidence_digest()
        )
        bundle.reviewer_approval.signature = base64.b64encode(private_key.sign(_review_payload(bundle))).decode('ascii')
        bundle.bundle_digest = bundle.compute_digest()
        return bundle

    @staticmethod
    def verify_reviewer_signature(bundle: PortableEvidenceBundle, trusted_keys: Optional[dict] = None) -> bool:
        """Trust keys must come from the verifier's configuration, never from the bundle."""
        if not bundle.reviewer_approval or not trusted_keys:
            return False
        appr = bundle.reviewer_approval
        trust = trusted_keys.get(appr.key_id)
        if not trust or trust.get('revoked', False) or appr.role not in AUTHORIZED_REVIEWER_ROLES:
            return False
        if trust.get('reviewer_id') != appr.reviewer_id or trust.get('role') != appr.role or appr.algorithm != 'Ed25519':
            return False
        if not (trust.get('not_before', 0) <= appr.timestamp_epoch <= min(time.time() + 60, trust.get('not_after', float('inf')))):
            return False
        if appr.evidence_digest != bundle.evidence_digest() or not EmbedProofEngine.verify_bundle_digest(bundle):
            return False
        try:
            Ed25519PublicKey.from_public_bytes(base64.b64decode(trust['public_key'], validate=True)).verify(base64.b64decode(appr.signature, validate=True), _review_payload(bundle))
            return True
        except (InvalidSignature, ValueError, KeyError, TypeError):
            return False

    @staticmethod
    def verify_bundle_digest(bundle: PortableEvidenceBundle) -> bool:
        """Verifies the AEGIS Canonical Sorted JSON hash of the portable evidence bundle."""
        return bundle.compute_digest() == bundle.bundle_digest


def _review_payload(bundle):
    approval = bundle.reviewer_approval.model_dump(exclude={'signature'})
    return canonical_v2({'domain': REVIEW_DOMAIN_PREFIX, 'approval': approval})
