from .wasm_emit import WasmFunc, I32, F64
from .layout import (
    ARR_LEN_BASE, ARR_OFF_BASE, ARR_ETAG_BASE, ARR_EVAL_BASE,
    ST_ARR_COUNT, ST_ARR_ELEM_N, FN_STDLIB_ARR_SORT,
)


def build_stdlib_arr_to_sorted() -> WasmFunc:
    """stdlib_arr_to_sorted(arr_id: i32) -> i32: returns a new sorted DOD array (non-mutating)."""
    # params: 0=arr; locals: 1=len, 2=soff, 3=nid, 4=doff, 5=i
    f = WasmFunc([I32], [I32], [(5, I32)])
    ARR, LEN, SOFF, NID, DOFF, I = range(6)

    f.i32_const(ARR_LEN_BASE).local_get(ARR).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)
    f.i32_const(ARR_OFF_BASE).local_get(ARR).i32_const(2).i32_shl().i32_add().i32_load().local_set(SOFF)

    # Allocate new array of length LEN
    f.i32_const(ST_ARR_COUNT).i32_load().local_set(NID)
    f.i32_const(ST_ARR_ELEM_N).i32_load().local_set(DOFF)
    f.i32_const(ARR_LEN_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(LEN).i32_store()
    f.i32_const(ARR_OFF_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(DOFF).i32_store()
    f.i32_const(ST_ARR_COUNT).local_get(NID).i32_const(1).i32_add().i32_store()
    f.i32_const(ST_ARR_ELEM_N).local_get(DOFF).local_get(LEN).i32_add().i32_store()

    # Copy all elements from src to dst
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(LEN).i32_ge_s().br_if(1)
    f.i32_const(ARR_ETAG_BASE).local_get(DOFF).local_get(I).i32_add().i32_add()
    f.i32_const(ARR_ETAG_BASE).local_get(SOFF).local_get(I).i32_add().i32_add().i32_load8_u().i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(DOFF).local_get(I).i32_add().i32_const(3).i32_shl().i32_add()
    f.i32_const(ARR_EVAL_BASE).local_get(SOFF).local_get(I).i32_add().i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    # Sort new array in-place and return nid
    f.local_get(NID).call(FN_STDLIB_ARR_SORT)
    return f


def build_stdlib_arr_with() -> WasmFunc:
    """stdlib_arr_with(arr_id: i32, idx: i32, tag: i32, val: f64) -> i32: returns a new DOD array with arr[idx] replaced."""
    # params: 0=arr, 1=idx, 2=tag, 3=val(f64); locals: 4=len, 5=soff, 6=nid, 7=doff, 8=i
    f = WasmFunc([I32, I32, I32, F64], [I32], [(5, I32)])
    ARR, IDX, TAG, VAL, LEN, SOFF, NID, DOFF, I = range(9)

    f.i32_const(ARR_LEN_BASE).local_get(ARR).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)
    f.i32_const(ARR_OFF_BASE).local_get(ARR).i32_const(2).i32_shl().i32_add().i32_load().local_set(SOFF)

    # Normalize negative idx: if idx < 0, idx = len + idx
    f.local_get(IDX).i32_const(0).i32_lt_s().if_()
    f.local_get(LEN).local_get(IDX).i32_add().local_set(IDX)
    f.end()

    # Allocate new array of length LEN
    f.i32_const(ST_ARR_COUNT).i32_load().local_set(NID)
    f.i32_const(ST_ARR_ELEM_N).i32_load().local_set(DOFF)
    f.i32_const(ARR_LEN_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(LEN).i32_store()
    f.i32_const(ARR_OFF_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(DOFF).i32_store()
    f.i32_const(ST_ARR_COUNT).local_get(NID).i32_const(1).i32_add().i32_store()
    f.i32_const(ST_ARR_ELEM_N).local_get(DOFF).local_get(LEN).i32_add().i32_store()

    # Copy all elements from src to dst
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(LEN).i32_ge_s().br_if(1)
    f.i32_const(ARR_ETAG_BASE).local_get(DOFF).local_get(I).i32_add().i32_add()
    f.i32_const(ARR_ETAG_BASE).local_get(SOFF).local_get(I).i32_add().i32_add().i32_load8_u().i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(DOFF).local_get(I).i32_add().i32_const(3).i32_shl().i32_add()
    f.i32_const(ARR_EVAL_BASE).local_get(SOFF).local_get(I).i32_add().i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    # If 0 <= idx < len, overwrite new_arr[idx] with (tag, val)
    f.local_get(IDX).i32_const(0).i32_ge_s()
    f.local_get(IDX).local_get(LEN).i32_lt_s()
    f.i32_and().if_()
    f.i32_const(ARR_ETAG_BASE).local_get(DOFF).local_get(IDX).i32_add().i32_add().local_get(TAG).i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(DOFF).local_get(IDX).i32_add().i32_const(3).i32_shl().i32_add().local_get(VAL).f64_store()
    f.end()

    f.local_get(NID)
    return f
