from .wasm_emit import WasmFunc, I32, F64
from .layout import (
    ARR_LEN_BASE, ARR_OFF_BASE, ARR_ETAG_BASE, ARR_EVAL_BASE,
    OBJ_LEN_BASE, OBJ_PKEY_BASE, OBJ_PTAG_BASE, OBJ_PVAL_BASE,
    SYM_OFF_BASE, SYM_LEN_BASE, ST_ARR_COUNT, ST_ARR_ELEM_N,
    TAG_STR, FN_STR_ALLOC,
)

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


def build_stdlib_obj_iter() -> WasmFunc:
    """stdlib_obj_iter(obj_id: i32, kind: i32) -> i32: kind=0 -> Object.keys, kind=1 -> Object.values (returns arr_id)."""
    # params: 0=obj_id, 1=kind; locals: 2=len, 3=arr_id, 4=off, 5=k, 6=sym, 7=sid
    f = WasmFunc([I32, I32], [I32], [(6, I32)])
    OBJ, KIND, LEN, AID, OFF, K, SYM, SID = range(8)
    f.i32_const(OBJ_LEN_BASE).local_get(OBJ).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)
    f.i32_const(ST_ARR_COUNT).i32_load().local_set(AID)
    f.i32_const(ST_ARR_ELEM_N).i32_load().local_set(OFF)
    f.i32_const(ARR_LEN_BASE).local_get(AID).i32_const(2).i32_shl().i32_add().local_get(LEN).i32_store()
    f.i32_const(ARR_OFF_BASE).local_get(AID).i32_const(2).i32_shl().i32_add().local_get(OFF).i32_store()
    f.i32_const(ST_ARR_COUNT).local_get(AID).i32_const(1).i32_add().i32_store()
    f.i32_const(ST_ARR_ELEM_N).local_get(OFF).local_get(LEN).i32_add().i32_store()
    f.i32_const(0).local_set(K)
    f.block().loop()
    f.local_get(K).local_get(LEN).i32_ge_s().br_if(1)
    f.local_get(KIND).i32_eqz().if_()
    # Object.keys
    f.i32_const(OBJ_PKEY_BASE).local_get(OBJ).i32_const(4).i32_shl().local_get(K).i32_add().i32_add().i32_load8_u().local_set(SYM)
    f.i32_const(SYM_OFF_BASE).local_get(SYM).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(SYM_LEN_BASE).local_get(SYM).i32_const(2).i32_shl().i32_add().i32_load()
    f.call(FN_STR_ALLOC).local_set(SID)
    f.i32_const(ARR_ETAG_BASE).local_get(OFF).local_get(K).i32_add().i32_add().i32_const(TAG_STR).i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(OFF).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().local_get(SID).f64_convert_i32_s().f64_store()
    f.else_()
    # Object.values
    f.i32_const(ARR_ETAG_BASE).local_get(OFF).local_get(K).i32_add().i32_add()
    f.i32_const(OBJ_PTAG_BASE).local_get(OBJ).i32_const(4).i32_shl().local_get(K).i32_add().i32_add().i32_load8_u().i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(OFF).local_get(K).i32_add().i32_const(3).i32_shl().i32_add()
    f.i32_const(OBJ_PVAL_BASE).local_get(OBJ).i32_const(4).i32_shl().local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.end()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()
    f.local_get(AID)
    return f
