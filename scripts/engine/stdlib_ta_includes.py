"""TypedArray.prototype.includes(val) as a DOD Wasm helper (SameValueZero).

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


def build_stdlib_ta_includes() -> WasmFunc:
    """stdlib_ta_includes(ta_id: i32, val: f64) -> i32 (0 or 1).

    Scans elements 0..len-1 of ta_id as f64 (promoting f32/u8/i32 appropriately)
    using SameValueZero semantics (-0 === +0, NaN matches NaN in Float32Array
    and Float64Array) and returns 1 if found, 0 otherwise.
    """
    # params: 0=ta_id (i32), 1=val (f64)
    # i32 locals: 2=len, 3=base, 4=kind, 5=i, 6=val_nan
    # f64 locals: 7=elem
    f = WasmFunc([I32, F64], [I32], [(5, I32), (1, F64)])
    TA_ID, VAL, LEN, BASE, KIND, I, VAL_NAN, ELEM = range(8)

    # len = F32_LEN_BASE[ta_id]
    f.i32_const(F32_LEN_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)
    # base = F32_DATA_BASE + F32_OFF_BASE[ta_id]
    f.i32_const(F32_OFF_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(F32_DATA_BASE).i32_add().local_set(BASE)
    # kind = TA_KIND_BASE[ta_id]
    f.i32_const(TA_KIND_BASE).local_get(TA_ID).i32_add().i32_load8_u().local_set(KIND)

    # val_nan = (val != val)
    f.local_get(VAL).local_get(VAL).f64_ne().local_set(VAL_NAN)

    # i = 0 .. len - 1
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(LEN).i32_ge_s().br_if(1)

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

    # SameValueZero: if val is NaN, match when elem is NaN; else elem == val
    f.local_get(VAL_NAN).if_()
    f.local_get(ELEM).local_get(ELEM).f64_ne().if_()
    f.i32_const(1).ret()
    f.end()
    f.else_()
    f.local_get(ELEM).local_get(VAL).f64_eq().if_()
    f.i32_const(1).ret()
    f.end()
    f.end()

    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.i32_const(0)
    return f
