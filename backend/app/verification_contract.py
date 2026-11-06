"""Versioned evidence envelope. Integrity is deliberately separate from authorization."""
import hashlib
import json
from datetime import date
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator


def canonical_v1(value) -> bytes:
    """AEGIS sorted JSON v1; not advertised as RFC8785. No rounding or field removal."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def digest(value) -> str:
    return hashlib.sha256(canonical_v1(value)).hexdigest()


def normalize_numbers(value):
    """JSON transports cannot preserve the distinction between 12000 and 12000.0.

    Normalize only integer-valued floats. Do not round, drop fields or normalize text.
    This is AEGIS v2 transport normalization, not an RFC8785 implementation.
    """
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, list):
        return [normalize_numbers(item) for item in value]
    if isinstance(value, dict):
        return {key:normalize_numbers(item) for key,item in value.items()}
    return value


def canonical_v2(value):
    return canonical_v1(normalize_numbers(value))


class ClaimScope(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    asset_id: str = Field(min_length=1, max_length=100)
    geometry_hash: str | None = None
    period_start: date
    period_end: date
    claim_type: Literal["vegetation_change", "water_pumping_accounting"]
    units: str = Field(min_length=1)

    @model_validator(mode="after")
    def ordered(self):
        if self.period_end < self.period_start:
            raise ValueError("Observation end precedes start")
        return self

    def identity(self):
        return digest(self.model_dump(mode="json"))


class SourceProvenance(BaseModel):
    """
    Provenance tracking for raw observations or input datasets.
    Captures source ID, acquisition time, raw source hash, method version,
    and engine code/model hashes.
    """
    model_config = ConfigDict(extra="forbid")
    source_id: str = Field(min_length=1, max_length=200, description="Identifier of the data feed, sensor, tile or document source")
    acquisition_time: str = Field(min_length=1, max_length=100, description="ISO 8601 acquisition timestamp or observation window")
    source_hash: str = Field(min_length=1, max_length=100, description="Cryptographic hash of raw input/source bytes")
    method_version: str = Field(min_length=1, max_length=100, description="Versioned algorithm or methodology identifier")
    code_hash: Optional[str] = Field(default=None, description="SHA-256 digest of engine implementation code")
    model_hash: Optional[str] = Field(default=None, description="SHA-256 digest of model weights or parameters")


class VerificationLifecycle(BaseModel):
    """
    Explicit lifecycle stages separating computation from verification and settlement.
    Enforces Phase 0 invariant: computation != verification != authorization != confirmed transaction.
    """
    model_config = ConfigDict(extra="forbid")
    computation_completed: bool = False
    scientific_checks_passed: bool = False
    report_hash_matched: bool = False
    independently_reproduced: bool = False
    reviewer_approved: bool = False
    transaction_confirmed: bool = False
    settlement_eligible: bool = False

    def is_eligible_for_settlement(self, data_mode: str) -> bool:
        """
        Enforce strict Phase 0 gate:
        Settlement is ONLY permitted when all stages are verified AND data is not synthetic/unavailable.
        """
        if data_mode != "observed":
            return False
        return (
            self.computation_completed and
            self.scientific_checks_passed and
            self.report_hash_matched and
            self.independently_reproduced and
            self.reviewer_approved and
            self.transaction_confirmed
        )


def envelope(
    scope: ClaimScope,
    payload: dict,
    *,
    method: str,
    data_mode: str,
    provenance: Optional[SourceProvenance] = None,
    lifecycle: Optional[VerificationLifecycle] = None,
    schema_version: str = 'aegis-evidence-2'
) -> dict:
    if data_mode not in {"observed", "supplied", "modeled", "synthetic", "unavailable"}:
        raise ValueError("Unknown evidence mode")

    inputs = payload.get("inputs", {})
    if provenance is None:
        src_id = str(inputs.get("source_id") or payload.get("source_id") or "unspecified_source")
        acq_time = str(inputs.get("acquisition_time") or payload.get("acquisition_time") or str(scope.period_start))
        provenance = SourceProvenance(
            source_id=src_id,
            acquisition_time=acq_time,
            source_hash=digest(inputs),
            method_version=method,
            code_hash=payload.get("code_digest"),
            model_hash=payload.get("model_hash"),
        )

    if lifecycle is None:
        lifecycle = VerificationLifecycle(
            computation_completed=True,
            scientific_checks_passed=bool(payload.get("result", {}).get("eligible", False) or payload.get("passed", False)),
            report_hash_matched=False,
            independently_reproduced=False,
            reviewer_approved=False,
            transaction_confirmed=False,
            settlement_eligible=False,
        )

    # Invariant: synthetic, modeled or unapproved evidence can NEVER be settlement eligible
    settlement_ok = lifecycle.is_eligible_for_settlement(data_mode)
    lifecycle = lifecycle.model_copy(update={"settlement_eligible": settlement_ok})

    body = {
        "schema_version": schema_version,
        "serialization": "aegis-sorted-json-v1" if schema_version == 'aegis-evidence-1' else 'aegis-normalized-json-v2',
        "scope": scope.model_dump(mode="json"),
        "claim_id": scope.identity(),
        "method": method,
        "data_mode": data_mode,
        "provenance": provenance.model_dump(mode="json"),
        "lifecycle": lifecycle.model_dump(mode="json"),
        "payload": payload,
        "source_digest": digest(inputs),
        "authorization": {
            "reviewer_approved": lifecycle.reviewer_approved,
            "transaction_confirmed": lifecycle.transaction_confirmed,
            "settlement_eligible": settlement_ok,
        },
    }
    if schema_version == 'aegis-evidence-2':
        body = normalize_numbers(body)
    return {**body, "digest": digest(body)}


def check_envelope(document: dict) -> bool:
    try:
        if document.get("schema_version") not in {"aegis-evidence-1", "aegis-evidence-2"}:
            return False
        ClaimScope.model_validate(document["scope"])
        if document["claim_id"] != ClaimScope.model_validate(document["scope"]).identity():
            return False
        auth = document.get("authorization", {})
        data_mode = document.get("data_mode")
        if data_mode not in {"observed", "supplied", "modeled", "synthetic", "unavailable"}:
            return False
        lifecycle = VerificationLifecycle.model_validate(document["lifecycle"])
        if lifecycle.settlement_eligible != lifecycle.is_eligible_for_settlement(data_mode):
            return False
        if auth != {"reviewer_approved": lifecycle.reviewer_approved,
                    "transaction_confirmed": lifecycle.transaction_confirmed,
                    "settlement_eligible": lifecycle.is_eligible_for_settlement(data_mode)}:
            return False
        body = {k:v for k,v in document.items() if k != 'digest'}
        if document['schema_version'] == 'aegis-evidence-2':
            body = normalize_numbers(body)
        return document.get("digest") == digest(body)
    except (ValueError, TypeError, KeyError):
        return False

