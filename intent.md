# Intent: zerolang-js-wasm (Phase 1a)

## Purpose
Provide a statically verifiable, Data-Oriented Design (DOD) JavaScript expression engine compiled to `wasm32-core` bytecode, forming Phase 1a of a QuickJS-compliant JavaScript engine.

## Linear Memory Layout (Per-Isolate 64 KB Context Slice)
All offsets are relative to `ctx_base` (0 for single-threaded / isolate 0; `tid * 65536` for multi-threaded shared-memory isolates):

| Offset Range     | Size   | Purpose (SoA)                                        |
|------------------|--------|------------------------------------------------------|
| `0x0000..0x3FFF` | 16 KB  | UTF-8 JS source input buffer                         |
| `0x4000..0x4FFF` | 4 KB   | `tok_kind: u8[4096]` (token kind tags)               |
| `0x5000..0x6FFF` | 8 KB   | `tok_off: u32[2048]` (source byte offset per token)  |
| `0x7000..0x8FFF` | 8 KB   | `tok_num: f64[1024]` (parsed f64 literal pool)       |
| `0x9000..0xAFFF` | 8 KB   | `bytecode: u8[8192]` (dense VM bytecode stream)      |
| `0xB000..0xCFFF` | 8 KB   | `const_pool: f64[1024]` (f64 constants)              |
| `0xD000..0xD7FF` | 2 KB   | `tag_stack: u8[2048]` (split SoA value tags)         |
| `0xD800..0xF7FF` | 8 KB   | `val_stack: f64[1024]` (split SoA value payloads)    |
| `0xF800..0xFEFF` | 1.75KB | Scratch / parser state (`cur_tok`, `tok_count`, `bc_len`, `const_count`) |
| `0xFF00..0xFFFF` | 256 B  | Result slot: `0xFF00` = `tag: i32`, `0xFF08` = `val: f64` |

## Value Tags (`u8`)
- `0`: `undefined`
- `1`: `null`
- `2`: `boolean` (`0.0` = `false`, `1.0` = `true`)
- `3`: `number` (IEEE-754 `f64`)

## Exported ABI
- `eval(src_ptr: i32, src_len: i32) -> i32`
  - Evaluates JS expression at `src_ptr..src_ptr+src_len` in isolate 0 (`ctx_base = 0`).
  - Returns `0` on success (result in `0xFF00` tag, `0xFF08` f64 payload), negative error code on failure (`-1` lex error, `-2` syntax error, `-3` stack/capacity overflow, `-4` runtime error).
- `lex(src_ptr: i32, src_len: i32) -> i32`
  - Lexes source into the SoA token arrays; returns token count (`>= 0`) or `-1` on error.

## Bounds & Safety
- No `memory.grow`, no syscalls, no heap pointer chasing.
- All buffer writes are bounds-checked against fixed slab capacities.
- Deterministic across 1..N threads when each thread uses a disjoint `ctx_base`.

## Out of Scope (Deferred to Phase 1b+)
- Statements (`let`, `if`, `while`, `for`, `function`) — Phase 1b
- Objects, arrays, closures, GC — Phase 2
- Exceptions (`try`/`catch`), `==` coercion, built-ins — Phase 3
- ES6+ (`class`, `Proxy`, `Symbol`, `async`/`await`, RegExp) — Phase 4–5
