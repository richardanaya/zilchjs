#!/usr/bin/env node
/**
 * 4-worker parallel unit-test runner for zerolang-js-wasm.
 * Runs all tests/public.json cases across 4 Worker threads via an atomic
 * SharedArrayBuffer work queue and compares wall-clock time vs single-threaded.
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { Worker, isMainThread, workerData, parentPort } from "node:worker_threads";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.dirname(__dirname);

function makeRunner(wasmBytes) {
  const mod = new WebAssembly.Module(wasmBytes);
  const inst = new WebAssembly.Instance(mod);
  const { eval: jsEval, memory } = inst.exports;
  const enc = new TextEncoder();
  const dec = new TextDecoder();

  return function evalCase(expr) {
    let mem = new Uint8Array(memory.buffer);
    let dv = new DataView(memory.buffer);
    const bytes = enc.encode(expr);
    mem.set(bytes, 0x0000);
    const rc = jsEval(0, bytes.length);
    mem = new Uint8Array(memory.buffer);
    dv = new DataView(memory.buffer);
    if (rc !== 0) return { err: rc };
    const tag = dv.getInt32(0xFF00, true);
    const val = dv.getFloat64(0xFF08, true);
    if (tag === 0) return { v: undefined };
    if (tag === 1) return { v: null };
    if (tag === 2) return { v: val !== 0 };
    if (tag === 3) return { v: val };
    if (tag === 4) {
      const sid = Math.trunc(val);
      const off = dv.getUint32(0x10000 + sid * 4, true);
      const len = dv.getUint32(0x10800 + sid * 4, true);
      return { v: dec.decode(mem.subarray(0x11000 + off, 0x11000 + off + len)) };
    }
    return { v: val };
  };
}

function matches(got, expect) {
  if (got.err !== undefined) return false;
  const exp = expect === "__undefined__" ? undefined : expect;
  if (typeof exp === "number" && Number.isNaN(exp)) return Number.isNaN(got.v);
  return Object.is(got.v, exp);
}

if (!isMainThread) {
  const { wasmBytes, cases, queueBuf } = workerData;
  const q = new Int32Array(queueBuf);
  const run = makeRunner(wasmBytes);
  let pass = 0;
  let fail = 0;
  while (true) {
    const idx = Atomics.add(q, 0, 1);
    if (idx >= cases.length) break;
    const c = cases[idx];
    if (matches(run(c.expr), c.expect)) pass++;
    else fail++;
  }
  parentPort.postMessage({ pass, fail });
} else {
  const wasmBytes = fs.readFileSync(path.join(ROOT, "build", "js_vm.wasm"));
  const { cases } = JSON.parse(fs.readFileSync(path.join(ROOT, "tests", "public.json"), "utf8"));
  const NUM_WORKERS = 4;
  const queueBuf = new SharedArrayBuffer(4);
  const t0 = performance.now();
  const workers = [];
  for (let i = 0; i < NUM_WORKERS; i++) {
    workers.push(
      new Promise((resolve, reject) => {
        const w = new Worker(fileURLToPath(import.meta.url), {
          workerData: { wasmBytes, cases, queueBuf },
        });
        w.on("message", resolve);
        w.on("error", reject);
      })
    );
  }
  const results = await Promise.all(workers);
  const dt = performance.now() - t0;
  const pass = results.reduce((s, r) => s + r.pass, 0);
  const fail = results.reduce((s, r) => s + r.fail, 0);
  console.log(`Parallel unit suite (${NUM_WORKERS} workers): ${pass}/${cases.length} passed, ${fail} failed in ${dt.toFixed(2)} ms`);
  if (fail > 0) process.exit(1);
}
