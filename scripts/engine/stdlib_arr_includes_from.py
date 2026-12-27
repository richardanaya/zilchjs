"""Array.prototype.includes(val, fromIndex) as a DOD Wasm helper.

Arrays in zerolang-js-wasm (TAG_ARR) use the Pages 4-5 DOD arena:
- ARR_LEN_BASE  (u32[1024]): element count per arr_id
- ARR_OFF_BASE  (u32[1024]): starting element index in the shared element arena
- ARR_ETAG_BASE (u8[8192]):  element type tags
- ARR_EVAL_BASE (f64[8192]): element f64 payloads
"""

from .wasm_emit import WasmFunc, I32, F64
from .layout import (
    ARR_LEN_BASE,
    ARR_OFF_BASE,
    ARR_ETAG_BASE,
    ARR_EVAL_BASE,
    TAG_UNDEF,
    TAG_NULL,
    TAG_STR,
    FN_STR_EQ,
)


def build_stdlib_arr_includes_from() -> WasmFunc:
    """stdlib_arr_includes_from(arr_id: i32, tag: i32, val: f64, from_idx: i32) -> i32 (0 or 1).

    Implements ECMA-262 Array.prototype.includes(searchElement, fromIndex):
    - Negative fromIndex is resolved as max(len + fromIndex, 0).
    - Uses SameValueZero comparison: +0 equals -0, NaN matches NaN, and strings
      are compared by content via FN_STR_EQ.
    """
    # params: 0=arr_id (i32), 1=tag (i32), 2=val (f64), 3=from_idx (i32)
    # i32 locals: 4=len, 5=off, 6=i, 7=etag, 8=val_is_nan
    # f64 locals: 9=eval
    f = WasmFunc([I32, I32, F64, I32], [I32], [(5, I32), (1, F64)])
    ARR_ID, TAG, VAL, FROM_IDX, LEN, OFF, I, ETAG, VAL_IS_NAN, EVAL = range(10)

    # len = ARR_LEN_BASE[arr_id], off = ARR_OFF_BASE[arr_id]
    f.i32_const(ARR_LEN_BASE).local_get(ARR_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)
    f.i32_const(ARR_OFF_BASE).local_get(ARR_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(OFF)

    # Normalize negative from_idx: if from_idx < 0 -> max(len + from_idx, 0)
    f.local_get(FROM_IDX).i32_const(0).i32_lt_s().if_()
    f.local_get(LEN).local_get(FROM_IDX).i32_add().local_tee(FROM_IDX).i32_const(0).i32_lt_s().if_()
    f.i32_const(0).local_set(FROM_IDX)
    f.end()
    f.end()

    # Precompute val_is_nan = (val != val) for SameValueZero NaN matching
    f.local_get(VAL).local_get(VAL).f64_ne().local_set(VAL_IS_NAN)

    # Scan i = from_idx .. len - 1
    f.local_get(FROM_IDX).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(LEN).i32_ge_s().br_if(1)

    # etag = ARR_ETAG_BASE[off + i]
    f.i32_const(ARR_ETAG_BASE).local_get(OFF).local_get(I).i32_add().i32_add().i32_load8_u().local_set(ETAG)

    f.local_get(ETAG).local_get(TAG).i32_eq().if_()
    # undefined / null match by tag alone
    f.local_get(TAG).i32_const(TAG_UNDEF).i32_eq()
    f.local_get(TAG).i32_const(TAG_NULL).i32_eq()
    f.i32_or().if_()
    f.i32_const(1).ret()
    f.end()

    # eval = ARR_EVAL_BASE[(off + i) << 3]
    f.i32_const(ARR_EVAL_BASE).local_get(OFF).local_get(I).i32_add().i32_const(3).i32_shl().i32_add().f64_load().local_set(EVAL)

    # String comparison by value via FN_STR_EQ
    f.local_get(TAG).i32_const(TAG_STR).i32_eq().if_()
    f.local_get(EVAL).i32_trunc_f64_s().local_get(VAL).i32_trunc_f64_s().call(FN_STR_EQ).if_()
    f.i32_const(1).ret()
    f.end()
    f.else_()
    # SameValueZero: (eval == val) || (val_is_nan && eval != eval)
    f.local_get(EVAL).local_get(VAL).f64_eq()
    f.local_get(VAL_IS_NAN).local_get(EVAL).local_get(EVAL).f64_ne().i32_and()
    f.i32_or().if_()
    f.i32_const(1).ret()
    f.end()
    f.end()
    f.end()

    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.i32_const(0)
    return f
