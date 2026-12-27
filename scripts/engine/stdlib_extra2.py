from .wasm_emit import WasmFunc, I32, F64
from .layout import (
    ARR_LEN_BASE, ARR_OFF_BASE, ARR_ETAG_BASE, ARR_EVAL_BASE,
    STR_OFF_BASE, STR_LEN_BASE, STR_DATA_BASE,
    FN_LEAF_IS_WS, FN_LEAF_STRICT_EQ, FN_STR_ALLOC,
)

# ============================================================
# Additional Standard Library Built-in Algorithms (Part 2)
# ============================================================

def build_stdlib_str_trim_side() -> WasmFunc:
    """stdlib_str_trim_side(str_id: i32, mode: i32) -> i32: mode=0 trimStart, 1=trimEnd, 2=trim."""
    # params: 0=sid, 1=mode; locals: 2=start, 3=end
    f = WasmFunc([I32, I32], [I32], [(2, I32)])
    SID, MODE, START, END = range(4)
    f.i32_const(STR_OFF_BASE).local_get(SID).i32_const(2).i32_shl().i32_add().i32_load().i32_const(STR_DATA_BASE).i32_add().local_set(START)
    f.local_get(START).i32_const(STR_LEN_BASE).local_get(SID).i32_const(2).i32_shl().i32_add().i32_load().i32_add().local_set(END)
    f.local_get(MODE).i32_eqz().local_get(MODE).i32_const(2).i32_eq().i32_or().if_()
    f.block().loop()
    f.local_get(START).local_get(END).i32_ge_s().br_if(1)
    f.local_get(START).i32_load8_u().call(FN_LEAF_IS_WS).i32_eqz().br_if(1)
    f.local_get(START).i32_const(1).i32_add().local_set(START)
    f.br(0)
    f.end().end()
    f.end()
    f.local_get(MODE).i32_const(1).i32_eq().local_get(MODE).i32_const(2).i32_eq().i32_or().if_()
    f.block().loop()
    f.local_get(END).local_get(START).i32_le_s().br_if(1)
    f.local_get(END).i32_const(1).i32_sub().i32_load8_u().call(FN_LEAF_IS_WS).i32_eqz().br_if(1)
    f.local_get(END).i32_const(1).i32_sub().local_set(END)
    f.br(0)
    f.end().end()
    f.end()
    f.local_get(START).local_get(END).local_get(START).i32_sub().call(FN_STR_ALLOC)
    return f


def build_stdlib_arr_last_indexof() -> WasmFunc:
    """stdlib_arr_last_indexof(arr_id: i32, tag: i32, val: f64) -> i32: scans backwards from len-1 to 0, returns index or -1."""
    # params: 0=arr, 1=tag, 2=val; locals: 3=off, 4=k
    f = WasmFunc([I32, I32, F64], [I32], [(2, I32)])
    ARR, TAG, VAL, OFF, K = range(5)
    f.i32_const(ARR_OFF_BASE).local_get(ARR).i32_const(2).i32_shl().i32_add().i32_load().local_set(OFF)
    f.i32_const(ARR_LEN_BASE).local_get(ARR).i32_const(2).i32_shl().i32_add().i32_load().i32_const(1).i32_sub().local_set(K)
    f.block().loop()
    f.local_get(K).i32_const(0).i32_lt_s().br_if(1)
    f.i32_const(ARR_ETAG_BASE).local_get(OFF).local_get(K).i32_add().i32_add().i32_load8_u()
    f.i32_const(ARR_EVAL_BASE).local_get(OFF).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_load()
    f.local_get(TAG).local_get(VAL).call(FN_LEAF_STRICT_EQ).if_()
    f.local_get(K).ret()
    f.end()
    f.local_get(K).i32_const(1).i32_sub().local_set(K)
    f.br(0)
    f.end().end()
    f.i32_const(-1)
    return f
