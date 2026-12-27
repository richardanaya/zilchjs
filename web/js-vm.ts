/**
 * Zero-copy TypeScript wrapper for zerolang-js-wasm (33.5 KB fuel-bounded JS sandbox).
 * TypedArrays (Float32Array, Uint8Array, Int32Array, Float64Array) returned from eval()
 * are direct views into Wasm linear memory — ready for Three.js BufferAttribute or WebGPU writeBuffer.
 */
export type JSResult =
  | undefined
  | null
  | boolean
  | number
  | string
  | Float32Array
  | Uint8Array
  | Int32Array
  | Float64Array;

export class ZeroJS {
  private memory: WebAssembly.Memory;
  private jsEval: (ptr: number, len: number) => number;
  private gcMark: () => number;
  private u8: Uint8Array;
  private dv: DataView;
  private enc = new TextEncoder();
  private dec = new TextDecoder();

  private constructor(instance: WebAssembly.Instance) {
    const exp = instance.exports as unknown as {
      memory: WebAssembly.Memory;
      eval: (ptr: number, len: number) => number;
      gc_mark: () => number;
    };
    this.memory = exp.memory;
    this.jsEval = exp.eval;
    this.gcMark = exp.gc_mark;
    this.u8 = new Uint8Array(this.memory.buffer);
    this.dv = new DataView(this.memory.buffer);
  }

  static async create(wasmBytes: BufferSource): Promise<ZeroJS> {
    const { instance } = await WebAssembly.instantiate(wasmBytes);
    return new ZeroJS(instance);
  }

  eval(code: string): JSResult {
    const bytes = this.enc.encode(code);
    if (bytes.length > 0x3000) throw new Error("Source exceeds 12 KB input slab");
    this.u8.set(bytes, 0);
    const rc = this.jsEval(0, bytes.length);
    if (rc === -6) throw new Error("Execution fuel limit exceeded (infinite loop guard)");
    if (rc !== 0) throw new Error(`ZeroJS eval error (code ${rc})`);

    const tag = this.dv.getInt32(0xff00, true);
    const val = this.dv.getFloat64(0xff08, true);
    switch (tag) {
      case 0: return undefined;
      case 1: return null;
      case 2: return val !== 0;
      case 3: return val;
      case 4: {
        const id = val | 0;
        const off = this.dv.getUint32(0x10000 + id * 4, true);
        const len = this.dv.getUint32(0x10800 + id * 4, true);
        return this.dec.decode(this.u8.subarray(0x11000 + off, 0x11000 + off + len));
      }
      case 9: {
        // Zero-copy TypedArray view directly into Page 3 (0x20100..)
        const id = val | 0;
        const byteOff = 0x20100 + this.dv.getUint32(0x20000 + id * 4, true);
        const len = this.dv.getUint32(0x20080 + id * 4, true);
        const kind = this.u8[0x200c0 + id];
        if (kind === 0) return new Float32Array(this.memory.buffer, byteOff, len);
        if (kind === 1) return new Uint8Array(this.memory.buffer, byteOff, len);
        if (kind === 2) return new Int32Array(this.memory.buffer, byteOff, len);
        return new Float64Array(this.memory.buffer, byteOff, len);
      }
      default:
        return val;
    }
  }

  gc(): number {
    return this.gcMark();
  }
}
