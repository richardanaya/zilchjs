#!/usr/bin/env node
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { getQuickJS } from "quickjs-emscripten";

const ROOT = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const wasmBytes = fs.readFileSync(path.join(ROOT, "build", "js_vm.wasm"));
const { instance } = await WebAssembly.instantiate(wasmBytes);
const { memory, eval: jsEval } = instance.exports;
const u8 = new Uint8Array(memory.buffer);
const dv = new DataView(memory.buffer);
const enc = new TextEncoder();

const QuickJS = await getQuickJS();
const qjsVm = QuickJS.newContext();

function runZero(src) {
  const b = enc.encode(src);
  u8.set(b, 0);
  const t0 = performance.now();
  const rc = jsEval(0, b.length);
  const dt = performance.now() - t0;
  if (rc !== 0) throw new Error(`zerolang eval error ${rc}`);
  return { val: dv.getFloat64(0xFF08, true), dt };
}

function runQjs(src) {
  const vm = QuickJS.newContext();
  const t0 = performance.now();
  const res = vm.evalCode(src);
  const dt = performance.now() - t0;
  if (res.error) {
    const err = vm.dump(res.error);
    res.error.dispose();
    vm.dispose();
    throw new Error(`quickjs error: ${JSON.stringify(err)}`);
  }
  const val = vm.dump(res.value);
  res.value.dispose();
  vm.dispose();
  return { val, dt };
}

const BENCHMARKS = [
  {
    name: "fib(25)",
    src: "function fib(n) { if (n <= 1) { return n; } return fib(n - 1) + fib(n - 2); } fib(25);",
  },
  {
    name: "1M for-loop",
    src: "let s = 0; for (let i = 0; i < 1000000; i = i + 1) { s = s + i; } s;",
  },
  {
    name: "100k arr loop",
    src: "let a = [1, 2, 3, 4, 5]; let s = 0; for (let i = 0; i < 100000; i = i + 1) { s = s + a[i % 5]; } s;",
  },
  {
    name: "100k obj loop",
    src: "let p = { x: 3, y: 7 }; let s = 0; for (let i = 0; i < 100000; i = i + 1) { s = s + p.x + p.y; } s;",
  },
];

// Warmup both engines
runZero("function fib(n) { if (n <= 1) { return n; } return fib(n - 1) + fib(n - 2); } fib(15);");
runQjs("function fib(n) { if (n <= 1) { return n; } return fib(n - 1) + fib(n - 2); } fib(15);");

console.log(`Binary size: zerolang-js-wasm = ${wasmBytes.length} bytes\n`);
for (const b of BENCHMARKS) {
  const z = runZero(b.src);
  const q = runQjs(b.src);
  if (z.val !== q.val) {
    throw new Error(`Mismatch on ${b.name}: zero=${z.val} vs qjs=${q.val}`);
  }
  const speedup = (q.dt / z.dt).toFixed(2);
  console.log(
    `${b.name.padEnd(15)} | zerolang: ${z.dt.toFixed(2).padStart(7)} ms | quickjs-wasm: ${q.dt.toFixed(2).padStart(7)} ms | ${speedup}x faster (val=${z.val})`
  );
}

qjsVm.dispose();
