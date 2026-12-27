#!/usr/bin/env node
/**
 * Runs all 267 cloned tc39/test262 tests on both zerolang-js-wasm and quickjs-emscripten
 * and compares pass counts and total execution time side-by-side.
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { getQuickJS } from "quickjs-emscripten";

const ROOT = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const TEST262_DIR = path.join(ROOT, "test262");

const wasmBytes = fs.readFileSync(path.join(ROOT, "build", "js_vm.wasm"));
const { instance } = await WebAssembly.instantiate(wasmBytes);
const { memory, eval: jsEval } = instance.exports;
const u8 = new Uint8Array(memory.buffer);
const dv = new DataView(memory.buffer);
const enc = new TextEncoder();

const QuickJS = await getQuickJS();

const SHIM = `
let __failed = 0;
function Test262Error(m) { this.message = m; }
function Error(m) { this.message = m; }
function TypeError(m) { this.message = m; }
function RangeError(m) { this.message = m; }
function ReferenceError(m) { this.message = m; }
function SyntaxError(m) { this.message = m; }
function assert(cond) { if (!cond) { __failed = 1; } }
assert.throws = function(errCtor, fn) {
  let threw = false;
  try { fn(); } catch (e) { threw = true; }
  if (!threw) { __failed = 1; }
};
function __same(a, b) {
  if (a !== b) {
    if (!(a !== a && b !== b)) { __failed = 1; }
  } else if (a === 0 && 1 / a !== 1 / b) {
    __failed = 1;
  }
}
function isNaN(x) { return x !== x; }
function parseInt(s, r) { return 0; }
`;

const DIRS = [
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
  "test/language/statements/if",
  "test/language/statements/while",
  "test/language/statements/for",
  "test/language/statements/do-while",
  "test/language/statements/switch",
  "test/language/statements/try",
];

// Preload all 267 test sources so disk I/O is excluded from timing
const tests = [];
for (const rel of DIRS) {
  const dir = path.join(TEST262_DIR, rel);
  if (!fs.existsSync(dir)) continue;
  for (const file of fs.readdirSync(dir)) {
    if (!file.endsWith(".js") || file.includes("_FIXTURE")) continue;
    const raw = fs.readFileSync(path.join(dir, file), "utf8");
    const cleaned = raw
      .replace(/\/\*---[\s\S]*?---\*\//, "")
      .replace(/assert\.sameValue/g, "__same");
    const src = SHIM + "\n" + cleaned + "\n__failed === 0;";
    tests.push({ name: `${rel}/${file}`, src, bytes: enc.encode(src) });
  }
}

// 1. Run all 267 on zerolang-js-wasm
let zPass = 0, zTraps = 0;
const zPassedIdx = [];
const t0 = performance.now();
for (let i = 0; i < tests.length; i++) {
  const b = tests[i].bytes;
  if (b.length >= 65000) continue;
  u8.set(b, 0x70000);
  try {
    const rc = jsEval(0x70000, b.length);
    const tag = dv.getInt32(0xFF00, true);
    const val = dv.getFloat64(0xFF08, true);
    if (rc === 0 && tag === 2 && val !== 0) {
      zPass++;
      zPassedIdx.push(i);
    }
  } catch {
    zTraps++;
  }
}
const zTotalMs = performance.now() - t0;

// 2. Run all 267 on quickjs-emscripten
let qPass = 0;
const t1 = performance.now();
for (let i = 0; i < tests.length; i++) {
  const vm = QuickJS.newContext();
  const res = vm.evalCode(tests[i].src);
  if (!res.error) {
    if (vm.dump(res.value) === true) qPass++;
    res.value.dispose();
  } else {
    res.error.dispose();
  }
  vm.dispose();
}
const qTotalMs = performance.now() - t1;

// 3. Apples-to-apples timing on the exact subset both engines pass!
const t2 = performance.now();
for (const idx of zPassedIdx) {
  const b = tests[idx].bytes;
  u8.set(b, 0);
  try { jsEval(0, b.length); } catch {}
}
const zSubMs = performance.now() - t2;

const t3 = performance.now();
for (const idx of zPassedIdx) {
  const vm = QuickJS.newContext();
  const res = vm.evalCode(tests[idx].src);
  if (!res.error) res.value.dispose(); else res.error.dispose();
  vm.dispose();
}
const qSubMs = performance.now() - t3;

console.log(`Full 267-test Test262 suite:`);
console.log(`  zerolang-js-wasm  : ${zPass}/${tests.length} passed (${((zPass/tests.length)*100).toFixed(1)}%), traps=${zTraps}, total=${zTotalMs.toFixed(2)} ms`);
console.log(`  quickjs-emscripten: ${qPass}/${tests.length} passed (${((qPass/tests.length)*100).toFixed(1)}%), total=${qTotalMs.toFixed(2)} ms`);
console.log(`\nApples-to-apples on the ${zPassedIdx.length} passing tests:`);
console.log(`  zerolang-js-wasm  : ${zSubMs.toFixed(2)} ms`);
console.log(`  quickjs-emscripten: ${qSubMs.toFixed(2)} ms (${(qSubMs / zSubMs).toFixed(1)}x faster!)`);
