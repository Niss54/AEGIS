"""
AEGIS -> Stellar / Soroban Client Adapter (stellar-sdk >= 11.0.0)

Honesty & Fail-Closed Guarantees:
- Reads secrets ONLY from environment variables (never hardcoded, never logged).
- Loads PUBLIC contract IDs from `stellar/deployments/testnet.json` if env vars
  are unset (zero secrets stored in JSON).
- Queries real Soroban RPC `get_health()` and `get_latest_ledger()` — NEVER
  fabricates ledger sequences, block heights, or transaction hashes.
- Parses real `Error(Contract, #N)` codes from Soroban simulation/execution
  responses and maps them cleanly to structured HTTP errors.
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

logger = logging.getLogger("aegis.stellar")

try:
    from stellar_sdk import (
        Address as StellarAddress,
        Keypair,
        Network,
        SorobanServer,
        TransactionBuilder,
        scval,
    )
    from stellar_sdk.exceptions import NotFoundError as StellarNotFoundError
    from stellar_sdk.soroban_rpc import GetTransactionStatus

    HAS_STELLAR_SDK = True
except Exception as _imp_err:  # pragma: no cover - exercised only if sdk absent
    HAS_STELLAR_SDK = False
    _STELLAR_IMPORT_ERROR = str(_imp_err)
    SorobanServer = None
    Keypair = None
    Network = None
    TransactionBuilder = None
    scval = None
    StellarAddress = None
    StellarNotFoundError = Exception
    GetTransactionStatus = None

DEFAULT_RPC_URL = "https://soroban-testnet.stellar.org"
DEFAULT_PASSPHRASE = "Test SDF Network ; September 2015"
EXPLORER_BASE = "https://stellar.expert/explorer/testnet"

ORIGIN_NAME_TO_CODE: Dict[str, int] = {
    "observed": 0,
    "modeled": 1,
    "synthetic": 2,
}
ORIGIN_CODE_TO_NAME: Dict[int, str] = {v: k for k, v in ORIGIN_NAME_TO_CODE.items()}

REGISTRY_ERRORS: Dict[int, Tuple[str, int]] = {
    1: ("AlreadyInitialized", 409),
    2: ("NotInitialized", 503),
    3: ("UnauthorizedIssuer", 403),
    4: ("InvalidSchemaVersion", 400),
    5: ("InvalidDataOrigin", 400),
    6: ("DigestAlreadyAnchored", 409),
    7: ("EvidenceNotFound", 404),
    8: ("CounterOverflow", 500),
}

POOL_ERRORS: Dict[int, Tuple[str, int]] = {
    1: ("AlreadyInitialized", 409),
    2: ("NotInitialized", 503),
    3: ("UnauthorizedAgent", 403),
    4: ("InvalidAmount", 400),
    5: ("EvidenceNotAnchored", 400),
    6: ("SyntheticEvidenceRejected", 403),
    7: ("ModeledEvidenceRejected", 403),
    8: ("InvalidDataOrigin", 400),
    9: ("DigestAlreadySettled", 409),
    10: ("ClaimPeriodAlreadySettled", 409),
    11: ("DepthBelowThreshold", 400),
    12: ("InsufficientLiquidity", 400),
    13: ("ArithmeticOverflow", 500),
}

_CONTRACT_ERR_RE = re.compile(r"Error\(Contract,\s*#(\d+)\)")
_HEX32_RE = re.compile(r"^(?:0x)?([0-9a-fA-F]{64})$")


class StellarClientError(Exception):
    """Structured error carrying an HTTP status code and contract error metadata."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 500,
        error_name: str = "StellarError",
        contract_code: Optional[int] = None,
        raw_error: Optional[str] = None,
    ):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_name = error_name
        self.contract_code = contract_code
        self.raw_error = raw_error

    def to_dict(self) -> Dict[str, Any]:
        return {
            "error": self.error_name,
            "contract_error_code": self.contract_code,
            "message": self.message,
            "raw_error": self.raw_error,
        }


def parse_hex32(value: str, field_name: str) -> bytes:
    """Validates a 32-byte hex digest (with optional 0x prefix) and returns raw bytes."""
    if not isinstance(value, str):
        raise StellarClientError(
            f"{field_name} must be a 64-character hex string.",
            status_code=400,
            error_name="InvalidHexDigest",
        )
    m = _HEX32_RE.match(value.strip())
    if not m:
        raise StellarClientError(
            f"{field_name} must be exactly 32 bytes (64 hex chars).",
            status_code=400,
            error_name="InvalidHexDigest",
        )
    return bytes.fromhex(m.group(1))


def parse_soroban_contract_error(
    raw_error: str, contract: str = "pool"
) -> Dict[str, Any]:
    """Maps Soroban `Error(Contract, #N)` strings into named errors and HTTP codes."""
    table = POOL_ERRORS if contract == "pool" else REGISTRY_ERRORS
    match = _CONTRACT_ERR_RE.search(raw_error or "")
    if match:
        code = int(match.group(1))
        name, http_status = table.get(code, (f"ContractError_{code}", 400))
        return {
            "contract_code": code,
            "error_name": name,
            "http_status": http_status,
            "message": f"Soroban {contract} contract rejected call: {name} (#{code})",
        }
    return {
        "contract_code": None,
        "error_name": "SorobanSimulationError",
        "http_status": 400,
        "message": f"Soroban {contract} call failed: {raw_error}",
    }


def normalize_origin(origin: int | str) -> int:
    """Accepts 0/1/2 or 'observed'/'modeled'/'synthetic' and returns u32 code."""
    if isinstance(origin, int) and not isinstance(origin, bool):
        if origin in (0, 1, 2):
            return origin
        raise StellarClientError(
            f"Invalid data_origin integer '{origin}'. Expected 0, 1, or 2.",
            status_code=400,
            error_name="InvalidDataOrigin",
        )
    key = str(origin).strip().lower()
    if key in ORIGIN_NAME_TO_CODE:
        return ORIGIN_NAME_TO_CODE[key]
    raise StellarClientError(
        f"Invalid data_origin '{origin}'. Expected observed (0), modeled (1), or synthetic (2).",
        status_code=400,
        error_name="InvalidDataOrigin",
    )


def _deployments_path() -> Path:
    return (
        Path(__file__).resolve().parents[3]
        / "stellar"
        / "deployments"
        / "testnet.json"
    )


class StellarSorobanClient:
    """Real Soroban RPC adapter for `aegis_evidence_registry` and `aegis_settlement_pool`."""

    def __init__(self) -> None:
        self._deployments_file = _deployments_path()

    def load_deployments(self) -> Dict[str, Any]:
        """Reads public deployment manifest if present (zero private keys)."""
        if not self._deployments_file.is_file():
            return {}
        try:
            return json.loads(self._deployments_file.read_text(encoding="utf-8-sig"))
        except Exception as exc:
            logger.warning("Failed to parse stellar deployments manifest: %s", exc)
            return {}

    def _config(self) -> Dict[str, Any]:
        manifest = self.load_deployments()
        contracts = manifest.get("contracts", {}) if isinstance(manifest, dict) else {}
        public_accts = manifest.get("public_accounts", {}) if isinstance(manifest, dict) else {}
        params = manifest.get("parameters", {}) if isinstance(manifest, dict) else {}

        network = os.getenv("STELLAR_NETWORK", manifest.get("network", "testnet")).strip()
        rpc_url = os.getenv("STELLAR_RPC_URL", manifest.get("rpc_url", DEFAULT_RPC_URL)).strip()
        passphrase = os.getenv(
            "STELLAR_NETWORK_PASSPHRASE",
            manifest.get("network_passphrase", DEFAULT_PASSPHRASE),
        ).strip()
        evidence_id = os.getenv(
            "STELLAR_EVIDENCE_CONTRACT_ID",
            contracts.get("evidence_registry", {}).get("contract_id", ""),
        ).strip()
        pool_id = os.getenv(
            "STELLAR_POOL_CONTRACT_ID",
            contracts.get("settlement_pool", {}).get("contract_id", ""),
        ).strip()
        token_id = os.getenv(
            "STELLAR_TOKEN_CONTRACT_ID",
            contracts.get("token_sac", {}).get("contract_id", ""),
        ).strip()

        return {
            "network": network,
            "rpc_url": rpc_url,
            "passphrase": passphrase,
            "evidence_contract_id": evidence_id,
            "pool_contract_id": pool_id,
            "token_contract_id": token_id,
            "issuer_secret": os.getenv("STELLAR_ISSUER_SECRET", "").strip(),
            "agent_secret": os.getenv("STELLAR_AGENT_SECRET", "").strip(),
            "public_accounts": public_accts,
            "parameters": params,
            "manifest": manifest,
        }

    def _require_sdk(self) -> None:
        if not HAS_STELLAR_SDK:
            raise StellarClientError(
                "stellar-sdk is not installed in the backend Python environment.",
                status_code=503,
                error_name="StellarSdkMissing",
            )

    def _server(self, rpc_url: str) -> Any:
        self._require_sdk()
        return SorobanServer(server_url=rpc_url)

    def _contract_explorer_url(self, contract_id: str) -> Optional[str]:
        if not contract_id:
            return None
        return f"{EXPLORER_BASE}/contract/{contract_id}"

    def _tx_explorer_url(self, tx_hash: str) -> str:
        return f"{EXPLORER_BASE}/tx/{tx_hash}"

    def get_status(self) -> Dict[str, Any]:
        """Queries live Soroban RPC health and latest ledger sequence (never faked)."""
        cfg = self._config()
        base: Dict[str, Any] = {
            "network": cfg["network"],
            "rpc_url": cfg["rpc_url"],
            "sdk_installed": HAS_STELLAR_SDK,
            "contracts": {
                "evidence_registry": cfg["evidence_contract_id"] or None,
                "settlement_pool": cfg["pool_contract_id"] or None,
                "token_sac": cfg["token_contract_id"] or None,
            },
            "explorer_urls": {
                "evidence_registry": self._contract_explorer_url(cfg["evidence_contract_id"]),
                "settlement_pool": self._contract_explorer_url(cfg["pool_contract_id"]),
                "token_sac": self._contract_explorer_url(cfg["token_contract_id"]),
            },
            "signing_configured": {
                "issuer": bool(cfg["issuer_secret"]),
                "agent": bool(cfg["agent_secret"]),
            },
            "public_accounts": cfg["public_accounts"],
            "parameters": cfg["parameters"],
            "latest_ledger": None,
            "rpc_status": None,
            "connected": False,
        }

        if not HAS_STELLAR_SDK:
            base["status"] = "sdk_missing"
            return base

        try:
            server = self._server(cfg["rpc_url"])
            health = server.get_health()
            latest = server.get_latest_ledger()
            base["rpc_status"] = getattr(health, "status", "unknown")
            base["latest_ledger"] = getattr(latest, "sequence", None)
            base["connected"] = base["rpc_status"] == "healthy"
            if not cfg["evidence_contract_id"] or not cfg["pool_contract_id"]:
                base["status"] = "not_configured"
            else:
                base["status"] = "connected" if base["connected"] else "degraded"
            return base
        except Exception as exc:
            base["status"] = "rpc_unreachable"
            base["error"] = str(exc)
            return base

    def _simulate_read(
        self,
        *,
        contract_id: str,
        function_name: str,
        parameters: list[Any],
        contract_label: str,
        source_public_key: Optional[str] = None,
    ) -> Any:
        cfg = self._config()
        if not contract_id:
            raise StellarClientError(
                f"STELLAR contract ID for {contract_label} is not configured.",
                status_code=503,
                error_name="NotConfigured",
            )
        server = self._server(cfg["rpc_url"])
        pub = (
            source_public_key
            or cfg["public_accounts"].get("admin")
            or cfg["public_accounts"].get("agent")
            or cfg["public_accounts"].get("issuer")
        )
        if not pub and cfg["issuer_secret"]:
            pub = Keypair.from_secret(cfg["issuer_secret"]).public_key
        if not pub and cfg["agent_secret"]:
            pub = Keypair.from_secret(cfg["agent_secret"]).public_key
        if not pub:
            raise StellarClientError(
                "No public Stellar account available to build simulation transaction.",
                status_code=503,
                error_name="NotConfigured",
            )

        try:
            account = server.load_account(pub)
        except StellarNotFoundError as exc:
            raise StellarClientError(
                f"Source account {pub} was not found on {cfg['network']}.",
                status_code=503,
                error_name="SourceAccountNotFunded",
                raw_error=str(exc),
            ) from exc

        tx = (
            TransactionBuilder(account, cfg["passphrase"], base_fee=100)
            .add_time_bounds(0, 0)
            .append_invoke_contract_function_op(
                contract_id=contract_id,
                function_name=function_name,
                parameters=parameters,
            )
            .build()
        )
        sim = server.simulate_transaction(tx)
        if sim.error:
            parsed = parse_soroban_contract_error(sim.error, contract=contract_label)
            raise StellarClientError(
                parsed["message"],
                status_code=parsed["http_status"],
                error_name=parsed["error_name"],
                contract_code=parsed["contract_code"],
                raw_error=sim.error,
            )
        if not sim.results:
            return None
        return scval.from_xdr_base64(sim.results[0].xdr) if hasattr(scval, "from_xdr_base64") else sim.results[0].xdr

    def _decode_scval_record(self, val: Any) -> Dict[str, Any]:
        """Converts stellar_sdk SCVal map/primitive objects to plain JSON-serializable dicts."""
        from stellar_sdk import xdr as stellar_xdr

        if isinstance(val, str):
            sc = stellar_xdr.SCVal.from_xdr(val)
        else:
            sc = val
        return scval.to_native(sc)

    def _format_native(self, obj: Any) -> Any:
        if obj is None or isinstance(obj, (bool, int, float, str)):
            return obj
        if isinstance(obj, (bytes, bytearray)):
            return bytes(obj).hex()
        if HAS_STELLAR_SDK and StellarAddress is not None and isinstance(obj, StellarAddress):
            return obj.address
        if isinstance(obj, dict):
            return {str(k): self._format_native(v) for k, v in obj.items()}
        if isinstance(obj, (list, tuple)):
            return [self._format_native(i) for i in obj]
        return str(obj)

    def _submit_contract_tx(
        self,
        *,
        secret: str,
        contract_id: str,
        function_name: str,
        parameters: list[Any],
        contract_label: str,
        simulate_only: bool = False,
        fallback_public_key: Optional[str] = None,
        timeout_sec: int = 35,
    ) -> Dict[str, Any]:
        cfg = self._config()
        if not contract_id:
            raise StellarClientError(
                f"Contract ID for {contract_label} is not configured.",
                status_code=503,
                error_name="NotConfigured",
            )
        server = self._server(cfg["rpc_url"])

        if simulate_only and not secret:
            res = self._simulate_read(
                contract_id=contract_id,
                function_name=function_name,
                parameters=parameters,
                contract_label=contract_label,
                source_public_key=fallback_public_key,
            )
            native = self._format_native(scval.to_native(res)) if (res is not None and not isinstance(res, str)) else res
            return {
                "status": "simulated_success",
                "submitted": False,
                "tx_hash": None,
                "explorer_url": None,
                "result": native,
            }

        if not secret:
            raise StellarClientError(
                f"Signing secret for {contract_label} is not configured in environment variables.",
                status_code=503,
                error_name="SigningKeyNotConfigured",
            )

        kp = Keypair.from_secret(secret)
        try:
            account = server.load_account(kp.public_key)
        except StellarNotFoundError as exc:
            raise StellarClientError(
                f"Signer account {kp.public_key} is not funded on {cfg['network']}.",
                status_code=503,
                error_name="SignerAccountNotFunded",
                raw_error=str(exc),
            ) from exc

        tx = (
            TransactionBuilder(account, cfg["passphrase"], base_fee=100)
            .set_timeout(60)
            .append_invoke_contract_function_op(
                contract_id=contract_id,
                function_name=function_name,
                parameters=parameters,
            )
            .build()
        )

        sim = server.simulate_transaction(tx)
        if sim.error:
            parsed = parse_soroban_contract_error(sim.error, contract=contract_label)
            raise StellarClientError(
                parsed["message"],
                status_code=parsed["http_status"],
                error_name=parsed["error_name"],
                contract_code=parsed["contract_code"],
                raw_error=sim.error,
            )

        if simulate_only:
            result_val = None
            if sim.results:
                from stellar_sdk import xdr as stellar_xdr

                result_val = self._format_native(
                    scval.to_native(stellar_xdr.SCVal.from_xdr(sim.results[0].xdr))
                )
            return {
                "status": "simulated_success",
                "submitted": False,
                "tx_hash": None,
                "explorer_url": None,
                "result": result_val,
            }

        prepared = server.prepare_transaction(tx, simulation_response=sim)
        prepared.sign(kp)
        send_resp = server.send_transaction(prepared)
        if getattr(send_resp, "status", "") == "ERROR":
            raise StellarClientError(
                f"Soroban RPC rejected transaction submission: {send_resp.error_result_xdr}",
                status_code=502,
                error_name="TransactionRejected",
                raw_error=str(send_resp.error_result_xdr),
            )

        tx_hash = send_resp.hash
        deadline = time.time() + timeout_sec
        tx_resp = server.get_transaction(tx_hash)
        while tx_resp.status == GetTransactionStatus.NOT_FOUND and time.time() < deadline:
            time.sleep(2.0)
            tx_resp = server.get_transaction(tx_hash)

        if tx_resp.status == GetTransactionStatus.SUCCESS:
            ret_val = None
            if getattr(tx_resp, "return_value", None) is not None:
                ret_val = self._format_native(scval.to_native(tx_resp.return_value))
            return {
                "status": "SUCCESS",
                "submitted": True,
                "tx_hash": tx_hash,
                "ledger": getattr(tx_resp, "ledger", None),
                "explorer_url": self._tx_explorer_url(tx_hash),
                "result": ret_val,
            }

        if tx_resp.status == GetTransactionStatus.FAILED:
            raw_err = str(getattr(tx_resp, "result_xdr", "transaction failed"))
            parsed = parse_soroban_contract_error(raw_err, contract=contract_label)
            raise StellarClientError(
                parsed["message"],
                status_code=parsed["http_status"],
                error_name=parsed["error_name"],
                contract_code=parsed["contract_code"],
                raw_error=raw_err,
            )

        raise StellarClientError(
            f"Transaction {tx_hash} timed out awaiting ledger confirmation.",
            status_code=504,
            error_name="TransactionTimeout",
            raw_error=tx_hash,
        )

    def anchor_evidence(
        self,
        *,
        digest_hex: str,
        report_ref_hex: str,
        claim_key_hex: str,
        schema_version: int = 2,
        data_origin: int | str = 0,
        simulate_only: bool = False,
    ) -> Dict[str, Any]:
        cfg = self._config()
        origin_code = normalize_origin(data_origin)
        digest_bytes = parse_hex32(digest_hex, "digest")
        report_ref_bytes = parse_hex32(report_ref_hex, "report_ref")
        claim_key_bytes = parse_hex32(claim_key_hex, "claim_key")

        issuer_pub = (
            Keypair.from_secret(cfg["issuer_secret"]).public_key
            if (HAS_STELLAR_SDK and cfg["issuer_secret"])
            else cfg["public_accounts"].get("issuer", "")
        )
        if not issuer_pub:
            raise StellarClientError(
                "No issuer public address or STELLAR_ISSUER_SECRET configured.",
                status_code=503,
                error_name="NotConfigured",
            )

        self._require_sdk()
        params = [
            scval.to_address(issuer_pub),
            scval.to_bytes(digest_bytes),
            scval.to_bytes(report_ref_bytes),
            scval.to_bytes(claim_key_bytes),
            scval.to_uint32(int(schema_version)),
            scval.to_uint32(origin_code),
        ]
        res = self._submit_contract_tx(
            secret=cfg["issuer_secret"],
            contract_id=cfg["evidence_contract_id"],
            function_name="anchor_evidence",
            parameters=params,
            contract_label="registry",
            simulate_only=simulate_only,
            fallback_public_key=issuer_pub,
        )
        return {
            **res,
            "contract_id": cfg["evidence_contract_id"],
            "digest": digest_bytes.hex(),
            "claim_key": claim_key_bytes.hex(),
            "data_origin": ORIGIN_CODE_TO_NAME[origin_code],
            "data_origin_code": origin_code,
        }

    def settle_relief(
        self,
        *,
        evidence_digest_hex: str,
        depth_cm: int,
        beneficiary: str,
        data_origin: Optional[int | str] = None,
        simulate_only: bool = False,
    ) -> Dict[str, Any]:
        # Fail-closed backend guard BEFORE sending any live settlement transaction
        if data_origin is not None:
            origin_code = normalize_origin(data_origin)
            if origin_code == 2 and not simulate_only:
                raise StellarClientError(
                    "Backend fail-closed gate: synthetic evidence (origin=2) is strictly ineligible for relief settlement.",
                    status_code=403,
                    error_name="SyntheticEvidenceRejected",
                    contract_code=6,
                )

        cfg = self._config()
        digest_bytes = parse_hex32(evidence_digest_hex, "evidence_digest")
        if int(depth_cm) < 0:
            raise StellarClientError(
                "depth_cm must be non-negative.",
                status_code=400,
                error_name="InvalidDepth",
            )

        agent_pub = (
            Keypair.from_secret(cfg["agent_secret"]).public_key
            if (HAS_STELLAR_SDK and cfg["agent_secret"])
            else cfg["public_accounts"].get("agent", "")
        )
        if not agent_pub:
            raise StellarClientError(
                "No agent public address or STELLAR_AGENT_SECRET configured.",
                status_code=503,
                error_name="NotConfigured",
            )

        self._require_sdk()
        params = [
            scval.to_address(agent_pub),
            scval.to_bytes(digest_bytes),
            scval.to_uint32(int(depth_cm)),
            scval.to_address(beneficiary.strip()),
        ]
        res = self._submit_contract_tx(
            secret=cfg["agent_secret"],
            contract_id=cfg["pool_contract_id"],
            function_name="settle_relief",
            parameters=params,
            contract_label="pool",
            simulate_only=simulate_only,
            fallback_public_key=agent_pub,
        )
        return {
            **res,
            "contract_id": cfg["pool_contract_id"],
            "evidence_digest": digest_bytes.hex(),
            "depth_cm": int(depth_cm),
            "beneficiary": beneficiary.strip(),
        }

    def get_evidence_record(self, digest_hex: str) -> Dict[str, Any]:
        cfg = self._config()
        digest_bytes = parse_hex32(digest_hex, "digest")
        self._require_sdk()
        raw = self._simulate_read(
            contract_id=cfg["evidence_contract_id"],
            function_name="get_record",
            parameters=[scval.to_bytes(digest_bytes)],
            contract_label="registry",
        )
        from stellar_sdk import xdr as stellar_xdr

        sc = stellar_xdr.SCVal.from_xdr(raw) if isinstance(raw, str) else raw
        rec = self._format_native(scval.to_native(sc))
        origin_code = rec.get("data_origin")
        rec["data_origin_label"] = ORIGIN_CODE_TO_NAME.get(origin_code, "unknown")
        return {
            "contract_id": cfg["evidence_contract_id"],
            "anchored": True,
            "record": rec,
        }

    def is_claim_settled(self, claim_key_hex: str) -> Dict[str, Any]:
        cfg = self._config()
        claim_bytes = parse_hex32(claim_key_hex, "claim_key")
        self._require_sdk()
        raw = self._simulate_read(
            contract_id=cfg["pool_contract_id"],
            function_name="is_claim_settled",
            parameters=[scval.to_bytes(claim_bytes)],
            contract_label="pool",
        )
        from stellar_sdk import xdr as stellar_xdr

        sc = stellar_xdr.SCVal.from_xdr(raw) if isinstance(raw, str) else raw
        settled = bool(scval.to_native(sc))
        return {
            "contract_id": cfg["pool_contract_id"],
            "claim_key": claim_bytes.hex(),
            "settled": settled,
        }

    def get_pool_balance(self) -> Dict[str, Any]:
        cfg = self._config()
        self._require_sdk()
        raw = self._simulate_read(
            contract_id=cfg["pool_contract_id"],
            function_name="get_pool_balance",
            parameters=[],
            contract_label="pool",
        )
        from stellar_sdk import xdr as stellar_xdr

        sc = stellar_xdr.SCVal.from_xdr(raw) if isinstance(raw, str) else raw
        stroops = int(scval.to_native(sc))
        return {
            "contract_id": cfg["pool_contract_id"],
            "token_sac_id": cfg["token_contract_id"],
            "balance_stroops": stroops,
            "balance_xlm": round(stroops / 10_000_000, 7),
            "explorer_url": self._contract_explorer_url(cfg["pool_contract_id"]),
        }


stellar_client = StellarSorobanClient()
