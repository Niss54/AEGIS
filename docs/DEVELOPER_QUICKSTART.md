# Climate evidence for developers

Use Node 20 or later. The CLI and library have zero runtime package dependencies. The npm stdio server runs offline by default. Connecting a Hub enables the pump comparison tool.

## Run the offline demonstration

From the AEGIS checkout, run these commands.

```sh
node bin/aegis.js demo
node bin/aegis.js demo --json
npm pack
```

To use a local release in a different project, copy the resulting tarball into that project and install it.

```sh
npm install --offline ./aegis-climate-3.7.0.tgz
npm exec --offline -- aegis demo
npm exec --offline -- aegis mcp config
```

The Bhuj example reads a pinned November archive. Expect 12 matching image digests, reported project and control NDVI changes of +0.2415 and +0.0451, and a net gain of +0.1964. The trial flips one byte in a private buffer and identifies `ndvi_change.png`. The scientific observations come from the saved report. Fresh imagery reproduction runs separately in the Forest engine.

## Connect an agent

Merge the generated `mcpServers` entry into your client's configuration and restart the client. It contains absolute paths to Node and the installed CLI. Regenerate it after moving the installation. From the checkout use `node bin/aegis.js` in place of `npm exec --offline -- aegis`.

Try this prompt.

> Audit the Bhuj satellite evidence with a tamper trial. Show the project change, the control change, the net change and the image that failed. Cite the evidence references and explain what was verified.

| MCP tool | How to enable it |
| --- | --- |
| `audit_forest_evidence` | Always available for `source: "bhuj"`. Add `--forest-dir DIR --sha256 DIGEST` to `mcp config` for `source: "workspace"`. |
| `verify_portable_review` | Add `--trust public-trust.json` to `mcp config`. Supply an AEGIS-PORTABLE-v2 export as the `package` argument. The operator supplies the public keys. |
| `compare_water_plans` | Add `--hub http://127.0.0.1:8000` to `mcp config`. Arguments go to the configured server's HTTP JSON-RPC endpoint. |

The corresponding environment variables are `AEGIS_FOREST_DIR`, `AEGIS_FOREST_SHA256`, `AEGIS_TRUST_FILE` and `AEGIS_HUB_URL`. Use `aegis tools --json` in the same environment for the effective catalog. The Hub address can also be a full endpoint. Use a trusted HTTPS endpoint for remote deployments. MCP client messages may include the evidence submitted to your agent.

## Compare schedules

Start the AEGIS backend from the checkout with its Python dependencies installed.

```sh
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

In the consumer project run the supplied example or edit its JSON.

```sh
npm exec --offline -- aegis water compare --example --hub http://127.0.0.1:8000
npm exec --offline -- aegis water example > schedules.json
npm exec --offline -- aegis water compare schedules.json --hub http://127.0.0.1:8000
```

Compare 2–8 named schedules over 24 hourly demand and grid values. The Python engine applies one tank policy to every schedule. Hours 0–23 are hourly checks and hour 24 is the closing balance. In the example, shift-and-refill saves a modeled 1,680,000 g CO₂. The lower-emissions schedule finishes 4,000,000 L short, so its admissible savings are null. Ranking uses unrounded scores, includes ties and returns an empty list if every schedule fails. The Hub playground exposes the same editable inputs and raw response.

## Check your own exports

```sh
npm exec --offline -- aegis forest verify ./forest-export --sha256 TRUSTED_REPORT_SHA256
npm exec --offline -- aegis review verify portable.json --trust public-trust.json --require-approved
```

Obtain the reference SHA-256 of the exact report file bytes independently from a trusted publisher. Supply the directory containing `report.json` and its PNG files. The report's own Keccak `reportHash` serves a different purpose. File integrity can pass even when scientific checks in the archived report failed.

For review verification use the portable JSON export and an independently maintained public trust file. A genuine signature may carry a rejection. Use `--require-approved` in CI to require an approval as well. Offline checks reflect the supplied trust list and signed version. Consult the current registry for subsequent amendments and revocations.

These evidence commands return exit code 0 on success, 1 for a failed check or no eligible schedule, and 2 for usage, file or transport errors. Review and water accept `-` for JSON on stdin.

## Use the library or an MCP client

```js
import { auditForestExample, verifyPortableReview } from "aegis-climate";
const result = auditForestExample(true);
console.log(result.observation?.net_gain_ndvi, result.tamper_trial?.detected);
// verifyPortableReview(exportedPackage, trustedKeys) returns a signature verdict and the signed decision.
```

The package also exports `auditForestDirectory` and `compareWaterPlans` with TypeScript declarations. To run the [MCP client example](../examples/mcp-client.mjs) in a consumer project, install `@modelcontextprotocol/sdk@1` alongside the tarball and run `node node_modules/aegis-climate/examples/mcp-client.mjs`. Set `AEGIS_HUB_URL` to include the water comparison. [MCP tool protocol](https://modelcontextprotocol.io/specification/2025-11-25/server/tools)
