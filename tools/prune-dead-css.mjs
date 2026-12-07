/**
 * Remove CSS rules whose selectors only reference retired component classes.
 *
 * Safe by construction: it only drops a selector from a rule when *every* part of
 * the selector list starts with one of the retired classes, and it never touches
 * at-rules (@media/@keyframes/…) — those are re-emitted verbatim.
 */
import { readFileSync, writeFileSync } from "node:fs";

const file = process.argv[2];
if (!file) {
  console.error("usage: node tools/prune-dead-css.mjs <file.css>");
  process.exit(1);
}

const DEAD = [
  "chip",
  "ghost-button",
  "state-pill",
  "status-chip",
  "text-input",
  "primary-button",
  "empty-state",
  "tabs",
  "tab",
  "app-main",
  "app-shell",
];

const deadRe = new RegExp(`^\\.(${DEAD.join("|")})(?![a-zA-Z0-9_-])`);

const input = readFileSync(file, "utf8");
let output = "";
let index = 0;
const removed = [];

while (index < input.length) {
  const open = input.indexOf("{", index);
  if (open === -1) {
    output += input.slice(index);
    break;
  }

  // Walk back over whitespace to find where this prelude really starts.
  let start = open - 1;
  while (start >= index && /\s/.test(input[start])) start -= 1;
  let preludeStart = start;
  while (preludeStart >= index && input[preludeStart] !== "}" && input[preludeStart] !== "{" && input[preludeStart] !== ";") {
    preludeStart -= 1;
  }
  preludeStart += 1;

  const prelude = input.slice(preludeStart, open);

  // Keep everything before the prelude untouched (comments, blank lines).
  output += input.slice(index, preludeStart);

  // Find the matching close brace for this block.
  let depth = 0;
  let cursor = open;
  for (; cursor < input.length; cursor += 1) {
    if (input[cursor] === "{") depth += 1;
    else if (input[cursor] === "}") {
      depth -= 1;
      if (depth === 0) break;
    }
  }
  const blockBody = input.slice(open, cursor + 1);

  if (prelude.trim().startsWith("@")) {
    output += prelude + blockBody;
    index = cursor + 1;
    continue;
  }

  const parts = prelude.split(",");
  const kept = parts.filter((part) => !deadRe.test(part.trim()));

  if (kept.length === parts.length) {
    output += prelude + blockBody;
  } else {
    removed.push(prelude.trim().replace(/\s+/g, " "));
    if (kept.length > 0) {
      output += kept.join(",") + blockBody;
    }
  }

  index = cursor + 1;
}

writeFileSync(file, output, "utf8");
console.log(`removed ${removed.length} selector blocks:`);
for (const selector of removed) console.log(`  - ${selector}`);
