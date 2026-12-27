"""ES2023 non-mutating TypedArray methods (toReversed, toSorted) as DOD Wasm helpers.

TypedArrays in zerolang-js-wasm (TAG_F32ARR) use the Page 3 DOD slab:
- F32_OFF_BASE  (u32[32]): byte offset into F32_DATA_BASE
- F32_LEN_BASE  (u32[32]): element count
- TA_KIND_BASE  (u8[32]):  0=Float32Array, 1=Uint8Array, 2=Int32Array, 3=Float64Array
- F32_DATA_BASE:           raw byte slab
"""

from .wasm_emit import WasmFunc, I32
from .layout import (
    F32_LEN_BASE,
    FN_STDLIB_TA_SLICE,
    FN_STDLIB_TA_REVERSE,
    FN_STDLIB_TA_SORT,
)


def build_stdlib_ta_to_reversed() -> WasmFunc:
    """stdlib_ta_to_reversed(ta_id: i32) -> i32 (new_ta_id).

    Clones ta_id via FN_STDLIB_TA_SLICE(ta_id, 0, F32_LEN_BASE[ta_id]),
    reverses the clone in-place via FN_STDLIB_TA_REVERSE(nid), and returns nid.
    """
    # params: 0=ta_id (i32)
    f = WasmFunc([I32], [I32], [])
    TA_ID = 0

    f.local_get(TA_ID)
    f.i32_const(0)
    f.i32_const(F32_LEN_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load()
    f.call(FN_STDLIB_TA_SLICE)
    f.call(FN_STDLIB_TA_REVERSE)
    return f


def build_stdlib_ta_to_sorted() -> WasmFunc:
    """stdlib_ta_to_sorted(ta_id: i32) -> i32 (new_ta_id).

    Clones ta_id via FN_STDLIB_TA_SLICE(ta_id, 0, F32_LEN_BASE[ta_id]),
    sorts the clone in-place via FN_STDLIB_TA_SORT(nid), and returns nid.
    """
    # params: 0=ta_id (i32)
    f = WasmFunc([I32], [I32], [])
    TA_ID = 0

    f.local_get(TA_ID)
    f.i32_const(0)
    f.i32_const(F32_LEN_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load()
    f.call(FN_STDLIB_TA_SLICE)
    f.call(FN_STDLIB_TA_SORT)
    return f
