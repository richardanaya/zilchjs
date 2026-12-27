from .wasm_emit import WasmFunc, I32
from .layout import (
    TAG_STR,
    TAG_ARR,
    STR_OFF_BASE,
    STR_LEN_BASE,
    STR_DATA_BASE,
    ARR_LEN_BASE,
    ARR_OFF_BASE,
    ARR_ETAG_BASE,
    ARR_EVAL_BASE,
    ST_ARR_COUNT,
    ST_ARR_ELEM_N,
    FN_STR_ALLOC,
)


def build_stdlib_arr_from() -> WasmFunc:
    """stdlib_arr_from(tag: i32, val_i32: i32) -> i32: Array.from(iterable).

    - TAG_STR: returns a new DOD array of 1-char strings for each byte of the string.
    - TAG_ARR: returns a shallow copy of the source DOD array.
    - Otherwise: returns an empty DOD array (length 0).
    """
    # params: 0=tag, 1=val_i32; locals: 2=len, 3=soff, 4=nid, 5=doff, 6=k, 7=sid
    f = WasmFunc([I32, I32], [I32], [(6, I32)])
    TAG, VAL, LEN, SOFF, NID, DOFF, K, SID = range(8)

    # Allocate array header (nid, doff) upfront; LEN is populated per branch
    f.i32_const(ST_ARR_COUNT).i32_load().local_set(NID)
    f.i32_const(ST_ARR_ELEM_N).i32_load().local_set(DOFF)
    f.i32_const(ARR_OFF_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(DOFF).i32_store()
    f.i32_const(ST_ARR_COUNT).local_get(NID).i32_const(1).i32_add().i32_store()

    f.local_get(TAG).i32_const(TAG_STR).i32_eq().if_()
    # TAG_STR: split into 1-byte strings
    f.i32_const(STR_LEN_BASE).local_get(VAL).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)
    f.i32_const(STR_OFF_BASE).local_get(VAL).i32_const(2).i32_shl().i32_add().i32_load().local_set(SOFF)
    f.i32_const(ARR_LEN_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(LEN).i32_store()
    f.i32_const(ST_ARR_ELEM_N).local_get(DOFF).local_get(LEN).i32_add().i32_store()

    f.i32_const(0).local_set(K)
    f.block().loop()
    f.local_get(K).local_get(LEN).i32_ge_s().br_if(1)
    # sid = str_alloc(STR_DATA_BASE + soff + k, 1)
    f.i32_const(STR_DATA_BASE).local_get(SOFF).i32_add().local_get(K).i32_add()
    f.i32_const(1).call(FN_STR_ALLOC).local_set(SID)
    f.i32_const(ARR_ETAG_BASE).local_get(DOFF).local_get(K).i32_add().i32_add()
    f.i32_const(TAG_STR).i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(DOFF).local_get(K).i32_add().i32_const(3).i32_shl().i32_add()
    f.local_get(SID).f64_convert_i32_s().f64_store()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()

    f.else_()
    f.local_get(TAG).i32_const(TAG_ARR).i32_eq().if_()
    # TAG_ARR: shallow copy all (etag, eval) elements
    f.i32_const(ARR_LEN_BASE).local_get(VAL).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)
    f.i32_const(ARR_OFF_BASE).local_get(VAL).i32_const(2).i32_shl().i32_add().i32_load().local_set(SOFF)
    f.i32_const(ARR_LEN_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(LEN).i32_store()
    f.i32_const(ST_ARR_ELEM_N).local_get(DOFF).local_get(LEN).i32_add().i32_store()

    f.i32_const(0).local_set(K)
    f.block().loop()
    f.local_get(K).local_get(LEN).i32_ge_s().br_if(1)
    f.i32_const(ARR_ETAG_BASE).local_get(DOFF).local_get(K).i32_add().i32_add()
    f.i32_const(ARR_ETAG_BASE).local_get(SOFF).local_get(K).i32_add().i32_add().i32_load8_u().i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(DOFF).local_get(K).i32_add().i32_const(3).i32_shl().i32_add()
    f.i32_const(ARR_EVAL_BASE).local_get(SOFF).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()

    f.else_()
    # Other tags: empty array (length 0)
    f.i32_const(ARR_LEN_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().i32_const(0).i32_store()
    f.end()
    f.end()

    f.local_get(NID)
    return f
