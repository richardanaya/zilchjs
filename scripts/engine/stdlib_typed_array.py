"""TypedArray.prototype.fill(val) as a DOD Wasm helper.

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


def build_stdlib_ta_fill() -> WasmFunc:
    """stdlib_ta_fill(ta_id: i32, val: f64) -> i32 (ta_id).

    Fills all elements 0..len-1 of ta_id with val, handling all 4 TypedArray
    kinds (0=Float32Array, 1=Uint8Array, 2=Int32Array, 3=Float64Array),
    and returns ta_id.
    """
    # params: 0=ta_id (i32), 1=val (f64)
    # i32 locals: 2=len, 3=base, 4=kind, 5=i
    f = WasmFunc([I32, F64], [I32], [(4, I32)])
    TA_ID, VAL, LEN, BASE, KIND, I = range(6)

    # len = F32_LEN_BASE[ta_id]
    f.i32_const(F32_LEN_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)
    # base = F32_DATA_BASE + F32_OFF_BASE[ta_id]
    f.i32_const(F32_OFF_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(F32_DATA_BASE).i32_add().local_set(BASE)
    # kind = TA_KIND_BASE[ta_id]
    f.i32_const(TA_KIND_BASE).local_get(TA_ID).i32_add().i32_load8_u().local_set(KIND)

    # i = 0 .. len - 1
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(LEN).i32_ge_s().br_if(1)

    f.local_get(KIND).i32_eqz().if_()
    # kind 0: Float32Array
    f.local_get(BASE).local_get(I).i32_const(2).i32_shl().i32_add()
    f.local_get(VAL).f32_demote_f64().f32_store()
    f.else_()
    f.local_get(KIND).i32_const(1).i32_eq().if_()
    # kind 1: Uint8Array
    f.local_get(BASE).local_get(I).i32_add()
    f.local_get(VAL).i32_trunc_f64_s().i32_store8()
    f.else_()
    f.local_get(KIND).i32_const(2).i32_eq().if_()
    # kind 2: Int32Array
    f.local_get(BASE).local_get(I).i32_const(2).i32_shl().i32_add()
    f.local_get(VAL).i32_trunc_f64_s().i32_store()
    f.else_()
    # kind 3: Float64Array
    f.local_get(BASE).local_get(I).i32_const(3).i32_shl().i32_add()
    f.local_get(VAL).f64_store()
    f.end().end().end()

    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.local_get(TA_ID)
    return f
