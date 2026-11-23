// Exercise the public entry points from an offline install, outside the source tree.
import assert from "node:assert/strict";
import {execFileSync} from "node:child_process";
import {mkdtempSync, mkdirSync, rmSync, writeFileSync} from "node:fs";
import {createRequire} from "node:module";
import {tmpdir} from "node:os";
import path from "node:path";
import {fileURLToPath} from "node:url";

const root = fileURLToPath(new URL("../", import.meta.url));
const scratch = mkdtempSync(path.join(tmpdir(), "aegis-npm-consumer-"));
const consumer = path.join(scratch, "consumer");
const env = {...process.env, npm_config_cache: path.join(scratch, "cache"), npm_config_offline: "true",
  AEGIS_HUB_URL: "", AEGIS_TRUST_FILE: "", AEGIS_FOREST_DIR: "", AEGIS_FOREST_SHA256: ""};
function npm(args, cwd) {
  if (!process.env.npm_execpath) throw new Error("Run this check with npm run test:pack");
  return execFileSync(process.execPath, [process.env.npm_execpath, ...args], {cwd, env, encoding: "utf8"});
}
try {
  mkdirSync(consumer);
  writeFileSync(path.join(consumer, "package.json"), '{"private":true}');
  const [packed] = JSON.parse(npm(["pack", "--ignore-scripts", "--json", "--pack-destination", scratch], root));
  const files = packed.files.map(item => item.path);
  assert.equal(files.filter(file => file.endsWith(".png")).length, 12);
  assert.ok(!files.some(file => /(?:^|\/)(?:runtime|node_modules|\.env)(?:\/|$)|\.(?:key|pem)$/.test(file)));
  npm(["install", "--offline", "--ignore-scripts", "--no-audit", "--no-fund", path.join(scratch, packed.filename)], consumer);
  const api = createRequire(path.join(consumer, "consumer.cjs"))(packed.name);
  assert.equal(api.auditForestExample().images_matched, 12);
  const demo = JSON.parse(npm(["exec", "--offline", "--", "aegis", "demo", "--json"], consumer));
  assert.equal(demo.observation.net_gain_ndvi, 0.1964);
  assert.equal(demo.tamper_trial.detected, true);
  const config = JSON.parse(npm(["exec", "--offline", "--", "aegis", "mcp", "config"], consumer)).mcpServers["aegis-climate"];
  const messages = [
    {id: 1, method: "initialize", params: {protocolVersion: "2025-11-25", capabilities: {}, clientInfo: {name: "pack-test", version: "1"}}},
    {method: "notifications/initialized"}, {id: 2, method: "tools/list"},
    {id: 3, method: "tools/call", params: {name: "audit_forest_evidence", arguments: {}}},
  ].map(message => JSON.stringify({jsonrpc: "2.0", ...message})).join("\n");
  const replies = execFileSync(config.command, config.args, {cwd: consumer, env, input: messages+"\n", encoding: "utf8"}).trim().split("\n").map(line => JSON.parse(line));
  assert.deepEqual(replies.map(r => r.id), [1, 2, 3]);
  assert.ok(replies[1].result.tools.some(t => t.name === "audit_forest_evidence"));
  assert.equal(replies[2].result.structuredContent.images_matched, 12);
  console.log(`${packed.name}@${packed.version}: offline install, SDK import, npm bin, generated config and stdio audit passed (${packed.size} packed bytes).`);
} finally {
  rmSync(scratch, {recursive: true, force: true});
}
