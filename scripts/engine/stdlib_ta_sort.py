"""TypedArray.prototype.sort() as a DOD Wasm helper (in-place insertion sort).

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


def build_stdlib_ta_sort() -> WasmFunc:
    """stdlib_ta_sort(ta_id: i32) -> i32 (ta_id).

    Sorts elements 0..len-1 of ta_id in-place in ascending numeric order
    (stable insertion sort, NaN sorted last for float kinds) across all 4
    TypedArray kinds (0=Float32Array, 1=Uint8Array, 2=Int32Array,
    3=Float64Array) and returns ta_id.
    """
    # params: 0=ta_id (i32)
    # i32 locals: 1=len, 2=base, 3=kind, 4=i, 5=j, 6=key_i, 7=cur_i
    # f64 locals: 8=key_f, 9=cur_f
    f = WasmFunc([I32], [I32], [(7, I32), (2, F64)])
    TA_ID, LEN, BASE, KIND, I, J, KEY_I, CUR_I, KEY_F, CUR_F = range(10)

    # len = F32_LEN_BASE[ta_id]
    f.i32_const(F32_LEN_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)
    # if len <= 1: return ta_id
    f.local_get(LEN).i32_const(1).i32_le_s().if_()
    f.local_get(TA_ID).ret()
    f.end()

    # base = F32_DATA_BASE + F32_OFF_BASE[ta_id]
    f.i32_const(F32_OFF_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(F32_DATA_BASE).i32_add().local_set(BASE)
    # kind = TA_KIND_BASE[ta_id]
    f.i32_const(TA_KIND_BASE).local_get(TA_ID).i32_add().i32_load8_u().local_set(KIND)

    def emit_float_should_shift() -> None:
        # (cur_f > key_f) | ((cur_f != cur_f) & (key_f == key_f))
        f.local_get(CUR_F).local_get(KEY_F).f64_gt()
        f.local_get(CUR_F).local_get(CUR_F).f64_ne()
        f.local_get(KEY_F).local_get(KEY_F).f64_eq()
        f.i32_and()
        f.i32_or()

    f.local_get(KIND).i32_eqz().if_()
    # ------------------------------------------------------------------
    # kind 0: Float32Array (4 bytes, promoted to f64 for comparison)
    # ------------------------------------------------------------------
    f.i32_const(1).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(LEN).i32_ge_s().br_if(1)

    f.local_get(BASE).local_get(I).i32_const(2).i32_shl().i32_add().f32_load().f64_promote_f32().local_set(KEY_F)
    f.local_get(I).i32_const(1).i32_sub().local_set(J)

    f.block().loop()
    f.local_get(J).i32_const(0).i32_lt_s().br_if(1)
    f.local_get(BASE).local_get(J).i32_const(2).i32_shl().i32_add().f32_load().f64_promote_f32().local_set(CUR_F)
    emit_float_should_shift()
    f.i32_eqz().br_if(1)
    f.local_get(BASE).local_get(J).i32_const(1).i32_add().i32_const(2).i32_shl().i32_add()
    f.local_get(CUR_F).f32_demote_f64().f32_store()
    f.local_get(J).i32_const(1).i32_sub().local_set(J)
    f.br(0)
    f.end().end()

    f.local_get(BASE).local_get(J).i32_const(1).i32_add().i32_const(2).i32_shl().i32_add()
    f.local_get(KEY_F).f32_demote_f64().f32_store()

    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.else_()
    f.local_get(KIND).i32_const(1).i32_eq().if_()
    # ------------------------------------------------------------------
    # kind 1: Uint8Array (1 byte, 0..255)
    # ------------------------------------------------------------------
    f.i32_const(1).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(LEN).i32_ge_s().br_if(1)

    f.local_get(BASE).local_get(I).i32_add().i32_load8_u().local_set(KEY_I)
    f.local_get(I).i32_const(1).i32_sub().local_set(J)

    f.block().loop()
    f.local_get(J).i32_const(0).i32_lt_s().br_if(1)
    f.local_get(BASE).local_get(J).i32_add().i32_load8_u().local_set(CUR_I)
    f.local_get(CUR_I).local_get(KEY_I).i32_le_s().br_if(1)
    f.local_get(BASE).local_get(J).i32_const(1).i32_add().i32_add()
    f.local_get(CUR_I).i32_store8()
    f.local_get(J).i32_const(1).i32_sub().local_set(J)
    f.br(0)
    f.end().end()

    f.local_get(BASE).local_get(J).i32_const(1).i32_add().i32_add()
    f.local_get(KEY_I).i32_store8()

    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.else_()
    f.local_get(KIND).i32_const(2).i32_eq().if_()
    # ------------------------------------------------------------------
    # kind 2: Int32Array (4 bytes, signed i32)
    # ------------------------------------------------------------------
    f.i32_const(1).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(LEN).i32_ge_s().br_if(1)

    f.local_get(BASE).local_get(I).i32_const(2).i32_shl().i32_add().i32_load().local_set(KEY_I)
    f.local_get(I).i32_const(1).i32_sub().local_set(J)

    f.block().loop()
    f.local_get(J).i32_const(0).i32_lt_s().br_if(1)
    f.local_get(BASE).local_get(J).i32_const(2).i32_shl().i32_add().i32_load().local_set(CUR_I)
    f.local_get(CUR_I).local_get(KEY_I).i32_le_s().br_if(1)
    f.local_get(BASE).local_get(J).i32_const(1).i32_add().i32_const(2).i32_shl().i32_add()
    f.local_get(CUR_I).i32_store()
    f.local_get(J).i32_const(1).i32_sub().local_set(J)
    f.br(0)
    f.end().end()

    f.local_get(BASE).local_get(J).i32_const(1).i32_add().i32_const(2).i32_shl().i32_add()
    f.local_get(KEY_I).i32_store()

    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.else_()
    # ------------------------------------------------------------------
    # kind 3: Float64Array (8 bytes, f64)
    # ------------------------------------------------------------------
    f.i32_const(1).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(LEN).i32_ge_s().br_if(1)

    f.local_get(BASE).local_get(I).i32_const(3).i32_shl().i32_add().f64_load().local_set(KEY_F)
    f.local_get(I).i32_const(1).i32_sub().local_set(J)

    f.block().loop()
    f.local_get(J).i32_const(0).i32_lt_s().br_if(1)
    f.local_get(BASE).local_get(J).i32_const(3).i32_shl().i32_add().f64_load().local_set(CUR_F)
    emit_float_should_shift()
    f.i32_eqz().br_if(1)
    f.local_get(BASE).local_get(J).i32_const(1).i32_add().i32_const(3).i32_shl().i32_add()
    f.local_get(CUR_F).f64_store()
    f.local_get(J).i32_const(1).i32_sub().local_set(J)
    f.br(0)
    f.end().end()

    f.local_get(BASE).local_get(J).i32_const(1).i32_add().i32_const(3).i32_shl().i32_add()
    f.local_get(KEY_F).f64_store()

    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.end().end().end()

    f.local_get(TA_ID)
    return f
