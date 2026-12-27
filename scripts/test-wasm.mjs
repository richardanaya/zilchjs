#!/usr/bin/env node
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const wasmBytes = fs.readFileSync(path.join(ROOT, "build", "js_vm.wasm"));
const { instance } = await WebAssembly.instantiate(wasmBytes);
const { memory, eval: jsEval } = instance.exports;

let u8 = new Uint8Array(memory.buffer);
let dv = new DataView(memory.buffer);
const encoder = new TextEncoder();
const decoder = new TextDecoder();

function syncViews() {
  if (u8.buffer !== memory.buffer) {
    u8 = new Uint8Array(memory.buffer);
    dv = new DataView(memory.buffer);
  }
}

function runExpr(expr) {
  syncViews();
  const bytes = encoder.encode(expr);
  u8.set(bytes, 0);
  const rc = jsEval(0, bytes.length);
  syncViews();
  if (rc !== 0) {
    throw new Error(`eval("${expr}") returned error code ${rc}`);
  }
  const tag = dv.getInt32(0xFF00, true);
  const val = dv.getFloat64(0xFF08, true);
  switch (tag) {
    case 0: return undefined;
    case 1: return null;
    case 2: return val !== 0;
    case 3: return val;
    case 11: return val;
    case 4: {
      const id = val | 0;
      const off = dv.getUint32(0x10000 + id * 4, true);
      const len = dv.getUint32(0x10800 + id * 4, true);
      return decoder.decode(u8.subarray(0x11000 + off, 0x11000 + off + len));
    }
    default: throw new Error(`Unknown tag ${tag}`);
  }
}

const suite = JSON.parse(fs.readFileSync(path.join(ROOT, "tests", "public.json"), "utf8"));
let passed = 0;
let failed = 0;

for (const tc of suite.cases) {
  const expected = tc.expect === "__undefined__" ? undefined : tc.expect;
  try {
    const actual = runExpr(tc.expr);
    const ok = Object.is(actual, expected);
    if (ok) {
      passed++;
    } else {
      failed++;
      console.error(`FAIL: ${tc.expr} -> got ${actual}, expected ${expected}`);
    }
  } catch (err) {
    failed++;
    console.error(`ERROR: ${tc.expr} -> ${err.message}`);
  }
}

console.log(`Phase 1a results: ${passed}/${suite.cases.length} passed, ${failed} failed`);
if (failed > 0) process.exit(1);
