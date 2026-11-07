#!/usr/bin/env node

/**
 * AEGIS-CLIMATE Autonomous Agentic CLI & MCP Transport
 * Package: aegis-climate (Node.js zero-dependency runner)
 * Operational Scope:
 *   - Interactive Menu Wizard & Global Centroid Geocoding
 *   - Deterministic Local Climate-Risk Stress-Test Simulator
 *   - Claude Desktop & Cursor IDE Stdio MCP Tool Protocol
 *   - Configured baseline elevations & simplified depth-damage proxies
 *   (Note: Full 30m raster hydrology runs in Python/FastAPI backend; not in this zero-dep CLI)
 */

const readline = require("readline");
const https = require("https");
const crypto = require("crypto");

const {version: VERSION} = require("../package.json");
const {serve, settings, catalog} = require("../lib/mcp");
const {evidenceCommand} = require("../lib/commands");

// ANSI Terminal Colors
const C = {
  reset: "\x1b[0m",
  bold: "\x1b[1m",
  dim: "\x1b[2m",
  cyan: "\x1b[36m",
  green: "\x1b[32m",
  yellow: "\x1b[33m",
  red: "\x1b[31m",
  magenta: "\x1b[35m",
  blue: "\x1b[34m",
  gray: "\x1b[90m"
};

const BANNER_ART = [
  "    /\\    _____ ____ ___ ____  ",
  "   /  \\  | ____/ ___|_ _/ ___| ",
  "  / /\\ \\ |  _|| |  _ | |\\___ \\ ",
  " / ____ \\| |__| |_| || | ___) |",
  "/_/    \\_\\_____|____|___|____/ "
].join("\n");
const BANNER = `
${C.cyan}${C.bold}${BANNER_ART}${C.reset}
${C.bold}AEGIS-CLIMATE v${VERSION} — Evidence-Verified Climate Planning & Risk CLI${C.reset}
${C.gray}Environmental Risk, Planning & Sorted-JSON Integrity Fingerprinting (Local Testbed)${C.reset}
`;

// Offline Pre-Configured Global Hotspots Dictionary
const OFFLINE_HOTSPOTS = {
  singapore: { name: "Singapore — Marina Bay & Kallang Basin", region: "ASEAN Coastal Corridor", lat: 1.2868, lon: 103.8545, baseElev: 4.2 },
  mumbai: { name: "Mumbai — Mithi River & Kurla Basin", region: "Maharashtra, India", lat: 19.0728, lon: 72.8797, baseElev: 6.5 },
  lucknow: { name: "Lucknow — Gomti River Basin & Lowlands", region: "Uttar Pradesh, India", lat: 26.8393, lon: 80.9231, baseElev: 126.0 },
  delhi: { name: "Delhi-NCR — Yamuna Floodplain Corridor", region: "National Capital Region, India", lat: 28.6139, lon: 77.2090, baseElev: 216.0 },
  bangkok: { name: "Bangkok — Chao Phraya River Delta", region: "Central Thailand", lat: 13.7563, lon: 100.5018, baseElev: 1.8 },
  jakarta: { name: "Jakarta — Ciliwung Basin & North Coast", region: "Java, Indonesia", lat: -6.2088, lon: 106.8456, baseElev: 2.1 },
  bengaluru: { name: "Bengaluru — Bellandur Tech Corridor", region: "Karnataka, India", lat: 12.9352, lon: 77.6775, baseElev: 885.0 },
  kolkata: { name: "Kolkata — Hooghly Basin & East Wetlands", region: "West Bengal, India", lat: 22.5726, lon: 88.3639, baseElev: 9.0 },
  chennai: { name: "Chennai — Adyar & Cooum Coastal Corridor", region: "Tamil Nadu, India", lat: 13.0827, lon: 80.2707, baseElev: 6.0 },
  hyderabad: { name: "Hyderabad — Musi River Basin", region: "Telangana, India", lat: 17.3850, lon: 78.4867, baseElev: 505.0 },
  patna: { name: "Patna — Ganga-Punpun Flood Confluence", region: "Bihar, India", lat: 25.5941, lon: 85.1376, baseElev: 53.0 },
  tokyo: { name: "Tokyo — Arakawa River Lowland & Bay", region: "Kanto, Japan", lat: 35.6762, lon: 139.6503, baseElev: 5.0 },
  newyork: { name: "New York — Lower Manhattan & Jamaica Bay", region: "New York, USA", lat: 40.7128, lon: -74.0060, baseElev: 10.0 },
  london: { name: "London — Thames Estuary Lowlands", region: "Greater London, UK", lat: 51.5074, lon: -0.1278, baseElev: 11.0 }
};

// Registered MCP Climate & Risk Tools
const MCP_TOOLS = [
  {
    name: "run_flood_classifier",
    description: "Evaluates empirical disaster centroid baseline coordinates and computes deterministic waterlogging depth & risk-tier proxies.",
    inputSchema: {
      type: "object",
      properties: {
        rainfall_mm: { type: "number", description: "Simulated or actual rainfall in mm" },
        soil_saturation_pct: { type: "number", description: "Soil saturation percentage (0-100)" },
        elevation_m: { type: "number", description: "Terrain elevation above sea level in meters" }
      },
      required: ["rainfall_mm", "soil_saturation_pct"]
    }
  },
  {
    name: "delineate_watershed",
    description: "Shows a fixed illustrative watershed fixture. No raster routing runs in the npm scenario tool.",
    inputSchema: {
      type: "object",
      properties: {
        basin_id: { type: "string", description: "Basin identifier, e.g. mumbai_mithi or lucknow_gomti" },
        precipitation_mm: { type: "number", description: "Peak precipitation event in mm" }
      },
      required: ["basin_id"]
    }
  },
  {
    name: "evaluate_financial_var",
    description: "Computes illustrative Enterprise Value-at-Risk (VaR), asset damage proxies, and insurance shortfall using simplified depth-damage formulas.",
    inputSchema: {
      type: "object",
      properties: {
        depth_cm: { type: "number", description: "Waterlogging ingress depth in centimeters" },
        asset_valuation_usd: { type: "number", description: "Notional asset valuation in USD" }
      },
      required: ["depth_cm"]
    }
  },
  {
    name: "verify_biomass_carbon_mrv",
    description: "Unavailable legacy minting action. Use audit_forest_evidence to inspect measured vegetation change.",
    inputSchema: {
      type: "object",
      properties: {
        project_id: { type: "string", description: "Wetland restoration project identifier" },
        delta_ndvi: { type: "number", description: "Biomass gain delta NDVI" }
      },
      required: ["project_id", "delta_ndvi"]
    }
  },
  {
    name: "verify_evidence_integrity",
    description: "Checks 0x-prefixed 32-byte hex formatting only. Use audit_forest_evidence or verify_portable_review to check actual evidence.",
    inputSchema: {
      type: "object",
      properties: {
        evidence_digest: { type: "string", description: "0x prefixed 32-byte Keccak-256 evidence hash" }
      },
      required: ["evidence_digest"]
    }
  }
];

// Asynchronous Geocoding Service (Open-Meteo Free Geocoding API + Offline Fallback)
function resolveCityCoordinates(query) {
  return new Promise((resolve) => {
    if (!query || typeof query !== "string") {
      return resolve(OFFLINE_HOTSPOTS["mumbai"]);
    }
    const cleanKey = query.trim().toLowerCase().replace(/[^a-z0-9]/g, "");

    // 1. Check offline dictionary first
    for (const [k, v] of Object.entries(OFFLINE_HOTSPOTS)) {
      if (cleanKey.includes(k) || k.includes(cleanKey)) {
        return resolve(v);
      }
    }

    // 2. Perform live geocoding over HTTPS with 2-second timeout
    const url = `https://geocoding-api.open-meteo.com/v1/search?name=${encodeURIComponent(query.trim())}&count=1`;
    const req = https.get(url, (res) => {
      let data = "";
      res.on("data", (chunk) => { data += chunk; });
      res.on("end", () => {
        try {
          const parsed = JSON.parse(data);
          if (parsed && parsed.results && parsed.results.length > 0) {
            const r = parsed.results[0];
            const state = r.admin1 ? `, ${r.admin1}` : "";
            const country = r.country ? `, ${r.country}` : "";
            const resolved = {
              name: `${r.name}${state}${country}`,
              region: `${r.admin1 || r.country || "Planetary Centroid"}`,
              lat: Number(r.latitude.toFixed(4)),
              lon: Number(r.longitude.toFixed(4)),
              baseElev: typeof r.elevation === "number" ? r.elevation : 25.0
            };
            return resolve(resolved);
          }
        } catch (e) {}
        // Fallback for custom search if not found in geocoding
        return resolve({
          name: `${query.trim().toUpperCase()} — Centroid Evaluation`,
          region: "Custom Coordinate Centroid",
          lat: 20.0,
          lon: 78.0,
          baseElev: 50.0
        });
      });
    });

    req.on("error", () => {
      // Offline fallback
      return resolve({
        name: `${query.trim().toUpperCase()} — Offline Centroid Evaluation`,
        region: "Local Elevation Simulation",
        lat: 20.0,
        lon: 78.0,
        baseElev: 50.0
      });
    });

    req.setTimeout(2500, () => {
      req.destroy();
      return resolve({
        name: `${query.trim().toUpperCase()} — Centroid Evaluation`,
        region: "Local Simulation Centroid",
        lat: 20.0,
        lon: 78.0,
        baseElev: 50.0
      });
    });
  });
}

// Deterministic Recursive Key-Sorting JSON Serialization (Explicitly not full RFC 8785 JCS)
function canonicalizeSortedJson(val) {
  if (val === null || typeof val !== "object") {
    return JSON.stringify(val);
  }
  if (Array.isArray(val)) {
    return "[" + val.map(canonicalizeSortedJson).join(",") + "]";
  }
  const keys = Object.keys(val).sort();
  return "{" + keys.map(k => JSON.stringify(k) + ":" + canonicalizeSortedJson(val[k])).join(",") + "}";
}

// Deterministic Physics Engine (Zero-Downtime Autonomous Edge Execution)
function computeLocalFloodPhysics(lat, lon, locationName, elevationM, rainMm, satPct) {
  const normRain = Math.min(1.0, rainMm / 150.0);
  const normSat = Math.min(1.0, satPct / 100.0);

  // Elevation physics: low-lying coastal/river basins (<15m) accumulate higher surge depth
  const elevationFactor = elevationM <= 10.0 ? 1.25 : elevationM <= 50.0 ? 1.05 : elevationM <= 150.0 ? 0.90 : 0.75;
  const rawScore = ((normRain * 0.58) + (normSat * 0.42)) * elevationFactor;
  const riskScore = Math.min(0.98, Math.max(0.18, rawScore));
  
  const riskTier = riskScore >= 0.75 ? "CRITICAL" : riskScore >= 0.50 ? "HIGH" : riskScore >= 0.35 ? "MODERATE" : "LOW";
  const depthCm = Math.round((25 + riskScore * 80) * (elevationFactor >= 1.0 ? 1.05 : 0.88));
  const varInr = Math.round(riskScore * 12500000000);
  const fxUsdRate = 83.2; // Fixed illustrative exchange rate assumption (INR/USD)
  const varUsd = Math.round(varInr / fxUsdRate);

  const payload = {
    data_mode: "modeled_scenario",
    settlement_eligible: false,
    event_id: `AEGIS-${Date.now().toString(36).toUpperCase()}`,
    location_name: locationName,
    lat,
    lon,
    elevation_m: elevationM,
    timestamp: new Date().toISOString(),
    agent1: {
      flood_probability: Number(riskScore.toFixed(3)),
      risk_tier: riskTier,
      input_telemetry: {
        rainfall_mm: rainMm,
        soil_saturation_pct: satPct,
        elevation_meters: elevationM
      },
      model_confidence: null,
      model_basis: "Deterministic scenario calculation derived from empirical IMD disaster centroid reference benchmarks; unvalidated against independent held-out flood events in this CLI run."
    },
    agent2: {
      waterlogging_depth_cm: depthCm,
      dem_resolution_m: null,
      flow_accumulation_cells: Math.round(depthCm * 14.2),
      inundation_area_sqkm: Number((depthCm * 0.048).toFixed(2)),
      topographic_wetness_index: Number((9.2 + riskScore * 4.6).toFixed(2))
    },
    agent3: {
      value_at_risk_inr: varInr,
      value_at_risk_usd: varUsd,
      fx_usd_assumption_inr: fxUsdRate,
      insurance_shortfall_pct: Number((riskScore * 38.5).toFixed(1)),
      brsr_disclosure_tier: riskTier === "CRITICAL" ? "MANDATORY_DISCLOSURE_PRINCIPLE_6" : "MONITOR",
      modeled_threshold_met: depthCm >= 50,
      parametric_payout_triggered: false
    }
  };

  const canonicalStr = canonicalizeSortedJson(payload);
  const hash = "0x" + crypto.createHash("sha256").update(canonicalStr).digest("hex");
  payload.cryptographic_proof = {
    canonical_sha256: hash,
    serialization_method: "aegis-canonical-sorted-json",
    conformance_status: "LOCAL_SORTED_JSON_SHA256",
    testbed_status: "Deterministic Local Testbed Fingerprint",
    polygon_amoy_status: "NOT_BROADCAST_IN_CLI"
  };

  return payload;
}

// -------------------------------------------------------------
// ANALYSIS RUNNER
// -------------------------------------------------------------
async function runAnalyze(cityQuery, rainArg, satArg) {
  console.log(BANNER);

  let rain = 115;
  if (rainArg !== undefined && rainArg !== null) {
    const parsedRain = parseFloat(rainArg);
    if (isNaN(parsedRain) || parsedRain < 0) {
      console.error(`\n${C.red}${C.bold}[INPUT REJECTED]${C.reset} Invalid rainfall: '${rainArg}'. Rainfall must be a non-negative number (mm).\n`);
      process.exit(1);
    }
    rain = parsedRain;
  }

  let sat = 88;
  if (satArg !== undefined && satArg !== null) {
    const parsedSat = parseFloat(satArg);
    if (isNaN(parsedSat) || parsedSat < 0 || parsedSat > 100) {
      console.error(`\n${C.red}${C.bold}[INPUT REJECTED]${C.reset} Invalid soil saturation: '${satArg}'. Soil saturation percentage must be between 0 and 100.\n`);
      process.exit(1);
    }
    sat = parsedSat;
  }

  const target = await resolveCityCoordinates(cityQuery || "singapore");

  const res = computeLocalFloodPhysics(target.lat, target.lon, target.name, target.baseElev, rain, sat);

  console.log(`${C.cyan}${C.bold}[TARGET CENTROID]${C.reset} ${target.name}`);
  console.log(`  • Coordinates           : ${target.lat >= 0 ? target.lat + "°N" : Math.abs(target.lat) + "°S"}, ${target.lon >= 0 ? target.lon + "°E" : Math.abs(target.lon) + "°W"}`);
  console.log(`  • Configured Elevation  : ${target.baseElev.toFixed(1)}m ASL (Centroid Baseline Preset)`);
  console.log(`  • Scenario Precipitation: +${rain}mm (SIMULATED INPUT) | ${sat}% Soil Saturation\n`);

  console.log(`${C.yellow}Executing Four-Stage Deterministic Climate-Risk Assessment...${C.reset}`);

  console.log(`\n${C.green}✓ STAGE 1: HYDROLOGICAL RISK SCENARIO${C.reset}`);
  console.log(`  • Scenario Hazard Score : ${C.bold}${(res.agent1.flood_probability * 100).toFixed(1)}%${C.reset} (DETERMINISTIC STRESS-TEST)`);
  console.log(`  • Risk Severity Tier   : ${res.agent1.risk_tier === "CRITICAL" ? C.red : C.yellow}${C.bold}[${res.agent1.risk_tier}]${C.reset}`);
  console.log(`  • Model Disclosure     : ${C.dim}Illustrative scenario score; not an operational calibrated forecast${C.reset}`);

  console.log(`\n${C.green}✓ STAGE 2: TOPOGRAPHIC & INUNDATION ESTIMATE${C.reset}`);
  console.log(`  • Inundation Depth     : ${C.bold}${res.agent2.waterlogging_depth_cm} cm${C.reset} (SIMPLIFIED HYDROLOGIC ESTIMATE)`);
  console.log(`  • Basin Exposure Proxy : ${res.agent2.inundation_area_sqkm} sq.km (Illustrative proxy; Illustrative TWI: ${res.agent2.topographic_wetness_index})`);
  console.log(`  • Terrain Data Note    : ${C.dim}Centroid baseline preset (Full raster analysis is a separate backend workflow; not invoked in this CLI run)${C.reset}`);

  console.log(`\n${C.green}✓ STAGE 3: FINANCIAL EXPOSURE & PARAMETRIC RULES${C.reset}`);
  console.log(`  • Notional Exposure    : ${C.bold}$${(res.agent3.value_at_risk_usd / 1000000).toFixed(1)}M USD${C.reset} (Global Municipal & Corporate Value-at-Risk Proxy)`);
  console.log(`  • Parametric Bond Rule : ${res.agent3.modeled_threshold_met ? C.green + "THRESHOLD SATISFIED (DisasterBond.sol PoC Rule Met)" : C.gray + "THRESHOLD NOT REACHED"}${C.reset}`);
  console.log(`  • Settlement Status    : ${C.dim}Local trigger satisfied; no on-chain fund transfer executed in CLI${C.reset}`);

  console.log(`\n${C.magenta}✓ STAGE 4: LOCAL EVIDENCE FINGERPRINT${C.reset}`);
  console.log(`  • Local Canonical Hash : ${C.bold}${res.cryptographic_proof.canonical_sha256}${C.reset}`);
  console.log(`  • Serialization        : ${C.dim}aegis-canonical-sorted-json (recursive key-sorted JSON)${C.reset}`);
  console.log(`  • Digest               : ${C.dim}local SHA-256 over sorted JSON preimage${C.reset}`);
  console.log(`  • On-Chain Anchoring   : ${C.dim}NOT EXECUTED BY THIS CLI (Local deterministic testbed mode)${C.reset}\n`);

  console.log(`${C.gray}Demo mode: simulated rainfall and deterministic estimates only. This CLI computes a local SHA-256 fingerprint. It does not validate source-data truth, publish to Polygon Amoy, or execute financial settlement.${C.reset}\n`);
}

// -------------------------------------------------------------
// MCP STDIO SERVER (JSON-RPC 2.0 for Claude & Cursor)
// -------------------------------------------------------------
function numberArgument(value, name, minimum = -Infinity, maximum = Infinity) {
  if (!Number.isFinite(value) || value < minimum || value > maximum) throw new Error(`Invalid numeric parameter: ${name}`);
  return value;
}

function runLegacyTool(name, args) {
  switch (name) {
    case "run_flood_classifier": {
      const rain = numberArgument(args.rainfall_mm, "rainfall_mm", 0);
      const sat = numberArgument(args.soil_saturation_pct, "soil_saturation_pct", 0, 100);
      const elevation = numberArgument(args.elevation_m ?? 20, "elevation_m");
      return computeLocalFloodPhysics(19.0728, 72.8797, "Mumbai Centroid", elevation, rain, sat);
    }
    case "delineate_watershed":
      return {data_mode: "illustrative_fixture", basin_id: args.basin_id, d8_flow_direction: "NOT_COMPUTED",
        mean_twi: 10.42, manning_roughness: 0.015, peak_runoff_velocity_ms: 2.14};
    case "evaluate_financial_var": {
      const depth = numberArgument(args.depth_cm, "depth_cm", 0);
      const principal = numberArgument(args.asset_valuation_usd ?? 10000000, "asset_valuation_usd", 0);
      return {data_mode: "modeled_scenario", depth_cm: depth, damage_factor: Number((depth / 120).toFixed(3)),
        direct_asset_loss_usd: Math.round(principal * (depth / 120)), modeled_threshold_met: depth >= 50,
        parametric_payout_eligible: false, settlement_eligible: false};
    }
    case "verify_biomass_carbon_mrv":
      throw new Error("ACTION_NOT_AUTHORIZED: NDVI alone cannot verify carbon or mint credits. Use audit_forest_evidence.");
    case "verify_evidence_integrity":
      return {digest: args.evidence_digest, digest_format_valid: typeof args.evidence_digest === "string" && /^0x[0-9a-f]{64}$/i.test(args.evidence_digest),
        content_verified: false, settlement_verified: false};
    default:
      throw new Error("Unknown tool");
  }
}

function runMcpServer() {
  return serve(settings(), MCP_TOOLS, runLegacyTool);
}

function listTools(json = false) {
  const tools = catalog(settings(), MCP_TOOLS);
  if (json) console.log(JSON.stringify(tools, null, 2));
  else for (const tool of tools) console.log(`${tool.name}  ${tool.description}`);
}

// -------------------------------------------------------------
// INTERACTIVE WIZARD (npx aegis-climate without arguments)
// -------------------------------------------------------------
function startInteractiveWizard() {
  console.log(BANNER);
  console.log(`${C.bold}Select a Planetary Centroid or Operational Mode:${C.reset}\n`);
  console.log(`  ${C.cyan}[1]${C.reset} 🇸🇬 Singapore — Marina Bay & Kallang Basin (Coastal Surge & Marina Barrage)`);
  console.log(`  ${C.cyan}[2]${C.reset} 🇮🇳 Mumbai — Mithi River & Kurla Basin (Monsoon Cloudburst)`);
  console.log(`  ${C.cyan}[3]${C.reset} 🇮🇳 Lucknow — Gomti River Basin & Lowlands (Gangetic Alluvial Plain)`);
  console.log(`  ${C.cyan}[4]${C.reset} 🇮🇳 Delhi-NCR — Yamuna Floodplain Corridor (Riverbed Inundation)`);
  console.log(`  ${C.cyan}[5]${C.reset} 🇹🇭 Bangkok — Chao Phraya River Delta (Tidal Inundation)`);
  console.log(`  ${C.cyan}[6]${C.reset} 🇮🇩 Jakarta — Ciliwung Basin & North Coast (Land Subsidence)`);
  console.log(`  ${C.cyan}[7]${C.reset} 🇮🇳 Bengaluru — Bellandur Tech Corridor (Urban Lake Breach)`);
  console.log(`  ${C.cyan}[8]${C.reset} ✍️  Type Any Custom City or Coordinates (e.g. Lucknow, Tokyo, Varanasi, London)`);
  console.log(`  ${C.cyan}[9]${C.reset} 🔌 Start MCP Stdio Server (for Claude Desktop / Cursor IDE)`);
  console.log(`  ${C.cyan}[0]${C.reset} 📋 List available MCP tools\n`);

  const rl = readline.createInterface({
    input: process.stdin,
    output: process.stdout
  });

  rl.question(`${C.bold}Enter your choice [1-0 or city name]: ${C.reset}`, async (answer) => {
    rl.close();
    const ans = (answer || "1").trim();

    if (ans === "1") {
      await runAnalyze("singapore");
    } else if (ans === "2") {
      await runAnalyze("mumbai");
    } else if (ans === "3") {
      await runAnalyze("lucknow");
    } else if (ans === "4") {
      await runAnalyze("delhi");
    } else if (ans === "5") {
      await runAnalyze("bangkok");
    } else if (ans === "6") {
      await runAnalyze("jakarta");
    } else if (ans === "7") {
      await runAnalyze("bengaluru");
    } else if (ans === "8") {
      const rl2 = readline.createInterface({ input: process.stdin, output: process.stdout });
      rl2.question(`\n${C.bold}Enter City Name: ${C.reset}`, async (cityInput) => {
        rl2.close();
        await runAnalyze(cityInput || "lucknow");
      });
    } else if (ans === "9") {
      console.log(`${C.green}Starting MCP Stdio Server (JSON-RPC 2.0)...${C.reset}`);
      await runMcpServer();
    } else if (ans === "0") {
      listTools();
    } else {
      // If user typed city name directly in the prompt
      await runAnalyze(ans);
    }
  });
}

// -------------------------------------------------------------
// MAIN ENTRYPOINT
// -------------------------------------------------------------
const args = process.argv.slice(2);

async function main() {
  if (args.length === 0) {
    // If user runs just `npx aegis-climate` or `node bin/aegis.js`
    startInteractiveWizard();
  } else {
    const first = args[0].toLowerCase();

    if (["demo", "review", "forest", "water"].includes(first) || (first === "mcp" && args.length > 1)) {
      process.exitCode = await evidenceCommand(first, args.slice(1), __filename);
    } else if (first === "--version" || first === "-v") {
      console.log(VERSION);
    } else if (first === "mcp") {
      await runMcpServer();
    } else if (first === "tools" || first === "list-tools") {
      listTools(args.includes("--json"));
    } else if (first === "help" || first === "--help" || first === "-h") {
      console.log(BANNER);
      console.log(`${C.bold}USAGE:${C.reset}`);
      console.log("  aegis demo [--json]                         Audit Bhuj evidence and challenge one image");
      console.log("  aegis forest verify DIR --sha256 DIGEST      Verify a pinned forest export and its images");
      console.log("  aegis review verify FILE --trust KEYS [--require-approved]");
      console.log("  aegis water example                         Print editable 24-hour schedules as JSON");
      console.log("  aegis water compare FILE|-|--example --hub URL");
      console.log("  aegis mcp config [--hub URL] [--trust KEYS] [--forest-dir DIR --sha256 DIGEST]");
      console.log(`  ${C.cyan}npx aegis-climate${C.reset}                         (Interactive Menu Wizard)`);
      console.log(`  ${C.cyan}npx aegis-climate lucknow${C.reset}                 (Analyze any city directly)`);
      console.log(`  ${C.cyan}npx aegis-climate analyze tokyo --rain 130${C.reset}   (Analyze with parameters)`);
      console.log(`  ${C.cyan}npx aegis-climate mcp${C.reset}                     (Start MCP Stdio Server)`);
      console.log(`  ${C.cyan}npx aegis-climate tools${C.reset}                   (List MCP tools)\n`);
    } else {
      // If command is `analyze <city>` or directly `<city>`
      let city = first === "analyze" ? (args[1] || "singapore") : first;
      let rain = null;
      let sat = null;

      for (let i = 1; i < args.length; i++) {
        if (args[i] === "--rain" && args[i + 1]) rain = args[i + 1];
        if (args[i] === "--sat" && args[i + 1]) sat = args[i + 1];
      }

      await runAnalyze(city, rain, sat);
    }
  }
}

main().catch(err => {
  console.error(err.message);
  process.exitCode = 2;
});
