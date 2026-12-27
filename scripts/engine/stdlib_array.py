from .wasm_emit import WasmFunc, I32, F64
from .layout import *

# --- from stdlib_splice.py ---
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


# --- from stdlib_arr_extra2.py ---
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


# --- from stdlib_arr_extra3.py ---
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


# --- from stdlib_arr_extra4.py ---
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


# --- from stdlib_arr_keys.py ---
def build_stdlib_arr_keys() -> WasmFunc:
    """stdlib_arr_keys(arr_id: i32) -> i32: returns a new DOD array of indices [0, 1, ..., len-1]."""
    # params: 0=arr_id; locals: 1=len, 2=nid, 3=doff, 4=i
    f = WasmFunc([I32], [I32], [(4, I32)])
    ARR, LEN, NID, DOFF, I = range(5)

    # Load length of source array
    f.i32_const(ARR_LEN_BASE).local_get(ARR).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)

    # Allocate new DOD array of length LEN
    f.i32_const(ST_ARR_COUNT).i32_load().local_set(NID)
    f.i32_const(ST_ARR_ELEM_N).i32_load().local_set(DOFF)
    f.i32_const(ARR_LEN_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(LEN).i32_store()
    f.i32_const(ARR_OFF_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(DOFF).i32_store()
    f.i32_const(ST_ARR_COUNT).local_get(NID).i32_const(1).i32_add().i32_store()
    f.i32_const(ST_ARR_ELEM_N).local_get(DOFF).local_get(LEN).i32_add().i32_store()

    # Fill i = 0..len-1 with (TAG_NUM, f64(i))
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(LEN).i32_ge_s().br_if(1)
    f.i32_const(ARR_ETAG_BASE).local_get(DOFF).local_get(I).i32_add().i32_add()
    f.i32_const(TAG_NUM).i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(DOFF).local_get(I).i32_add().i32_const(3).i32_shl().i32_add()
    f.local_get(I).f64_convert_i32_s().f64_store()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.local_get(NID)
    return f


# --- from stdlib_arr_entries.py ---
def build_stdlib_arr_entries() -> WasmFunc:
    """stdlib_arr_entries(arr_id: i32) -> i32: returns a new DOD array of [index, value] pairs."""
    # params: 0=arr_id; locals: 1=len, 2=soff, 3=out_id, 4=out_off, 5=i, 6=pair_id, 7=pair_off, 8=res
    f = WasmFunc([I32], [I32], [(8, I32)])
    ARR, LEN, SOFF, OUT_ID, OUT_OFF, I, PAIR_ID, PAIR_OFF, RES = range(9)

    # Load length and element offset of source array
    f.i32_const(ARR_LEN_BASE).local_get(ARR).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)
    f.i32_const(ARR_OFF_BASE).local_get(ARR).i32_const(2).i32_shl().i32_add().i32_load().local_set(SOFF)

    # Allocate outer result array of length LEN, reserving max(len, 16) slots
    f.i32_const(ST_ARR_COUNT).i32_load().local_set(OUT_ID)
    f.i32_const(ST_ARR_ELEM_N).i32_load().local_set(OUT_OFF)
    f.i32_const(ARR_LEN_BASE).local_get(OUT_ID).i32_const(2).i32_shl().i32_add().local_get(LEN).i32_store()
    f.i32_const(ARR_OFF_BASE).local_get(OUT_ID).i32_const(2).i32_shl().i32_add().local_get(OUT_OFF).i32_store()
    f.i32_const(ST_ARR_COUNT).local_get(OUT_ID).i32_const(1).i32_add().i32_store()

    f.local_get(LEN).local_set(RES)
    f.local_get(RES).i32_const(16).i32_lt_s().if_()
    f.i32_const(16).local_set(RES)
    f.end()
    f.i32_const(ST_ARR_ELEM_N).local_get(OUT_OFF).local_get(RES).i32_add().i32_store()

    # Loop i = 0..len-1
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(LEN).i32_ge_s().br_if(1)

    # Allocate 2-element pair array
    f.i32_const(ST_ARR_COUNT).i32_load().local_set(PAIR_ID)
    f.i32_const(ST_ARR_ELEM_N).i32_load().local_set(PAIR_OFF)
    f.i32_const(ARR_LEN_BASE).local_get(PAIR_ID).i32_const(2).i32_shl().i32_add().i32_const(2).i32_store()
    f.i32_const(ARR_OFF_BASE).local_get(PAIR_ID).i32_const(2).i32_shl().i32_add().local_get(PAIR_OFF).i32_store()
    f.i32_const(ST_ARR_COUNT).local_get(PAIR_ID).i32_const(1).i32_add().i32_store()
    f.i32_const(ST_ARR_ELEM_N).local_get(PAIR_OFF).i32_const(2).i32_add().i32_store()

    # pair[0] = (TAG_NUM, f64(i))
    f.i32_const(ARR_ETAG_BASE).local_get(PAIR_OFF).i32_add().i32_const(TAG_NUM).i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(PAIR_OFF).i32_const(3).i32_shl().i32_add()
    f.local_get(I).f64_convert_i32_s().f64_store()

    # pair[1] = (ARR_ETAG_BASE[src_off + i], ARR_EVAL_BASE[src_off + i])
    f.i32_const(ARR_ETAG_BASE).local_get(PAIR_OFF).i32_const(1).i32_add().i32_add()
    f.i32_const(ARR_ETAG_BASE).local_get(SOFF).local_get(I).i32_add().i32_add().i32_load8_u().i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(PAIR_OFF).i32_const(1).i32_add().i32_const(3).i32_shl().i32_add()
    f.i32_const(ARR_EVAL_BASE).local_get(SOFF).local_get(I).i32_add().i32_const(3).i32_shl().i32_add().f64_load().f64_store()

    # out[i] = (TAG_ARR, f64(pair_id))
    f.i32_const(ARR_ETAG_BASE).local_get(OUT_OFF).local_get(I).i32_add().i32_add().i32_const(TAG_ARR).i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(OUT_OFF).local_get(I).i32_add().i32_const(3).i32_shl().i32_add()
    f.local_get(PAIR_ID).f64_convert_i32_s().f64_store()

    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.local_get(OUT_ID)
    return f

# --- merged from stdlib_arr_from.py ---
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

# --- merged from stdlib_flat_depth.py ---
MAX_FLAT_DEPTH = 16


def build_stdlib_arr_flat_depth(fn_self: int) -> WasmFunc:
    """stdlib_arr_flat_depth(arr_id: i32, depth: i32) -> i32.

    Flattens nested DOD arrays (TAG_ARR) recursively up to ``depth`` levels:
      - If ``depth <= 0``, returns a shallow copy of ``arr_id``.
      - Otherwise clamps ``depth`` to ``MAX_FLAT_DEPTH`` (16) to guarantee
        bounded Wasm call-stack depth, flattens 1 level into a new DOD array,
        and recurses via ``fn_self(nid, depth - 1)`` only while ``depth > 1``
        and at least one nested ``TAG_ARR`` element remains.
    """
    # params: 0=arr, 1=depth
    # locals: 2=len, 3=off, 4=nid, 5=doff, 6=nlen, 7=k, 8=tag,
    #         9=sub, 10=slen, 11=soff, 12=j, 13=stag, 14=has_arr
    f = WasmFunc([I32, I32], [I32], [(13, I32)])
    (
        ARR,
        DEPTH,
        LEN,
        OFF,
        NID,
        DOFF,
        NLEN,
        K,
        TAG,
        SUB,
        SLEN,
        SOFF,
        J,
        STAG,
        HAS_ARR,
    ) = range(15)

    # Load source array length and element offset
    f.i32_const(ARR_LEN_BASE).local_get(ARR).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)
    f.i32_const(ARR_OFF_BASE).local_get(ARR).i32_const(2).i32_shl().i32_add().i32_load().local_set(OFF)

    # Allocate destination array header & element slice start
    f.i32_const(ST_ARR_COUNT).i32_load().local_set(NID)
    f.i32_const(ST_ARR_ELEM_N).i32_load().local_set(DOFF)

    # If depth <= 0: return a shallow copy of arr_id
    f.local_get(DEPTH).i32_const(0).i32_le_s().if_()
    f.i32_const(0).local_set(K)
    f.block().loop()
    f.local_get(K).local_get(LEN).i32_ge_s().br_if(1)
    f.i32_const(ARR_ETAG_BASE).local_get(DOFF).local_get(K).i32_add().i32_add()
    f.i32_const(ARR_ETAG_BASE).local_get(OFF).local_get(K).i32_add().i32_add().i32_load8_u().i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(DOFF).local_get(K).i32_add().i32_const(3).i32_shl().i32_add()
    f.i32_const(ARR_EVAL_BASE).local_get(OFF).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()
    f.i32_const(ARR_LEN_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(LEN).i32_store()
    f.i32_const(ARR_OFF_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(DOFF).i32_store()
    f.i32_const(ST_ARR_COUNT).local_get(NID).i32_const(1).i32_add().i32_store()
    f.i32_const(ST_ARR_ELEM_N).local_get(DOFF).local_get(LEN).i32_add().i32_store()
    f.local_get(NID).ret()
    f.end()

    # Clamp depth to MAX_FLAT_DEPTH (16) for bounded Wasm stack depth
    f.local_get(DEPTH).i32_const(MAX_FLAT_DEPTH).i32_gt_s().if_()
    f.i32_const(MAX_FLAT_DEPTH).local_set(DEPTH)
    f.end()

    # Flatten 1 level into NID, tracking whether any nested TAG_ARR remains
    f.i32_const(0).local_set(NLEN)
    f.i32_const(0).local_set(HAS_ARR)
    f.i32_const(0).local_set(K)
    f.block().loop()
    f.local_get(K).local_get(LEN).i32_ge_s().br_if(1)
    f.i32_const(ARR_ETAG_BASE).local_get(OFF).local_get(K).i32_add().i32_add().i32_load8_u().local_tee(TAG)
    f.i32_const(TAG_ARR).i32_eq().if_()
    f.i32_const(ARR_EVAL_BASE).local_get(OFF).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(SUB)
    f.i32_const(ARR_LEN_BASE).local_get(SUB).i32_const(2).i32_shl().i32_add().i32_load().local_set(SLEN)
    f.i32_const(ARR_OFF_BASE).local_get(SUB).i32_const(2).i32_shl().i32_add().i32_load().local_set(SOFF)
    f.i32_const(0).local_set(J)
    f.block().loop()
    f.local_get(J).local_get(SLEN).i32_ge_s().br_if(1)
    f.i32_const(ARR_ETAG_BASE).local_get(SOFF).local_get(J).i32_add().i32_add().i32_load8_u().local_set(STAG)
    f.local_get(STAG).i32_const(TAG_ARR).i32_eq().if_()
    f.i32_const(1).local_set(HAS_ARR)
    f.end()
    f.i32_const(ARR_ETAG_BASE).local_get(DOFF).local_get(NLEN).i32_add().i32_add().local_get(STAG).i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(DOFF).local_get(NLEN).i32_add().i32_const(3).i32_shl().i32_add()
    f.i32_const(ARR_EVAL_BASE).local_get(SOFF).local_get(J).i32_add().i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.local_get(NLEN).i32_const(1).i32_add().local_set(NLEN)
    f.local_get(J).i32_const(1).i32_add().local_set(J)
    f.br(0)
    f.end().end()
    f.else_()
    f.i32_const(ARR_ETAG_BASE).local_get(DOFF).local_get(NLEN).i32_add().i32_add().local_get(TAG).i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(DOFF).local_get(NLEN).i32_add().i32_const(3).i32_shl().i32_add()
    f.i32_const(ARR_EVAL_BASE).local_get(OFF).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.local_get(NLEN).i32_const(1).i32_add().local_set(NLEN)
    f.end()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()

    # Finalize NID before any recursive call so ST_ARR_COUNT / ST_ARR_ELEM_N are up to date
    f.i32_const(ARR_LEN_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(NLEN).i32_store()
    f.i32_const(ARR_OFF_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(DOFF).i32_store()
    f.i32_const(ST_ARR_COUNT).local_get(NID).i32_const(1).i32_add().i32_store()
    f.i32_const(ST_ARR_ELEM_N).local_get(DOFF).local_get(NLEN).i32_add().i32_store()

    # Recurse if depth > 1 and nested arrays remain
    f.local_get(DEPTH).i32_const(1).i32_gt_s().local_get(HAS_ARR).i32_and().if_()
    f.local_get(NID).local_get(DEPTH).i32_const(1).i32_sub().call(fn_self).ret()
    f.end()

    f.local_get(NID)
    return f

# --- merged from stdlib_arr_includes_from.py ---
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
