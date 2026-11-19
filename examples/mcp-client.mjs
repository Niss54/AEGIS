// In a consumer project install the AEGIS tarball and @modelcontextprotocol/sdk@1.
import {execFileSync} from "node:child_process";
import {createRequire} from "node:module";
import {Client} from "@modelcontextprotocol/sdk/client/index.js";
import {StdioClientTransport} from "@modelcontextprotocol/sdk/client/stdio.js";

const require = createRequire(import.meta.url);
const entry = require.resolve("aegis-climate/bin/aegis.js");
function cli(args) {
  return JSON.parse(execFileSync(process.execPath, [entry, ...args], {encoding: "utf8"}));
}
const config = cli(["mcp", "config"]).mcpServers["aegis-climate"];
const client = new Client({name: "climate-evidence-consumer", version: "1.0.0"});
try {
  await client.connect(new StdioClientTransport(config));
  const {tools} = await client.listTools();
  const audit = await client.callTool({name: "audit_forest_evidence", arguments: {tamper_trial: true}});
  if (audit.isError) throw new Error(audit.content[0].text);
  const evidence = audit.structuredContent;
  if (!evidence.integrity_valid || !evidence.tamper_trial.detected) throw new Error("Evidence check failed");
  console.log(JSON.stringify({project: evidence.observation.project, net_gain_ndvi: evidence.observation.net_gain_ndvi,
    images_verified: evidence.images_matched, changed_image: evidence.tamper_trial.file, references: evidence.observation.evidence_refs}, null, 2));
  if (tools.some(tool => tool.name === "compare_water_plans")) {
    const comparison = await client.callTool({name: "compare_water_plans", arguments: cli(["water", "example"])});
    if (comparison.isError) throw new Error(comparison.content[0].text);
    console.log(JSON.stringify(comparison.structuredContent, null, 2));
  }
} finally {
  await client.close();
}
