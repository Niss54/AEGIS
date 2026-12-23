"""
Deterministic Evidence Canonicalizer
Conforms to PRD 2: Section 6 Canonicalization Requirements (E-062 through E-065).
Produces byte-identical JSON across Python and TypeScript implementations.
"""
import json
import math
import unicodedata
from typing import Any, Dict
from backend.app.evidence.schema import ClimateEvidenceBundle


MUTABLE_TRANSPORT_FIELDS = {
    "digest",
    "content_digest",
    "transaction_hash",
    "tx_hash",
    "anchor_status",
    "chain_id",
    "block_number",
    "receipt",
    "verifier_result",
    "confirmations"
}


def _normalize_obj(obj: Any) -> Any:
    """Recursively normalizes data structures for deterministic serialization."""
    if isinstance(obj, dict):
        # Alphabetically sort keys, excluding mutable transport metadata
        return {
            k: _normalize_obj(v)
            for k, v in sorted(obj.items())
            if k not in MUTABLE_TRANSPORT_FIELDS
        }
    elif isinstance(obj, list):
        return [_normalize_obj(item) for item in obj]
    elif isinstance(obj, float):
        if math.isnan(obj) or math.isinf(obj):
            raise ValueError("Cannot canonicalize NaN or Infinity float values.")
        # Round to 6 decimal places to eliminate platform-dependent float rounding discrepancies
        rounded = round(obj, 6)
        if rounded.is_integer():
            return int(rounded)
        return rounded
    elif isinstance(obj, str):
        # Unicode Normalization Form C (NFC)
        return unicodedata.normalize("NFC", obj)
    return obj


def canonicalize_bundle(bundle: ClimateEvidenceBundle) -> bytes:
    """
    Serializes a validated ClimateEvidenceBundle into canonical UTF-8 bytes.
    Guarantees:
    - Keys sorted alphabetically
    - No formatting whitespace (separators=(',', ':'))
    - Unicode NFC normalization
    - Mutable transport metadata stripped from preimage
    """
    raw_dict = bundle.model_dump(exclude_none=False)
    normalized = _normalize_obj(raw_dict)
    canonical_str = json.dumps(
        normalized,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":")
    )
    return canonical_str.encode("utf-8")


def canonicalize_dict(data: Dict[str, Any]) -> bytes:
    """Canonicalizes an arbitrary dictionary conforming to the evidence schema."""
    normalized = _normalize_obj(data)
    canonical_str = json.dumps(
        normalized,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":")
    )
    return canonical_str.encode("utf-8")


# ─── CANONICAL v2 (STELLAR / SOROBAN SHA-256) ───────────────────────────────
# Fixes v1 limitations:
# 1. Preserves exact float precision (no 6-decimal rounding collision).
# 2. Does NOT strip `chain_id`, `network`, or `contract_id` (domain-bound).
# 3. Uses explicit domain separation prefix + SHA-256 for Soroban compatibility.
# 4. Rejects NaN / Infinity strictly.

import hashlib as _hashlib

V2_EXCLUDED_TRANSPORT_FIELDS = {
    "digest",
    "digest_sha256",
    "content_digest",
    "transaction_hash",
    "tx_hash",
    "anchor_status",
    "receipt",
    "verifier_result",
    "confirmations",
}


def _normalize_v2(obj: Any) -> Any:
    """Exact deterministic normalizer without float truncation or chain stripping."""
    if isinstance(obj, dict):
        return {
            str(k): _normalize_v2(v)
            for k, v in sorted(obj.items(), key=lambda kv: str(kv[0]))
            if k not in V2_EXCLUDED_TRANSPORT_FIELDS
        }
    if isinstance(obj, list):
        return [_normalize_v2(item) for item in obj]
    if isinstance(obj, float):
        if math.isnan(obj) or math.isinf(obj):
            raise ValueError("Cannot canonicalize NaN or Infinity float values in v2.")
        return obj
    if isinstance(obj, str):
        return unicodedata.normalize("NFC", obj)
    return obj


def canonicalize_v2_sha256(
    bundle: Dict[str, Any],
    *,
    network: str = "stellar-testnet",
    contract_id: str = "",
    schema_version: str = "2.0.0",
) -> bytes:
    """
    Produces domain-separated canonical UTF-8 JSON bytes for v2 SHA-256 hashing.
    Preserves exact float precision and binds `schema_version`, `network`, and
    `contract_id` so digests cannot be replayed across chains or contracts.
    """
    if not isinstance(bundle, dict):
        raise ValueError("v2 bundle payload must be a JSON object/dict.")
    if not network or not network.strip():
        raise ValueError("network identifier is required for v2 domain separation.")

    envelope = {
        "domain": {
            "contract_id": unicodedata.normalize("NFC", str(contract_id).strip()),
            "network": unicodedata.normalize("NFC", str(network).strip()),
            "prefix": "AEGIS_EVIDENCE_V2_SHA256",
            "schema_version": unicodedata.normalize("NFC", str(schema_version).strip()),
        },
        "payload": _normalize_v2(bundle),
    }
    canonical_str = json.dumps(
        envelope,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    )
    return canonical_str.encode("utf-8")


def compute_v2_digest_hex(
    bundle: Dict[str, Any],
    *,
    network: str = "stellar-testnet",
    contract_id: str = "",
    schema_version: str = "2.0.0",
) -> str:
    """Returns 64-character lowercase SHA-256 hex digest of canonical v2 envelope."""
    return _hashlib.sha256(
        canonicalize_v2_sha256(
            bundle,
            network=network,
            contract_id=contract_id,
            schema_version=schema_version,
        )
    ).hexdigest()


def compute_claim_key(
    asset_id: str,
    geometry_hash: str,
    period_start: str,
    period_end: str,
    method_version: str,
) -> str:
    """
    Computes stable SHA-256 period-deduplication key preventing double-counting
    even when timestamps or auxiliary report fields change between submissions:
        claim_key = sha256(asset_id|geometry_hash|period_start|period_end|method_version)
    """
    parts = [asset_id, geometry_hash, period_start, period_end, method_version]
    cleaned: list[str] = []
    for name, val in zip(
        ["asset_id", "geometry_hash", "period_start", "period_end", "method_version"],
        parts,
    ):
        if val is None or not str(val).strip():
            raise ValueError(f"claim_key component '{name}' must be non-empty.")
        cleaned.append(unicodedata.normalize("NFC", str(val).strip()))
    preimage = "|".join(cleaned).encode("utf-8")
    return _hashlib.sha256(preimage).hexdigest()

