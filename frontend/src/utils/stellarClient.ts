/**
 * Typed client for AEGIS Stellar / Soroban Testnet API endpoints (`/stellar/*`).
 * Never fabricates transaction hashes or ledger heights.
 */

export type DataOrigin = "observed" | "modeled" | "synthetic";

export const STELLAR_EXPLORER_TESTNET = "https://stellar.expert/explorer/testnet";

export function contractExplorerUrl(contractId?: string | null): string | null {
  if (!contractId) return null;
  return `${STELLAR_EXPLORER_TESTNET}/contract/${contractId}`;
}

export function txExplorerUrl(txHash?: string | null): string | null {
  if (!txHash) return null;
  return `${STELLAR_EXPLORER_TESTNET}/tx/${txHash}`;
}

export interface StellarStatusResponse {
  status: "connected" | "not_configured" | "rpc_unreachable" | "sdk_missing" | "degraded";
  network: string;
  rpc_url: string;
  sdk_installed: boolean;
  connected: boolean;
  rpc_status: string | null;
  latest_ledger: number | null;
  contracts: {
    evidence_registry: string | null;
    settlement_pool: string | null;
    token_sac: string | null;
  };
  explorer_urls: {
    evidence_registry: string | null;
    settlement_pool: string | null;
    token_sac: string | null;
  };
  signing_configured: {
    issuer: boolean;
    agent: boolean;
  };
  public_accounts?: Record<string, string>;
  parameters?: Record<string, any>;
  error?: string;
}

export interface CanonicalizeResponse {
  schema_version: string;
  network: string;
  contract_id: string;
  claim_key: string;
  digest_sha256: string;
  data_origin_code: number;
  eligible_for_settlement: boolean;
}

export interface StellarTxResponse {
  status: string;
  submitted?: boolean;
  tx_hash?: string | null;
  ledger?: number | null;
  explorer_url?: string | null;
  contract_id?: string;
  digest?: string;
  claim_key?: string;
  evidence_digest?: string;
  data_origin?: string;
  data_origin_code?: number;
  depth_cm?: number;
  beneficiary?: string;
  result?: any;
  error?: string;
  contract_error_code?: number | null;
  message?: string;
  raw_error?: string;
}

export interface PoolBalanceResponse {
  contract_id: string;
  token_sac_id: string;
  balance_stroops: number;
  balance_xlm: number;
  explorer_url: string | null;
}

export interface DeploymentManifest {
  schema_version: string;
  network: string;
  network_passphrase: string;
  rpc_url: string;
  deployed_at_utc?: string;
  contracts: {
    evidence_registry: { contract_id: string; wasm_sha256?: string; explorer_url: string };
    settlement_pool: { contract_id: string; wasm_sha256?: string; explorer_url: string };
    token_sac: { asset: string; contract_id: string; explorer_url: string };
  };
  parameters?: Record<string, any>;
  public_accounts?: Record<string, string>;
  proofs?: Record<string, any>;
}

async function parseJsonSafe(res: Response): Promise<any> {
  try {
    return await res.json();
  } catch {
    return { message: `HTTP ${res.status} (${res.statusText})` };
  }
}

export async function fetchStellarStatus(backendBase: string): Promise<StellarStatusResponse> {
  const res = await fetch(`${backendBase}/stellar/status`);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function fetchStellarDeployments(backendBase: string): Promise<DeploymentManifest | null> {
  const res = await fetch(`${backendBase}/stellar/deployments`);
  if (res.status === 404) return null;
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function fetchPoolBalance(backendBase: string): Promise<PoolBalanceResponse> {
  const res = await fetch(`${backendBase}/stellar/pool-balance`);
  const body = await parseJsonSafe(res);
  if (!res.ok) throw new Error(body?.message || body?.detail || `HTTP ${res.status}`);
  return body;
}

export async function canonicalizeV2(
  backendBase: string,
  payload: {
    asset_id: string;
    geometry_hash: string;
    period_start: string;
    period_end: string;
    method_version?: string;
    data_origin: DataOrigin;
    depth_cm: number;
    contract_id?: string;
    extra?: Record<string, unknown>;
  }
): Promise<CanonicalizeResponse> {
  const res = await fetch(`${backendBase}/stellar/canonicalize`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const body = await parseJsonSafe(res);
  if (!res.ok) throw new Error(body?.message || body?.detail || `HTTP ${res.status}`);
  return body;
}

export async function anchorEvidence(
  backendBase: string,
  payload: {
    digest: string;
    report_ref: string;
    claim_key: string;
    schema_version?: number;
    data_origin: DataOrigin;
    simulate_only?: boolean;
  }
): Promise<{ ok: boolean; status: number; data: StellarTxResponse }> {
  const res = await fetch(`${backendBase}/stellar/anchor`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await parseJsonSafe(res);
  return { ok: res.ok, status: res.status, data };
}

export async function settleRelief(
  backendBase: string,
  payload: {
    evidence_digest: string;
    depth_cm: number;
    beneficiary: string;
    data_origin?: DataOrigin;
    simulate_only?: boolean;
  }
): Promise<{ ok: boolean; status: number; data: StellarTxResponse }> {
  const res = await fetch(`${backendBase}/stellar/settle`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await parseJsonSafe(res);
  return { ok: res.ok, status: res.status, data };
}

export async function fetchClaimStatus(
  backendBase: string,
  claimKey: string
): Promise<{ contract_id: string; claim_key: string; settled: boolean }> {
  const res = await fetch(`${backendBase}/stellar/claim/${claimKey}/status`);
  const body = await parseJsonSafe(res);
  if (!res.ok) throw new Error(body?.message || body?.detail || `HTTP ${res.status}`);
  return body;
}

export async function sha256HexBrowser(input: string): Promise<string> {
  const enc = new TextEncoder().encode(input);
  const buf = await crypto.subtle.digest("SHA-256", enc);
  return Array.from(new Uint8Array(buf))
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}
