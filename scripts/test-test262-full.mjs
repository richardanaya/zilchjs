#!/usr/bin/env node
/**
 * Full cloned tc39/test262/test/language conformance runner (all 1,640 tests:
 * both positive and negative parse/early/runtime tests, with per-directory breakdown).
 *
 * Usage:
 *   node scripts/test-test262-full.mjs               # run zerolang-js-wasm on all 1,640 tests
 *   node scripts/test-test262-full.mjs --vs-quickjs  # also compare side-by-side with QuickJS
 *   node scripts/test-test262-full.mjs --failures    # print remaining failing test paths
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const TEST262_DIR = process.env.TEST262_DIR || path.join(ROOT, "test262");
const LANG_DIR = path.join(TEST262_DIR, "test", "language");
const args = new Set(process.argv.slice(2));
const vsQuickJS = args.has("--vs-quickjs");
const showFailures = args.has("--failures");

if (!fs.existsSync(LANG_DIR)) {
  console.log(`Test262 not found at ${LANG_DIR}.`);
  process.exit(0);
}

const wasmBytes = fs.readFileSync(path.join(ROOT, "build", "js_vm.wasm"));
const { instance } = await WebAssembly.instantiate(wasmBytes);
const { memory, eval: jsEval } = instance.exports;
const u8 = new Uint8Array(memory.buffer);
const dv = new DataView(memory.buffer);
const enc = new TextEncoder();

const SHIM = `
let __failed = 0;
function Test262Error(m) { this.message = m; }
function assert(cond) { if (!cond) { __failed = 1; } }
assert.throws = function(errCtor, fn) {
  let threw = false;
  try { fn(); } catch (e) { threw = true; }
  if (!threw) { __failed = 1; }
};
assert.notSameValue = function(a, b) {
  if (a === b && (a !== 0 || 1 / a === 1 / b)) { __failed = 1; }
  if (a !== a && b !== b) { __failed = 1; }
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

const TCO_HELPER = "var $MAX_ITERATIONS = 100000;\n";

const PROPERTY_HELPER = `
function verifyProperty(obj, name, desc) {
  var d = Object.getOwnPropertyDescriptor(obj, name);
  if (!d) { __failed = 1; return; }
  if (desc.value !== undefined) { __same(d.value, desc.value); }
  if (desc.writable !== undefined) { __same(d.writable, desc.writable); }
  if (desc.enumerable !== undefined) { __same(d.enumerable, desc.enumerable); }
  if (desc.configurable !== undefined) { __same(d.configurable, desc.configurable); }
}
`;

function walk(dir, out = []) {
  for (const ent of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, ent.name);
    if (ent.isDirectory()) walk(full, out);
    else if (ent.name.endsWith(".js") && !ent.name.includes("_FIXTURE")) out.push(full);
  }
  return out;
}

const files = walk(LANG_DIR).sort();
const tests = files.map((full) => {
  const rel = path.relative(LANG_DIR, full);
  const group = path.dirname(rel);
  const raw = fs.readFileSync(full, "utf8");
  const fmMatch = raw.match(/\/\*---([\s\S]*?)---\*\//);
  const fm = fmMatch ? fmMatch[1] : "";
  const isNeg = /\bnegative:/.test(fm);
  const negPhase = (fm.match(/phase:\s*(\w+)/) || [])[1] || "";
  const isStrict = /flags:.*onlyStrict/.test(fm) && !/flags:.*raw/.test(fm);
  const needsTco = /includes:[\s\S]*?tcoHelper\.js/.test(fm);
  const needsProp = /includes:[\s\S]*?propertyHelper\.js/.test(fm);
  const cleaned = raw
    .replace(/\/\*---[\s\S]*?---\*\//, "")
    .replace(/assert\.sameValue/g, "__same");
  const strictPrefix = isStrict ? "\"use strict\";\n" : "";
  const helpers = (needsTco ? TCO_HELPER : "") + (needsProp ? PROPERTY_HELPER : "");
  const src = isNeg ? `${strictPrefix}${cleaned}` : `${strictPrefix}${SHIM}\n${helpers}${cleaned}\n__failed === 0;`;
  return { rel, group, isNeg, negPhase, src, bytes: enc.encode(src) };
});

const byGroup = new Map();
const getGroup = (g) => {
  if (!byGroup.has(g)) byGroup.set(g, { total: 0, pass: 0, pos: 0, posPass: 0, neg: 0, negPass: 0, qPass: 0 });
  return byGroup.get(g);
};

let total = 0, pass = 0, posTotal = 0, posPass = 0, negTotal = 0, negPass = 0, traps = 0;
const failures = [];

const t0 = performance.now();
for (const t of tests) {
  total++;
  const g = getGroup(t.group);
  g.total++;
  if (t.isNeg) { negTotal++; g.neg++; } else { posTotal++; g.pos++; }

  let ok = false;
  let rc = -99, tag = -1, val = 0;
  if (t.bytes.length < 65000) {
    u8.set(t.bytes, 0x70000);
    try {
      rc = jsEval(0x70000, t.bytes.length);
      tag = dv.getInt32(0xFF00, true);
      val = dv.getFloat64(0xFF08, true);
      if (t.isNeg) {
        ok = rc !== 0;
      } else {
        ok = rc === 0 && tag === 2 && val !== 0;
      }
    } catch {
      traps++;
      rc = -999;
    }
  }
  if (ok) {
    pass++;
    g.pass++;
    if (t.isNeg) { negPass++; g.negPass++; } else { posPass++; g.posPass++; }
  } else {
    failures.push({ rel: t.rel, isNeg: t.isNeg, rc, tag, val });
  }
}
const zMs = performance.now() - t0;

let qPass = 0, qMs = 0;
if (vsQuickJS) {
  const { getQuickJS } = await import("quickjs-emscripten");
  const QuickJS = await getQuickJS();
  const t1 = performance.now();
  for (const t of tests) {
    const g = getGroup(t.group);
    const rt = QuickJS.newRuntime();
    rt.setMaxStackSize(256 * 1024);
    const vm = rt.newContext();
    let ok = false;
    try {
      const res = vm.evalCode(t.src);
      if (t.isNeg) {
        ok = Boolean(res.error);
      } else if (!res.error) {
        ok = vm.dump(res.value) === true;
      }
      if (res.error) res.error.dispose();
      else res.value.dispose();
    } catch {
      ok = false;
    }
    try { vm.dispose(); } catch {}
    try { rt.dispose(); } catch {}
    if (ok) { qPass++; g.qPass++; }
  }
  qMs = performance.now() - t1;
}

console.log(`=== Full Test262/test/language Conformance (${total} tests) ===`);
console.log(`zerolang-js-wasm : ${pass}/${total} (${((pass * 100) / total).toFixed(1)}%) | pos ${posPass}/${posTotal} (${((posPass * 100) / posTotal).toFixed(1)}%) | neg ${negPass}/${negTotal} (${((negPass * 100) / negTotal).toFixed(1)}%) | traps=${traps} | ${zMs.toFixed(1)} ms`);
if (vsQuickJS) {
  console.log(`quickjs-emscripten: ${qPass}/${total} (${((qPass * 100) / total).toFixed(1)}%) | ${qMs.toFixed(1)} ms (${(qMs / zMs).toFixed(1)}x slower)`);
}
console.log("");
for (const [grp, g] of [...byGroup.entries()].sort((a, b) => a[0].localeCompare(b[0]))) {
  const pct = ((g.pass * 100) / g.total).toFixed(1).padStart(5);
  const qCol = vsQuickJS ? ` | qjs ${String(g.qPass).padStart(3)}/${String(g.total).padEnd(3)}` : "";
  console.log(`  ${grp.padEnd(42)} ${String(g.pass).padStart(3)}/${String(g.total).padEnd(3)} (${pct}%)  [pos ${g.posPass}/${g.pos}, neg ${g.negPass}/${g.neg}]${qCol}`);
}
if (showFailures) {
  console.log(`\nRemaining failures (${failures.length}):`);
  for (const f of failures) {
    console.log(`  ${f.isNeg ? "[NEG]" : "[POS]"} ${f.rel} (rc=${f.rc} tag=${f.tag} val=${f.val})`);
  }
}
