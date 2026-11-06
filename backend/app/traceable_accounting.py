"""
AEGIS-CLIMATE Traceable Calculation DAG, Quantity Accounting & Selective Disclosure
Ported and synthesized from Ingot architecture.

Provides:
1. Traceable Calculation Graph (DAG where intermediate terms link to raw document SHA-256 hashes)
2. Salted Field-Level Selective Disclosure (prove compliance without leaking contractor rates or private PII)
3. Duplicate Claim Prevention Registry (rejects double-spending/double-claiming of environmental assets)
"""
from __future__ import annotations

import hashlib
import json
import math
import secrets
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Any, Optional, Set, Tuple
from pydantic import BaseModel, Field, ConfigDict
from eth_hash.auto import keccak


def canonical_json(data: Any) -> bytes:
    """Deterministic AEGIS Canonical Sorted JSON representation (not full RFC 8785 JCS)."""
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def keccak256_hex(data: bytes) -> str:
    return "0x" + keccak(data).hex()


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class EvidenceProvenance(BaseModel):
    document_id: str
    document_name: str
    sha256_checksum: str
    page_or_record_ref: str
    timestamp_utc: str


class ExtractedDocumentQuantity(BaseModel):
    """
    Source-linked quantity extracted from procurement/work invoices or sensor logs.
    Enforces separation of AI extraction from arithmetic and approval decisions.
    """
    extraction_id: str
    document_id: str
    document_name: str
    sha256_checksum: str
    raw_text_snippet: str
    field_name: str
    extracted_value: float
    unit: str
    confidence_score: float = Field(ge=0, le=1)
    extraction_method: str = "ai_parser"  # "ai_parser", "rule_based", "manual"
    requires_human_review: bool = False
    review_status: str = "PENDING_REVIEW"  # "PENDING_REVIEW", "APPROVED", "REJECTED"
    reviewed_by: Optional[str] = None
    review_timestamp: Optional[str] = None
    review_rationale: Optional[str] = None

    def validate_and_gate(self, min_confidence: float = 0.85, supported_units: Optional[Set[str]] = None) -> bool:
        """Gating logic: flags low-confidence, negative, non-finite, or unsupported unit extractions."""
        if self.extracted_value <= 0 or math.isnan(self.extracted_value) or math.isinf(self.extracted_value):
            self.requires_human_review = True
            return False
        if supported_units and self.unit.lower() not in {u.lower() for u in supported_units}:
            self.requires_human_review = True
            return False
        if self.confidence_score < min_confidence:
            self.requires_human_review = True
            return False
        return True

    def approve(self, reviewer_id: str, rationale: str = "Reviewed and verified against original source"):
        """Human reviewer explicit sign-off."""
        self.review_status = "APPROVED"
        self.reviewed_by = reviewer_id
        self.review_timestamp = datetime.now(timezone.utc).isoformat()
        self.review_rationale = rationale
        self.requires_human_review = False

    def to_calculation_input(self) -> CalculationInput:
        """Converts extraction into a CalculationInput. Blocks unapproved extractions requiring review."""
        from backend.app.calculation import UNITS
        if not math.isfinite(self.extracted_value) or self.extracted_value <= 0 or self.unit not in UNITS:
            raise ValueError("INVALID_EXTRACTION_VALUE_OR_UNIT: correct the source-linked value before use")
        if self.review_status == 'REJECTED' or ((self.requires_human_review or self.confidence_score < 0.85) and (self.review_status != "APPROVED" or not self.reviewed_by)):
            raise ValueError(
                f"UNAPPROVED_EXTRACTION: Extraction '{self.extraction_id}' requires human review approval before calculation incorporation."
            )
        prov = EvidenceProvenance(
            document_id=self.document_id,
            document_name=self.document_name,
            sha256_checksum=self.sha256_checksum,
            page_or_record_ref=f"Snippet: {self.raw_text_snippet[:60]}",
            timestamp_utc=self.review_timestamp or datetime.now(timezone.utc).isoformat()
        )
        return CalculationInput(
            name=self.field_name,
            value=self.extracted_value,
            unit=self.unit,
            provenance=prov
        )


class CalculationInput(BaseModel):
    name: str
    value: float
    unit: str
    provenance: Optional[EvidenceProvenance] = None


class CalculationNode(BaseModel):
    node_id: str
    metric_name: str
    formula: str
    inputs: List[CalculationInput]
    dependencies: List[str] = Field(default_factory=list)
    result_value: float
    unit: str
    node_hash: str = ""

    def compute_hash(self) -> str:
        payload = {
            "node_id": self.node_id,
            "metric_name": self.metric_name,
            "formula": self.formula,
            "inputs": [inp.model_dump() for inp in self.inputs],
            "dependencies": sorted(self.dependencies),
            "result_value": round(self.result_value, 6),
            "unit": self.unit
        }
        return keccak256_hex(canonical_json(payload))


class TraceableCalculationDAG:
    """Directed Acyclic Graph of calculations with evidence provenance and dependency tracking."""
    def __init__(self):
        self.nodes: Dict[str, CalculationNode] = {}

    def add_node(
        self,
        node_id: str,
        metric_name: str,
        formula: str,
        inputs: List[CalculationInput],
        result_value: float,
        unit: str,
        dependencies: Optional[List[str]] = None
    ) -> CalculationNode:
        deps = dependencies or []
        if node_id in self.nodes:
            raise ValueError('DUPLICATE_NODE_ID: create a new version instead of overwriting a dependency')
        for dep in deps:
            if dep not in self.nodes:
                raise ValueError(f"MISSING_DEPENDENCY: Prerequisite node '{dep}' does not exist in DAG.")

        from backend.app.calculation import evaluate_formula
        computed = evaluate_formula(formula, [(x.name,x.value,x.unit) for x in inputs],
            [(d,self.nodes[d].result_value,self.nodes[d].unit) for d in deps], unit)
        if not math.isfinite(result_value) or not math.isclose(result_value, computed, rel_tol=1e-10, abs_tol=1e-10):
            raise ValueError('ARITHMETIC_MISMATCH')
        node = CalculationNode(
            node_id=node_id,
            metric_name=metric_name,
            formula=formula,
            inputs=inputs,
            dependencies=deps,
            result_value=result_value,
            unit=unit
        )
        node.node_hash = node.compute_hash()
        self.nodes[node_id] = node
        return node

    def verify_dag_integrity(self) -> bool:
        """Verifies that every calculation node matches its recomputed cryptographic hash and dependencies exist."""
        for node in self.nodes.values():
            if node.compute_hash() != node.node_hash:
                return False
            for dep in node.dependencies:
                if dep not in self.nodes:
                    return False
        # Rebuild in insertion order: rejects cycles, wrong units and false arithmetic.
        try:
            rebuilt = TraceableCalculationDAG()
            for node in self.nodes.values():
                rebuilt.add_node(node.node_id,node.metric_name,node.formula,node.inputs,node.result_value,node.unit,node.dependencies)
        except ValueError:
            return False
        return True

    def export_trace(self) -> Dict[str, Any]:
        return {
            "node_count": len(self.nodes),
            "integrity_verified": self.verify_dag_integrity(),
            "nodes": [n.model_dump() for n in self.nodes.values()]
        }


# ─── SELECTIVE DISCLOSURE (SALTED COMMITMENTS) ───────────────────────────────

class SaltedFieldCommitment(BaseModel):
    field_name: str
    commitment_hash: str # keccak256(canonical(field + value + salt))


class SelectiveDisclosureRecord(BaseModel):
    record_id: str
    root_commitment: str
    field_commitments: Dict[str, str] # field_name -> commitment_hash
    salts: Dict[str, str] = Field(default_factory=dict, description="Private salts (kept off-chain)")
    values: Dict[str, Any] = Field(default_factory=dict, description="Private raw values")


class SelectiveDisclosureEngine:
    """
    Allows revealing arbitrary subsets of record fields while proving they were
    committed in the original root hash without revealing unshared fields.
    """
    @staticmethod
    def create_record(record_id: str, fields: Dict[str, Any]) -> SelectiveDisclosureRecord:
        field_commitments = {}
        salts = {}
        
        for k, v in fields.items():
            salt = secrets.token_hex(16)
            salts[k] = salt
            payload = {"field": k, "value": v, "salt": salt}
            field_commitments[k] = keccak256_hex(canonical_json(payload))

        # Root commitment is hash of sorted field commitment array
        sorted_hashes = [field_commitments[k] for k in sorted(field_commitments.keys())]
        root = keccak256_hex(canonical_json({"record_id": record_id, "commitments": sorted_hashes}))

        return SelectiveDisclosureRecord(
            record_id=record_id,
            root_commitment=root,
            field_commitments=field_commitments,
            salts=salts,
            values=fields
        )

    @staticmethod
    def generate_proof(
        record: SelectiveDisclosureRecord,
        disclose_fields: List[str]
    ) -> Dict[str, Any]:
        """Generates a disclosure proof disclosing only requested fields and their salts."""
        revealed = {}
        for f in disclose_fields:
            if f in record.values:
                revealed[f] = {
                    "value": record.values[f],
                    "salt": record.salts[f],
                    "commitment": record.field_commitments[f]
                }
        return {
            "record_id": record.record_id,
            "root_commitment": record.root_commitment,
            "all_field_commitments": record.field_commitments,
            "revealed_fields": revealed
        }

    @staticmethod
    def verify_disclosure(proof: Dict[str, Any]) -> bool:
        """Verifies that all revealed fields match their individual commitments and the root commitment."""
        try:
            if not isinstance(proof, dict):
                return False
            all_commits = proof.get("all_field_commitments")
            record_id = proof.get("record_id")
            expected_root = proof.get("root_commitment")
            revealed = proof.get("revealed_fields")
            if (not isinstance(all_commits, dict) or not all_commits
                    or not isinstance(record_id, str) or not record_id
                    or not isinstance(expected_root, str) or not expected_root
                    or not isinstance(revealed, dict) or not revealed):
                return False

            # Check root commitment integrity
            sorted_hashes = [all_commits[k] for k in sorted(all_commits.keys())]
            recomputed_root = keccak256_hex(canonical_json({"record_id": record_id, "commitments": sorted_hashes}))
            if recomputed_root != expected_root:
                return False

            # Verify each revealed field's salt and value matches its commitment
            for field_name, details in revealed.items():
                if not isinstance(details, dict) or not {"value", "salt", "commitment"} <= details.keys():
                    return False
                payload = {"field": field_name, "value": details["value"], "salt": details["salt"]}
                expected_commit = keccak256_hex(canonical_json(payload))
                if expected_commit != details["commitment"]:
                    return False
                if all_commits.get(field_name) != expected_commit:
                    return False

            return True
        except (TypeError, KeyError, ValueError):
            return False

    @staticmethod
    def verify_attested_disclosure(proof: Dict[str, Any], trusted_keys: Optional[dict] = None) -> Dict[str, Any]:
        """Offline verification of disclosure integrity and reviewer-signed commitment attestation."""
        from backend.app.evidence_bundle import EmbedProofEngine, PortableEvidenceBundle
        integrity = SelectiveDisclosureEngine.verify_disclosure(proof)
        attestation_valid = False
        source_bound = False
        if integrity and isinstance(proof, dict) and proof.get("attestation") and trusted_keys:
            try:
                attestation = PortableEvidenceBundle.model_validate(proof["attestation"])
                metrics = attestation.active_version.metrics
                attestation_valid = (
                    metrics.get("purpose") == "reviewed-document-disclosure-v1"
                    and attestation.project_id == proof["record_id"]
                    and metrics.get("root_commitment") == proof["root_commitment"]
                    and EmbedProofEngine.verify_reviewer_signature(attestation, trusted_keys)
                )
                source_sha = metrics.get("source_sha256")
                source_bound = bool(
                    attestation_valid
                    and isinstance(source_sha, str)
                    and source_sha
                    and all(
                        not isinstance(d.get("value"), dict) or d["value"].get("source_sha256") == source_sha
                        for d in proof["revealed_fields"].values()
                    )
                )
            except (ValueError, KeyError, TypeError, AttributeError):
                attestation_valid = False
                source_bound = False
        return {
            "integrity_valid": integrity,
            "attestation_valid": attestation_valid,
            "source_bound": source_bound,
            "valid": bool(integrity and attestation_valid and source_bound),
            "revocation_checked_live": False,
            "settlement_verified": False,
        }


# ─── DUPLICATE CLAIM PREVENTION REGISTRY ─────────────────────────────────────

class ClaimRecord(BaseModel):
    """Record of an authorized or registered environmental claim."""
    model_config = ConfigDict(extra="ignore")
    claim_id: str
    asset_id: str
    period_start: str
    period_end: str
    claim_type: str
    quantity: float
    units: str
    registered_at: str
    status: str = "ACTIVE"  # "ACTIVE", "REVOKED", "SUPERSEDED"
    caller_reference: Optional[str] = None
    max_allowance: Optional[float] = None
    revocation_reason: Optional[str] = None
    revoked_by: Optional[str] = None
    superseded_by: Optional[str] = None
    revision_history: List[Dict[str, Any]] = Field(default_factory=list)


from backend.app.claim_registry import DuplicateClaimRegistry
