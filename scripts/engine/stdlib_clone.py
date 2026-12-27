"""Recursive structuredClone(val) implementation for zerolang-js-wasm.

Standalone module providing ``build_stdlib_deep_clone(fn_self: int) -> WasmFunc``
matching the DOD array and object ABI in ``scripts/engine/layout.py``.
"""

from .wasm_emit import WasmFunc, I32, F64
from .layout import (
    ARR_LEN_BASE,
    ARR_OFF_BASE,
    ARR_ETAG_BASE,
    ARR_EVAL_BASE,
    ST_ARR_COUNT,
    ST_ARR_ELEM_N,
    OBJ_LEN_BASE,
    OBJ_PKEY_BASE,
    OBJ_PTAG_BASE,
    OBJ_PVAL_BASE,
    FN_LEAF_ALLOC_OBJ,
    TAG_ARR,
    TAG_OBJ,
)

MAX_CLONE_DEPTH = 16


def build_stdlib_deep_clone(fn_self: int) -> WasmFunc:
    """stdlib_deep_clone(tag: i32, val: f64, depth: i32) -> f64.

    Deep-clones DOD values recursively up to ``depth`` levels (clamped to
    ``MAX_CLONE_DEPTH = 16``):
      - If ``depth <= 0``, returns ``val`` unchanged.
      - If ``tag == TAG_ARR``, allocates a new ``TAG_ARR``, reserves its
        element slots (``ST_ARR_COUNT++``, ``ST_ARR_ELEM_N += len``) before
        recursing, and clones each element via ``fn_self(etag, eval, depth - 1)``.
        Returns ``f64(new_arr_id)``.
      - If ``tag == TAG_OBJ``, allocates a new ``TAG_OBJ`` via
        ``FN_LEAF_ALLOC_OBJ(-1)``, sets ``OBJ_LEN_BASE[new_obj] = olen``, and
        copies each property ``(key, tag, fn_self(ptag, pval, depth - 1))``.
        Returns ``f64(new_obj_id)``.
      - For all other tags (primitives, strings, functions, etc.), returns
        ``val`` unchanged.
    """
    # params: 0=tag(i32), 1=val(f64), 2=depth(i32)
    # locals: 3=id, 4=len, 5=off, 6=nid, 7=doff, 8=k, 9=etag, 10=pkey (i32)
    #         11=eval, 12=cval (f64)
    f = WasmFunc([I32, F64, I32], [F64], [(8, I32), (2, F64)])
    TAG, VAL, DEPTH, ID, LEN, OFF, NID, DOFF, K, ETAG, PKEY, EVAL, CVAL = range(13)

    # If depth <= 0, return val unchanged
    f.local_get(DEPTH).i32_const(0).i32_le_s().if_()
    f.local_get(VAL).ret()
    f.end()

    # Clamp depth to MAX_CLONE_DEPTH (16) for bounded Wasm stack depth
    f.local_get(DEPTH).i32_const(MAX_CLONE_DEPTH).i32_gt_s().if_()
    f.i32_const(MAX_CLONE_DEPTH).local_set(DEPTH)
    f.end()

    # Case 1: TAG_ARR
    f.local_get(TAG).i32_const(TAG_ARR).i32_eq().if_()
    f.local_get(VAL).i32_trunc_f64_s().local_set(ID)
    f.i32_const(ARR_LEN_BASE).local_get(ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)
    f.i32_const(ARR_OFF_BASE).local_get(ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(OFF)

    # Allocate new array header & reserve element slice BEFORE recursing
    f.i32_const(ST_ARR_COUNT).i32_load().local_set(NID)
    f.i32_const(ST_ARR_ELEM_N).i32_load().local_set(DOFF)
    f.i32_const(ARR_LEN_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(LEN).i32_store()
    f.i32_const(ARR_OFF_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(DOFF).i32_store()
    f.i32_const(ST_ARR_COUNT).local_get(NID).i32_const(1).i32_add().i32_store()
    f.i32_const(ST_ARR_ELEM_N).local_get(DOFF).local_get(LEN).i32_add().i32_store()

    # Clone each element recursively
    f.i32_const(0).local_set(K)
    f.block().loop()
    f.local_get(K).local_get(LEN).i32_ge_s().br_if(1)
    f.i32_const(ARR_ETAG_BASE).local_get(OFF).local_get(K).i32_add().i32_add().i32_load8_u().local_set(ETAG)
    f.i32_const(ARR_EVAL_BASE).local_get(OFF).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_load().local_set(EVAL)
    f.local_get(ETAG).local_get(EVAL).local_get(DEPTH).i32_const(1).i32_sub().call(fn_self).local_set(CVAL)
    f.i32_const(ARR_ETAG_BASE).local_get(DOFF).local_get(K).i32_add().i32_add().local_get(ETAG).i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(DOFF).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().local_get(CVAL).f64_store()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()

    f.local_get(NID).f64_convert_i32_s().ret()
    f.end()

    # Case 2: TAG_OBJ
    f.local_get(TAG).i32_const(TAG_OBJ).i32_eq().if_()
    f.local_get(VAL).i32_trunc_f64_s().local_set(ID)
    f.i32_const(OBJ_LEN_BASE).local_get(ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)

    # Allocate new object via FN_LEAF_ALLOC_OBJ(-1) and set its property count
    f.i32_const(-1).call(FN_LEAF_ALLOC_OBJ).local_set(NID)
    f.i32_const(OBJ_LEN_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(LEN).i32_store()

    f.local_get(ID).i32_const(4).i32_shl().local_set(OFF)
    f.local_get(NID).i32_const(4).i32_shl().local_set(DOFF)

    # Clone each property recursively
    f.i32_const(0).local_set(K)
    f.block().loop()
    f.local_get(K).local_get(LEN).i32_ge_s().br_if(1)
    f.i32_const(OBJ_PKEY_BASE).local_get(OFF).local_get(K).i32_add().i32_add().i32_load8_u().local_set(PKEY)
    f.i32_const(OBJ_PTAG_BASE).local_get(OFF).local_get(K).i32_add().i32_add().i32_load8_u().local_set(ETAG)
    f.i32_const(OBJ_PVAL_BASE).local_get(OFF).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_load().local_set(EVAL)
    f.local_get(ETAG).local_get(EVAL).local_get(DEPTH).i32_const(1).i32_sub().call(fn_self).local_set(CVAL)
    f.i32_const(OBJ_PKEY_BASE).local_get(DOFF).local_get(K).i32_add().i32_add().local_get(PKEY).i32_store8()
    f.i32_const(OBJ_PTAG_BASE).local_get(DOFF).local_get(K).i32_add().i32_add().local_get(ETAG).i32_store8()
    f.i32_const(OBJ_PVAL_BASE).local_get(DOFF).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().local_get(CVAL).f64_store()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()

    f.local_get(NID).f64_convert_i32_s().ret()
    f.end()

    # All other tags: return val unchanged
    f.local_get(VAL)
    return f
