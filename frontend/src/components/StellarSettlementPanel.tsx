import React, { useCallback, useEffect, useState } from "react";
import {
  ShieldCheck,
  RefreshCw,
  ExternalLink,
  AlertTriangle,
  CheckCircle2,
  XCircle,
  Lock,
  Coins,
  Copy,
  Check,
  Radio,
} from "lucide-react";
import {
  type DataOrigin,
  type DeploymentManifest,
  type PoolBalanceResponse,
  type StellarStatusResponse,
  type StellarTxResponse,
  anchorEvidence,
  canonicalizeV2,
  contractExplorerUrl,
  fetchPoolBalance,
  fetchStellarDeployments,
  fetchStellarStatus,
  settleRelief,
  sha256HexBrowser,
  txExplorerUrl,
} from "../utils/stellarClient";

interface StellarSettlementPanelProps {
  backendBase: string;
  activeHotspot?: { id?: string; name?: string; lat?: number; lon?: number } | null;
  currentAssessment?: any;
  onSwitchLegacyEvm?: () => void;
}

const ORIGIN_STYLES: Record<DataOrigin, { bg: string; border: string; text: string; label: string }> = {
  observed: {
    bg: "rgba(16, 185, 129, 0.14)",
    border: "#10B981",
    text: "#34D399",
    label: "OBSERVED (origin=0) · Settlement Eligible",
  },
  modeled: {
    bg: "rgba(245, 158, 11, 0.14)",
    border: "#F59E0B",
    text: "#FBBF24",
    label: "MODELED (origin=1) · Restricted by Policy",
  },
  synthetic: {
    bg: "rgba(239, 68, 68, 0.14)",
    border: "#EF4444",
    text: "#F87171",
    label: "SYNTHETIC (origin=2) · Blocked On-Chain",
  },
};

export const StellarSettlementPanel: React.FC<StellarSettlementPanelProps> = ({
  backendBase,
  activeHotspot,
  currentAssessment,
  onSwitchLegacyEvm,
}) => {
  const [status, setStatus] = useState<StellarStatusResponse | null>(null);
  const [manifest, setManifest] = useState<DeploymentManifest | null>(null);
  const [poolBalance, setPoolBalance] = useState<PoolBalanceResponse | null>(null);
  const [loadingStatus, setLoadingStatus] = useState<boolean>(false);
  const [statusError, setStatusError] = useState<string | null>(null);

  const [assetId, setAssetId] = useState<string>(activeHotspot?.id || "mumbai-mithi");
  const [dataOrigin, setDataOrigin] = useState<DataOrigin>("observed");
  const [depthCm, setDepthCm] = useState<number>(
    Number(currentAssessment?.agent2?.waterlogging_depth_cm) || 72
  );
  const [periodStart, setPeriodStart] = useState<string>("2026-12-23T00:00:00Z");
  const [periodEnd, setPeriodEnd] = useState<string>("2026-12-24T00:00:00Z");
  const [beneficiary, setBeneficiary] = useState<string>("");

  const [computedDigest, setComputedDigest] = useState<string>("");
  const [computedClaimKey, setComputedClaimKey] = useState<string>("");
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [copiedKey, setCopiedKey] = useState<string | null>(null);
  const [logs, setLogs] = useState<
    Array<{ id: string; title: string; ok: boolean; detail: string; txHash?: string | null; code?: number | null }>
  >([]);

  const pushLog = (entry: {
    title: string;
    ok: boolean;
    detail: string;
    txHash?: string | null;
    code?: number | null;
  }) => {
    setLogs((prev) => [{ id: `${Date.now()}-${Math.random()}`, ...entry }, ...prev.slice(0, 11)]);
  };

  const refreshAll = useCallback(async () => {
    setLoadingStatus(true);
    setStatusError(null);
    try {
      const [st, dep] = await Promise.all([
        fetchStellarStatus(backendBase),
        fetchStellarDeployments(backendBase).catch(() => null),
      ]);
      setStatus(st);
      setManifest(dep);
      if (!beneficiary && (dep?.public_accounts?.beneficiary || st.public_accounts?.beneficiary)) {
        setBeneficiary(dep?.public_accounts?.beneficiary || st.public_accounts?.beneficiary || "");
      }
      if (st.contracts.settlement_pool && st.connected) {
        try {
          const bal = await fetchPoolBalance(backendBase);
          setPoolBalance(bal);
        } catch {
          setPoolBalance(null);
        }
      }
    } catch (err: any) {
      setStatusError(err?.message || "Failed to reach backend /stellar/status");
    } finally {
      setLoadingStatus(false);
    }
  }, [backendBase, beneficiary]);

  useEffect(() => {
    refreshAll();
  }, [refreshAll]);

  const copyText = (val: string, key: string) => {
    navigator.clipboard.writeText(val);
    setCopiedKey(key);
    setTimeout(() => setCopiedKey(null), 1800);
  };

  const buildCanonical = async (overrideOrigin?: DataOrigin) => {
    const originToUse = overrideOrigin ?? dataOrigin;
    const poolContract = status?.contracts.settlement_pool || manifest?.contracts.settlement_pool.contract_id || "";
    const res = await canonicalizeV2(backendBase, {
      asset_id: assetId,
      geometry_hash: `geom-v1-${assetId}`,
      period_start: periodStart,
      period_end: periodEnd,
      method_version: "v2.0.0",
      data_origin: originToUse,
      depth_cm: depthCm,
      contract_id: poolContract,
      extra: { source: "aegis-stellar-panel" },
    });
    setComputedDigest(res.digest_sha256);
    setComputedClaimKey(res.claim_key);
    return res;
  };

  const handleAnchor = async () => {
    setBusyAction("anchor");
    try {
      const c = await buildCanonical();
      const reportRef = await sha256HexBrowser(`report-${assetId}-${Date.now()}`);
      const res = await anchorEvidence(backendBase, {
        digest: c.digest_sha256,
        report_ref: reportRef,
        claim_key: c.claim_key,
        schema_version: 2,
        data_origin: dataOrigin,
        simulate_only: !status?.signing_configured.issuer,
      });
      if (res.ok) {
        const d = res.data as StellarTxResponse;
        pushLog({
          title: d.submitted
            ? `Anchored ${dataOrigin.toUpperCase()} evidence on Testnet`
            : `Simulated anchor_evidence (${dataOrigin.toUpperCase()})`,
          ok: true,
          detail: d.submitted
            ? `Ledger ${d.ledger ?? "confirmed"} · digest ${c.digest_sha256.slice(0, 16)}…`
            : "Simulation succeeded (configure STELLAR_ISSUER_SECRET on backend to broadcast).",
          txHash: d.tx_hash,
        });
      } else {
        pushLog({
          title: `Anchor rejected (${res.data.error || res.status})`,
          ok: false,
          detail: res.data.message || JSON.stringify(res.data),
          code: res.data.contract_error_code,
        });
      }
    } catch (err: any) {
      pushLog({ title: "Anchor failed", ok: false, detail: err?.message || String(err) });
    } finally {
      setBusyAction(null);
    }
  };

  const handleTestUnanchored = async () => {
    setBusyAction("unanchored");
    try {
      const unanchored = await sha256HexBrowser(`never-anchored-${Date.now()}`);
      const res = await settleRelief(backendBase, {
        evidence_digest: unanchored,
        depth_cm: Math.max(depthCm, 70),
        beneficiary: beneficiary || manifest?.public_accounts?.beneficiary || "GAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAWHF",
        simulate_only: true,
      });
      pushLog({
        title: res.ok
          ? "Unexpected success on unanchored digest"
          : `ON-CHAIN REJECTION: ${res.data.error || "EvidenceNotAnchored"}`,
        ok: !res.ok,
        detail: res.data.message || "Cross-contract EvidenceRegistry lookup rejected unanchored digest.",
        code: res.data.contract_error_code,
      });
    } catch (err: any) {
      pushLog({ title: "Unanchored test error", ok: false, detail: err?.message || String(err) });
    } finally {
      setBusyAction(null);
    }
  };

  const handleSettle = async (simulateOnly: boolean) => {
    setBusyAction(simulateOnly ? "sim_settle" : "settle");
    try {
      const digest = computedDigest || (await buildCanonical()).digest_sha256;
      const targetBen = beneficiary || manifest?.public_accounts?.beneficiary || "";
      if (!targetBen) {
        throw new Error("Enter a valid Stellar Testnet beneficiary address (G...).");
      }
      const res = await settleRelief(backendBase, {
        evidence_digest: digest,
        depth_cm: depthCm,
        beneficiary: targetBen,
        data_origin: dataOrigin,
        simulate_only: simulateOnly,
      });
      if (res.ok) {
        pushLog({
          title: res.data.submitted
            ? "SETTLED: Real SAC XLM payout transferred on Testnet"
            : "Simulation PASSED (eligible for live settlement)",
          ok: true,
          detail: `depth=${depthCm}cm · beneficiary=${targetBen.slice(0, 10)}…`,
          txHash: res.data.tx_hash,
        });
        await refreshAll();
      } else {
        pushLog({
          title: `REJECTED: ${res.data.error || res.status}`,
          ok: false,
          detail: res.data.message || JSON.stringify(res.data),
          code: res.data.contract_error_code,
        });
      }
    } catch (err: any) {
      pushLog({ title: "Settlement request error", ok: false, detail: err?.message || String(err) });
    } finally {
      setBusyAction(null);
    }
  };

  const originBadge = ORIGIN_STYLES[dataOrigin];
  const regId = status?.contracts.evidence_registry || manifest?.contracts.evidence_registry.contract_id;
  const poolId = status?.contracts.settlement_pool || manifest?.contracts.settlement_pool.contract_id;
  const tokenId = status?.contracts.token_sac || manifest?.contracts.token_sac.contract_id;
  const proofs = manifest?.proofs ? Object.entries(manifest.proofs) : [];

  return (
    <main
      style={{
        flex: 1,
        minHeight: 0,
        overflowY: "auto",
        padding: "24px",
        display: "flex",
        flexDirection: "column",
        gap: "20px",
      }}
    >
      {/* ── HERO BANNER ── */}
      <div
        style={{
          background: "linear-gradient(135deg, #0d1624 0%, #101f33 60%, #0d2420 100%)",
          border: "1px solid #1e4b5a",
          borderRadius: "14px",
          padding: "20px 24px",
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          flexWrap: "wrap",
          gap: "16px",
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: "14px" }}>
          <div
            style={{
              width: "44px",
              height: "44px",
              borderRadius: "10px",
              background: "rgba(56, 189, 248, 0.14)",
              border: "1px solid #38BDF8",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
            }}
          >
            <ShieldCheck size={24} color="#38BDF8" />
          </div>
          <div>
            <div style={{ display: "flex", alignItems: "center", gap: "10px", flexWrap: "wrap" }}>
              <h2 style={{ margin: 0, fontSize: "19px", fontWeight: 700, color: "#FFFFFF" }}>
                Stellar Testnet (LIVE) — New Dec 2026 Layer
              </h2>
              <span
                style={{
                  background: status?.connected ? "rgba(16, 185, 129, 0.18)" : "rgba(245, 158, 11, 0.18)",
                  border: `1px solid ${status?.connected ? "#10B981" : "#F59E0B"}`,
                  color: status?.connected ? "#34D399" : "#FBBF24",
                  fontSize: "11px",
                  fontWeight: 700,
                  padding: "3px 9px",
                  borderRadius: "20px",
                  display: "inline-flex",
                  alignItems: "center",
                  gap: "6px",
                }}
              >
                <Radio size={12} />
                {status?.connected
                  ? `CONNECTED · LEDGER #${status.latest_ledger?.toLocaleString()}`
                  : status?.status?.toUpperCase() || "CHECKING RPC..."}
              </span>
            </div>
            <p style={{ margin: "4px 0 0", fontSize: "12.5px", color: "#94A3B8" }}>
              Evidence-gated parametric flood relief via Soroban cross-contract verification,
              native XLM SAC transfers, synthetic-evidence rejection, and period{" "}
              <code style={{ color: "#38BDF8" }}>claim_key</code> double-counting defense.
            </p>
          </div>
        </div>

        <div style={{ display: "flex", gap: "10px", flexWrap: "wrap" }}>
          <button
            onClick={refreshAll}
            disabled={loadingStatus}
            style={{
              background: "rgba(255,255,255,0.06)",
              border: "1px solid rgba(255,255,255,0.18)",
              color: "#E2E8F0",
              padding: "8px 13px",
              borderRadius: "8px",
              fontSize: "12px",
              fontWeight: 600,
              cursor: "pointer",
              display: "flex",
              alignItems: "center",
              gap: "6px",
            }}
          >
            <RefreshCw size={13} />
            <span>{loadingStatus ? "Syncing..." : "Refresh Testnet"}</span>
          </button>
          {onSwitchLegacyEvm && (
            <button
              onClick={onSwitchLegacyEvm}
              style={{
                background: "rgba(167, 139, 250, 0.1)",
                border: "1px solid rgba(167, 139, 250, 0.35)",
                color: "#C4B5FD",
                padding: "8px 13px",
                borderRadius: "8px",
                fontSize: "12px",
                fontWeight: 600,
                cursor: "pointer",
              }}
            >
              View Legacy EVM (Polygon Amoy / Local)
            </button>
          )}
        </div>
      </div>

      {statusError && (
        <div
          style={{
            background: "rgba(239, 68, 68, 0.12)",
            border: "1px solid #EF4444",
            borderRadius: "10px",
            padding: "12px 16px",
            color: "#FCA5A5",
            fontSize: "12.5px",
            display: "flex",
            alignItems: "center",
            gap: "8px",
          }}
        >
          <AlertTriangle size={16} />
          <span>{statusError}</span>
        </div>
      )}

      {/* ── DEPLOYED CONTRACTS & LIVE BALANCE ── */}
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(240px, 1fr))",
          gap: "14px",
        }}
      >
        {[
          { label: "aegis_evidence_registry", id: regId, key: "reg" },
          { label: "aegis_settlement_pool", id: poolId, key: "pool" },
          { label: "Native XLM SAC Token", id: tokenId, key: "sac" },
        ].map((item) => (
          <div
            key={item.key}
            style={{
              background: "#121720",
              border: "1px solid #243044",
              borderRadius: "10px",
              padding: "14px",
              display: "flex",
              flexDirection: "column",
              gap: "6px",
            }}
          >
            <div style={{ fontSize: "11px", color: "#94A3B8", textTransform: "uppercase", letterSpacing: "0.5px" }}>
              {item.label}
            </div>
            <div
              style={{
                fontFamily: "var(--font-mono)",
                fontSize: "11.5px",
                color: item.id ? "#38BDF8" : "#64748B",
                wordBreak: "break-all",
              }}
            >
              {item.id || "Not deployed / not configured"}
            </div>
            {item.id && (
              <div style={{ display: "flex", gap: "10px", marginTop: "4px" }}>
                <button
                  onClick={() => copyText(item.id!, item.key)}
                  style={{
                    background: "none",
                    border: "none",
                    padding: 0,
                    color: "#CBD5E1",
                    cursor: "pointer",
                    fontSize: "11px",
                    display: "inline-flex",
                    alignItems: "center",
                    gap: "4px",
                  }}
                >
                  {copiedKey === item.key ? <Check size={12} color="#10B981" /> : <Copy size={12} />}
                  Copy ID
                </button>
                <a
                  href={contractExplorerUrl(item.id)!}
                  target="_blank"
                  rel="noreferrer"
                  style={{
                    color: "#34D399",
                    textDecoration: "none",
                    fontSize: "11px",
                    display: "inline-flex",
                    alignItems: "center",
                    gap: "4px",
                  }}
                >
                  Stellar Expert <ExternalLink size={11} />
                </a>
              </div>
            )}
          </div>
        ))}

        <div
          style={{
            background: "#121720",
            border: "1px solid #243044",
            borderRadius: "10px",
            padding: "14px",
            display: "flex",
            flexDirection: "column",
            gap: "6px",
          }}
        >
          <div style={{ fontSize: "11px", color: "#94A3B8", textTransform: "uppercase", letterSpacing: "0.5px" }}>
            Live Pool SAC Balance
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: "8px", fontSize: "22px", fontWeight: 700, color: "#34D399" }}>
            <Coins size={18} />
            {poolBalance ? `${poolBalance.balance_xlm.toFixed(2)} XLM` : "—"}
          </div>
          <div style={{ fontSize: "11px", color: "#64748B" }}>
            {poolBalance ? `${poolBalance.balance_stroops.toLocaleString()} stroops` : "Connect RPC to read balance"}
          </div>
        </div>
      </div>

      {/* ── INTERACTIVE JUDGE DEMO ── */}
      <div
        style={{
          background: "#121720",
          border: "1px solid #243044",
          borderRadius: "12px",
          padding: "20px",
          display: "flex",
          flexDirection: "column",
          gap: "16px",
        }}
      >
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "10px" }}>
          <h3 style={{ margin: 0, fontSize: "15.5px", fontWeight: 700, color: "#FFFFFF" }}>
            Interactive Evidence-Gated Settlement Verifier
          </h3>
          <span
            style={{
              background: originBadge.bg,
              border: `1px solid ${originBadge.border}`,
              color: originBadge.text,
              fontSize: "11px",
              fontWeight: 700,
              padding: "4px 10px",
              borderRadius: "20px",
            }}
          >
            {originBadge.label}
          </span>
        </div>

        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(190px, 1fr))", gap: "12px" }}>
          <label style={{ display: "flex", flexDirection: "column", gap: "5px", fontSize: "11.5px", color: "#94A3B8" }}>
            Asset / Basin ID
            <input
              value={assetId}
              onChange={(e) => setAssetId(e.target.value)}
              style={{ background: "#0b0f17", border: "1px solid #2b384e", borderRadius: "7px", padding: "8px", color: "#FFF" }}
            />
          </label>
          <label style={{ display: "flex", flexDirection: "column", gap: "5px", fontSize: "11.5px", color: "#94A3B8" }}>
            Data Origin Classification
            <select
              value={dataOrigin}
              onChange={(e) => setDataOrigin(e.target.value as DataOrigin)}
              style={{ background: "#0b0f17", border: "1px solid #2b384e", borderRadius: "7px", padding: "8px", color: "#FFF" }}
            >
              <option value="observed">Observed (0) — Eligible</option>
              <option value="modeled">Modeled (1) — Policy-gated</option>
              <option value="synthetic">Synthetic (2) — Always Rejected</option>
            </select>
          </label>
          <label style={{ display: "flex", flexDirection: "column", gap: "5px", fontSize: "11.5px", color: "#94A3B8" }}>
            Flood Depth (cm)
            <input
              type="number"
              min={0}
              value={depthCm}
              onChange={(e) => setDepthCm(Number(e.target.value))}
              style={{ background: "#0b0f17", border: "1px solid #2b384e", borderRadius: "7px", padding: "8px", color: "#FFF" }}
            />
          </label>
          <label style={{ display: "flex", flexDirection: "column", gap: "5px", fontSize: "11.5px", color: "#94A3B8" }}>
            Beneficiary (Stellar G…)
            <input
              value={beneficiary}
              onChange={(e) => setBeneficiary(e.target.value)}
              placeholder="G..."
              style={{ background: "#0b0f17", border: "1px solid #2b384e", borderRadius: "7px", padding: "8px", color: "#FFF", fontFamily: "var(--font-mono)", fontSize: "11px" }}
            />
          </label>
        </div>

        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: "12px" }}>
          <label style={{ display: "flex", flexDirection: "column", gap: "5px", fontSize: "11.5px", color: "#94A3B8" }}>
            Period Start (claim_key)
            <input
              value={periodStart}
              onChange={(e) => setPeriodStart(e.target.value)}
              style={{ background: "#0b0f17", border: "1px solid #2b384e", borderRadius: "7px", padding: "8px", color: "#FFF", fontFamily: "var(--font-mono)", fontSize: "11px" }}
            />
          </label>
          <label style={{ display: "flex", flexDirection: "column", gap: "5px", fontSize: "11.5px", color: "#94A3B8" }}>
            Period End (claim_key)
            <input
              value={periodEnd}
              onChange={(e) => setPeriodEnd(e.target.value)}
              style={{ background: "#0b0f17", border: "1px solid #2b384e", borderRadius: "7px", padding: "8px", color: "#FFF", fontFamily: "var(--font-mono)", fontSize: "11px" }}
            />
          </label>
        </div>

        <div style={{ display: "flex", flexWrap: "wrap", gap: "10px" }}>
          <button
            onClick={handleAnchor}
            disabled={busyAction !== null}
            style={{
              background: "#0ea5e9",
              border: "none",
              color: "#FFF",
              padding: "9px 14px",
              borderRadius: "8px",
              fontSize: "12.5px",
              fontWeight: 700,
              cursor: "pointer",
            }}
          >
            {busyAction === "anchor" ? "Anchoring…" : "1. Anchor Canonical v2 Bundle"}
          </button>
          <button
            onClick={handleTestUnanchored}
            disabled={busyAction !== null}
            style={{
              background: "rgba(239, 68, 68, 0.16)",
              border: "1px solid #EF4444",
              color: "#FCA5A5",
              padding: "9px 14px",
              borderRadius: "8px",
              fontSize: "12.5px",
              fontWeight: 700,
              cursor: "pointer",
              display: "inline-flex",
              alignItems: "center",
              gap: "6px",
            }}
          >
            <Lock size={13} />
            {busyAction === "unanchored" ? "Simulating…" : "2. Simulate Unanchored Rejection"}
          </button>
          <button
            onClick={() => handleSettle(true)}
            disabled={busyAction !== null}
            style={{
              background: "rgba(245, 158, 11, 0.16)",
              border: "1px solid #F59E0B",
              color: "#FCD34D",
              padding: "9px 14px",
              borderRadius: "8px",
              fontSize: "12.5px",
              fontWeight: 700,
              cursor: "pointer",
            }}
          >
            {busyAction === "sim_settle" ? "Simulating…" : "3. Simulate settle_relief"}
          </button>
          <button
            onClick={() => handleSettle(false)}
            disabled={busyAction !== null || !status?.signing_configured.agent}
            title={
              status?.signing_configured.agent
                ? "Broadcast live settle_relief transaction on Testnet"
                : "Set STELLAR_AGENT_SECRET in backend .env to enable live payouts"
            }
            style={{
              background: status?.signing_configured.agent ? "#10B981" : "rgba(100,116,139,0.2)",
              border: "none",
              color: status?.signing_configured.agent ? "#042f2e" : "#94A3B8",
              padding: "9px 14px",
              borderRadius: "8px",
              fontSize: "12.5px",
              fontWeight: 700,
              cursor: status?.signing_configured.agent ? "pointer" : "not-allowed",
            }}
          >
            {busyAction === "settle" ? "Settling…" : "4. Settle Live on Testnet"}
          </button>
        </div>

        {(computedDigest || computedClaimKey) && (
          <div
            style={{
              background: "#0b0f17",
              border: "1px solid #1e293b",
              borderRadius: "8px",
              padding: "10px 12px",
              fontFamily: "var(--font-mono)",
              fontSize: "11px",
              color: "#CBD5E1",
              display: "flex",
              flexDirection: "column",
              gap: "4px",
              wordBreak: "break-all",
            }}
          >
            <div>
              <span style={{ color: "#64748B" }}>v2 SHA-256 digest: </span>
              {computedDigest}
            </div>
            <div>
              <span style={{ color: "#64748B" }}>period claim_key : </span>
              {computedClaimKey}
            </div>
          </div>
        )}

        {/* Action Results Log */}
        {logs.length > 0 && (
          <div style={{ display: "flex", flexDirection: "column", gap: "8px" }}>
            {logs.map((entry) => (
              <div
                key={entry.id}
                style={{
                  background: entry.ok ? "rgba(16, 185, 129, 0.08)" : "rgba(239, 68, 68, 0.08)",
                  border: `1px solid ${entry.ok ? "#065F46" : "#7F1D1D"}`,
                  borderRadius: "8px",
                  padding: "10px 12px",
                  fontSize: "12px",
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  flexWrap: "wrap",
                  gap: "8px",
                }}
              >
                <div style={{ display: "flex", alignItems: "flex-start", gap: "8px" }}>
                  {entry.ok ? <CheckCircle2 size={15} color="#34D399" /> : <XCircle size={15} color="#F87171" />}
                  <div>
                    <div style={{ fontWeight: 700, color: entry.ok ? "#34D399" : "#FCA5A5" }}>
                      {entry.title}
                      {entry.code ? ` (Contract #${entry.code})` : ""}
                    </div>
                    <div style={{ color: "#CBD5E1", fontSize: "11.5px", marginTop: "2px" }}>{entry.detail}</div>
                  </div>
                </div>
                {entry.txHash && (
                  <a
                    href={txExplorerUrl(entry.txHash)!}
                    target="_blank"
                    rel="noreferrer"
                    style={{
                      color: "#38BDF8",
                      textDecoration: "none",
                      fontSize: "11.5px",
                      fontWeight: 600,
                      display: "inline-flex",
                      alignItems: "center",
                      gap: "4px",
                    }}
                  >
                    View TX <ExternalLink size={11} />
                  </a>
                )}
              </div>
            ))}
          </div>
        )}
      </div>

      {/* ── VERIFIED TESTNET PROOF LOG FROM testnet.json ── */}
      {proofs.length > 0 && (
        <div
          style={{
            background: "#121720",
            border: "1px solid #243044",
            borderRadius: "12px",
            padding: "20px",
          }}
        >
          <h3 style={{ margin: "0 0 12px", fontSize: "15px", fontWeight: 700, color: "#FFFFFF" }}>
            Verified Stellar Testnet Proof Transactions (`stellar/deployments/testnet.json`)
          </h3>
          <div style={{ display: "flex", flexDirection: "column", gap: "8px" }}>
            {proofs.map(([label, val]: [string, any]) => (
              <div
                key={label}
                style={{
                  background: "#0b0f17",
                  border: "1px solid #1e293b",
                  borderRadius: "8px",
                  padding: "10px 12px",
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  flexWrap: "wrap",
                  gap: "8px",
                  fontSize: "12px",
                }}
              >
                <div>
                  <strong style={{ color: "#E2E8F0" }}>{label}</strong>
                  {val?.result && (
                    <span style={{ marginLeft: "8px", color: "#94A3B8", fontFamily: "var(--font-mono)", fontSize: "11px" }}>
                      {String(val.result)}
                    </span>
                  )}
                </div>
                {val?.explorer_url && (
                  <a
                    href={val.explorer_url}
                    target="_blank"
                    rel="noreferrer"
                    style={{ color: "#38BDF8", textDecoration: "none", display: "inline-flex", alignItems: "center", gap: "4px", fontSize: "11.5px" }}
                  >
                    {val.tx_hash ? `${String(val.tx_hash).slice(0, 14)}…` : "Open Explorer"}
                    <ExternalLink size={11} />
                  </a>
                )}
              </div>
            ))}
          </div>
        </div>
      )}
    </main>
  );
};
