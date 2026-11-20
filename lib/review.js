const { createHash, createPublicKey, verify } = require("node:crypto");
const { isDeepStrictEqual } = require("node:util");

// Match the Python verifier's permitted reviewer roles and signed domain.
const ROLES = new Set(["SENIOR_HYDROLOGIST", "RISK_AUDITOR", "MUNICIPAL_OFFICER", "CERTIFIED_MRV_AUDITOR", "LEAD_CLIMATE_AUDITOR", "INDEPENDENT_AUDITOR"]);
const DECISIONS = new Set(["APPROVED", "REJECTED", "CHANGES_REQUESTED"]);
const sha256 = text => createHash("sha256").update(text, "utf8").digest("hex");

function normalized(value) {
  if (typeof value === "number") return Object.is(value, -0) ? 0 : value;
  if (Array.isArray(value)) return value.map(normalized);
  if (value && typeof value === "object") {
    return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, normalized(v)]));
  }
  return value;
}

function matches(preimage, value) {
  return typeof preimage === "string" && isDeepStrictEqual(normalized(JSON.parse(preimage)), normalized(value));
}

function decodeBase64(value, length) {
  const bytes = Buffer.from(value, "base64");
  if (bytes.length !== length || bytes.toString("base64") !== value) throw new Error("Invalid encoding");
  return bytes;
}

function verifyPortableReview(pkg, trust) {
  const invalid = reason => ({reviewer_signature_valid: false, decision: null, reason, settlement_verified: false});
  try {
    if (pkg?.format !== "AEGIS-PORTABLE-v2" || pkg.bundle?.schema_version !== "AEGIS-BUNDLE-v2.0") return invalid("UNSUPPORTED_FORMAT");
    const {bundle_digest, ...body} = pkg.bundle;
    const {reviewer_approval: approval, ...evidence} = body;
    if (!approval) return invalid("UNSIGNED");
    const key = trust && Object.hasOwn(trust, approval.key_id) && trust[approval.key_id];
    if (!key || key.revoked || !ROLES.has(approval.role) || key.reviewer_id !== approval.reviewer_id ||
        key.role !== approval.role || approval.algorithm !== "Ed25519") return invalid("UNTRUSTED_REVIEWER");
    const time = approval.timestamp_epoch;
    if (!Number.isFinite(time) || !((key.not_before ?? 0) <= time && time <= Math.min(Date.now() / 1000 + 60, key.not_after ?? Infinity))) return invalid("SIGNING_TIME_OUT_OF_RANGE");
    if (!DECISIONS.has(approval.decision)) return invalid("INVALID_DECISION");
    if (!matches(pkg.canonical_bundle, body) || sha256(pkg.canonical_bundle) !== bundle_digest ||
        !matches(pkg.canonical_evidence, evidence) || sha256(pkg.canonical_evidence) !== approval.evidence_digest) return invalid("BUNDLE_MISMATCH");
    const {signature, ...signed} = approval;
    if (!matches(pkg.canonical_approval, {domain: "AEGIS_REVIEW_ED25519_V2", approval: signed})) return invalid("APPROVAL_MISMATCH");
    const publicKey = createPublicKey({
      key: Buffer.concat([Buffer.from("302a300506032b6570032100", "hex"), decodeBase64(key.public_key, 32)]),
      format: "der", type: "spki",
    });
    if (!verify(null, Buffer.from(pkg.canonical_approval), publicKey, decodeBase64(signature, 64))) return invalid("INVALID_SIGNATURE");
    return {
      reviewer_signature_valid: true, decision: approval.decision, reviewer_id: approval.reviewer_id,
      role: approval.role, bundle_digest, settlement_verified: false,
    };
  } catch {
    return invalid("MALFORMED_PACKAGE_OR_KEY");
  }
}

module.exports = {verifyPortableReview};
