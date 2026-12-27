"""TypedArray.prototype.lastIndexOf(val) and at(idx) as DOD Wasm helpers.

TypedArrays in zerolang-js-wasm (TAG_F32ARR) use the Page 3 DOD slab:
- F32_OFF_BASE  (u32[32]): byte offset into F32_DATA_BASE
- F32_LEN_BASE  (u32[32]): element count
- TA_KIND_BASE  (u8[32]):  0=Float32Array, 1=Uint8Array, 2=Int32Array, 3=Float64Array
- F32_DATA_BASE:           raw byte slab
"""

from .wasm_emit import WasmFunc, I32, F64
from .layout import (
    F32_OFF_BASE,
    F32_LEN_BASE,
    TA_KIND_BASE,
    F32_DATA_BASE,
)


def build_stdlib_ta_last_indexof() -> WasmFunc:
    """stdlib_ta_last_indexof(ta_id: i32, val: f64) -> i32 (idx or -1).

    Scans elements len-1..0 of ta_id as f64 (promoting f32/u8/i32 appropriately)
    and returns the last index i where elem == val, or -1 if not found.
    """
    # params: 0=ta_id (i32), 1=val (f64)
    # i32 locals: 2=len, 3=base, 4=kind, 5=i
    # f64 locals: 6=elem
    f = WasmFunc([I32, F64], [I32], [(4, I32), (1, F64)])
    TA_ID, VAL, LEN, BASE, KIND, I, ELEM = range(7)

    # len = F32_LEN_BASE[ta_id]
    f.i32_const(F32_LEN_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)
    # base = F32_DATA_BASE + F32_OFF_BASE[ta_id]
    f.i32_const(F32_OFF_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(F32_DATA_BASE).i32_add().local_set(BASE)
    # kind = TA_KIND_BASE[ta_id]
    f.i32_const(TA_KIND_BASE).local_get(TA_ID).i32_add().i32_load8_u().local_set(KIND)

    # i = len - 1 .. 0
    f.local_get(LEN).i32_const(1).i32_sub().local_set(I)
    f.block().loop()
    f.local_get(I).i32_const(0).i32_lt_s().br_if(1)

    f.local_get(KIND).i32_eqz().if_()
    # kind 0: Float32Array
    f.local_get(BASE).local_get(I).i32_const(2).i32_shl().i32_add().f32_load().f64_promote_f32().local_set(ELEM)
    f.else_()
    f.local_get(KIND).i32_const(1).i32_eq().if_()
    # kind 1: Uint8Array (0..255 fits in non-negative i32)
    f.local_get(BASE).local_get(I).i32_add().i32_load8_u().f64_convert_i32_s().local_set(ELEM)
    f.else_()
    f.local_get(KIND).i32_const(2).i32_eq().if_()
    # kind 2: Int32Array
    f.local_get(BASE).local_get(I).i32_const(2).i32_shl().i32_add().i32_load().f64_convert_i32_s().local_set(ELEM)
    f.else_()
    # kind 3: Float64Array
    f.local_get(BASE).local_get(I).i32_const(3).i32_shl().i32_add().f64_load().local_set(ELEM)
    f.end().end().end()

    f.local_get(ELEM).local_get(VAL).f64_eq().if_()
    f.local_get(I).ret()
    f.end()

    f.local_get(I).i32_const(1).i32_sub().local_set(I)
    f.br(0)
    f.end().end()

    f.i32_const(-1)
    return f


def build_stdlib_ta_at() -> WasmFunc:
    """stdlib_ta_at(ta_id: i32, idx: i32) -> f64 (element or NaN).

    Supports negative indices (idx < 0 -> idx + len). Returns the element at
    idx promoted to f64 across all 4 TypedArray kinds, or NaN if out of bounds.
    """
    # params: 0=ta_id (i32), 1=idx (i32)
    # i32 locals: 2=len, 3=base, 4=kind
    f = WasmFunc([I32, I32], [F64], [(3, I32)])
    TA_ID, IDX, LEN, BASE, KIND = range(5)

    # len = F32_LEN_BASE[ta_id]
    f.i32_const(F32_LEN_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)

    # if idx < 0: idx += len
    f.local_get(IDX).i32_const(0).i32_lt_s().if_()
    f.local_get(IDX).local_get(LEN).i32_add().local_set(IDX)
    f.end()

    # if idx < 0 or idx >= len: return NaN
    f.local_get(IDX).i32_const(0).i32_lt_s()
    f.local_get(IDX).local_get(LEN).i32_ge_s()
    f.i32_or().if_()
    f.f64_const(float("nan")).ret()
    f.end()

    # base = F32_DATA_BASE + F32_OFF_BASE[ta_id]
    f.i32_const(F32_OFF_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(F32_DATA_BASE).i32_add().local_set(BASE)
    # kind = TA_KIND_BASE[ta_id]
    f.i32_const(TA_KIND_BASE).local_get(TA_ID).i32_add().i32_load8_u().local_set(KIND)

    # kind 0: Float32Array
    f.local_get(KIND).i32_eqz().if_()
    f.local_get(BASE).local_get(IDX).i32_const(2).i32_shl().i32_add().f32_load().f64_promote_f32().ret()
    f.end()

    # kind 1: Uint8Array
    f.local_get(KIND).i32_const(1).i32_eq().if_()
    f.local_get(BASE).local_get(IDX).i32_add().i32_load8_u().f64_convert_i32_s().ret()
    f.end()

    # kind 2: Int32Array
    f.local_get(KIND).i32_const(2).i32_eq().if_()
    f.local_get(BASE).local_get(IDX).i32_const(2).i32_shl().i32_add().i32_load().f64_convert_i32_s().ret()
    f.end()

    # kind 3: Float64Array
    f.local_get(BASE).local_get(IDX).i32_const(3).i32_shl().i32_add().f64_load()
    return f
