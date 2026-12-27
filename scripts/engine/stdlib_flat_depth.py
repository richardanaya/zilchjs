"""Recursive Array.prototype.flat(depth) implementation for zerolang-js-wasm.

Standalone module providing ``build_stdlib_arr_flat_depth(fn_self: int) -> WasmFunc``
matching the DOD array ABI in ``scripts/engine/stdlib.py``.
"""

from .wasm_emit import WasmFunc, I32
from .layout import (
    ARR_LEN_BASE,
    ARR_OFF_BASE,
    ARR_ETAG_BASE,
    ARR_EVAL_BASE,
    ST_ARR_COUNT,
    ST_ARR_ELEM_N,
    TAG_ARR,
)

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
