from .wasm_emit import WasmFunc, I32
from .layout import (
    ARR_LEN_BASE, ARR_OFF_BASE, ARR_ETAG_BASE, ARR_EVAL_BASE,
    ST_ARR_COUNT, ST_ARR_ELEM_N,
)


def build_stdlib_arr_to_reversed() -> WasmFunc:
    """stdlib_arr_to_reversed(arr_id: i32) -> i32: returns a new DOD array with elements in reverse order."""
    # params: 0=arr; locals: 1=len, 2=soff, 3=nid, 4=doff, 5=i, 6=sidx
    f = WasmFunc([I32], [I32], [(6, I32)])
    ARR, LEN, SOFF, NID, DOFF, I, SIDX = range(7)

    f.i32_const(ARR_LEN_BASE).local_get(ARR).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)
    f.i32_const(ARR_OFF_BASE).local_get(ARR).i32_const(2).i32_shl().i32_add().i32_load().local_set(SOFF)

    # Allocate new array of length LEN
    f.i32_const(ST_ARR_COUNT).i32_load().local_set(NID)
    f.i32_const(ST_ARR_ELEM_N).i32_load().local_set(DOFF)
    f.i32_const(ARR_LEN_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(LEN).i32_store()
    f.i32_const(ARR_OFF_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(DOFF).i32_store()
    f.i32_const(ST_ARR_COUNT).local_get(NID).i32_const(1).i32_add().i32_store()
    f.i32_const(ST_ARR_ELEM_N).local_get(DOFF).local_get(LEN).i32_add().i32_store()

    # Copy dst[i] = src[len - 1 - i]
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(LEN).i32_ge_s().br_if(1)
    f.local_get(SOFF).local_get(LEN).i32_const(1).i32_sub().local_get(I).i32_sub().i32_add().local_set(SIDX)
    f.i32_const(ARR_ETAG_BASE).local_get(DOFF).local_get(I).i32_add().i32_add()
    f.i32_const(ARR_ETAG_BASE).local_get(SIDX).i32_add().i32_load8_u().i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(DOFF).local_get(I).i32_add().i32_const(3).i32_shl().i32_add()
    f.i32_const(ARR_EVAL_BASE).local_get(SIDX).i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.local_get(NID)
    return f


def build_stdlib_arr_copy_within() -> WasmFunc:
    """stdlib_arr_copy_within(arr_id: i32, target: i32, start: i32, end: i32) -> i32: in-place copyWithin."""
    # params: 0=arr, 1=target, 2=start, 3=end; locals: 4=len, 5=off, 6=count, 7=tmp, 8=k
    f = WasmFunc([I32, I32, I32, I32], [I32], [(5, I32)])
    ARR, TARGET, START, END, LEN, OFF, COUNT, TMP, K = range(9)

    f.i32_const(ARR_LEN_BASE).local_get(ARR).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)
    f.i32_const(ARR_OFF_BASE).local_get(ARR).i32_const(2).i32_shl().i32_add().i32_load().local_set(OFF)

    # Normalize target, start, end against len
    for idx in (TARGET, START, END):
        f.local_get(idx).i32_const(0).i32_lt_s().if_()
        f.local_get(LEN).local_get(idx).i32_add().local_tee(idx).i32_const(0).i32_lt_s().if_()
        f.i32_const(0).local_set(idx)
        f.end()
        f.else_()
        f.local_get(idx).local_get(LEN).i32_gt_s().if_()
        f.local_get(LEN).local_set(idx)
        f.end()
        f.end()

    # count = min(end - start, len - target)
    f.local_get(END).local_get(START).i32_sub().local_set(COUNT)
    f.local_get(LEN).local_get(TARGET).i32_sub().local_set(TMP)
    f.local_get(TMP).local_get(COUNT).i32_lt_s().if_()
    f.local_get(TMP).local_set(COUNT)
    f.end()

    # If count > 0, copy elements (backwards if overlapping with start < target < start + count)
    f.local_get(COUNT).i32_const(0).i32_gt_s().if_()
    f.local_get(START).local_get(TARGET).i32_lt_s()
    f.local_get(TARGET).local_get(START).local_get(COUNT).i32_add().i32_lt_s()
    f.i32_and().if_()
    # Copy backwards: k = count - 1 down to 0
    f.local_get(COUNT).i32_const(1).i32_sub().local_set(K)
    f.block().loop()
    f.local_get(K).i32_const(0).i32_lt_s().br_if(1)
    f.i32_const(ARR_ETAG_BASE).local_get(OFF).local_get(TARGET).i32_add().local_get(K).i32_add().i32_add()
    f.i32_const(ARR_ETAG_BASE).local_get(OFF).local_get(START).i32_add().local_get(K).i32_add().i32_add().i32_load8_u().i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(OFF).local_get(TARGET).i32_add().local_get(K).i32_add().i32_const(3).i32_shl().i32_add()
    f.i32_const(ARR_EVAL_BASE).local_get(OFF).local_get(START).i32_add().local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.local_get(K).i32_const(1).i32_sub().local_set(K)
    f.br(0)
    f.end().end()
    f.else_()
    # Copy forwards: k = 0 up to count - 1
    f.i32_const(0).local_set(K)
    f.block().loop()
    f.local_get(K).local_get(COUNT).i32_ge_s().br_if(1)
    f.i32_const(ARR_ETAG_BASE).local_get(OFF).local_get(TARGET).i32_add().local_get(K).i32_add().i32_add()
    f.i32_const(ARR_ETAG_BASE).local_get(OFF).local_get(START).i32_add().local_get(K).i32_add().i32_add().i32_load8_u().i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(OFF).local_get(TARGET).i32_add().local_get(K).i32_add().i32_const(3).i32_shl().i32_add()
    f.i32_const(ARR_EVAL_BASE).local_get(OFF).local_get(START).i32_add().local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()
    f.end()
    f.end()

    f.local_get(ARR)
    return f
