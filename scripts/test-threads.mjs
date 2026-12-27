#!/usr/bin/env node
/**
 * Multi-threaded isolate determinism & scaling benchmark.
 * Runs a batch of JS programs across 1, 2, and 4 Worker threads (each with its own
 * zero-copy Wasm isolate) and verifies bit-for-bit identical f64 outputs.
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { Worker, isMainThread, parentPort, workerData } from "node:worker_threads";

const ROOT = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const WASM_PATH = path.join(ROOT, "build", "js_vm.wasm");

if (!isMainThread) {
  const { wasmBytes, jobs } = workerData;
  const { instance } = await WebAssembly.instantiate(wasmBytes);
  const { memory, eval: jsEval } = instance.exports;
  const u8 = new Uint8Array(memory.buffer);
  const dv = new DataView(memory.buffer);
  const enc = new TextEncoder();

  const out = new Float64Array(jobs.length);
  for (let i = 0; i < jobs.length; i++) {
    const b = enc.encode(jobs[i]);
    u8.set(b, 0);
    const rc = jsEval(0, b.length);
    if (rc !== 0) throw new Error(`eval failed (${rc}) on job ${i}`);
    out[i] = dv.getFloat64(0xFF08, true);
  }
  parentPort.postMessage(out);
  process.exit(0);
}

const wasmBytes = fs.readFileSync(WASM_PATH);
const N_JOBS = 16;
const jobs = Array.from({ length: N_JOBS }, (_, idx) => {
  const n = 20 + (idx % 4);
  return `function fib(n) { if (n <= 1) { return n; } return fib(n - 1) + fib(n - 2); } fib(${n});`;
});

async function runWithThreads(numThreads) {
  const t0 = performance.now();
  const chunkSize = Math.ceil(jobs.length / numThreads);
  const promises = [];
  for (let t = 0; t < numThreads; t++) {
    const slice = jobs.slice(t * chunkSize, (t + 1) * chunkSize);
    if (slice.length === 0) continue;
    promises.push(new Promise((resolve, reject) => {
      const w = new Worker(fileURLToPath(import.meta.url), {
        workerData: { wasmBytes, jobs: slice },
      });
      w.on("message", resolve);
      w.on("error", reject);
    }));
  }
  const chunks = await Promise.all(promises);
  const dt = performance.now() - t0;
  const combined = new Float64Array(jobs.length);
  let off = 0;
  for (const c of chunks) {
    combined.set(c, off);
    off += c.length;
  }
  return { dt, combined };
}

let baseline = null;
for (const threads of [1, 2, 4]) {
  const { dt, combined } = await runWithThreads(threads);
  if (!baseline) {
    baseline = combined;
  } else {
    for (let i = 0; i < baseline.length; i++) {
      if (!Object.is(baseline[i], combined[i])) {
        console.error(`Determinism mismatch at thread=${threads}, job=${i}: ${combined[i]} !== ${baseline[i]}`);
        process.exit(1);
      }
    }
  }
  console.log(`threads=${threads}: ${N_JOBS} fib(20..23) jobs in ${dt.toFixed(2)} ms (deterministic: OK)`);
}
