"""Extended DataView / ArrayBuffer f64 and u16 read/write helpers as DOD Wasm functions.

Built on top of the existing TAG_F32ARR (Uint8Array) Page 3 DOD slab:
- F32_OFF_BASE  (u32[32]): byte offset into F32_DATA_BASE
- F32_DATA_BASE:           raw byte slab
- ERR_SCRATCH   (0x2E1F0): 16-byte aligned scratch buffer used for big-endian f64 byte-swapping
"""

from .wasm_emit import WasmFunc, I32, F64
from .layout import (
    F32_OFF_BASE,
    F32_DATA_BASE,
    ERR_SCRATCH,
)


def _emit_addr(f: WasmFunc, ta_id: int, byte_off: int, addr: int) -> None:
    """Emit: addr = F32_DATA_BASE + F32_OFF_BASE[ta_id] + byte_off."""
    f.i32_const(F32_OFF_BASE).local_get(ta_id).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(F32_DATA_BASE).i32_add()
    f.local_get(byte_off).i32_add()
    f.local_set(addr)


def build_stdlib_dv_get_f64() -> WasmFunc:
    """stdlib_dv_get_f64(ta_id: i32, byte_off: i32, little_endian: i32) -> f64.

    Reads an IEEE-754 64-bit float at `byte_off` from the raw byte buffer of
    `ta_id`. Uses little-endian when `little_endian != 0`, and big-endian
    (the DataView default) when `little_endian == 0`.
    """
    # params: 0=ta_id (i32), 1=byte_off (i32), 2=little_endian (i32)
    # i32 locals: 3=addr
    f = WasmFunc([I32, I32, I32], [F64], [(1, I32)])
    TA_ID, BYTE_OFF, LITTLE_ENDIAN, ADDR = range(4)

    _emit_addr(f, TA_ID, BYTE_OFF, ADDR)

    f.local_get(LITTLE_ENDIAN).if_(F64)
    # Little-endian: Wasm linear memory is little-endian; align=0 allows unaligned access
    f.local_get(ADDR).f64_load(off=0, align=0)
    f.else_()
    # Big-endian: byte-swap 8 bytes into ERR_SCRATCH, then f64.load
    for i in range(8):
        f.i32_const(ERR_SCRATCH).local_get(ADDR).i32_load8_u(off=7 - i).i32_store8(off=i)
    f.i32_const(ERR_SCRATCH).f64_load(off=0, align=3)
    f.end()

    return f


def build_stdlib_dv_set_f64() -> WasmFunc:
    """stdlib_dv_set_f64(ta_id: i32, byte_off: i32, val: f64, little_endian: i32) -> i32.

    Writes an IEEE-754 64-bit float `val` at `byte_off` in the raw byte buffer
    of `ta_id`. Uses little-endian when `little_endian != 0`, and big-endian
    (the DataView default) when `little_endian == 0`. Returns 0.
    """
    # params: 0=ta_id (i32), 1=byte_off (i32), 2=val (f64), 3=little_endian (i32)
    # i32 locals: 4=addr
    f = WasmFunc([I32, I32, F64, I32], [I32], [(1, I32)])
    TA_ID, BYTE_OFF, VAL, LITTLE_ENDIAN, ADDR = range(5)

    _emit_addr(f, TA_ID, BYTE_OFF, ADDR)

    f.local_get(LITTLE_ENDIAN).if_()
    # Little-endian: align=0 allows unaligned store
    f.local_get(ADDR).local_get(VAL).f64_store(off=0, align=0)
    f.else_()
    # Big-endian: f64.store into ERR_SCRATCH, then copy 8 bytes reversed to addr
    f.i32_const(ERR_SCRATCH).local_get(VAL).f64_store(off=0, align=3)
    for i in range(8):
        f.local_get(ADDR).i32_const(ERR_SCRATCH).i32_load8_u(off=7 - i).i32_store8(off=i)
    f.end()

    f.i32_const(0)
    return f


def build_stdlib_dv_get_u16() -> WasmFunc:
    """stdlib_dv_get_u16(ta_id: i32, byte_off: i32, little_endian: i32) -> i32.

    Reads an unsigned 16-bit integer (0..65535) at `byte_off` from the raw byte
    buffer of `ta_id`. Uses little-endian when `little_endian != 0`, and
    big-endian (the DataView default) when `little_endian == 0`.
    """
    # params: 0=ta_id (i32), 1=byte_off (i32), 2=little_endian (i32)
    # i32 locals: 3=addr
    f = WasmFunc([I32, I32, I32], [I32], [(1, I32)])
    TA_ID, BYTE_OFF, LITTLE_ENDIAN, ADDR = range(4)

    _emit_addr(f, TA_ID, BYTE_OFF, ADDR)

    f.local_get(LITTLE_ENDIAN).if_(I32)
    # Little-endian: b0 | (b1 << 8)
    f.local_get(ADDR).i32_load8_u(off=0)
    f.local_get(ADDR).i32_load8_u(off=1).i32_const(8).i32_shl().i32_or()
    f.else_()
    # Big-endian: (b0 << 8) | b1
    f.local_get(ADDR).i32_load8_u(off=0).i32_const(8).i32_shl()
    f.local_get(ADDR).i32_load8_u(off=1).i32_or()
    f.end()

    return f


def build_stdlib_dv_set_u16() -> WasmFunc:
    """stdlib_dv_set_u16(ta_id: i32, byte_off: i32, val: i32, little_endian: i32) -> i32.

    Writes the low 16 bits of `val` at `byte_off` in the raw byte buffer of
    `ta_id`. Uses little-endian when `little_endian != 0`, and big-endian
    (the DataView default) when `little_endian == 0`. Returns 0.
    """
    # params: 0=ta_id (i32), 1=byte_off (i32), 2=val (i32), 3=little_endian (i32)
    # i32 locals: 4=addr
    f = WasmFunc([I32, I32, I32, I32], [I32], [(1, I32)])
    TA_ID, BYTE_OFF, VAL, LITTLE_ENDIAN, ADDR = range(5)

    _emit_addr(f, TA_ID, BYTE_OFF, ADDR)

    f.local_get(LITTLE_ENDIAN).if_()
    # Little-endian: LSB at off=0, MSB at off=1 (i32_store8 masks low 8 bits)
    f.local_get(ADDR).local_get(VAL).i32_store8(off=0)
    f.local_get(ADDR).local_get(VAL).i32_const(8).i32_shr_u().i32_store8(off=1)
    f.else_()
    # Big-endian: MSB at off=0, LSB at off=1
    f.local_get(ADDR).local_get(VAL).i32_const(8).i32_shr_u().i32_store8(off=0)
    f.local_get(ADDR).local_get(VAL).i32_store8(off=1)
    f.end()

    f.i32_const(0)
    return f
