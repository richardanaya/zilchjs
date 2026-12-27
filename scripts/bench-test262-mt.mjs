#!/usr/bin/env node
/**
 * Multi-threaded Test262 benchmark for zerolang-js-wasm.
 * Runs all 668 cloned tc39/test262 tests in parallel across 4 Worker threads
 * (each owning an isolated zerolang-js-wasm instance) via an atomic
 * SharedArrayBuffer work queue, and compares wall-clock time and speedup
 * against single-threaded execution.
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { Worker, isMainThread, parentPort, workerData } from "node:worker_threads";

const ROOT = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const WASM_PATH = path.join(ROOT, "build", "js_vm.wasm");
const TEST262_DIR = process.env.TEST262_DIR || path.join(ROOT, "test262");
const NUM_WORKERS = 4;

if (!isMainThread) {
  const { wasmBytes, payloadSab, offsets, lengths, ctrlSab, totalTests } = workerData;
  const wasmMod = new WebAssembly.Module(wasmBytes);
  let instance = new WebAssembly.Instance(wasmMod);
  let { memory, eval: jsEval } = instance.exports;
  let u8 = new Uint8Array(memory.buffer);
  let dv = new DataView(memory.buffer);
  const payload = new Uint8Array(payloadSab);
  const nextIdx = new Int32Array(ctrlSab, 0, 1);

  const runBatch = () => {
    let pass = 0;
    let traps = 0;
    while (true) {
      const i = Atomics.add(nextIdx, 0, 1);
      if (i >= totalTests) break;
      const len = lengths[i];
      if (len >= 12000) continue;
      const off = offsets[i];
      u8.set(payload.subarray(off, off + len), 0);
      try {
        const rc = jsEval(0, len);
        const tag = dv.getInt32(0xFF00, true);
        const val = dv.getFloat64(0xFF08, true);
        if (rc === 0 && tag === 2 && val !== 0) {
          pass++;
        }
      } catch {
        traps++;
        instance = new WebAssembly.Instance(wasmMod);
        ({ memory, eval: jsEval } = instance.exports);
        u8 = new Uint8Array(memory.buffer);
        dv = new DataView(memory.buffer);
      }
    }
    return { pass, traps };
  };

  parentPort.on("message", (msg) => {
    if (msg === "run") {
      parentPort.postMessage(runBatch());
    } else if (msg === "exit") {
      process.exit(0);
    }
  });

  parentPort.postMessage("ready");
} else {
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

  const enc = new TextEncoder();
  const encodedTests = [];
  let totalBytes = 0;

  for (const rel of DIRS) {
    const dir = path.join(TEST262_DIR, rel);
    if (!fs.existsSync(dir)) continue;
    for (const file of fs.readdirSync(dir)) {
      if (!file.endsWith(".js") || file.includes("_FIXTURE")) continue;
      const raw = fs.readFileSync(path.join(dir, file), "utf8");
      const cleaned = raw
        .replace(/\/\*---[\s\S]*?---\*\//, "")
        .replace(/throw\s+new\s+Test262Error\([\s\S]*?\);/g, "throw 1;")
        .replace(/assert\.sameValue/g, "__same");
      const src = SHIM + "\n" + cleaned + "\n__failed === 0;";
      const bytes = enc.encode(src);
      encodedTests.push(bytes);
      totalBytes += bytes.length;
    }
  }

  const totalTests = encodedTests.length;
  const wasmBytes = fs.readFileSync(WASM_PATH);

  // Pack all test payloads into a SharedArrayBuffer for zero-copy worker access
  const payloadSab = new SharedArrayBuffer(totalBytes);
  const payloadView = new Uint8Array(payloadSab);
  const offsets = new Int32Array(new SharedArrayBuffer(totalTests * 4));
  const lengths = new Int32Array(new SharedArrayBuffer(totalTests * 4));
  let cursor = 0;
  for (let i = 0; i < totalTests; i++) {
    const b = encodedTests[i];
    payloadView.set(b, cursor);
    offsets[i] = cursor;
    lengths[i] = b.length;
    cursor += b.length;
  }

  const ctrlSab = new SharedArrayBuffer(4);
  const nextIdx = new Int32Array(ctrlSab, 0, 1);

  // 1. Single-threaded baseline
  const stMod = new WebAssembly.Module(wasmBytes);
  let stInstance = new WebAssembly.Instance(stMod);
  let { memory: stMemory, eval: stEval } = stInstance.exports;
  let stU8 = new Uint8Array(stMemory.buffer);
  let stDv = new DataView(stMemory.buffer);

  function runSingleThreaded() {
    let pass = 0;
    let traps = 0;
    const t0 = performance.now();
    for (let i = 0; i < totalTests; i++) {
      const b = encodedTests[i];
      if (b.length >= 12000) continue;
      stU8.set(b, 0);
      try {
        const rc = stEval(0, b.length);
        const tag = stDv.getInt32(0xFF00, true);
        const val = stDv.getFloat64(0xFF08, true);
        if (rc === 0 && tag === 2 && val !== 0) {
          pass++;
        }
      } catch {
        traps++;
        stInstance = new WebAssembly.Instance(stMod);
        ({ memory: stMemory, eval: stEval } = stInstance.exports);
        stU8 = new Uint8Array(stMemory.buffer);
        stDv = new DataView(stMemory.buffer);
      }
    }
    const ms = performance.now() - t0;
    return { pass, traps, ms };
  }

  // 2. Spawn 4 workers with isolated zerolang-js-wasm instances
  const workers = [];
  for (let w = 0; w < NUM_WORKERS; w++) {
    const worker = new Worker(fileURLToPath(import.meta.url), {
      workerData: {
        wasmBytes,
        payloadSab,
        offsets,
        lengths,
        ctrlSab,
        totalTests,
      },
    });
    workers.push(worker);
  }

  await Promise.all(
    workers.map(
      (worker) =>
        new Promise((resolve, reject) => {
          worker.once("message", (msg) => {
            if (msg === "ready") resolve();
            else reject(new Error(`Unexpected worker startup message: ${msg}`));
          });
          worker.once("error", reject);
        })
    )
  );

  async function runMultiThreaded() {
    Atomics.store(nextIdx, 0, 0);
    const t0 = performance.now();
    const results = await Promise.all(
      workers.map(
        (worker) =>
          new Promise((resolve, reject) => {
            worker.once("message", resolve);
            worker.once("error", reject);
            worker.postMessage("run");
          })
      )
    );
    const ms = performance.now() - t0;
    let pass = 0;
    let traps = 0;
    for (const r of results) {
      pass += r.pass;
      traps += r.traps;
    }
    return { pass, traps, ms };
  }

  const st = runSingleThreaded();
  const mt = await runMultiThreaded();

  for (const worker of workers) {
    worker.postMessage("exit");
  }

  if (st.pass !== mt.pass || st.traps !== mt.traps) {
    console.error(
      `Result mismatch: single-threaded (${st.pass} pass, ${st.traps} traps) vs multi-threaded (${mt.pass} pass, ${mt.traps} traps)`
    );
    process.exit(1);
  }

  const pct = ((mt.pass / totalTests) * 100).toFixed(1);
  const speedup = st.ms / mt.ms;

  console.log(`Test262 suite (${totalTests} tests) on zerolang-js-wasm:`);
  console.log(
    `  Single-threaded (1 instance)  : ${st.pass}/${totalTests} passed (${pct}%), traps=${st.traps}, wall-clock=${st.ms.toFixed(2)} ms`
  );
  console.log(
    `  Multi-threaded  (${NUM_WORKERS} workers)   : ${mt.pass}/${totalTests} passed (${pct}%), traps=${mt.traps}, wall-clock=${mt.ms.toFixed(2)} ms`
  );
  console.log(`  Speedup (${NUM_WORKERS} workers vs 1 thread): ${speedup.toFixed(2)}x`);
}
