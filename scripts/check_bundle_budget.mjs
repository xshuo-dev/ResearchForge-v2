/// Bundle budget gate.
///
/// The web bundle is the first thing a user downloads, so its size is a product
/// property, not a build detail. These limits are the current size plus a small
/// headroom: a change that blows past them has to be a deliberate decision
/// (raise the number in the same commit), not an accident.
import { readFileSync, statSync } from "node:fs";

const BUDGET = [
  { file: "apps/web/dist/app.js", limit: 1_650_000 },
  { file: "apps/web/dist/app.css", limit: 215_000 },
  { file: "apps/desktop/dist/app.js", limit: 1_380_000 },
];

let failed = false;
for (const entry of BUDGET) {
  let size = 0;
  try {
    size = statSync(entry.file).size;
  } catch {
    console.log(`skip  ${entry.file} (not built)`);
    continue;
  }
  const ratio = size / entry.limit;
  const state = size <= entry.limit ? "ok  " : "FAIL";
  console.log(`${state}  ${entry.file}  ${size} B / ${entry.limit} B  (${(ratio * 100).toFixed(1)}%)`);
  if (size > entry.limit) failed = true;
}

if (failed) {
  console.error("\nBundle budget exceeded. Shrink the bundle or raise the limit deliberately.");
  process.exit(1);
}

// Keep the import used so the module stays a script even after edits.
void readFileSync;
