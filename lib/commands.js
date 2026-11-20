const {parseArgs} = require("node:util");
const {auditForestExample, auditForestDirectory, compareWaterPlans, verifyPortableReview} = require("./index");
const {settings, clientConfig, readJson} = require("./mcp");
const exampleSchedules = require("../frontend/src/examples/pump-schedules.json");

const jsonFlag = {type: "boolean"};
const stringFlag = {type: "string"};
const print = value => console.log(JSON.stringify(value, null, 2));

function options(args, flags) {
  return parseArgs({args, options: {...flags, json: jsonFlag}, allowPositionals: true});
}

async function evidenceCommand(command, args, entry) {
  if (command === "demo") {
    const {values, positionals} = options(args, {});
    if (positionals.length) throw new Error("Usage: aegis demo [--json]");
    const audit = auditForestExample(true);
    if (values.json || !audit.integrity_valid) print(audit);
    else {
      const observed = audit.observation;
      console.log([
        observed.project, observed.source,
        `Report SHA-256: ${audit.report_sha256}`,
        `Images matched: ${audit.images_matched}/${audit.images_checked}`,
        `NDVI change: project +${observed.project_delta_ndvi}, control +${observed.control_delta_ndvi}, net +${observed.net_gain_ndvi}`,
        `Archived scientific checks: ${observed.checks.filter(check => check.pass).length}/${observed.checks.length} passed`,
        `One-byte tamper trial: ${audit.tamper_trial.reason} (${audit.tamper_trial.file})`,
        "Scope: offline archive integrity. The observation and checks come from the stored report.",
      ].join("\n"));
    }
    return audit.integrity_valid && audit.tamper_trial?.detected ? 0 : 1;
  }
  if (command === "forest" && args[0] === "verify") {
    const {values, positionals} = options(args.slice(1), {sha256: stringFlag});
    if (positionals.length !== 1 || !values.sha256) throw new Error("Usage: aegis forest verify DIRECTORY --sha256 TRUSTED_REPORT_SHA256");
    const result = auditForestDirectory(positionals[0], values.sha256);
    print(result);
    return result.integrity_valid ? 0 : 1;
  }
  if (command === "review" && args[0] === "verify") {
    const {values, positionals} = options(args.slice(1), {trust: stringFlag, "require-approved": jsonFlag});
    const trustFile = values.trust || process.env.AEGIS_TRUST_FILE;
    if (positionals.length !== 1 || !trustFile || trustFile === "-") throw new Error("Usage: aegis review verify FILE|- --trust PUBLIC_KEYS.json [--require-approved]");
    const result = verifyPortableReview(readJson(positionals[0]), readJson(trustFile));
    print(result);
    return result.reviewer_signature_valid && (!values["require-approved"] || result.decision === "APPROVED") ? 0 : 1;
  }
  if (command === "water" && args.length === 1 && args[0] === "example") {
    print(exampleSchedules);
    return 0;
  }
  if (command === "water" && args[0] === "compare") {
    const {values, positionals} = options(args.slice(1), {hub: stringFlag, example: jsonFlag});
    if (values.example ? positionals.length !== 0 : positionals.length !== 1) throw new Error("Usage: aegis water compare FILE|-|--example [--hub URL]");
    const result = await compareWaterPlans(values.example ? exampleSchedules : readJson(positionals[0]), values.hub || process.env.AEGIS_HUB_URL);
    print(result);
    return result.recommended.length ? 0 : 1;
  }
  if (command === "mcp" && args[0] === "config") {
    const {values, positionals} = options(args.slice(1), {hub: stringFlag, trust: stringFlag, "forest-dir": stringFlag, sha256: stringFlag});
    if (positionals.length) throw new Error("Usage: aegis mcp config [--hub URL] [--trust PUBLIC_KEYS.json] [--forest-dir DIR --sha256 DIGEST]");
    const env = {...process.env};
    for (const [flag, name] of Object.entries({hub: "AEGIS_HUB_URL", trust: "AEGIS_TRUST_FILE", "forest-dir": "AEGIS_FOREST_DIR", sha256: "AEGIS_FOREST_SHA256"})) {
      if (values[flag] !== undefined) env[name] = values[flag];
    }
    print(clientConfig(entry, settings(env)));
    return 0;
  }
  throw new Error(`Unknown ${command} command. Run aegis --help.`);
}

module.exports = {evidenceCommand};
