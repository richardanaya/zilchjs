from .wasm_emit import WasmFunc, I32
from .layout import (
    ARR_LEN_BASE, ARR_OFF_BASE, ARR_ETAG_BASE, ARR_EVAL_BASE,
    ST_ARR_COUNT, ST_ARR_ELEM_N,
)


def build_stdlib_arr_to_spliced() -> WasmFunc:
    """stdlib_arr_to_spliced(arr_id: i32, start: i32, del_count: i32) -> i32: ES2023 non-mutating toSpliced."""
    # params: 0=arr, 1=start, 2=del; locals: 3=len, 4=soff, 5=nlen, 6=nid, 7=doff, 8=i, 9=tail
    f = WasmFunc([I32, I32, I32], [I32], [(7, I32)])
    ARR, START, DEL, LEN, SOFF, NLEN, NID, DOFF, I, TAIL = range(10)

    f.i32_const(ARR_LEN_BASE).local_get(ARR).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)
    f.i32_const(ARR_OFF_BASE).local_get(ARR).i32_const(2).i32_shl().i32_add().i32_load().local_set(SOFF)

    # Normalize start: if start < 0 -> max(len + start, 0); else -> min(start, len)
    f.local_get(START).i32_const(0).i32_lt_s().if_()
    f.local_get(LEN).local_get(START).i32_add().local_set(START)
    f.local_get(START).i32_const(0).i32_lt_s().if_()
    f.i32_const(0).local_set(START)
    f.end()
    f.else_()
    f.local_get(START).local_get(LEN).i32_gt_s().if_()
    f.local_get(LEN).local_set(START)
    f.end()
    f.end()

    # Clamp del_count: max(0, min(del_count, len - start))
    f.local_get(DEL).i32_const(0).i32_lt_s().if_()
    f.i32_const(0).local_set(DEL)
    f.end()
    f.local_get(LEN).local_get(START).i32_sub().local_set(TAIL)
    f.local_get(DEL).local_get(TAIL).i32_gt_s().if_()
    f.local_get(TAIL).local_set(DEL)
    f.end()

    # Allocate new array of length nlen = len - del_count
    f.local_get(LEN).local_get(DEL).i32_sub().local_set(NLEN)
    f.i32_const(ST_ARR_COUNT).i32_load().local_set(NID)
    f.i32_const(ST_ARR_ELEM_N).i32_load().local_set(DOFF)
    f.i32_const(ARR_LEN_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(NLEN).i32_store()
    f.i32_const(ARR_OFF_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(DOFF).i32_store()
    f.i32_const(ST_ARR_COUNT).local_get(NID).i32_const(1).i32_add().i32_store()
    f.i32_const(ST_ARR_ELEM_N).local_get(DOFF).local_get(NLEN).i32_add().i32_store()

    # Copy [0 .. start)
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(START).i32_ge_s().br_if(1)
    f.i32_const(ARR_ETAG_BASE).local_get(DOFF).local_get(I).i32_add().i32_add()
    f.i32_const(ARR_ETAG_BASE).local_get(SOFF).local_get(I).i32_add().i32_add().i32_load8_u().i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(DOFF).local_get(I).i32_add().i32_const(3).i32_shl().i32_add()
    f.i32_const(ARR_EVAL_BASE).local_get(SOFF).local_get(I).i32_add().i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    # Copy [start + del_count .. len) into [start .. nlen)
    f.local_get(START).local_get(DEL).i32_add().local_set(TAIL)
    f.local_get(START).local_set(I)
    f.block().loop()
    f.local_get(TAIL).local_get(LEN).i32_ge_s().br_if(1)
    f.i32_const(ARR_ETAG_BASE).local_get(DOFF).local_get(I).i32_add().i32_add()
    f.i32_const(ARR_ETAG_BASE).local_get(SOFF).local_get(TAIL).i32_add().i32_add().i32_load8_u().i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(DOFF).local_get(I).i32_add().i32_const(3).i32_shl().i32_add()
    f.i32_const(ARR_EVAL_BASE).local_get(SOFF).local_get(TAIL).i32_add().i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.local_get(TAIL).i32_const(1).i32_add().local_set(TAIL)
    f.br(0)
    f.end().end()

    f.local_get(NID)
    return f
