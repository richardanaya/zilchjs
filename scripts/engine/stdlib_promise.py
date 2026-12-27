from .wasm_emit import WasmFunc, I32, F64
from .layout import *

# --- merged from stdlib_promise_all.py ---


def build_stdlib_promise_all() -> WasmFunc:
    """stdlib_promise_all(arr_id: i32) -> i32: Promise.all(arr).

    Allocates a new DOD array `out_arr` of length `ARR_LEN_BASE[arr_id]`.
    For each element `k` of `arr_id`:
      - if `etag == TAG_PROM`, unwraps `(PROM_TAG_BASE[p], PROM_VAL_BASE[p])` into `out_arr[k]`;
      - otherwise copies `(etag, eval)` directly into `out_arr[k]`.
    Allocates a new resolved Promise (`pid = ST_PROM_COUNT++`) with
    `PROM_TAG_BASE[pid] = TAG_ARR` and `PROM_VAL_BASE[pid] = f64(out_arr)`,
    and returns `pid`.
    """
    # params: 0=arr_id; locals: 1=len, 2=soff, 3=nid, 4=doff, 5=k, 6=etag, 7=pid
    f = WasmFunc([I32], [I32], [(7, I32)])
    ARR_ID, LEN, SOFF, NID, DOFF, K, ETAG, PID = range(8)

    # Read source array length and element offset
    f.i32_const(ARR_LEN_BASE).local_get(ARR_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)
    f.i32_const(ARR_OFF_BASE).local_get(ARR_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(SOFF)

    # Allocate output array (nid, doff)
    f.i32_const(ST_ARR_COUNT).i32_load().local_set(NID)
    f.i32_const(ST_ARR_ELEM_N).i32_load().local_set(DOFF)
    f.i32_const(ARR_LEN_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(LEN).i32_store()
    f.i32_const(ARR_OFF_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(DOFF).i32_store()
    f.i32_const(ST_ARR_COUNT).local_get(NID).i32_const(1).i32_add().i32_store()
    f.i32_const(ST_ARR_ELEM_N).local_get(DOFF).local_get(LEN).i32_add().i32_store()

    # Copy / unwrap each element k in 0..len-1
    f.i32_const(0).local_set(K)
    f.block().loop()
    f.local_get(K).local_get(LEN).i32_ge_s().br_if(1)

    f.i32_const(ARR_ETAG_BASE).local_get(SOFF).local_get(K).i32_add().i32_add().i32_load8_u().local_set(ETAG)

    f.local_get(ETAG).i32_const(TAG_PROM).i32_eq().if_()
    # Unwrap Promise element: pid = i32(ARR_EVAL_BASE[soff + k])
    f.i32_const(ARR_EVAL_BASE).local_get(SOFF).local_get(K).i32_add().i32_const(3).i32_shl().i32_add()
    f.f64_load().i32_trunc_f64_s().local_set(PID)
    f.i32_const(ARR_ETAG_BASE).local_get(DOFF).local_get(K).i32_add().i32_add()
    f.i32_const(PROM_TAG_BASE).local_get(PID).i32_add().i32_load8_u().i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(DOFF).local_get(K).i32_add().i32_const(3).i32_shl().i32_add()
    f.i32_const(PROM_VAL_BASE).local_get(PID).i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.else_()
    # Copy non-Promise element directly
    f.i32_const(ARR_ETAG_BASE).local_get(DOFF).local_get(K).i32_add().i32_add()
    f.local_get(ETAG).i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(DOFF).local_get(K).i32_add().i32_const(3).i32_shl().i32_add()
    f.i32_const(ARR_EVAL_BASE).local_get(SOFF).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.end()

    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()

    # Allocate resolved Promise wrapping out_arr (nid)
    f.i32_const(ST_PROM_COUNT).i32_load().local_set(PID)
    f.i32_const(ST_PROM_COUNT).local_get(PID).i32_const(1).i32_add().i32_store()
    f.i32_const(PROM_TAG_BASE).local_get(PID).i32_add().i32_const(TAG_ARR).i32_store8()
    f.i32_const(PROM_VAL_BASE).local_get(PID).i32_const(3).i32_shl().i32_add().local_get(NID).f64_convert_i32_s().f64_store()

    f.local_get(PID)
    return f

# --- merged from stdlib_promise_ext.py ---


def build_stdlib_promise_all_settled() -> WasmFunc:
    """stdlib_promise_all_settled(arr_id: i32) -> i32: Promise.allSettled(arr).

    Allocates a new DOD array `out_arr` of length `ARR_LEN_BASE[arr_id]`.
    For each element `k` of `arr_id`:
      - unwraps `TAG_PROM` via `(PROM_TAG_BASE[p], PROM_VAL_BASE[p])` (or uses
        the element directly if not a Promise),
      - allocates a result object `{ status: "fulfilled", value: unwrapped }`,
      - stores `(TAG_OBJ, f64(obj_id))` in `out_arr[k]`.
    Allocates a new resolved Promise (`pid = ST_PROM_COUNT++`) with
    `PROM_TAG_BASE[pid] = TAG_ARR` and `PROM_VAL_BASE[pid] = f64(out_arr)`,
    and returns `pid`.
    """
    # params: 0=ARR_ID
    # locals (I32): 1=LEN, 2=SOFF, 3=NID, 4=DOFF, 5=K, 6=ETAG, 7=PID,
    #               8=OBJ, 9=OBASE, 10=SYM_STATUS, 11=SYM_VALUE, 12=STR_FULFILLED, 13=UTAG
    # locals (F64): 14=UVAL
    f = WasmFunc([I32], [I32], [(13, I32), (1, F64)])
    (
        ARR_ID, LEN, SOFF, NID, DOFF, K, ETAG, PID,
        OBJ, OBASE, SYM_STATUS, SYM_VALUE, STR_FULFILLED, UTAG, UVAL,
    ) = range(15)

    def write_scratch(text: str):
        for idx, ch in enumerate(text.encode("ascii")):
            f.i32_const(ERR_SCRATCH + idx).i32_const(ch).i32_store8()

    # Read source array length and element offset
    f.i32_const(ARR_LEN_BASE).local_get(ARR_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)
    f.i32_const(ARR_OFF_BASE).local_get(ARR_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(SOFF)

    # Allocate output array (nid, doff)
    f.i32_const(ST_ARR_COUNT).i32_load().local_set(NID)
    f.i32_const(ST_ARR_ELEM_N).i32_load().local_set(DOFF)
    f.i32_const(ARR_LEN_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(LEN).i32_store()
    f.i32_const(ARR_OFF_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(DOFF).i32_store()
    f.i32_const(ST_ARR_COUNT).local_get(NID).i32_const(1).i32_add().i32_store()
    f.i32_const(ST_ARR_ELEM_N).local_get(DOFF).local_get(LEN).i32_add().i32_store()

    # Intern "status", "value" and allocate "fulfilled" once before the loop
    write_scratch("status")
    f.i32_const(ERR_SCRATCH).i32_const(6).call(FN_INTERN_IDENT).local_set(SYM_STATUS)

    write_scratch("value")
    f.i32_const(ERR_SCRATCH).i32_const(5).call(FN_INTERN_IDENT).local_set(SYM_VALUE)

    write_scratch("fulfilled")
    f.i32_const(ERR_SCRATCH).i32_const(9).call(FN_STR_ALLOC).local_set(STR_FULFILLED)

    # For each element k in 0..len-1
    f.i32_const(0).local_set(K)
    f.block().loop()
    f.local_get(K).local_get(LEN).i32_ge_s().br_if(1)

    f.i32_const(ARR_ETAG_BASE).local_get(SOFF).local_get(K).i32_add().i32_add().i32_load8_u().local_set(ETAG)

    f.local_get(ETAG).i32_const(TAG_PROM).i32_eq().if_()
    # Unwrap Promise element
    f.i32_const(ARR_EVAL_BASE).local_get(SOFF).local_get(K).i32_add().i32_const(3).i32_shl().i32_add()
    f.f64_load().i32_trunc_f64_s().local_set(PID)
    f.i32_const(PROM_TAG_BASE).local_get(PID).i32_add().i32_load8_u().local_set(UTAG)
    f.i32_const(PROM_VAL_BASE).local_get(PID).i32_const(3).i32_shl().i32_add().f64_load().local_set(UVAL)
    f.else_()
    # Use non-Promise element directly
    f.local_get(ETAG).local_set(UTAG)
    f.i32_const(ARR_EVAL_BASE).local_get(SOFF).local_get(K).i32_add().i32_const(3).i32_shl().i32_add()
    f.f64_load().local_set(UVAL)
    f.end()

    # Allocate result object { status: "fulfilled", value: unwrapped }
    f.i32_const(-1).call(FN_LEAF_ALLOC_OBJ).local_set(OBJ)
    f.local_get(OBJ).i32_const(4).i32_shl().local_set(OBASE)

    # Prop 0: status = "fulfilled"
    f.i32_const(OBJ_PKEY_BASE).local_get(OBASE).i32_add().local_get(SYM_STATUS).i32_store8()
    f.i32_const(OBJ_PTAG_BASE).local_get(OBASE).i32_add().i32_const(TAG_STR).i32_store8()
    f.i32_const(OBJ_PVAL_BASE).local_get(OBASE).i32_const(3).i32_shl().i32_add()
    f.local_get(STR_FULFILLED).f64_convert_i32_s().f64_store()

    # Prop 1: value = (UTAG, UVAL)
    f.i32_const(OBJ_PKEY_BASE).local_get(OBASE).i32_const(1).i32_add().i32_add().local_get(SYM_VALUE).i32_store8()
    f.i32_const(OBJ_PTAG_BASE).local_get(OBASE).i32_const(1).i32_add().i32_add().local_get(UTAG).i32_store8()
    f.i32_const(OBJ_PVAL_BASE).local_get(OBASE).i32_const(1).i32_add().i32_const(3).i32_shl().i32_add()
    f.local_get(UVAL).f64_store()

    # OBJ_LEN[obj] = 2
    f.i32_const(OBJ_LEN_BASE).local_get(OBJ).i32_const(2).i32_shl().i32_add().i32_const(2).i32_store()

    # out_arr[k] = (TAG_OBJ, f64(OBJ))
    f.i32_const(ARR_ETAG_BASE).local_get(DOFF).local_get(K).i32_add().i32_add().i32_const(TAG_OBJ).i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(DOFF).local_get(K).i32_add().i32_const(3).i32_shl().i32_add()
    f.local_get(OBJ).f64_convert_i32_s().f64_store()

    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()

    # Allocate resolved Promise wrapping out_arr (nid)
    f.i32_const(ST_PROM_COUNT).i32_load().local_set(PID)
    f.i32_const(ST_PROM_COUNT).local_get(PID).i32_const(1).i32_add().i32_store()
    f.i32_const(PROM_TAG_BASE).local_get(PID).i32_add().i32_const(TAG_ARR).i32_store8()
    f.i32_const(PROM_VAL_BASE).local_get(PID).i32_const(3).i32_shl().i32_add().local_get(NID).f64_convert_i32_s().f64_store()

    f.local_get(PID)
    return f


def build_stdlib_promise_race() -> WasmFunc:
    """stdlib_promise_race(arr_id: i32) -> i32: Promise.race(arr).

    If `ARR_LEN_BASE[arr_id] > 0`, unwraps element `0` (reading `PROM_TAG_BASE[p]`
    and `PROM_VAL_BASE[p]` if `TAG_PROM`, else using element `0` directly) and
    returns a newly allocated `TAG_PROM` with that value.
    If `len == 0`, returns a `TAG_PROM` resolved with `TAG_UNDEF`.
    """
    # params: 0=ARR_ID; locals: 1=LEN, 2=SOFF, 3=ETAG, 4=SRC_PID, 5=PID
    f = WasmFunc([I32], [I32], [(5, I32)])
    ARR_ID, LEN, SOFF, ETAG, SRC_PID, PID = range(6)

    # Read source array length
    f.i32_const(ARR_LEN_BASE).local_get(ARR_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)

    # Allocate result Promise (pid = ST_PROM_COUNT++)
    f.i32_const(ST_PROM_COUNT).i32_load().local_set(PID)
    f.i32_const(ST_PROM_COUNT).local_get(PID).i32_const(1).i32_add().i32_store()

    f.local_get(LEN).i32_const(0).i32_gt_s().if_()
    f.i32_const(ARR_OFF_BASE).local_get(ARR_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(SOFF)
    f.i32_const(ARR_ETAG_BASE).local_get(SOFF).i32_add().i32_load8_u().local_set(ETAG)

    f.local_get(ETAG).i32_const(TAG_PROM).i32_eq().if_()
    # Unwrap Promise at index 0
    f.i32_const(ARR_EVAL_BASE).local_get(SOFF).i32_const(3).i32_shl().i32_add()
    f.f64_load().i32_trunc_f64_s().local_set(SRC_PID)
    f.i32_const(PROM_TAG_BASE).local_get(PID).i32_add()
    f.i32_const(PROM_TAG_BASE).local_get(SRC_PID).i32_add().i32_load8_u().i32_store8()
    f.i32_const(PROM_VAL_BASE).local_get(PID).i32_const(3).i32_shl().i32_add()
    f.i32_const(PROM_VAL_BASE).local_get(SRC_PID).i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.else_()
    # Use element 0 directly
    f.i32_const(PROM_TAG_BASE).local_get(PID).i32_add().local_get(ETAG).i32_store8()
    f.i32_const(PROM_VAL_BASE).local_get(PID).i32_const(3).i32_shl().i32_add()
    f.i32_const(ARR_EVAL_BASE).local_get(SOFF).i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.end()
    f.else_()
    # Empty array -> TAG_UNDEF
    f.i32_const(PROM_TAG_BASE).local_get(PID).i32_add().i32_const(TAG_UNDEF).i32_store8()
    f.i32_const(PROM_VAL_BASE).local_get(PID).i32_const(3).i32_shl().i32_add().f64_const(0.0).f64_store()
    f.end()

    f.local_get(PID)
    return f

# --- merged from stdlib_promise_2024.py ---


def build_stdlib_promise_any() -> WasmFunc:
    """stdlib_promise_any(arr_id: i32) -> i32: Promise.any(arr).

    If `ARR_LEN_BASE[arr_id] > 0`, unwraps element `0` (reading `PROM_TAG_BASE[p]`
    and `PROM_VAL_BASE[p]` if `TAG_PROM`, else using element `0` directly) and
    returns a newly allocated `TAG_PROM` with that value.
    If `len == 0`, returns a `TAG_PROM` resolved with `TAG_UNDEF`.
    """
    # params: 0=ARR_ID; locals: 1=LEN, 2=SOFF, 3=ETAG, 4=SRC_PID, 5=PID
    f = WasmFunc([I32], [I32], [(5, I32)])
    ARR_ID, LEN, SOFF, ETAG, SRC_PID, PID = range(6)

    # Read source array length
    f.i32_const(ARR_LEN_BASE).local_get(ARR_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)

    # Allocate result Promise (pid = ST_PROM_COUNT++)
    f.i32_const(ST_PROM_COUNT).i32_load().local_set(PID)
    f.i32_const(ST_PROM_COUNT).local_get(PID).i32_const(1).i32_add().i32_store()

    f.local_get(LEN).i32_const(0).i32_gt_s().if_()
    f.i32_const(ARR_OFF_BASE).local_get(ARR_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(SOFF)
    f.i32_const(ARR_ETAG_BASE).local_get(SOFF).i32_add().i32_load8_u().local_set(ETAG)

    f.local_get(ETAG).i32_const(TAG_PROM).i32_eq().if_()
    # Unwrap Promise at index 0
    f.i32_const(ARR_EVAL_BASE).local_get(SOFF).i32_const(3).i32_shl().i32_add()
    f.f64_load().i32_trunc_f64_s().local_set(SRC_PID)
    f.i32_const(PROM_TAG_BASE).local_get(PID).i32_add()
    f.i32_const(PROM_TAG_BASE).local_get(SRC_PID).i32_add().i32_load8_u().i32_store8()
    f.i32_const(PROM_VAL_BASE).local_get(PID).i32_const(3).i32_shl().i32_add()
    f.i32_const(PROM_VAL_BASE).local_get(SRC_PID).i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.else_()
    # Use element 0 directly
    f.i32_const(PROM_TAG_BASE).local_get(PID).i32_add().local_get(ETAG).i32_store8()
    f.i32_const(PROM_VAL_BASE).local_get(PID).i32_const(3).i32_shl().i32_add()
    f.i32_const(ARR_EVAL_BASE).local_get(SOFF).i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.end()
    f.else_()
    # Empty array -> TAG_UNDEF
    f.i32_const(PROM_TAG_BASE).local_get(PID).i32_add().i32_const(TAG_UNDEF).i32_store8()
    f.i32_const(PROM_VAL_BASE).local_get(PID).i32_const(3).i32_shl().i32_add().f64_const(0.0).f64_store()
    f.end()

    f.local_get(PID)
    return f
