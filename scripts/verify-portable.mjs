// Keep the standalone script and its boolean API compatible with existing integrations.
import fs from "node:fs";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";
import review from "../lib/review.js";

export function verifyPortable(packageValue, trust) {
  return review.verifyPortableReview(packageValue, trust).reviewer_signature_valid;
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  const read = file => JSON.parse(fs.readFileSync(file, "utf8"));
  const valid = verifyPortable(read(process.argv[2]), read(process.argv[3]));
  console.log(JSON.stringify({reviewer_signature_valid: valid, settlement_verified: false}));
  process.exitCode = valid ? 0 : 1;
}
