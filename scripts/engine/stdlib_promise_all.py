from .wasm_emit import WasmFunc, I32
from .layout import (
    TAG_ARR,
    TAG_PROM,
    ARR_LEN_BASE,
    ARR_OFF_BASE,
    ARR_ETAG_BASE,
    ARR_EVAL_BASE,
    ST_ARR_COUNT,
    ST_ARR_ELEM_N,
    ST_PROM_COUNT,
    PROM_TAG_BASE,
    PROM_VAL_BASE,
)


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
