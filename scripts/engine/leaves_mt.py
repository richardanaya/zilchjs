from .wasm_emit import WasmFunc, I32
from .layout import MT_TLS_BASE, MT_CTRL_BASE, SHM_SAB_BASE

# ============================================================
# Pure ZeroLang Multithreading & Memory-Isolation Leaves
# (zero-store, 100% provable via `zero verify-wasm-leaf` &
# `zero prove` under zerolang-wasm32-leaf-v1)
# ============================================================


def build_leaf_mt_tls_base() -> WasmFunc:
    """leaf_mt_tls_base(tid: i32) -> i32:
    Compute 16 KB-aligned per-thread TLS arena base:
    MT_TLS_BASE + ((tid & 31) << 14) within Pages 8..15 [0x80000, 0xFC000].
    """
    f = WasmFunc([I32], [I32], [])
    f.i32_const(MT_TLS_BASE)
    f.local_get(0).i32_const(31).i32_and().i32_const(14).i32_shl()
    f.i32_add()
    return f


def build_leaf_mt_chunk_end() -> WasmFunc:
    """leaf_mt_chunk_end(start: i32, chunk: i32, total: i32) -> i32:
    Overflow-safe unsigned chunk upper bound:
    if start >=u total: total
    elif chunk <u (total - start): start + chunk
    else: total
    """
    f = WasmFunc([I32, I32, I32], [I32], [])
    f.local_get(0).local_get(2).i32_ge_u().if_(I32)
    f.local_get(2)
    f.else_()
    f.local_get(1).local_get(2).local_get(0).i32_sub().i32_lt_u().if_(I32)
    f.local_get(0).local_get(1).i32_add()
    f.else_()
    f.local_get(2)
    f.end().end()
    return f


def build_leaf_mt_sab_addr() -> WasmFunc:
    """leaf_mt_sab_addr(base_off: i32, idx: i32) -> i32:
    Compute 4-byte aligned, sandboxed SharedArrayBuffer address:
    SHM_SAB_BASE + ((base_off + (idx << 2)) & 0x3FFFC) in [0x120000, 0x15FFFC].
    """
    f = WasmFunc([I32, I32], [I32], [])
    f.i32_const(SHM_SAB_BASE)
    f.local_get(0).local_get(1).i32_const(2).i32_shl().i32_add()
    f.i32_const(0x3FFFC).i32_and()
    f.i32_add()
    return f


def build_leaf_mt_cacheline_addr() -> WasmFunc:
    """leaf_mt_cacheline_addr(slot: i32) -> i32:
    Compute 64-byte cache-line-aligned atomic control slot address:
    MT_CTRL_BASE + ((slot & 15) << 6) in [0x100000, 0x1003C0].
    """
    f = WasmFunc([I32], [I32], [])
    f.i32_const(MT_CTRL_BASE)
    f.local_get(0).i32_const(15).i32_and().i32_const(6).i32_shl()
    f.i32_add()
    return f
