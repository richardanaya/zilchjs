from .wasm_emit import WasmFunc, I32
from .layout import (
    ARR_LEN_BASE, ARR_OFF_BASE, ARR_ETAG_BASE, ARR_EVAL_BASE,
    ST_ARR_COUNT, ST_ARR_ELEM_N,
)


def build_stdlib_arr_splice() -> WasmFunc:
    """stdlib_arr_splice(arr_id: i32, start: i32, del_count: i32) -> i32: removes del_count elements from start in-place and returns removed DOD array."""
    # params: 0=arr_id, 1=start, 2=del_count; locals: 3=len, 4=soff, 5=nid, 6=doff, 7=avail, 8=k
    f = WasmFunc([I32, I32, I32], [I32], [(6, I32)])
    ARR, START, DEL, LEN, SOFF, NID, DOFF, AVAIL, K = range(9)

    f.i32_const(ARR_LEN_BASE).local_get(ARR).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)
    f.i32_const(ARR_OFF_BASE).local_get(ARR).i32_const(2).i32_shl().i32_add().i32_load().local_set(SOFF)

    # Clamp start to [0, len]
    f.local_get(START).i32_const(0).i32_lt_s().if_().i32_const(0).local_set(START).end()
    f.local_get(START).local_get(LEN).i32_gt_s().if_().local_get(LEN).local_set(START).end()

    # Clamp del_count to [0, len - start]
    f.local_get(LEN).local_get(START).i32_sub().local_set(AVAIL)
    f.local_get(DEL).i32_const(0).i32_lt_s().if_().i32_const(0).local_set(DEL).end()
    f.local_get(DEL).local_get(AVAIL).i32_gt_s().if_().local_get(AVAIL).local_set(DEL).end()

    # Allocate new DOD Array for removed elements
    f.i32_const(ST_ARR_COUNT).i32_load().local_set(NID)
    f.i32_const(ST_ARR_ELEM_N).i32_load().local_set(DOFF)
    f.i32_const(ARR_LEN_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(DEL).i32_store()
    f.i32_const(ARR_OFF_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(DOFF).i32_store()
    f.i32_const(ST_ARR_COUNT).local_get(NID).i32_const(1).i32_add().i32_store()
    f.i32_const(ST_ARR_ELEM_N).local_get(DOFF).local_get(DEL).i32_add().i32_store()

    # Copy removed elements [start .. start + del_count) into new array
    f.i32_const(0).local_set(K)
    f.block().loop()
    f.local_get(K).local_get(DEL).i32_ge_s().br_if(1)
    f.i32_const(ARR_ETAG_BASE).local_get(DOFF).local_get(K).i32_add().i32_add()
    f.i32_const(ARR_ETAG_BASE).local_get(SOFF).local_get(START).i32_add().local_get(K).i32_add().i32_add().i32_load8_u().i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(DOFF).local_get(K).i32_add().i32_const(3).i32_shl().i32_add()
    f.i32_const(ARR_EVAL_BASE).local_get(SOFF).local_get(START).i32_add().local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()

    # Shift trailing elements [start + del_count .. len) left by del_count and update length
    f.local_get(DEL).i32_const(0).i32_gt_s().if_()
    f.local_get(START).local_get(DEL).i32_add().local_set(K)
    f.block().loop()
    f.local_get(K).local_get(LEN).i32_ge_s().br_if(1)
    f.i32_const(ARR_ETAG_BASE).local_get(SOFF).local_get(K).i32_add().local_get(DEL).i32_sub().i32_add()
    f.i32_const(ARR_ETAG_BASE).local_get(SOFF).local_get(K).i32_add().i32_add().i32_load8_u().i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(SOFF).local_get(K).i32_add().local_get(DEL).i32_sub().i32_const(3).i32_shl().i32_add()
    f.i32_const(ARR_EVAL_BASE).local_get(SOFF).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()
    f.i32_const(ARR_LEN_BASE).local_get(ARR).i32_const(2).i32_shl().i32_add().local_get(LEN).local_get(DEL).i32_sub().i32_store()
    f.end()

    f.local_get(NID)
    return f
