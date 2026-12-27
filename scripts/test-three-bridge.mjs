#!/usr/bin/env node
/**
 * End-to-end zero-copy Three.js / WebGPU vertex buffer bridge test.
 * Runs a procedural mesh generator inside build/js_vm.wasm and reads the
 * Float32Array directly from Wasm linear memory with zero copying.
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const wasmBytes = fs.readFileSync(path.join(ROOT, "build", "js_vm.wasm"));
const { instance } = await WebAssembly.instantiate(wasmBytes);
const { memory, eval: jsEval } = instance.exports;
const u8 = new Uint8Array(memory.buffer);
const dv = new DataView(memory.buffer);
const enc = new TextEncoder();

const script = `
class Vec3 {
  constructor(x, y, z) { this.x = x; this.y = y; this.z = z; }
  len() { return Math.sqrt(this.x * this.x + this.y * this.y + this.z * this.z); }
}
let verts = new Float32Array(9);
let p0 = new Vec3(0, 1, 0);
let p1 = new Vec3(-1, -1, 0);
let p2 = new Vec3(1, -1, 0);
verts[0] = p0.x; verts[1] = p0.y; verts[2] = p0.z;
verts[3] = p1.x; verts[4] = p1.y; verts[5] = p1.z;
verts[6] = p2.x; verts[7] = p2.y; verts[8] = p2.z;
verts;
`;

const bytes = enc.encode(script);
u8.set(bytes, 0);
const t0 = performance.now();
const rc = jsEval(0, bytes.length);
const dt = performance.now() - t0;
if (rc !== 0) throw new Error(`eval failed: ${rc}`);

const tag = dv.getInt32(0xff00, true);
const id = dv.getFloat64(0xff08, true) | 0;
const byteOff = 0x20100 + dv.getUint32(0x20000 + id * 4, true);
const len = dv.getUint32(0x20080 + id * 4, true);
const verts = new Float32Array(memory.buffer, byteOff, len);

console.log(`Zero-copy Float32Array (tag=${tag}, len=${len}, ${dt.toFixed(3)} ms):`, Array.from(verts));
if (tag !== 9 || len !== 9 || verts[1] !== 1 || verts[3] !== -1 || verts[6] !== 1) {
  throw new Error("Vertex buffer mismatch!");
}
console.log("Three.js / WebGPU zero-copy bridge: OK");
