"""Minimal DataView / ArrayBuffer i32 read/write helpers as DOD Wasm functions.

Built on top of the existing TAG_F32ARR (Uint8Array) Page 3 DOD slab:
- F32_OFF_BASE  (u32[32]): byte offset into F32_DATA_BASE
- F32_DATA_BASE:           raw byte slab
"""

from .wasm_emit import WasmFunc, I32
from .layout import (
    F32_OFF_BASE,
    F32_DATA_BASE,
)


def build_stdlib_dv_get_i32() -> WasmFunc:
    """stdlib_dv_get_i32(ta_id: i32, byte_off: i32, little_endian: i32) -> i32.

    Reads a 32-bit signed integer at `byte_off` from the raw byte buffer of
    `ta_id`. Uses little-endian when `little_endian != 0`, and big-endian
    (the DataView default) when `little_endian == 0`.
    """
    # params: 0=ta_id (i32), 1=byte_off (i32), 2=little_endian (i32)
    # i32 locals: 3=addr
    f = WasmFunc([I32, I32, I32], [I32], [(1, I32)])
    TA_ID, BYTE_OFF, LITTLE_ENDIAN, ADDR = range(4)

    # addr = F32_DATA_BASE + F32_OFF_BASE[ta_id] + byte_off
    f.i32_const(F32_OFF_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(F32_DATA_BASE).i32_add()
    f.local_get(BYTE_OFF).i32_add()
    f.local_set(ADDR)

    f.local_get(LITTLE_ENDIAN).if_(I32)
    # Little-endian: Wasm linear memory is little-endian; align=0 allows unaligned access
    f.local_get(ADDR).i32_load(off=0, align=0)
    f.else_()
    # Big-endian: (b0 << 24) | (b1 << 16) | (b2 << 8) | b3
    f.local_get(ADDR).i32_load8_u(off=0).i32_const(24).i32_shl()
    f.local_get(ADDR).i32_load8_u(off=1).i32_const(16).i32_shl().i32_or()
    f.local_get(ADDR).i32_load8_u(off=2).i32_const(8).i32_shl().i32_or()
    f.local_get(ADDR).i32_load8_u(off=3).i32_or()
    f.end()

    return f


def build_stdlib_dv_set_i32() -> WasmFunc:
    """stdlib_dv_set_i32(ta_id: i32, byte_off: i32, val: i32, little_endian: i32) -> i32.

    Writes a 32-bit integer `val` at `byte_off` in the raw byte buffer of
    `ta_id`. Uses little-endian when `little_endian != 0`, and big-endian
    (the DataView default) when `little_endian == 0`. Returns 0.
    """
    # params: 0=ta_id (i32), 1=byte_off (i32), 2=val (i32), 3=little_endian (i32)
    # i32 locals: 4=addr
    f = WasmFunc([I32, I32, I32, I32], [I32], [(1, I32)])
    TA_ID, BYTE_OFF, VAL, LITTLE_ENDIAN, ADDR = range(5)

    # addr = F32_DATA_BASE + F32_OFF_BASE[ta_id] + byte_off
    f.i32_const(F32_OFF_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(F32_DATA_BASE).i32_add()
    f.local_get(BYTE_OFF).i32_add()
    f.local_set(ADDR)

    f.local_get(LITTLE_ENDIAN).if_()
    # Little-endian: align=0 allows unaligned store
    f.local_get(ADDR).local_get(VAL).i32_store(off=0, align=0)
    f.else_()
    # Big-endian: store bytes MSB -> LSB (i32_store8 masks low 8 bits)
    f.local_get(ADDR).local_get(VAL).i32_const(24).i32_shr_u().i32_store8(off=0)
    f.local_get(ADDR).local_get(VAL).i32_const(16).i32_shr_u().i32_store8(off=1)
    f.local_get(ADDR).local_get(VAL).i32_const(8).i32_shr_u().i32_store8(off=2)
    f.local_get(ADDR).local_get(VAL).i32_store8(off=3)
    f.end()

    f.i32_const(0)
    return f
