from .wasm_emit import WasmFunc, I32, F64
from .layout import (
    ARR_LEN_BASE, ARR_OFF_BASE, ARR_ETAG_BASE, ARR_EVAL_BASE,
    ST_ARR_ELEM_N,
    STR_OFF_BASE, STR_LEN_BASE, STR_DATA_BASE, ST_STR_COUNT, ST_STR_PTR,
)

# ============================================================
# Additional Standard Library Built-in Algorithms
# ============================================================

def build_stdlib_str_pad() -> WasmFunc:
    """stdlib_str_pad(str_id: i32, target_len: i32, pad_char: i32, is_end: i32) -> i32: padStart (0) / padEnd (1)."""
    # params: 0=sid, 1=tlen, 2=pchar, 3=is_end; locals: 4=off, 5=len, 6=plen, 7=nid, 8=ptr, 9=pdst, 10=sdst, 11=i
    f = WasmFunc([I32, I32, I32, I32], [I32], [(8, I32)])
    SID, TLEN, PCHAR, IS_END, OFF, LEN, PLEN, NID, PTR, PDST, SDST, I = range(12)
    f.i32_const(STR_OFF_BASE).local_get(SID).i32_const(2).i32_shl().i32_add().i32_load().local_set(OFF)
    f.i32_const(STR_LEN_BASE).local_get(SID).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)
    f.local_get(TLEN).local_get(LEN).i32_le_s().if_().local_get(SID).ret().end()
    f.local_get(TLEN).local_get(LEN).i32_sub().local_set(PLEN)
    f.i32_const(ST_STR_COUNT).i32_load().local_set(NID)
    f.i32_const(ST_STR_PTR).i32_load().local_set(PTR)
    f.i32_const(STR_OFF_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(PTR).i32_store()
    f.i32_const(STR_LEN_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(TLEN).i32_store()
    f.local_get(IS_END).i32_eqz().if_()
    f.local_get(PTR).local_set(PDST)
    f.local_get(PTR).local_get(PLEN).i32_add().local_set(SDST)
    f.else_()
    f.local_get(PTR).local_set(SDST)
    f.local_get(PTR).local_get(LEN).i32_add().local_set(PDST)
    f.end()
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(PLEN).i32_ge_s().br_if(1)
    f.i32_const(STR_DATA_BASE).local_get(PDST).i32_add().local_get(I).i32_add().local_get(PCHAR).i32_store8()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(LEN).i32_ge_s().br_if(1)
    f.i32_const(STR_DATA_BASE).local_get(SDST).i32_add().local_get(I).i32_add()
    f.i32_const(STR_DATA_BASE).local_get(OFF).i32_add().local_get(I).i32_add().i32_load8_u().i32_store8()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()
    f.i32_const(ST_STR_PTR).local_get(PTR).local_get(TLEN).i32_add().i32_store()
    f.i32_const(ST_STR_COUNT).local_get(NID).i32_const(1).i32_add().i32_store()
    f.local_get(NID)
    return f


def build_stdlib_arr_unshift() -> WasmFunc:
    """stdlib_arr_unshift(arr_id: i32, tag: i32, val: f64) -> i32: prepends (tag, val) to arr_id, returns new length."""
    # params: 0=arr, 1=tag, 2=val; locals: 3=len, 4=off, 5=noff, 6=nlen, 7=k
    f = WasmFunc([I32, I32, F64], [I32], [(5, I32)])
    ARR, TAG, VAL, LEN, OFF, NOFF, NLEN, K = range(8)
    f.i32_const(ARR_LEN_BASE).local_get(ARR).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)
    f.i32_const(ARR_OFF_BASE).local_get(ARR).i32_const(2).i32_shl().i32_add().i32_load().local_set(OFF)
    f.local_get(LEN).i32_const(1).i32_add().local_set(NLEN)
    f.local_get(OFF).i32_eqz().if_()
    f.i32_const(ST_ARR_ELEM_N).i32_load().local_set(NOFF)
    f.i32_const(ST_ARR_ELEM_N).local_get(NOFF).local_get(NLEN).i32_add().i32_store()
    f.i32_const(0).local_set(K)
    f.block().loop()
    f.local_get(K).local_get(LEN).i32_ge_s().br_if(1)
    f.i32_const(ARR_ETAG_BASE).local_get(NOFF).i32_const(1).i32_add().local_get(K).i32_add().i32_add()
    f.i32_const(ARR_ETAG_BASE).local_get(OFF).local_get(K).i32_add().i32_add().i32_load8_u().i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(NOFF).i32_const(1).i32_add().local_get(K).i32_add().i32_const(3).i32_shl().i32_add()
    f.i32_const(ARR_EVAL_BASE).local_get(OFF).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()
    f.local_get(NOFF).local_set(OFF)
    f.else_()
    f.local_get(OFF).i32_const(1).i32_sub().local_set(OFF)
    f.end()
    f.i32_const(ARR_ETAG_BASE).local_get(OFF).i32_add().local_get(TAG).i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(OFF).i32_const(3).i32_shl().i32_add().local_get(VAL).f64_store()
    f.i32_const(ARR_OFF_BASE).local_get(ARR).i32_const(2).i32_shl().i32_add().local_get(OFF).i32_store()
    f.i32_const(ARR_LEN_BASE).local_get(ARR).i32_const(2).i32_shl().i32_add().local_get(NLEN).i32_store()
    f.local_get(NLEN)
    return f
