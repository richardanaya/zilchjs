#!/usr/bin/env python3
"""
Builds build/js_mt_worker.wasm: a shared-memory Wasm32 module demonstrating
lock-free atomic work-stealing (i32.atomic.rmw.add) and concurrent bitset
marking (i32.atomic.rmw.or), verifiable with `zero test --threads 1,2,4`.
"""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def uleb(v: int) -> bytes:
    out = bytearray()
    while True:
        b = v & 0x7F
        v >>= 7
        out.append(b | 0x80 if v else b)
        if not v:
            break
    return bytes(out)

def sleb(v: int) -> bytes:
    out = bytearray()
    while True:
        b = v & 0x7F
        v >>= 7
        if (v == 0 and (b & 0x40) == 0) or (v == -1 and (b & 0x40) != 0):
            out.append(b)
            break
        out.append(b | 0x80)
    return bytes(out)

def section(sec_id: int, payload: bytes) -> bytes:
    return bytes([sec_id]) + uleb(len(payload)) + payload

# Shared memory layout:
# 0x0000: next_job (atomic i32)
# 0x0008: done_count (atomic i32)
# 0x0100: results[16] (i32[16] = 64 bytes)
# 0x0200: GC_MARK_BITSET (atomic u32 bitset)

def build_fib_body() -> bytes:
    # func 0: fib(n: i32) -> i32
    c = bytearray()
    c.extend(b"\x00")  # 0 locals
    # if n <= 1 return n
    c.extend(b"\x20\x00\x41\x01\x4C\x04\x40\x20\x00\x0F\x0B")
    # return fib(n-1) + fib(n-2)
    c.extend(b"\x20\x00\x41\x01\x6B\x10\x00")
    c.extend(b"\x20\x00\x41\x02\x6B\x10\x00\x6A\x0B")
    return bytes(c)

def build_run_batch_body() -> bytes:
    # func 1: run_batch() -> ()
    # locals: 0=j (i32), 1=val (i32)
    c = bytearray()
    c.extend(b"\x01\x02\x7F")  # 2 x i32
    c.extend(b"\x02\x40\x03\x40")  # block; loop
    # j = i32.atomic.rmw.add(addr=0, 1)  -> 0xFE 0x1E align=2 off=0
    c.extend(b"\x41\x00\x41\x01\xFE\x1E\x02\x00\x22\x00")
    # if j >= 16: br 1 (break)
    c.extend(b"\x41\x10\x4E\x0D\x01")
    # val = fib(10 + (j & 7))
    c.extend(b"\x20\x00\x41\x07\x71\x41\x0A\x6A\x10\x00\x21\x01")
    # results[j] = val  at 0x100 + j*4
    c.extend(b"\x41" + sleb(0x100) + b"\x20\x00\x41\x02\x74\x6A\x20\x01\x36\x02\x00")
    # Concurrent GC bitset mark: i32.atomic.rmw.or(0x200, 1 << j) -> 0xFE 0x33 align=2 off=0
    c.extend(b"\x41" + sleb(0x200) + b"\x41\x01\x20\x00\x74\xFE\x33\x02\x00\x1A")
    # done_count++ via i32.atomic.rmw.add(0x08, 1)
    c.extend(b"\x41\x08\x41\x01\xFE\x1E\x02\x00\x1A")
    c.extend(b"\x0C\x00\x0B\x0B\x0B")  # br 0; end loop; end block; end func
    return bytes(c)

def main():
    # Types: 0: (i32)->i32, 1: ()->()
    type_sec = b"\x02\x60\x01\x7F\x01\x7F\x60\x00\x00"
    # Import section: env.memory (shared, min=1, max=1)
    imp_sec  = b"\x01\x03env\x06memory\x02\x03\x01\x01"
    func_sec = b"\x02\x00\x01"
    # Exports: run_batch
    exp_sec  = b"\x01\x09run_batch\x00\x01"

    b0 = build_fib_body()
    b1 = build_run_batch_body()
    code_sec = b"\x02" + uleb(len(b0)) + b0 + uleb(len(b1)) + b1

    wasm = (
        b"\x00asm\x01\x00\x00\x00"
        + section(1, type_sec)
        + section(2, imp_sec)
        + section(3, func_sec)
        + section(7, exp_sec)
        + section(10, code_sec)
    )

    out_path = os.path.join(ROOT, "build", "js_mt_worker.wasm")
    with open(out_path, "wb") as f:
        f.write(wasm)
    print(f"Built {out_path} ({len(wasm)} bytes)")

if __name__ == "__main__":
    main()
