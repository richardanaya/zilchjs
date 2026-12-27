"""Set constructor initializer (`new Set(iterable)`) as a DOD Wasm helper.

Sets in zerolang-js-wasm are represented as DOD arrays (TAG_ARR).
"""

from .wasm_emit import WasmFunc, I32, F64
from .layout import (
    ARR_LEN_BASE,
    ARR_OFF_BASE,
    ARR_ETAG_BASE,
    ARR_EVAL_BASE,
    ST_ARR_COUNT,
    ST_ARR_ELEM_N,
    FN_LEAF_STRICT_EQ,
)


def build_stdlib_set_from_arr() -> WasmFunc:
    """stdlib_set_from_arr(src_arr_id: i32) -> i32 (new_set_arr_id).

    Allocates a new TAG_ARR and copies all unique elements from src_arr_id,
    preserving insertion order and deduplicating via FN_LEAF_STRICT_EQ.
    """
    # params: 0=src_arr_id
    # i32 locals: 1=slen, 2=soff, 3=nid, 4=doff, 5=dlen, 6=i, 7=j, 8=etag, 9=found
    # f64 locals: 10=eval_
    f = WasmFunc([I32], [I32], [(9, I32), (1, F64)])
    (
        SRC_ID,
        SLEN, SOFF,
        NID, DOFF, DLEN,
        I, J, ETAG, FOUND,
        EVAL,
    ) = range(11)

    # Load source array length and element offset
    f.i32_const(ARR_LEN_BASE).local_get(SRC_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(SLEN)
    f.i32_const(ARR_OFF_BASE).local_get(SRC_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(SOFF)

    # Begin allocating destination TAG_ARR
    f.i32_const(ST_ARR_COUNT).i32_load().local_set(NID)
    f.i32_const(ST_ARR_ELEM_N).i32_load().local_set(DOFF)
    f.i32_const(0).local_set(DLEN)

    # Iterate over source elements and append unique values
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(SLEN).i32_ge_s().br_if(1)

    # Load (ETAG, EVAL) at SOFF + I
    f.i32_const(ARR_ETAG_BASE).local_get(SOFF).local_get(I).i32_add().i32_add().i32_load8_u().local_set(ETAG)
    f.i32_const(ARR_EVAL_BASE).local_get(SOFF).local_get(I).i32_add().i32_const(3).i32_shl().i32_add().f64_load().local_set(EVAL)

    # Check if (ETAG, EVAL) is already in [DOFF .. DOFF + DLEN)
    f.i32_const(0).local_set(FOUND)
    f.i32_const(0).local_set(J)
    f.block().loop()
    f.local_get(J).local_get(DLEN).i32_ge_s().br_if(1)
    f.i32_const(ARR_ETAG_BASE).local_get(DOFF).local_get(J).i32_add().i32_add().i32_load8_u()
    f.i32_const(ARR_EVAL_BASE).local_get(DOFF).local_get(J).i32_add().i32_const(3).i32_shl().i32_add().f64_load()
    f.local_get(ETAG).local_get(EVAL).call(FN_LEAF_STRICT_EQ).if_()
    f.i32_const(1).local_set(FOUND)
    f.br(2)
    f.end()
    f.local_get(J).i32_const(1).i32_add().local_set(J)
    f.br(0)
    f.end().end()

    # Append if not already present
    f.local_get(FOUND).i32_eqz().if_()
    f.i32_const(ARR_ETAG_BASE).local_get(DOFF).local_get(DLEN).i32_add().i32_add().local_get(ETAG).i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(DOFF).local_get(DLEN).i32_add().i32_const(3).i32_shl().i32_add().local_get(EVAL).f64_store()
    f.local_get(DLEN).i32_const(1).i32_add().local_set(DLEN)
    f.end()

    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    # Finalize destination TAG_ARR metadata
    f.i32_const(ARR_LEN_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(DLEN).i32_store()
    f.i32_const(ARR_OFF_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(DOFF).i32_store()
    f.i32_const(ST_ARR_COUNT).local_get(NID).i32_const(1).i32_add().i32_store()
    f.i32_const(ST_ARR_ELEM_N).local_get(DOFF).local_get(DLEN).i32_add().i32_store()

    f.local_get(NID)
    return f
