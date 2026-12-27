"""TypedArray.prototype.join(sep) as a DOD Wasm helper.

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
    TAG_NUM,
    FN_LEAF_TO_STRING,
    FN_STR_ALLOC,
    FN_STR_CONCAT,
)


def build_stdlib_ta_join() -> WasmFunc:
    """stdlib_ta_join(ta_id: i32, sep_str_id: i32) -> i32 (str_id).

    Joins elements 0..len-1 of ta_id into a string separated by sep_str_id
    across all 4 TypedArray kinds (0=Float32Array, 1=Uint8Array, 2=Int32Array,
    3=Float64Array), converting each element via FN_LEAF_TO_STRING(TAG_NUM, elem)
    and concatenating with FN_STR_CONCAT.
    """
    # params: 0=ta_id (i32), 1=sep_str_id (i32)
    # i32 locals: 2=len, 3=base, 4=kind, 5=i, 6=acc, 7=part
    # f64 locals: 8=elem
    f = WasmFunc([I32, I32], [I32], [(6, I32), (1, F64)])
    TA_ID, SEP_ID, LEN, BASE, KIND, I, ACC, PART, ELEM = range(9)

    # len = F32_LEN_BASE[ta_id]
    f.i32_const(F32_LEN_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)
    # base = F32_DATA_BASE + F32_OFF_BASE[ta_id]
    f.i32_const(F32_OFF_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(F32_DATA_BASE).i32_add().local_set(BASE)
    # kind = TA_KIND_BASE[ta_id]
    f.i32_const(TA_KIND_BASE).local_get(TA_ID).i32_add().i32_load8_u().local_set(KIND)

    # acc = ""
    f.i32_const(0x2F60).i32_const(0).call(FN_STR_ALLOC).local_set(ACC)

    # i = 0 .. len - 1
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(LEN).i32_ge_s().br_if(1)

    # if i > 0: acc = concat(acc, sep_str_id)
    f.local_get(I).i32_const(0).i32_gt_s().if_()
    f.local_get(ACC).local_get(SEP_ID).call(FN_STR_CONCAT).local_set(ACC)
    f.end()

    # load element i as f64 according to kind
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

    # part = leaf_to_string(TAG_NUM, elem); acc = concat(acc, part)
    f.i32_const(TAG_NUM).local_get(ELEM).call(FN_LEAF_TO_STRING).local_set(PART)
    f.local_get(ACC).local_get(PART).call(FN_STR_CONCAT).local_set(ACC)

    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.local_get(ACC)
    return f
