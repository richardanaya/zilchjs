#!/usr/bin/env node
/**
 * Filtered Test262 conformance runner for zerolang-js-wasm.
 * Usage: TEST262_DIR=/path/to/test262 node scripts/test-test262.mjs
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const TEST262_DIR = process.env.TEST262_DIR || path.join(ROOT, "test262");

if (!fs.existsSync(path.join(TEST262_DIR, "test", "language"))) {
  console.log(`Test262 not found at ${TEST262_DIR}.`);
  console.log(`Clone it with: git clone --depth 1 https://github.com/tc39/test262.git ${TEST262_DIR}`);
  process.exit(0);
}

const wasmBytes = fs.readFileSync(path.join(ROOT, "build", "js_vm.wasm"));
const { instance } = await WebAssembly.instantiate(wasmBytes);
const { memory, eval: jsEval } = instance.exports;
const u8 = new Uint8Array(memory.buffer);
const dv = new DataView(memory.buffer);
const enc = new TextEncoder();

// Minimal assert shim for Phase 1-2 (no throw/Error needed)
const SHIM = `
let __failed = 0;
function assert(cond) { if (!cond) { __failed = 1; } }
function __same(a, b) {
  if (a !== b) {
    if (!(a !== a && b !== b)) { __failed = 1; }
  } else if (a === 0 && 1 / a !== 1 / b) {
    __failed = 1;
  }
}
function isNaN(x) { return x !== x; }
`;

const TARGET_DIRS = [
  "test/language/literals/boolean",
  "test/language/literals/null",
  "test/language/expressions/addition",
  "test/language/expressions/subtraction",
  "test/language/expressions/multiplication",
  "test/language/expressions/division",
  "test/language/expressions/strict-equals",
  "test/language/expressions/logical-and",
  "test/language/expressions/logical-or",
  "test/language/expressions/conditional",
];

let total = 0, passed = 0, skipped = 0;

for (const rel of TARGET_DIRS) {
  const dir = path.join(TEST262_DIR, rel);
  if (!fs.existsSync(dir)) continue;
  for (const file of fs.readdirSync(dir)) {
    if (!file.endsWith(".js") || file.includes("_FIXTURE")) continue;
    const raw = fs.readFileSync(path.join(dir, file), "utf8");
    // Skip tests requiring ES6+ features, async, module, or negative (expected-throw) tests
    const cleaned = raw
      .replace(/\/\*---[\s\S]*?---\*\//, "")
      .replace(/throw\s+new\s+Test262Error\([\s\S]*?\);/g, "throw 1;")
      .replace(/assert\.sameValue/g, "__same");
    if (/features:|flags:.*(async|module|raw)|negative:/.test(raw) || /\b(new|eval|instanceof|RegExp|function\s*\(|Number\.|String\(|Boolean\(|Object\(|Array\()/.test(cleaned)) {
      skipped++;
      continue;
    }
    const src = SHIM + "\n" + cleaned + "\n__failed === 0;";
    const bytes = enc.encode(src);
    if (bytes.length >= 12000) { skipped++; continue; }
    total++;
    u8.set(bytes, 0);
    const rc = jsEval(0, bytes.length);
    const tag = dv.getInt32(0xFF00, true);
    const val = dv.getFloat64(0xFF08, true);
    if (rc === 0 && tag === 2 && val !== 0) passed++;
  }
}

console.log(`Test262 filtered run: ${passed}/${total} passed (${skipped} skipped)`);
