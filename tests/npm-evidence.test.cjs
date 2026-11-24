const test = require("node:test");
const assert = require("node:assert/strict");
const {createHash, generateKeyPairSync, sign} = require("node:crypto");
const {spawnSync} = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const {auditForestDirectory, auditForestExample, verifyPortableReview} = require("..");

const root = path.resolve(__dirname, "..");
const archive = path.join(root, "docs/validation/forest-public-archive-2026-11-24");
const cli = path.join(root, "bin/aegis.js");
const hash = bytes => createHash("sha256").update(bytes).digest("hex");

function temp(t) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "aegis-evidence-"));
  t.after(() => fs.rmSync(dir, {recursive: true, force: true}));
  return dir;
}

function run(args, input, env = {}) {
  return spawnSync(process.execPath, [cli, ...args], {input, encoding: "utf8", timeout: 20_000,
    env: {...process.env, AEGIS_HUB_URL: "", AEGIS_TRUST_FILE: "", AEGIS_FOREST_DIR: "", AEGIS_FOREST_SHA256: "", ...env}});
}

function session(messages, env) {
  const res = run(["mcp"], messages.map(msg => JSON.stringify({jsonrpc: "2.0", ...msg})).join("\n") + "\n", env);
  assert.equal(res.status, 0, res.stderr);
  return res.stdout.trim().split("\n").map(line => JSON.parse(line));
}

test("archived Bhuj case verifies stored NDVI, actual image files and a one-byte trial", () => {
  const before = hash(fs.readFileSync(path.join(archive, "ndvi_change.png")));
  const result = auditForestExample(true);
  assert.equal(result.integrity_valid, true);
  assert.equal(result.images_matched, 12);
  assert.equal(result.observation.net_gain_ndvi, 0.1964);
  assert.equal(result.observation.checks.filter(check => check.pass).length, 11);
  assert.ok(result.observation.windows.every(window => window.scene_ids.length));
  assert.equal(result.scientific_replay_performed, false);
  assert.equal(result.tamper_trial.expected_sha256, before);
  assert.notEqual(result.tamper_trial.actual_sha256, before);
  assert.equal(result.tamper_trial.file, "ndvi_change.png");
  assert.equal(hash(fs.readFileSync(path.join(archive, "ndvi_change.png"))), before);
});

test("consumer pin is independent, missing images and altered report never produce observations", t => {
  const dir = temp(t);
  const bytes = fs.readFileSync(path.join(archive, "report.json"));
  fs.writeFileSync(path.join(dir, "report.json"), bytes);
  const pin = hash(bytes);
  const missing = auditForestDirectory(dir, pin);
  assert.equal(missing.images_matched, 0);
  assert.equal(missing.issues.length, 12);
  const invalid = run(["forest", "verify", dir, "--sha256", pin]);
  assert.equal(invalid.status, 1);
  assert.equal(JSON.parse(invalid.stdout).observation, undefined);
  fs.appendFileSync(path.join(dir, "report.json"), "\n");
  const changed = auditForestDirectory(dir, pin);
  assert.equal(changed.report_pin_matched, false);
  assert.equal(changed.images_checked, 0);
  assert.equal(changed.issues[0].reason, "REPORT_PIN_MISMATCH");
  assert.equal(run(["forest", "verify", dir]).status, 2);
});

// A disposable reviewer signs exact preimages; cross-language exports are covered by pytest.
function signedReview(decision) {
  const {privateKey, publicKey} = generateKeyPairSync("ed25519");
  const evidence = {schema_version: "AEGIS-BUNDLE-v2.0", bundle_id: "fixture", data_mode: "supplied"};
  const canonical_evidence = JSON.stringify(evidence);
  const approval = {key_id: "qa", reviewer_id: "qa-reviewer", role: "RISK_AUDITOR", algorithm: "Ed25519",
    decision, evidence_digest: hash(canonical_evidence), timestamp_epoch: Math.floor(Date.now() / 1000), rationale: "QA only"};
  const canonical_approval = JSON.stringify({domain: "AEGIS_REVIEW_ED25519_V2", approval});
  const body = {...evidence, reviewer_approval: {...approval, signature: sign(null, Buffer.from(canonical_approval), privateKey).toString("base64")}};
  const canonical_bundle = JSON.stringify(body);
  const pkg = {format: "AEGIS-PORTABLE-v2", bundle: {...body, bundle_digest: hash(canonical_bundle)}, canonical_approval, canonical_bundle, canonical_evidence};
  const trust = {qa: {reviewer_id: "qa-reviewer", role: approval.role, public_key: publicKey.export({format: "jwk"}).x}};
  trust.qa.public_key = Buffer.from(trust.qa.public_key, "base64url").toString("base64");
  return {pkg, trust};
}

test("CI can require an approved decision separately from authenticating its signature", t => {
  const dir = temp(t);
  const {pkg, trust} = signedReview("REJECTED");
  const keys = path.join(dir, "public keys.json");
  fs.writeFileSync(keys, JSON.stringify(trust));
  assert.equal(verifyPortableReview(pkg, trust).decision, "REJECTED");
  const cmd = ["review", "verify", "-", "--trust", keys];
  assert.equal(run(cmd, JSON.stringify(pkg)).status, 0);
  assert.equal(run([...cmd, "--require-approved"], JSON.stringify(pkg)).status, 1);
  const result = session([{id: 1, method: "tools/call", params: {name: "verify_portable_review", arguments: {package: pkg}}}], {AEGIS_TRUST_FILE: keys});
  assert.equal(JSON.parse(result[0].result.content[0].text).decision, "REJECTED");
  assert.equal(verifyPortableReview(pkg, {}).reason, "UNTRUSTED_REVIEWER");
  assert.equal(verifyPortableReview(pkg, {qa: {...trust.qa, revoked: true}}).reviewer_signature_valid, false);
  pkg.bundle.reviewer_approval.decision = "APPROVED";
  assert.equal(verifyPortableReview(pkg, trust).reviewer_signature_valid, false);
});

test("stdio negotiates versions, stays silent on notifications and returns structured tool results", () => {
  const responses = session([
    {id: 0, method: "initialize", params: {protocolVersion: "2025-11-25"}},
    {method: "notifications/initialized"}, {id: "ping", method: "ping"},
    {id: 2, method: "tools/list"},
    {id: 3, method: "tools/call", params: {name: "audit_forest_evidence", arguments: {tamper_trial: true}}},
    {id: 4, method: "tools/call", params: {name: "verify_biomass_carbon_mrv", arguments: {project_id: "case", delta_ndvi: 0.5}}},
    {id: 5, method: "tools/call", params: {name: "audit_forest_evidence", arguments: {source: "workspace"}}},
  ]);
  assert.deepEqual(responses.map(r => r.id), [0, "ping", 2, 3, 4, 5]);
  assert.equal(responses[0].result.protocolVersion, "2025-11-25");
  const names = responses[2].result.tools.map(t => t.name);
  assert.ok(!names.includes("compare_water_plans") && !names.includes("verify_portable_review"));
  const call = responses[3].result;
  assert.equal(call.structuredContent.tamper_trial.detected, true);
  assert.deepEqual(JSON.parse(call.content[0].text), call.structuredContent);
  assert.equal(responses[4].result.isError, true);
  assert.match(responses[4].result.content[0].text, /ACTION_NOT_AUTHORIZED/);
  assert.equal(responses[5].result.isError, true);
  const old = session([{id: 0, method: "initialize", params: {protocolVersion: "2024-11-05"}}]);
  assert.equal(old[0].result.protocolVersion, "2024-11-05");
});

test("operator controls the evidence directory and the Hub; unavailable servers fail visibly", () => {
  const config = JSON.parse(run(["mcp", "config", "--hub", "http://127.0.0.1:1", "--forest-dir", archive,
    "--sha256", hash(fs.readFileSync(path.join(archive, "report.json")))]).stdout).mcpServers["aegis-climate"];
  assert.equal(config.command, process.execPath);
  assert.deepEqual(config.args, [cli, "mcp"]);
  const replies = session([
    {id: 1, method: "tools/list"},
    {id: 2, method: "tools/call", params: {name: "audit_forest_evidence", arguments: {source: "workspace"}}},
    {id: 3, method: "tools/call", params: {name: "compare_water_plans", arguments: {}}},
  ], config.env);
  assert.ok(replies[0].result.tools.some(t => t.name === "compare_water_plans"));
  assert.equal(JSON.parse(replies[1].result.content[0].text).images_matched, 12);
  assert.equal(replies[2].result.isError, true);
  assert.equal(run(["water", "compare", "--example"]).status, 2);
});
