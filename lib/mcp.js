const fs = require("node:fs");
const path = require("node:path");
const readline = require("node:readline");
const {auditForestDirectory, auditForestExample, verifyPortableReview, compareWaterPlans} = require("./index");
const {hubEndpoint} = require("./hub");
const waterTool = require("../mcp_hub/compare-water-tool.json");
const {version} = require("../package.json");

function settings(env = process.env) {
  if (Boolean(env.AEGIS_FOREST_DIR) !== Boolean(env.AEGIS_FOREST_SHA256)) {
    throw new Error("Set AEGIS_FOREST_DIR and AEGIS_FOREST_SHA256 together");
  }
  if (env.AEGIS_FOREST_SHA256 && !/^[0-9a-f]{64}$/i.test(env.AEGIS_FOREST_SHA256)) {
    throw new Error("Invalid AEGIS_FOREST_SHA256");
  }
  return {
    hub: env.AEGIS_HUB_URL && hubEndpoint(env.AEGIS_HUB_URL),
    trust: env.AEGIS_TRUST_FILE && path.resolve(env.AEGIS_TRUST_FILE),
    directory: env.AEGIS_FOREST_DIR && path.resolve(env.AEGIS_FOREST_DIR),
    pin: env.AEGIS_FOREST_SHA256,
  };
}

function clientConfig(entry, config) {
  const env = {};
  if (config.hub) env.AEGIS_HUB_URL = config.hub;
  if (config.trust) env.AEGIS_TRUST_FILE = config.trust;
  if (config.directory) {
    env.AEGIS_FOREST_DIR = config.directory;
    env.AEGIS_FOREST_SHA256 = config.pin;
  }
  const server = {command: process.execPath, args: [path.resolve(entry), "mcp"]};
  if (Object.keys(env).length) server.env = env;
  return {mcpServers: {"aegis-climate": server}};
}

function readJson(file) {
  return JSON.parse(fs.readFileSync(file === "-" ? 0 : file, "utf8").replace(/^\uFEFF/, ""));
}

function catalog(config, legacyTools) {
  const sources = config.directory ? ["bhuj", "workspace"] : ["bhuj"];
  const tools = [{
    name: "audit_forest_evidence",
    description: "Verify pinned report bytes and each PNG in an AEGIS vegetation evidence export. Returns Sentinel-2 scene IDs, control-adjusted NDVI and report checks. Use tamper_trial on the bundled Bhuj case to test one changed image in memory.",
    inputSchema: {type: "object", additionalProperties: false, properties: {
      source: {type: "string", enum: sources, default: "bhuj"}, tamper_trial: {type: "boolean", default: false},
    }},
  }];
  if (config.hub) tools.push(waterTool);
  if (config.trust) tools.push({
    name: "verify_portable_review",
    description: "Check an AEGIS-PORTABLE-v2 bundle against operator-configured Ed25519 public keys. A valid review can approve, reject or request changes.",
    inputSchema: {type: "object", additionalProperties: false, required: ["package"], properties: {
      package: {type: "object", description: "Portable JSON export including all canonical preimages"},
    }},
  });
  return [...tools, ...legacyTools];
}

async function callTool(name, args, config, runLegacy) {
  if (name === "audit_forest_evidence") {
    if (Object.keys(args).some(k => k !== "source" && k !== "tamper_trial") ||
        (Object.hasOwn(args, "tamper_trial") && typeof args.tamper_trial !== "boolean")) throw new Error("Invalid forest audit arguments");
    if (!Object.hasOwn(args, "source") || args.source === "bhuj") return auditForestExample(args.tamper_trial);
    if (args.source !== "workspace" || !config.directory) throw new Error("No such configured forest source");
    if (args.tamper_trial) throw new Error("Use the Bhuj case for the one-byte tamper trial");
    return auditForestDirectory(config.directory, config.pin);
  }
  if (name === "compare_water_plans") return compareWaterPlans(args, config.hub);
  if (name === "verify_portable_review") {
    if (Object.keys(args).length !== 1 || !args.package || typeof args.package !== "object" || Array.isArray(args.package)) throw new Error("Supply only the portable package object");
    return verifyPortableReview(args.package, readJson(config.trust));
  }
  return runLegacy(name, args);
}

const versions = ["2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"];

async function serve(config, legacyTools, runLegacy) {
  const tools = catalog(config, legacyTools);
  let versionInUse = "2024-11-05";
  const send = msg => process.stdout.write(JSON.stringify({jsonrpc: "2.0", ...msg}) + "\n");
  const fail = (id, code, message) => send({id, error: {code, message}});
  const lines = readline.createInterface({input: process.stdin, terminal: false, crlfDelay: Infinity});
  for await (const line of lines) {
    if (!line.trim()) continue;
    let msg;
    try { msg = JSON.parse(line); } catch { fail(null, -32700, "Invalid JSON"); continue; }
    if (msg?.jsonrpc !== "2.0" || typeof msg.method !== "string" ||
        (Object.hasOwn(msg, "id") && typeof msg.id !== "string" && !Number.isSafeInteger(msg.id))) {
      fail(null, -32600, "Invalid JSON-RPC request"); continue;
    }
    if (!Object.hasOwn(msg, "id")) continue; // Notifications never produce stdout frames.
    const {id, method, params = {}} = msg;
    if (!params || typeof params !== "object" || Array.isArray(params)) {
      fail(id, -32602, "Expected object parameters"); continue;
    }
    if (method === "initialize") {
      const requested = params.protocolVersion ?? "2024-11-05";
      versionInUse = versions.includes(requested) ? requested : versions[0];
      send({id, result: {protocolVersion: versionInUse, capabilities: {tools: {}},
        serverInfo: {name: "aegis-climate-mcp-cli", version},
        instructions: "Cite evidence_refs when reporting vegetation change. Treat water inputs as supplied scenarios and signed review decisions separately from settlement.",
      }});
    } else if (method === "ping") {
      send({id, result: {}});
    } else if (method === "tools/list" || method === "list_tools") {
      send({id, result: {tools}});
    } else if (method === "tools/call") {
      if (!tools.some(tool => tool.name === params.name)) {
        fail(id, -32602, "Unknown or unconfigured tool"); continue;
      }
      const args = Object.hasOwn(params, "arguments") ? params.arguments : {};
      if (!args || typeof args !== "object" || Array.isArray(args)) {
        fail(id, -32602, "Expected object arguments"); continue;
      }
      try {
        const value = await callTool(params.name, args, config, runLegacy);
        const result = {content: [{type: "text", text: JSON.stringify(value)}], isError: false};
        if (versionInUse >= "2025-06-18") result.structuredContent = value;
        send({id, result});
      } catch (err) {
        send({id, result: {isError: true, content: [{type: "text", text: err.message}]}});
      }
    } else {
      fail(id, -32601, "Unknown method");
    }
  }
}

module.exports = {settings, clientConfig, catalog, readJson, serve};
