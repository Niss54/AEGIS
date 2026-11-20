const { createHash } = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");

const CASE_DIRECTORY = path.join(__dirname, "../docs/validation/forest-public-archive-2026-11-24");
// Git can check out the same archived JSON with LF or CRLF. Pin both exact byte streams.
const CASE_PINS = [
  "c4761fa7b76055a91c23f84655b8233c5fbf5b138d0c14685daa3d176145a802",
  "d647eb2d58d7fb5d332cd7c4f8e7e72674b01ffeb3cbe8d39a7b8d334dc5728c",
];
const HEX = /^[a-f0-9]{64}$/i;
const sha256 = bytes => createHash("sha256").update(bytes).digest("hex");

function readArtifact(directory, name, limit) {
  const file = path.join(directory, name);
  const stat = fs.lstatSync(file);
  if (!stat.isFile() || stat.size > limit) throw new Error("Expected a regular file within the size limit");
  return fs.readFileSync(file);
}

function inspect(directory, pins, changeImage) {
  const bytes = readArtifact(directory, "report.json", 2_000_000);
  const digest = sha256(bytes);
  const result = {
    integrity_valid: false, report_sha256: digest, report_pin_matched: pins.includes(digest),
    images_checked: 0, images_matched: 0, issues: [], scientific_replay_performed: false,
    settlement_verified: false,
  };
  if (!result.report_pin_matched) {
    result.issues.push({file: "report.json", reason: "REPORT_PIN_MISMATCH"});
    return result;
  }
  const report = JSON.parse(bytes.toString("utf8"));
  if (report.method !== "AEGIS-NDVI-DiD-v1.2" || report.data_mode !== "observed_satellite" ||
      !Array.isArray(report.checks) || !report.checks.length ||
      !report.evidence || typeof report.evidence !== "object" || Array.isArray(report.evidence)) {
    throw new Error("Expected an AEGIS NDVI v1.2 forest report and image manifest");
  }
  const entries = Object.entries(report.evidence);
  if (!entries.length || entries.length > 64) throw new Error("Expected 1–64 evidence images");
  for (const [name, entry] of entries) {
    if (!/^[a-zA-Z0-9_-]+\.png$/.test(name) || entry?.file !== name || !HEX.test(entry.sha256)) {
      throw new Error("Invalid forest image manifest entry");
    }
    result.images_checked++;
    let image;
    try {
      image = readArtifact(directory, name, 20_000_000);
    } catch {
      result.issues.push({file: name, reason: "IMAGE_UNREADABLE"});
      continue;
    }
    if (name === changeImage && image.length) image[0] ^= 1; // Buffer is private to this read.
    const actual = sha256(image);
    if (actual !== entry.sha256.toLowerCase()) {
      result.issues.push({file: name, reason: "IMAGE_DIGEST_MISMATCH", expected_sha256: entry.sha256, actual_sha256: actual});
    } else {
      result.images_matched++;
    }
  }
  result.integrity_valid = result.issues.length === 0;
  if (result.integrity_valid) {
    const windows = ["baseline", "monitoring", "drySeason"].map(name => {
      const window = report.data[name];
      return {name, year: window.year, months: window.months, scene_ids: window.scenes.map(scene => scene.id)};
    });
    result.observation = {
      project: report.project.name, source: report.data.source, method: report.method, windows,
      report_hash: report.reportHash, project_delta_ndvi: report.results.projectDelta,
      control_delta_ndvi: report.results.controlDelta, net_gain_ndvi: report.results.netGain,
      reported_checks_passed: report.passed, checks: report.checks, limitations: report.limitations,
      evidence_refs: ["report.json#/results/netGain", "report.json#/checks", "report.json#/data", "ndvi_change.png"],
    };
  }
  return result;
}

function auditForestDirectory(directory, expectedSha256) {
  if (typeof expectedSha256 !== "string" || !HEX.test(expectedSha256)) {
    throw new Error("Supply the 64-character SHA-256 of report.json from a trusted reference");
  }
  return inspect(directory, [expectedSha256.toLowerCase()]);
}

function auditForestExample(tamperTrial = false) {
  const original = inspect(CASE_DIRECTORY, CASE_PINS);
  if (!tamperTrial || !original.integrity_valid) return original;
  const changed = inspect(CASE_DIRECTORY, CASE_PINS, "ndvi_change.png");
  const mismatch = changed.issues.find(item => item.reason === "IMAGE_DIGEST_MISMATCH" && item.file === "ndvi_change.png");
  return {...original, tamper_trial: {detected: Boolean(mismatch), ...mismatch}};
}

module.exports = {auditForestDirectory, auditForestExample};
