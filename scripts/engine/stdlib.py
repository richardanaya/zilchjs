from .wasm_emit import WasmFunc, I32, F64
from .layout import ARR_LEN_BASE, ARR_OFF_BASE, ARR_ETAG_BASE, ARR_EVAL_BASE

# ============================================================
# Standard Library Built-in Algorithms (extracted from vm_exec
# to keep the hot interpreter loop compact)
# ============================================================

def build_stdlib_arr_sort() -> WasmFunc:
    """stdlib_arr_sort(arr_id: i32) -> i32: in-place ascending insertion sort on DOD array."""
    # params: 0=arr_id; locals: 1=len, 2=off, 3=k, 4=idx, 5=ta; f64: 6=va, 7=vb
    f = WasmFunc([I32], [I32], [(5, I32), (2, F64)])
    ARR, LEN, OFF, K, IDX, TA, VA, VB = range(8)
    f.i32_const(ARR_LEN_BASE).local_get(ARR).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)
    f.i32_const(ARR_OFF_BASE).local_get(ARR).i32_const(2).i32_shl().i32_add().i32_load().local_set(OFF)
    f.i32_const(1).local_set(K)
    f.block().loop()
    f.local_get(K).local_get(LEN).i32_ge_s().br_if(1)
    f.i32_const(ARR_ETAG_BASE).local_get(OFF).local_get(K).i32_add().i32_add().i32_load8_u().local_set(TA)
    f.i32_const(ARR_EVAL_BASE).local_get(OFF).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_load().local_set(VA)
    f.local_get(K).i32_const(1).i32_sub().local_set(IDX)
    f.block().loop()
    f.local_get(IDX).i32_const(0).i32_lt_s().br_if(1)
    f.i32_const(ARR_EVAL_BASE).local_get(OFF).local_get(IDX).i32_add().i32_const(3).i32_shl().i32_add().f64_load().local_tee(VB)
    f.local_get(VA).f64_le().br_if(1)
    f.i32_const(ARR_ETAG_BASE).local_get(OFF).local_get(IDX).i32_add().i32_const(1).i32_add().i32_add()
    f.i32_const(ARR_ETAG_BASE).local_get(OFF).local_get(IDX).i32_add().i32_add().i32_load8_u().i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(OFF).local_get(IDX).i32_add().i32_const(1).i32_add().i32_const(3).i32_shl().i32_add()
    f.local_get(VB).f64_store()
    f.local_get(IDX).i32_const(1).i32_sub().local_set(IDX)
    f.br(0)
    f.end().end()
    f.i32_const(ARR_ETAG_BASE).local_get(OFF).local_get(IDX).i32_add().i32_const(1).i32_add().i32_add().local_get(TA).i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(OFF).local_get(IDX).i32_add().i32_const(1).i32_add().i32_const(3).i32_shl().i32_add().local_get(VA).f64_store()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()
    f.local_get(ARR)
    return f
