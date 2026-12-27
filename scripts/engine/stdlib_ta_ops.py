"""TypedArray.prototype.reverse() and indexOf(val) as DOD Wasm helpers.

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


def build_stdlib_ta_reverse() -> WasmFunc:
    """stdlib_ta_reverse(ta_id: i32) -> i32 (ta_id).

    Reverses elements 0..len-1 of ta_id in-place for all 4 TypedArray kinds
    (0=Float32Array, 1=Uint8Array, 2=Int32Array, 3=Float64Array) and returns ta_id.
    """
    # params: 0=ta_id (i32)
    # i32 locals: 1=len, 2=base, 3=kind, 4=lo, 5=hi, 6=p_lo, 7=p_hi, 8=tmp_i
    # f64 locals: 9=tmp_f
    f = WasmFunc([I32], [I32], [(8, I32), (1, F64)])
    TA_ID, LEN, BASE, KIND, LO, HI, P_LO, P_HI, TMP_I, TMP_F = range(10)

    # len = F32_LEN_BASE[ta_id]
    f.i32_const(F32_LEN_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)
    # base = F32_DATA_BASE + F32_OFF_BASE[ta_id]
    f.i32_const(F32_OFF_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(F32_DATA_BASE).i32_add().local_set(BASE)
    # kind = TA_KIND_BASE[ta_id]
    f.i32_const(TA_KIND_BASE).local_get(TA_ID).i32_add().i32_load8_u().local_set(KIND)

    # lo = 0, hi = len - 1
    f.i32_const(0).local_set(LO)
    f.local_get(LEN).i32_const(1).i32_sub().local_set(HI)

    f.block().loop()
    f.local_get(LO).local_get(HI).i32_ge_s().br_if(1)

    f.local_get(KIND).i32_const(1).i32_eq().if_()
    # kind 1: Uint8Array (1 byte)
    f.local_get(BASE).local_get(LO).i32_add().local_set(P_LO)
    f.local_get(BASE).local_get(HI).i32_add().local_set(P_HI)
    f.local_get(P_LO).i32_load8_u().local_set(TMP_I)
    f.local_get(P_LO).local_get(P_HI).i32_load8_u().i32_store8()
    f.local_get(P_HI).local_get(TMP_I).i32_store8()
    f.else_()
    f.local_get(KIND).i32_const(3).i32_eq().if_()
    # kind 3: Float64Array (8 bytes)
    f.local_get(BASE).local_get(LO).i32_const(3).i32_shl().i32_add().local_set(P_LO)
    f.local_get(BASE).local_get(HI).i32_const(3).i32_shl().i32_add().local_set(P_HI)
    f.local_get(P_LO).f64_load().local_set(TMP_F)
    f.local_get(P_LO).local_get(P_HI).f64_load().f64_store()
    f.local_get(P_HI).local_get(TMP_F).f64_store()
    f.else_()
    # kind 0 (Float32Array) or kind 2 (Int32Array): raw 4-byte swap
    f.local_get(BASE).local_get(LO).i32_const(2).i32_shl().i32_add().local_set(P_LO)
    f.local_get(BASE).local_get(HI).i32_const(2).i32_shl().i32_add().local_set(P_HI)
    f.local_get(P_LO).i32_load().local_set(TMP_I)
    f.local_get(P_LO).local_get(P_HI).i32_load().i32_store()
    f.local_get(P_HI).local_get(TMP_I).i32_store()
    f.end().end()

    f.local_get(LO).i32_const(1).i32_add().local_set(LO)
    f.local_get(HI).i32_const(1).i32_sub().local_set(HI)
    f.br(0)
    f.end().end()

    f.local_get(TA_ID)
    return f


def build_stdlib_ta_indexof() -> WasmFunc:
    """stdlib_ta_indexof(ta_id: i32, val: f64) -> i32 (idx or -1).

    Scans elements 0..len-1 of ta_id as f64 (promoting f32/u8/i32 appropriately)
    and returns the first index i where elem == val, or -1 if not found.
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

    f.local_get(ELEM).local_get(VAL).f64_eq().if_()
    f.local_get(I).ret()
    f.end()

    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.i32_const(-1)
    return f
