"""
Standalone JS Atomics stdlib helpers on Int32Array (TAG_F32ARR).

Memory layout (from layout.py):
- F32_OFF_BASE  (u32[32]): byte offset into F32_DATA_BASE (holds SHM_SAB_OFFSET + off for SharedArrayBuffer views)
- F32_DATA_BASE:           raw byte slab
"""

from .wasm_emit import WasmFunc, I32, I64, F64
from .layout import F32_OFF_BASE, F32_DATA_BASE


def build_stdlib_atomics_op(atomic: bool = False) -> WasmFunc:
    """
    stdlib_atomics_op(ta_id: i32, idx: i32, val: i32, op_kind: i32) -> i32

    Computes addr = F32_DATA_BASE + F32_OFF_BASE[ta_id] + (idx << 2) and performs:
      0: Atomics.load(ta, idx)             -> old
      1: Atomics.store(ta, idx, val)       -> val
      2: Atomics.add(ta, idx, val)         -> old
      3: Atomics.sub(ta, idx, val)         -> old
      4: Atomics.and(ta, idx, val)         -> old
      5: Atomics.or(ta, idx, val)          -> old
      6: Atomics.xor(ta, idx, val)         -> old
      7: Atomics.exchange(ta, idx, val)    -> old
    """
    TA_ID, IDX, VAL, OP_KIND = 0, 1, 2, 3
    ADDR, OLD = 4, 5
    f = WasmFunc([I32, I32, I32, I32], [I32], [(2, I32)])

    # addr = (F32_DATA_BASE + F32_OFF_BASE[ta_id] + (idx << 2)) & ~3
    f.i32_const(F32_OFF_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(F32_DATA_BASE).i32_add()
    f.local_get(IDX).i32_const(2).i32_shl().i32_add()
    f.i32_const(-4).i32_and().local_set(ADDR)

    # 0: load
    f.local_get(OP_KIND).i32_eqz().if_()
    f.local_get(ADDR)
    if atomic:
        f.code.extend((0xFE, 0x10, 0x02, 0x00))  # i32.atomic.load align=2 offset=0
    else:
        f.i32_load()
    f.ret()
    f.end()

    # 1: store -> returns val
    f.local_get(OP_KIND).i32_const(1).i32_eq().if_()
    f.local_get(ADDR).local_get(VAL)
    if atomic:
        f.code.extend((0xFE, 0x17, 0x02, 0x00))  # i32.atomic.store align=2 offset=0
    else:
        f.i32_store()
    f.local_get(VAL).ret()
    f.end()

    # 2: add -> returns old
    f.local_get(OP_KIND).i32_const(2).i32_eq().if_()
    if atomic:
        f.local_get(ADDR).local_get(VAL)
        f.code.extend((0xFE, 0x1E, 0x02, 0x00))  # i32.atomic.rmw.add align=2 offset=0
        f.ret()
    else:
        f.local_get(ADDR).i32_load().local_set(OLD)
        f.local_get(ADDR).local_get(OLD).local_get(VAL).i32_add().i32_store()
        f.local_get(OLD).ret()
    f.end()

    # 3: sub -> returns old
    f.local_get(OP_KIND).i32_const(3).i32_eq().if_()
    if atomic:
        f.local_get(ADDR).local_get(VAL)
        f.code.extend((0xFE, 0x25, 0x02, 0x00))  # i32.atomic.rmw.sub align=2 offset=0
        f.ret()
    else:
        f.local_get(ADDR).i32_load().local_set(OLD)
        f.local_get(ADDR).local_get(OLD).local_get(VAL).i32_sub().i32_store()
        f.local_get(OLD).ret()
    f.end()

    # 4: and -> returns old
    f.local_get(OP_KIND).i32_const(4).i32_eq().if_()
    if atomic:
        f.local_get(ADDR).local_get(VAL)
        f.code.extend((0xFE, 0x2C, 0x02, 0x00))  # i32.atomic.rmw.and align=2 offset=0
        f.ret()
    else:
        f.local_get(ADDR).i32_load().local_set(OLD)
        f.local_get(ADDR).local_get(OLD).local_get(VAL).i32_and().i32_store()
        f.local_get(OLD).ret()
    f.end()

    # 5: or -> returns old
    f.local_get(OP_KIND).i32_const(5).i32_eq().if_()
    if atomic:
        f.local_get(ADDR).local_get(VAL)
        f.code.extend((0xFE, 0x33, 0x02, 0x00))  # i32.atomic.rmw.or align=2 offset=0
        f.ret()
    else:
        f.local_get(ADDR).i32_load().local_set(OLD)
        f.local_get(ADDR).local_get(OLD).local_get(VAL).i32_or().i32_store()
        f.local_get(OLD).ret()
    f.end()

    # 6: xor -> returns old
    f.local_get(OP_KIND).i32_const(6).i32_eq().if_()
    if atomic:
        f.local_get(ADDR).local_get(VAL)
        f.code.extend((0xFE, 0x3A, 0x02, 0x00))  # i32.atomic.rmw.xor align=2 offset=0
        f.ret()
    else:
        f.local_get(ADDR).i32_load().local_set(OLD)
        f.local_get(ADDR).local_get(OLD).local_get(VAL).i32_xor().i32_store()
        f.local_get(OLD).ret()
    f.end()

    # 7: exchange -> returns old
    f.local_get(OP_KIND).i32_const(7).i32_eq().if_()
    if atomic:
        f.local_get(ADDR).local_get(VAL)
        f.code.extend((0xFE, 0x41, 0x02, 0x00))  # i32.atomic.rmw.xchg align=2 offset=0
        f.ret()
    else:
        f.local_get(ADDR).i32_load().local_set(OLD)
        f.local_get(ADDR).local_get(VAL).i32_store()
        f.local_get(OLD).ret()
    f.end()

    f.i32_const(0)
    return f


def build_stdlib_atomics_cmpxchg(atomic: bool = False) -> WasmFunc:
    """
    stdlib_atomics_cmpxchg(ta_id: i32, idx: i32, expected: i32, replacement: i32) -> i32

    Atomics.compareExchange(ta, idx, expected, replacement): returns old value.
    """
    TA_ID, IDX, EXPECTED, REPLACEMENT = 0, 1, 2, 3
    ADDR, OLD = 4, 5
    f = WasmFunc([I32, I32, I32, I32], [I32], [(2, I32)])

    # addr = (F32_DATA_BASE + F32_OFF_BASE[ta_id] + (idx << 2)) & ~3
    f.i32_const(F32_OFF_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(F32_DATA_BASE).i32_add()
    f.local_get(IDX).i32_const(2).i32_shl().i32_add()
    f.i32_const(-4).i32_and().local_set(ADDR)

    if atomic:
        f.local_get(ADDR).local_get(EXPECTED).local_get(REPLACEMENT)
        f.code.extend((0xFE, 0x48, 0x02, 0x00))  # i32.atomic.rmw.cmpxchg align=2 offset=0
    else:
        f.local_get(ADDR).i32_load().local_tee(OLD)
        f.local_get(EXPECTED).i32_eq().if_()
        f.local_get(ADDR).local_get(REPLACEMENT).i32_store()
        f.end()
        f.local_get(OLD)

    return f


def build_stdlib_atomics_wait(atomic: bool = False) -> WasmFunc:
    """
    stdlib_atomics_wait(ta_id: i32, idx: i32, expected: i32, timeout_ms: f64) -> i32

    Hardware WASM futex wait (memory.atomic.wait32) when atomic=True.
    Return codes match WASM memory.atomic.wait32 / JS Atomics.wait:
      0 -> "ok"        (woken by notify)
      1 -> "not-equal" (value at addr != expected)
      2 -> "timed-out"
    """
    TA_ID, IDX, EXPECTED, TIMEOUT_MS = 0, 1, 2, 3
    ADDR, TIMEOUT_NS = 4, 5
    f = WasmFunc([I32, I32, I32, F64], [I32], [(1, I32), (1, I64)])

    # addr = (F32_DATA_BASE + F32_OFF_BASE[ta_id] + (idx << 2)) & ~3
    f.i32_const(F32_OFF_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(F32_DATA_BASE).i32_add()
    f.local_get(IDX).i32_const(2).i32_shl().i32_add()
    f.i32_const(-4).i32_and().local_set(ADDR)

    if atomic:
        # timeout_ns = -1 if (timeout_ms < 0 || NaN || timeout_ms >= 9e12) else i64(timeout_ms) * 1_000_000
        f.local_get(TIMEOUT_MS).f64_const(0.0).f64_lt()
        f.local_get(TIMEOUT_MS).local_get(TIMEOUT_MS).f64_ne().i32_or()
        f.local_get(TIMEOUT_MS).f64_const(9000000000000.0).f64_ge().i32_or()
        f.if_()
        f.i64_const(-1).local_set(TIMEOUT_NS)
        f.else_()
        f.local_get(TIMEOUT_MS).i64_trunc_f64_s().i64_const(1000000).i64_mul().local_set(TIMEOUT_NS)
        f.end()

        f.local_get(ADDR).local_get(EXPECTED).local_get(TIMEOUT_NS).atomic_wait32(off=0, align=2)
    else:
        f.local_get(ADDR).i32_load().local_get(EXPECTED).i32_ne().if_()
        f.i32_const(1).ret()
        f.end()
        f.i32_const(2)

    return f


def build_stdlib_atomics_notify(atomic: bool = False) -> WasmFunc:
    """
    stdlib_atomics_notify(ta_id: i32, idx: i32, count: i32) -> i32

    Hardware WASM futex notify (memory.atomic.notify) when atomic=True.
    Returns number of woken waiters (0 when atomic=False).
    """
    TA_ID, IDX, COUNT = 0, 1, 2
    ADDR = 3
    f = WasmFunc([I32, I32, I32], [I32], [(1, I32)])

    # addr = (F32_DATA_BASE + F32_OFF_BASE[ta_id] + (idx << 2)) & ~3
    f.i32_const(F32_OFF_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(F32_DATA_BASE).i32_add()
    f.local_get(IDX).i32_const(2).i32_shl().i32_add()
    f.i32_const(-4).i32_and().local_set(ADDR)

    if atomic:
        # Clamp negative count (e.g. omitted / Infinity -> -1) to 0x7FFFFFFF to wake all waiters
        f.local_get(COUNT).i32_const(0).i32_lt_s().if_()
        f.i32_const(0x7FFFFFFF).local_set(COUNT)
        f.end()

        f.local_get(ADDR).local_get(COUNT).atomic_notify(off=0, align=2)
    else:
        f.i32_const(0)

    return f
