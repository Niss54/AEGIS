import React, { useState } from "react";
import {
  Shield,
  CheckCircle2,
  AlertTriangle,
  X,
  Upload,
  Flame
} from "lucide-react";
import type { EvidenceBundlePayload } from "./EvidencePanel";

interface EvidenceVerifierModalProps {
  isOpen: boolean;
  onClose: () => void;
  defaultBundle?: EvidenceBundlePayload | null;
  defaultDigest?: string;
  backendBase?: string;
}

export const EvidenceVerifierModal: React.FC<EvidenceVerifierModalProps> = props =>
  props.isOpen ? <VerifierSession key={props.defaultDigest} {...props} /> : null;

const VerifierSession: React.FC<EvidenceVerifierModalProps> = ({
  onClose,
  defaultBundle,
  defaultDigest = "",
  backendBase = "http://127.0.0.1:8000"
}) => {

  // Active bundle state that can be tampered or restored
  const originalBundle: EvidenceBundlePayload = defaultBundle || {
    schema_version: "1.0.0",
    evidence_id: "ev_23af39ff55334551",
    analysis: {
      analysis_id: "ANL-MUMBAI-2026-001",
      location: {
        label: "Mumbai — Mithi River Basin & Kurla Transit",
        latitude: 19.0728,
        longitude: 72.8797
      },
      created_at_utc: "2026-10-16T06:47:38Z",
      data_mode: "synthetic",
      inputs: [
        { source: "Open-Meteo", variable: "precipitation_24h", value: 142.5, unit: "mm", is_synthetic: true },
        { source: "Open-Meteo", variable: "precipitation_7d", value: 388.2, unit: "mm", is_synthetic: true },
        { source: "Open-Meteo", variable: "soil_saturation", value: 89.4, unit: "%", is_synthetic: true },
        { source: "SRTM-DEM", variable: "elevation", value: 4.2, unit: "m", is_synthetic: true }
      ],
      transformations: [
        { step: "Agent1_ML", method: "GradientBoostingClassifier", description: "Computed acute flood risk probability" },
        { step: "Agent2_GEO", method: "HAZUS_Topographical_Inundation", description: "Derived waterlogging depth and building exposures" },
        { step: "Agent3_FIN", method: "SEBI_BRSR_VaR_Synthesis", description: "Estimated corporate Value-at-Risk" }
      ],
      risk_output: {
        risk_score: 0.88,
        risk_tier: "CRITICAL",
        dominant_factor: "precipitation_7d_cumulative",
        model_id: "aegis-flood-classifier-v1"
      },
      exposure_output: {
        exposure_tier: "SEVERE_INUNDATION",
        waterlogging_depth_cm: 72,
        buildings_at_risk: 1420,
        methodology: "topographical_heuristic_hazus"
      },
      policy_output: {
        var_inr: 1450000000,
        stranded_asset_risk: "HIGH",
        compliance_gap_pct: 38
      }
    },
    model_manifest: {
      model_id: "aegis-flood-classifier-v1",
      artifact_sha256: "ecf12983bec200fe79116e07a27faec5d82bbbf8aa271ba7de8c9d9ba7f5ce8c",
      feature_schema_version: "v1.0.0",
      engine: "scikit-learn GradientBoostingClassifier"
    },
    code_revision: "a51f088",
    limitations: [
      "Inundation depth is derived from topographical elevation difference, not dynamic 2D hydraulic flood routing.",
      "Building exposure counts represent spatial intersections within radius, not surveyed structural assessments."
    ],
    hash_algorithm: "keccak256",
    canonicalization_version: "aegis-canonical-json-v1"
  };

  const [currentBundle, setCurrentBundle] = useState<EvidenceBundlePayload>(originalBundle);
  const [expectedDigest, setExpectedDigest] = useState<string>(defaultDigest);
  const [isTampered, setIsTampered] = useState<boolean>(false);
  const [isVerifying, setIsVerifying] = useState<boolean>(false);
  const [verificationResult, setVerificationResult] = useState<{
    status: "idle" | "pass" | "tampered";
    message: string;
    computedDigest?: string;
  }>({status: "idle", message: "Enter the reference digest and choose a bundle to verify."});

  const canVerify = /^0x[a-f0-9]{64}$/i.test(expectedDigest);
  async function verify(bundle: EvidenceBundlePayload) {
    setIsVerifying(true);
    setVerificationResult({status: "idle", message: "Computing the bundle digest…"});
    try {
      const res = await fetch(`${backendBase}/api/v1/evidence/verify`, {
        method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({expected_digest: expectedDigest, bundle}),
      });
      if (!res.ok) throw new Error(`Verification failed (HTTP ${res.status}).`);
      const data = await res.json();
      if (!["PASS", "FAIL"].includes(data.status) || typeof data.computed_digest !== "string")
        throw new Error("The verifier returned an incomplete result.");
      const match = data.status === "PASS";
      setVerificationResult({
        status: match ? "pass" : "tampered", computedDigest: data.computed_digest,
        message: match ? "The bundle matches the supplied reference digest." : "The computed digest differs from the reference.",
      });
    } catch (error) {
      setVerificationResult({status: "idle", message: error instanceof Error ? error.message : "Verifier unavailable."});
    } finally {
      setIsVerifying(false);
    }
  }

  function handleSimulateTamper() {
    const score = currentBundle.analysis.risk_output.risk_score;
    const changed = {...currentBundle, analysis: {...currentBundle.analysis,
      risk_output: {...currentBundle.analysis.risk_output, risk_score: score === 0.15 ? 0.16 : 0.15}}};
    setIsTampered(true);
    void verify(changed);
  }

  function handleRestoreOriginal() {
    setIsTampered(false);
    void verify(currentBundle);
  }

  async function handleFileUpload(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    e.target.value = "";
    setIsVerifying(true);
    try {
      const bundle = JSON.parse(await file.text());
      if (typeof bundle?.analysis?.risk_output?.risk_score !== "number") throw new Error("Invalid climate evidence bundle.");
      setCurrentBundle(bundle);
      setIsTampered(false);
      await verify(bundle);
    } catch {
      setVerificationResult({status: "idle", message: "Choose a climate evidence JSON file with a numeric risk score."});
    } finally {
      setIsVerifying(false);
    }
  }

  return (
    <div
      style={{
        position: "fixed",
        top: 0,
        left: 0,
        width: "100vw",
        height: "100vh",
        background: "rgba(0, 0, 0, 0.75)",
        backdropFilter: "blur(6px)",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        zIndex: 9999,
        padding: "16px"
      }}
    >
      <div
        style={{
          background: "#16181c",
          border: "1px solid #2d2640",
          borderRadius: "16px",
          width: "100%",
          maxWidth: "760px",
          maxHeight: "90vh",
          overflowY: "auto",
          padding: "24px",
          display: "flex",
          flexDirection: "column",
          gap: "20px",
          boxShadow: "0 10px 40px rgba(0, 0, 0, 0.8)"
        }}
      >
        {/* ── MODAL HEADER ── */}
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", borderBottom: "1px solid rgba(255,255,255,0.08)", paddingBottom: "14px" }}>
          <div style={{ display: "flex", alignItems: "center", gap: "12px" }}>
            <div
              style={{
                width: "40px",
                height: "40px",
                borderRadius: "10px",
                background: "rgba(167, 139, 250, 0.15)",
                border: "1px solid #A78BFA",
                display: "flex",
                alignItems: "center",
                justifyContent: "center"
              }}
            >
              <Shield size={20} color="#A78BFA" />
            </div>
            <div>
              <h3 style={{ margin: 0, fontSize: "17px", fontWeight: 700, color: "#FFFFFF" }}>
                Standalone Evidence Verifier & Tamper Sandbox
              </h3>
              <p style={{ margin: "2px 0 0 0", fontSize: "12px", color: "var(--color-text-secondary)" }}>
                PRD-2 §11 (E-125, E-126) Independent Cryptographic Proof & Replay Defense
              </p>
            </div>
          </div>
          <button
            onClick={onClose}
            style={{
              background: "transparent",
              border: "none",
              color: "var(--color-text-secondary)",
              cursor: "pointer",
              padding: "4px"
            }}
          >
            <X size={20} />
          </button>
        </div>

        {/* ── VERIFICATION STATUS BANNER ── */}
        <div
          style={{
            background:
              verificationResult.status === "pass"
                ? "rgba(16, 185, 129, 0.12)"
                : "rgba(239, 68, 68, 0.12)",
            border:
              verificationResult.status === "pass"
                ? "1px solid #10B981"
                : "1px solid #EF4444",
            borderRadius: "10px",
            padding: "16px",
            display: "flex",
            alignItems: "flex-start",
            gap: "14px"
          }}
        >
          {verificationResult.status === "pass" ? (
            <CheckCircle2 size={24} color="#10B981" style={{ flexShrink: 0, marginTop: "2px" }} />
          ) : (
            <AlertTriangle size={24} color="#EF4444" style={{ flexShrink: 0, marginTop: "2px" }} />
          )}
          <div style={{ display: "flex", flexDirection: "column", gap: "6px" }}>
            <h4
              style={{
                margin: 0,
                fontSize: "14px",
                fontWeight: 700,
                color: verificationResult.status === "pass" ? "#10B981" : "#EF4444"
              }}
            >
              {verificationResult.status === "pass"
                ? "Digest matches"
                : verificationResult.status === "idle" ? "Unverified" : "Digest mismatch"}
            </h4>
            <p style={{ margin: 0, fontSize: "12px", color: "#F8FAFC", lineHeight: 1.4 }}>
              {verificationResult.message}
            </p>
          </div>
        </div>

        {/* ── DIGEST COMPARISON AUDIT ── */}
        <div
          style={{
            background: "rgba(0, 0, 0, 0.4)",
            border: "1px solid rgba(255, 255, 255, 0.08)",
            borderRadius: "10px",
            padding: "16px",
            display: "flex",
            flexDirection: "column",
            gap: "10px",
            fontSize: "12px"
          }}
        >
          <label>Reference Keccak-256 digest
            <input value={expectedDigest} disabled={isVerifying} placeholder="0x…" onChange={event => {
              setExpectedDigest(event.target.value.trim());
              setIsTampered(false);
              setVerificationResult({status: "idle", message: "Verify against the new reference digest."});
            }} />
          </label>
          <button disabled={!canVerify || isVerifying} onClick={handleRestoreOriginal}>Verify current bundle</button>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginTop: "4px" }}>
            <span style={{ color: "var(--color-text-secondary)" }}>Computed Preimage Hash (Current):</span>
            <span
              style={{
                fontSize: "10px",
                background: isTampered ? "rgba(239, 68, 68, 0.2)" : "rgba(16, 185, 129, 0.2)",
                color: isTampered ? "#EF4444" : "#10B981",
                padding: "2px 6px",
                borderRadius: "4px",
                fontWeight: 700
              }}
            >
              {verificationResult.status === "idle" ? "UNCHECKED" : verificationResult.status === "pass" ? "MATCH" : "MISMATCH"}
            </span>
          </div>
          <code
            style={{
              fontFamily: "monospace",
              fontSize: "11px",
              color: isTampered ? "#EF4444" : "#10B981",
              background: "rgba(15, 23, 42, 0.8)",
              padding: "8px 10px",
              borderRadius: "6px",
              wordBreak: "break-all"
            }}
          >
            {verificationResult.computedDigest || "Pending verification"}
          </code>
        </div>

        {/* ── INTERACTIVE TAMPER SANDBOX CONTROLS ── */}
        <div
          style={{
            background: "rgba(255, 255, 255, 0.03)",
            border: "1px solid rgba(255, 255, 255, 0.1)",
            borderRadius: "10px",
            padding: "16px",
            display: "flex",
            flexDirection: "column",
            gap: "12px"
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: "8px" }}>
            <Flame size={16} color="#F59E0B" />
            <h4 style={{ margin: 0, fontSize: "13px", fontWeight: 700, color: "#FFFFFF" }}>
              Interactive Tamper Sandbox (PRD-2 §11 E-126)
            </h4>
          </div>
          <p style={{ margin: 0, fontSize: "12px", color: "var(--color-text-secondary)", lineHeight: 1.4 }}>
            The initial sample uses synthetic data. Change the risk score to compare the resulting digest with your reference.
          </p>

          <div style={{ display: "flex", gap: "10px", flexWrap: "wrap", marginTop: "4px" }}>
            <button
              onClick={handleSimulateTamper}
              disabled={!canVerify || isVerifying || isTampered}
              style={{
                background: isTampered ? "rgba(239, 68, 68, 0.3)" : "linear-gradient(135deg, #DC2626 0%, #B91C1C 100%)",
                border: "none",
                color: "#FFFFFF",
                padding: "8px 16px",
                borderRadius: "8px",
                fontSize: "12px",
                fontWeight: 700,
                cursor: isTampered ? "not-allowed" : "pointer",
                display: "flex",
                alignItems: "center",
                gap: "6px",
                boxShadow: "0 2px 10px rgba(220, 38, 38, 0.3)"
              }}
            >
              <Flame size={13} />
              Change risk score and verify
            </button>

            {isTampered && (
              <button
                onClick={handleRestoreOriginal}
                disabled={!canVerify || isVerifying}
                style={{
                  background: "linear-gradient(135deg, #10B981 0%, #059669 100%)",
                  border: "none",
                  color: "#FFFFFF",
                  padding: "8px 16px",
                  borderRadius: "8px",
                  fontSize: "12px",
                  fontWeight: 700,
                  cursor: "pointer",
                  display: "flex",
                  alignItems: "center",
                  gap: "6px",
                  boxShadow: "0 2px 10px rgba(16, 185, 129, 0.3)"
                }}
              >
                <CheckCircle2 size={13} />
                Restore Original Bundle
              </button>
            )}

            <label
              htmlFor="evidence-json-upload-input"
              style={{
                background: "rgba(255, 255, 255, 0.05)",
                border: "1px solid rgba(255, 255, 255, 0.15)",
                color: "var(--color-text-primary)",
                padding: "8px 16px",
                borderRadius: "8px",
                fontSize: "12px",
                fontWeight: 600,
                cursor: "pointer",
                display: "flex",
                alignItems: "center",
                gap: "6px"
              }}
            >
              <Upload size={13} />
              Upload .json Evidence
              <input
                id="evidence-json-upload-input"
                name="evidenceJsonUpload"
                aria-label="Upload JSON Evidence File"
                type="file" disabled={!canVerify || isVerifying}
                accept=".json"
                onChange={handleFileUpload}
                style={{ display: "none" }}
              />
            </label>
          </div>
        </div>

        {/* ── FOOTER CLOSE ── */}
        <div style={{ display: "flex", justifyContent: "flex-end", marginTop: "4px" }}>
          <button
            onClick={onClose}
            style={{
              background: "rgba(255, 255, 255, 0.1)",
              border: "1px solid rgba(255, 255, 255, 0.2)",
              color: "#FFFFFF",
              padding: "8px 20px",
              borderRadius: "8px",
              fontSize: "13px",
              fontWeight: 600,
              cursor: "pointer"
            }}
          >
            Close Verifier
          </button>
        </div>
      </div>
    </div>
  );
};
