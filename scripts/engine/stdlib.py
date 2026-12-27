from .wasm_emit import WasmFunc, I32, F64
from .layout import (
    ARR_LEN_BASE, ARR_OFF_BASE, ARR_ETAG_BASE, ARR_EVAL_BASE,
    OBJ_LEN_BASE, OBJ_PKEY_BASE, OBJ_PTAG_BASE, OBJ_PVAL_BASE,
    SYM_OFF_BASE, SYM_LEN_BASE, ST_ARR_COUNT, ST_ARR_ELEM_N,
    STR_OFF_BASE, STR_LEN_BASE, STR_DATA_BASE, ST_STR_COUNT, ST_STR_PTR,
    TAG_STR, TAG_ARR, FN_STR_ALLOC,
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
    f.local_get(KIND).i32_const(1).i32_eq().if_()
    # Object.values
    f.i32_const(ARR_ETAG_BASE).local_get(OFF).local_get(K).i32_add().i32_add()
    f.i32_const(OBJ_PTAG_BASE).local_get(OBJ).i32_const(4).i32_shl().local_get(K).i32_add().i32_add().i32_load8_u().i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(OFF).local_get(K).i32_add().i32_const(3).i32_shl().i32_add()
    f.i32_const(OBJ_PVAL_BASE).local_get(OBJ).i32_const(4).i32_shl().local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.else_()
    # Object.entries: allocate 2-element [key_str, val] pair array
    f.i32_const(OBJ_PKEY_BASE).local_get(OBJ).i32_const(4).i32_shl().local_get(K).i32_add().i32_add().i32_load8_u().local_set(SYM)
    f.i32_const(SYM_OFF_BASE).local_get(SYM).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(SYM_LEN_BASE).local_get(SYM).i32_const(2).i32_shl().i32_add().i32_load()
    f.call(FN_STR_ALLOC).local_set(SID)
    f.i32_const(ST_ARR_COUNT).i32_load().local_set(SYM)  # pair_arr_id
    f.i32_const(ST_ARR_COUNT).local_get(SYM).i32_const(1).i32_add().i32_store()
    # Pair elem off = ST_ARR_ELEM_N
    f.i32_const(ARR_LEN_BASE).local_get(SYM).i32_const(2).i32_shl().i32_add().i32_const(2).i32_store()
    f.i32_const(ARR_OFF_BASE).local_get(SYM).i32_const(2).i32_shl().i32_add().i32_const(ST_ARR_ELEM_N).i32_load().i32_store()
    f.i32_const(ARR_ETAG_BASE).i32_const(ST_ARR_ELEM_N).i32_load().i32_add().i32_const(TAG_STR).i32_store8()
    f.i32_const(ARR_EVAL_BASE).i32_const(ST_ARR_ELEM_N).i32_load().i32_const(3).i32_shl().i32_add().local_get(SID).f64_convert_i32_s().f64_store()
    f.i32_const(ARR_ETAG_BASE).i32_const(ST_ARR_ELEM_N).i32_load().i32_const(1).i32_add().i32_add()
    f.i32_const(OBJ_PTAG_BASE).local_get(OBJ).i32_const(4).i32_shl().local_get(K).i32_add().i32_add().i32_load8_u().i32_store8()
    f.i32_const(ARR_EVAL_BASE).i32_const(ST_ARR_ELEM_N).i32_load().i32_const(1).i32_add().i32_const(3).i32_shl().i32_add()
    f.i32_const(OBJ_PVAL_BASE).local_get(OBJ).i32_const(4).i32_shl().local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.i32_const(ST_ARR_ELEM_N).i32_const(ST_ARR_ELEM_N).i32_load().i32_const(2).i32_add().i32_store()
    f.i32_const(ARR_ETAG_BASE).local_get(OFF).local_get(K).i32_add().i32_add().i32_const(TAG_ARR).i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(OFF).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().local_get(SYM).f64_convert_i32_s().f64_store()
    f.end()
    f.end()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()
    f.local_get(AID)
    return f


def build_stdlib_str_case() -> WasmFunc:
    """stdlib_str_case(str_id: i32, to_upper: i32) -> i32: ASCII toLowerCase (0) / toUpperCase (1)."""
    # params: 0=sid, 1=upper; locals: 2=off, 3=len, 4=nid, 5=ptr, 6=i, 7=c
    f = WasmFunc([I32, I32], [I32], [(6, I32)])
    SID, UPPER, OFF, LEN, NID, PTR, I, C = range(8)
    f.i32_const(STR_OFF_BASE).local_get(SID).i32_const(2).i32_shl().i32_add().i32_load().local_set(OFF)
    f.i32_const(STR_LEN_BASE).local_get(SID).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)
    f.i32_const(ST_STR_COUNT).i32_load().local_set(NID)
    f.i32_const(ST_STR_PTR).i32_load().local_set(PTR)
    f.i32_const(STR_OFF_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(PTR).i32_store()
    f.i32_const(STR_LEN_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(LEN).i32_store()
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(LEN).i32_ge_s().br_if(1)
    f.i32_const(STR_DATA_BASE).local_get(OFF).i32_add().local_get(I).i32_add().i32_load8_u().local_set(C)
    f.local_get(UPPER).if_()
    f.local_get(C).i32_const(97).i32_ge_s().local_get(C).i32_const(122).i32_le_s().i32_and().if_()
    f.local_get(C).i32_const(32).i32_sub().local_set(C)
    f.end()
    f.else_()
    f.local_get(C).i32_const(65).i32_ge_s().local_get(C).i32_const(90).i32_le_s().i32_and().if_()
    f.local_get(C).i32_const(32).i32_add().local_set(C)
    f.end()
    f.end()
    f.i32_const(STR_DATA_BASE).local_get(PTR).i32_add().local_get(I).i32_add().local_get(C).i32_store8()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()
    f.i32_const(ST_STR_PTR).local_get(PTR).local_get(LEN).i32_add().i32_store()
    f.i32_const(ST_STR_COUNT).local_get(NID).i32_const(1).i32_add().i32_store()
    f.local_get(NID)
    return f


def build_stdlib_str_match() -> WasmFunc:
    """stdlib_str_match(hay_id: i32, ned_id: i32, mode: i32) -> i32: 0=startsWith, 1=endsWith, 2=includes."""
    # params: 0=hay, 1=ned, 2=mode; locals: 3=ho, 4=hl, 5=no, 6=nl, 7=i, 8=j, 9=ok, 10=start, 11=end
    f = WasmFunc([I32, I32, I32], [I32], [(9, I32)])
    HAY, NED, MODE, HO, HL, NO, NL, I, J, OK, START, END = range(12)
    f.i32_const(STR_OFF_BASE).local_get(HAY).i32_const(2).i32_shl().i32_add().i32_load().local_set(HO)
    f.i32_const(STR_LEN_BASE).local_get(HAY).i32_const(2).i32_shl().i32_add().i32_load().local_set(HL)
    f.i32_const(STR_OFF_BASE).local_get(NED).i32_const(2).i32_shl().i32_add().i32_load().local_set(NO)
    f.i32_const(STR_LEN_BASE).local_get(NED).i32_const(2).i32_shl().i32_add().i32_load().local_set(NL)
    f.local_get(NL).local_get(HL).i32_gt_s().if_().i32_const(0).ret().end()
    f.local_get(NL).i32_eqz().if_().i32_const(1).ret().end()
    # Set [START, END] search range for starting position I
    f.local_get(MODE).i32_eqz().if_()  # startsWith: [0, 0]
    f.i32_const(0).local_set(START)
    f.i32_const(0).local_set(END)
    f.else_()
    f.local_get(MODE).i32_const(1).i32_eq().if_()  # endsWith: [HL-NL, HL-NL]
    f.local_get(HL).local_get(NL).i32_sub().local_tee(START).local_set(END)
    f.else_()  # includes: [0, HL-NL]
    f.i32_const(0).local_set(START)
    f.local_get(HL).local_get(NL).i32_sub().local_set(END)
    f.end().end()
    f.local_get(START).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(END).i32_gt_s().br_if(1)
    f.i32_const(1).local_set(OK)
    f.i32_const(0).local_set(J)
    f.block().loop()
    f.local_get(J).local_get(NL).i32_ge_s().br_if(1)
    f.i32_const(STR_DATA_BASE).local_get(HO).i32_add().local_get(I).i32_add().local_get(J).i32_add().i32_load8_u()
    f.i32_const(STR_DATA_BASE).local_get(NO).i32_add().local_get(J).i32_add().i32_load8_u()
    f.i32_ne().if_()
    f.i32_const(0).local_set(OK)
    f.br(2)
    f.end()
    f.local_get(J).i32_const(1).i32_add().local_set(J)
    f.br(0)
    f.end().end()
    f.local_get(OK).if_().i32_const(1).ret().end()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()
    f.i32_const(0)
    return f


def build_stdlib_obj_assign() -> WasmFunc:
    """stdlib_obj_assign(dst_id: i32, src_id: i32) -> i32: copies all own props from src into dst, returns dst."""
    # params: 0=dst, 1=src; locals: 2=slen, 3=dlen, 4=k, 5=j, 6=sym, 7=found
    f = WasmFunc([I32, I32], [I32], [(6, I32)])
    DST, SRC, SLEN, DLEN, K, J, SYM, FOUND = range(8)
    f.i32_const(OBJ_LEN_BASE).local_get(SRC).i32_const(2).i32_shl().i32_add().i32_load().local_set(SLEN)
    f.i32_const(OBJ_LEN_BASE).local_get(DST).i32_const(2).i32_shl().i32_add().i32_load().local_set(DLEN)
    f.i32_const(0).local_set(K)
    f.block().loop()
    f.local_get(K).local_get(SLEN).i32_ge_s().br_if(1)
    f.i32_const(OBJ_PKEY_BASE).local_get(SRC).i32_const(4).i32_shl().local_get(K).i32_add().i32_add().i32_load8_u().local_set(SYM)
    f.i32_const(-1).local_set(FOUND)
    f.i32_const(0).local_set(J)
    f.block().loop()
    f.local_get(J).local_get(DLEN).i32_ge_s().br_if(1)
    f.i32_const(OBJ_PKEY_BASE).local_get(DST).i32_const(4).i32_shl().local_get(J).i32_add().i32_add().i32_load8_u()
    f.local_get(SYM).i32_eq().if_()
    f.local_get(J).local_set(FOUND)
    f.br(2)
    f.end()
    f.local_get(J).i32_const(1).i32_add().local_set(J)
    f.br(0)
    f.end().end()
    f.local_get(FOUND).i32_const(0).i32_lt_s().if_()
    f.local_get(DLEN).local_set(FOUND)
    f.i32_const(OBJ_PKEY_BASE).local_get(DST).i32_const(4).i32_shl().local_get(FOUND).i32_add().i32_add().local_get(SYM).i32_store8()
    f.local_get(DLEN).i32_const(1).i32_add().local_set(DLEN)
    f.end()
    f.i32_const(OBJ_PTAG_BASE).local_get(DST).i32_const(4).i32_shl().local_get(FOUND).i32_add().i32_add()
    f.i32_const(OBJ_PTAG_BASE).local_get(SRC).i32_const(4).i32_shl().local_get(K).i32_add().i32_add().i32_load8_u().i32_store8()
    f.i32_const(OBJ_PVAL_BASE).local_get(DST).i32_const(4).i32_shl().local_get(FOUND).i32_add().i32_const(3).i32_shl().i32_add()
    f.i32_const(OBJ_PVAL_BASE).local_get(SRC).i32_const(4).i32_shl().local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()
    f.i32_const(OBJ_LEN_BASE).local_get(DST).i32_const(2).i32_shl().i32_add().local_get(DLEN).i32_store()
    f.local_get(DST)
    return f


def build_stdlib_str_replace() -> WasmFunc:
    """stdlib_str_replace(hay_id: i32, from_id: i32, to_id: i32) -> i32: replaces first occurrence of from with to."""
    # params: 0=hay, 1=frm, 2=to; locals: 3=ho, 4=hl, 5=fo, 6=fl, 7=to_o, 8=to_l, 9=pos, 10=i, 11=j, 12=nid, 13=ptr
    f = WasmFunc([I32, I32, I32], [I32], [(11, I32)])
    HAY, FRM, TO, HO, HL, FO, FL, TOO, TOL, POS, I, J, NID, PTR = range(14)
    f.i32_const(STR_OFF_BASE).local_get(HAY).i32_const(2).i32_shl().i32_add().i32_load().local_set(HO)
    f.i32_const(STR_LEN_BASE).local_get(HAY).i32_const(2).i32_shl().i32_add().i32_load().local_set(HL)
    f.i32_const(STR_OFF_BASE).local_get(FRM).i32_const(2).i32_shl().i32_add().i32_load().local_set(FO)
    f.i32_const(STR_LEN_BASE).local_get(FRM).i32_const(2).i32_shl().i32_add().i32_load().local_set(FL)
    f.i32_const(STR_OFF_BASE).local_get(TO).i32_const(2).i32_shl().i32_add().i32_load().local_set(TOO)
    f.i32_const(STR_LEN_BASE).local_get(TO).i32_const(2).i32_shl().i32_add().i32_load().local_set(TOL)
    f.local_get(FL).local_get(HL).i32_gt_s().if_().local_get(HAY).ret().end()
    # Find first match POS
    f.i32_const(-1).local_set(POS)
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(HL).local_get(FL).i32_sub().i32_gt_s().br_if(1)
    f.i32_const(0).local_set(J)
    f.block().loop()
    f.local_get(J).local_get(FL).i32_ge_s().br_if(1)
    f.i32_const(STR_DATA_BASE).local_get(HO).i32_add().local_get(I).i32_add().local_get(J).i32_add().i32_load8_u()
    f.i32_const(STR_DATA_BASE).local_get(FO).i32_add().local_get(J).i32_add().i32_load8_u()
    f.i32_ne().br_if(1)
    f.local_get(J).i32_const(1).i32_add().local_set(J)
    f.br(0)
    f.end().end()
    f.local_get(J).local_get(FL).i32_eq().if_()
    f.local_get(I).local_set(POS)
    f.br(2)
    f.end()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()
    f.local_get(POS).i32_const(0).i32_lt_s().if_().local_get(HAY).ret().end()
    # Allocate new string: len = HL - FL + TOL
    f.i32_const(ST_STR_COUNT).i32_load().local_set(NID)
    f.i32_const(ST_STR_PTR).i32_load().local_set(PTR)
    f.i32_const(STR_OFF_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(PTR).i32_store()
    f.i32_const(STR_LEN_BASE).local_get(NID).i32_const(2).i32_shl().i32_add()
    f.local_get(HL).local_get(FL).i32_sub().local_get(TOL).i32_add().i32_store()
    # Copy prefix [0..POS)
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(POS).i32_ge_s().br_if(1)
    f.i32_const(STR_DATA_BASE).local_get(PTR).i32_add().local_get(I).i32_add()
    f.i32_const(STR_DATA_BASE).local_get(HO).i32_add().local_get(I).i32_add().i32_load8_u().i32_store8()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()
    # Copy replacement [0..TOL)
    f.i32_const(0).local_set(J)
    f.block().loop()
    f.local_get(J).local_get(TOL).i32_ge_s().br_if(1)
    f.i32_const(STR_DATA_BASE).local_get(PTR).i32_add().local_get(POS).i32_add().local_get(J).i32_add()
    f.i32_const(STR_DATA_BASE).local_get(TOO).i32_add().local_get(J).i32_add().i32_load8_u().i32_store8()
    f.local_get(J).i32_const(1).i32_add().local_set(J)
    f.br(0)
    f.end().end()
    # Copy suffix [POS+FL..HL)
    f.local_get(POS).local_get(FL).i32_add().local_set(I)
    f.local_get(POS).local_get(TOL).i32_add().local_set(J)
    f.block().loop()
    f.local_get(I).local_get(HL).i32_ge_s().br_if(1)
    f.i32_const(STR_DATA_BASE).local_get(PTR).i32_add().local_get(J).i32_add()
    f.i32_const(STR_DATA_BASE).local_get(HO).i32_add().local_get(I).i32_add().i32_load8_u().i32_store8()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.local_get(J).i32_const(1).i32_add().local_set(J)
    f.br(0)
    f.end().end()
    f.i32_const(ST_STR_PTR).local_get(PTR).local_get(HL).local_get(FL).i32_sub().local_get(TOL).i32_add().i32_add().i32_store()
    f.i32_const(ST_STR_COUNT).local_get(NID).i32_const(1).i32_add().i32_store()
    f.local_get(NID)
    return f


def build_stdlib_arr_reverse() -> WasmFunc:
    """stdlib_arr_reverse(arr_id: i32) -> i32: in-place reverse of DOD array."""
    # params: 0=arr; locals: 1=lo, 2=hi, 3=off, 4=tt; f64: 5=tv
    f = WasmFunc([I32], [I32], [(4, I32), (1, F64)])
    ARR, LO, HI, OFF, TT, TV = range(6)
    f.i32_const(ARR_OFF_BASE).local_get(ARR).i32_const(2).i32_shl().i32_add().i32_load().local_set(OFF)
    f.i32_const(0).local_set(LO)
    f.i32_const(ARR_LEN_BASE).local_get(ARR).i32_const(2).i32_shl().i32_add().i32_load().i32_const(1).i32_sub().local_set(HI)
    f.block().loop()
    f.local_get(LO).local_get(HI).i32_ge_s().br_if(1)
    # Swap tags
    f.i32_const(ARR_ETAG_BASE).local_get(OFF).local_get(LO).i32_add().i32_add().i32_load8_u().local_set(TT)
    f.i32_const(ARR_ETAG_BASE).local_get(OFF).local_get(LO).i32_add().i32_add()
    f.i32_const(ARR_ETAG_BASE).local_get(OFF).local_get(HI).i32_add().i32_add().i32_load8_u().i32_store8()
    f.i32_const(ARR_ETAG_BASE).local_get(OFF).local_get(HI).i32_add().i32_add().local_get(TT).i32_store8()
    # Swap values
    f.i32_const(ARR_EVAL_BASE).local_get(OFF).local_get(LO).i32_add().i32_const(3).i32_shl().i32_add().f64_load().local_set(TV)
    f.i32_const(ARR_EVAL_BASE).local_get(OFF).local_get(LO).i32_add().i32_const(3).i32_shl().i32_add()
    f.i32_const(ARR_EVAL_BASE).local_get(OFF).local_get(HI).i32_add().i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.i32_const(ARR_EVAL_BASE).local_get(OFF).local_get(HI).i32_add().i32_const(3).i32_shl().i32_add().local_get(TV).f64_store()
    f.local_get(LO).i32_const(1).i32_add().local_set(LO)
    f.local_get(HI).i32_const(1).i32_sub().local_set(HI)
    f.br(0)
    f.end().end()
    f.local_get(ARR)
    return f


def build_stdlib_arr_slice() -> WasmFunc:
    """stdlib_arr_slice(arr_id: i32, start: i32, end: i32) -> i32: returns new sliced DOD array."""
    # params: 0=arr, 1=start, 2=end; locals: 3=len, 4=soff, 5=nid, 6=doff, 7=nlen, 8=k
    f = WasmFunc([I32, I32, I32], [I32], [(6, I32)])
    ARR, START, END, LEN, SOFF, NID, DOFF, NLEN, K = range(9)
    f.i32_const(ARR_LEN_BASE).local_get(ARR).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)
    f.i32_const(ARR_OFF_BASE).local_get(ARR).i32_const(2).i32_shl().i32_add().i32_load().local_set(SOFF)
    f.local_get(START).i32_const(0).i32_lt_s().if_().i32_const(0).local_set(START).end()
    f.local_get(END).local_get(LEN).i32_gt_s().if_().local_get(LEN).local_set(END).end()
    f.local_get(END).local_get(START).i32_sub().local_tee(NLEN).i32_const(0).i32_lt_s().if_().i32_const(0).local_set(NLEN).end()
    f.i32_const(ST_ARR_COUNT).i32_load().local_set(NID)
    f.i32_const(ST_ARR_ELEM_N).i32_load().local_set(DOFF)
    f.i32_const(ARR_LEN_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(NLEN).i32_store()
    f.i32_const(ARR_OFF_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(DOFF).i32_store()
    f.i32_const(ST_ARR_COUNT).local_get(NID).i32_const(1).i32_add().i32_store()
    f.i32_const(ST_ARR_ELEM_N).local_get(DOFF).local_get(NLEN).i32_add().i32_store()
    f.i32_const(0).local_set(K)
    f.block().loop()
    f.local_get(K).local_get(NLEN).i32_ge_s().br_if(1)
    f.i32_const(ARR_ETAG_BASE).local_get(DOFF).local_get(K).i32_add().i32_add()
    f.i32_const(ARR_ETAG_BASE).local_get(SOFF).local_get(START).i32_add().local_get(K).i32_add().i32_add().i32_load8_u().i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(DOFF).local_get(K).i32_add().i32_const(3).i32_shl().i32_add()
    f.i32_const(ARR_EVAL_BASE).local_get(SOFF).local_get(START).i32_add().local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()
    f.local_get(NID)
    return f
