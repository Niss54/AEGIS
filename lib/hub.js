const { randomUUID } = require("node:crypto");

function hubEndpoint(address) {
  if (!address) throw new Error("Provide --hub URL or set AEGIS_HUB_URL to your AEGIS server");
  const url = new URL(address);
  if (!["https:", "http:"].includes(url.protocol) || url.username || url.password) {
    throw new Error("Use an HTTP(S) Hub URL without embedded credentials");
  }
  if (url.pathname === "/") url.pathname = "/mcp/invoke";
  return url.toString();
}

async function compareWaterPlans(input, hubUrl) {
  const endpoint = hubEndpoint(hubUrl);
  const id = randomUUID();
  let response;
  try {
    response = await fetch(endpoint, {
      method: "POST", redirect: "error", signal: AbortSignal.timeout(12_000),
      headers: {"Content-Type": "application/json", Accept: "application/json"},
      body: JSON.stringify({jsonrpc: "2.0", id, method: "tools/call", params: {name: "compare_water_plans", arguments: input}}),
    });
  } catch {
    throw new Error("Could not reach AEGIS Hub. Check the server and AEGIS_HUB_URL.");
  }
  if (!response.ok) throw new Error(`AEGIS Hub returned HTTP ${response.status}`);
  const rpc = await response.json();
  if (rpc.jsonrpc !== "2.0" || rpc.id !== id) throw new Error("Unexpected AEGIS Hub response ID or protocol");
  if (rpc.error) throw new Error(`AEGIS Hub: ${rpc.error.message}`);
  const data = rpc.result?.data;
  if (rpc.result?.isError || data?.method_version !== "aegis-water-accounting-v1" ||
      data?.settlement_eligible !== false || !Array.isArray(data.schedules) || !Array.isArray(data.recommended)) {
    throw new Error("AEGIS Hub did not return a water comparison");
  }
  return data;
}

module.exports = {compareWaterPlans, hubEndpoint};
