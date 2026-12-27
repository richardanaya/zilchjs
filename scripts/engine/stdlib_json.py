from .wasm_emit import WasmFunc, I32, F64
from .layout import (
    ARR_LEN_BASE, ARR_OFF_BASE, ARR_ETAG_BASE, ARR_EVAL_BASE,
    ST_ARR_COUNT, ST_ARR_ELEM_N,
    STR_OFF_BASE, STR_LEN_BASE, STR_DATA_BASE,
    TAG_NULL, TAG_BOOL, TAG_NUM, TAG_STR,
    FN_LEAF_IS_DIGIT, FN_LEAF_SKIP_WS_PTR, FN_STR_ALLOC,
)

# ============================================================
# JSON Standard Library Built-in Parser
# ============================================================

def build_stdlib_json_parse_arr() -> WasmFunc:
    """stdlib_json_parse_arr(str_id: i32) -> i32: parses a flat JSON array string into a newly allocated DOD array."""
    # params: 0=str_id; locals: 1..11=i32, 12..13=f64
    f = WasmFunc([I32], [I32], [(11, I32), (2, F64)])
    SID, P, END, AID, OFF, NLEN, C, START, ETAG, NEG, HDIG, OK, EVAL, FDIV = range(14)

    # P = STR_DATA_BASE + STR_OFF_BASE[SID], END = P + STR_LEN_BASE[SID]
    f.i32_const(STR_OFF_BASE).local_get(SID).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(STR_DATA_BASE).i32_add().local_set(P)
    f.local_get(P)
    f.i32_const(STR_LEN_BASE).local_get(SID).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_add().local_set(END)

    # Allocate DOD array header
    f.i32_const(ST_ARR_COUNT).i32_load().local_set(AID)
    f.i32_const(ST_ARR_ELEM_N).i32_load().local_set(OFF)
    f.i32_const(ST_ARR_COUNT).local_get(AID).i32_const(1).i32_add().i32_store()
    f.i32_const(ARR_OFF_BASE).local_get(AID).i32_const(2).i32_shl().i32_add().local_get(OFF).i32_store()
    f.i32_const(ARR_LEN_BASE).local_get(AID).i32_const(2).i32_shl().i32_add().i32_const(0).i32_store()
    f.i32_const(0).local_set(NLEN)

    # Skip leading whitespace and expect '[' (91)
    f.local_get(P).local_get(END).call(FN_LEAF_SKIP_WS_PTR).local_tee(P)
    f.local_get(END).i32_ge_s().if_().local_get(AID).ret().end()
    f.local_get(P).i32_load8_u().i32_const(91).i32_ne().if_().local_get(AID).ret().end()
    f.local_get(P).i32_const(1).i32_add().local_set(P)

    # Parse comma-separated elements until ']' (93)
    f.block().loop()
    f.local_get(P).local_get(END).call(FN_LEAF_SKIP_WS_PTR).local_tee(P)
    f.local_get(END).i32_ge_s().br_if(1)
    f.local_get(P).i32_load8_u().local_tee(C)
    f.i32_const(93).i32_eq().br_if(1)
    f.i32_const(1).local_set(OK)

    # Quoted string "..."
    f.local_get(C).i32_const(34).i32_eq().if_()
    f.local_get(P).i32_const(1).i32_add().local_tee(P).local_set(START)
    f.block().loop()
    f.local_get(P).local_get(END).i32_ge_s().br_if(1)
    f.local_get(P).i32_load8_u().local_tee(C).i32_const(34).i32_eq().br_if(1)
    f.local_get(C).i32_const(92).i32_eq()
    f.local_get(P).i32_const(1).i32_add().local_get(END).i32_lt_s().i32_and().if_()
    f.local_get(P).i32_const(2).i32_add().local_set(P)
    f.else_()
    f.local_get(P).i32_const(1).i32_add().local_set(P)
    f.end()
    f.br(0)
    f.end().end()
    f.i32_const(TAG_STR).local_set(ETAG)
    f.local_get(START).local_get(P).local_get(START).i32_sub().call(FN_STR_ALLOC).f64_convert_i32_s().local_set(EVAL)
    f.local_get(P).local_get(END).i32_lt_s().if_()
    f.local_get(P).i32_load8_u().i32_const(34).i32_eq().if_()
    f.local_get(P).i32_const(1).i32_add().local_set(P)
    f.end()
    f.end()

    f.else_()
    # Booleans ('t'/'f') and null ('n')
    f.local_get(C).i32_const(116).i32_eq()
    f.local_get(C).i32_const(102).i32_eq().i32_or()
    f.local_get(C).i32_const(110).i32_eq().i32_or().if_()
    f.local_get(C).i32_const(110).i32_eq().if_()
    f.i32_const(TAG_NULL).local_set(ETAG)
    f.f64_const(0.0).local_set(EVAL)
    f.else_()
    f.i32_const(TAG_BOOL).local_set(ETAG)
    f.local_get(C).i32_const(116).i32_eq().f64_convert_i32_s().local_set(EVAL)
    f.end()
    f.block().loop()
    f.local_get(P).local_get(END).i32_ge_s().br_if(1)
    f.local_get(P).i32_load8_u().local_tee(C)
    f.i32_const(97).i32_lt_s().local_get(C).i32_const(122).i32_gt_s().i32_or().br_if(1)
    f.local_get(P).i32_const(1).i32_add().local_set(P)
    f.br(0)
    f.end().end()

    f.else_()
    # Number: optional sign, integer digits, optional .fraction digits
    f.i32_const(0).local_set(NEG)
    f.local_get(C).i32_const(45).i32_eq().if_()
    f.i32_const(1).local_set(NEG)
    f.local_get(P).i32_const(1).i32_add().local_set(P)
    f.else_()
    f.local_get(C).i32_const(43).i32_eq().if_()
    f.local_get(P).i32_const(1).i32_add().local_set(P)
    f.end().end()
    f.f64_const(0.0).local_set(EVAL)
    f.i32_const(0).local_set(HDIG)
    f.block().loop()
    f.local_get(P).local_get(END).i32_ge_s().br_if(1)
    f.local_get(P).i32_load8_u().local_tee(C).call(FN_LEAF_IS_DIGIT).i32_eqz().br_if(1)
    f.i32_const(1).local_set(HDIG)
    f.local_get(EVAL).f64_const(10.0).f64_mul()
    f.local_get(C).i32_const(48).i32_sub().f64_convert_i32_s().f64_add().local_set(EVAL)
    f.local_get(P).i32_const(1).i32_add().local_set(P)
    f.br(0)
    f.end().end()
    f.local_get(P).local_get(END).i32_lt_s().if_()
    f.local_get(P).i32_load8_u().i32_const(46).i32_eq().if_()
    f.local_get(P).i32_const(1).i32_add().local_set(P)
    f.f64_const(10.0).local_set(FDIV)
    f.block().loop()
    f.local_get(P).local_get(END).i32_ge_s().br_if(1)
    f.local_get(P).i32_load8_u().local_tee(C).call(FN_LEAF_IS_DIGIT).i32_eqz().br_if(1)
    f.i32_const(1).local_set(HDIG)
    f.local_get(EVAL).local_get(C).i32_const(48).i32_sub().f64_convert_i32_s()
    f.local_get(FDIV).f64_div().f64_add().local_set(EVAL)
    f.local_get(FDIV).f64_const(10.0).f64_mul().local_set(FDIV)
    f.local_get(P).i32_const(1).i32_add().local_set(P)
    f.br(0)
    f.end().end()
    f.end().end()
    f.local_get(NEG).if_()
    f.local_get(EVAL).f64_neg().local_set(EVAL)
    f.end()
    f.i32_const(TAG_NUM).local_set(ETAG)
    f.local_get(HDIG).local_set(OK)
    f.end().end()

    # Abort if malformed element
    f.local_get(OK).i32_eqz().br_if(1)

    # Store element at OFF + NLEN
    f.i32_const(ARR_ETAG_BASE).local_get(OFF).local_get(NLEN).i32_add().i32_add()
    f.local_get(ETAG).i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(OFF).local_get(NLEN).i32_add().i32_const(3).i32_shl().i32_add()
    f.local_get(EVAL).f64_store()
    f.local_get(NLEN).i32_const(1).i32_add().local_set(NLEN)

    # Continue on ',', otherwise stop (at ']' or EOF)
    f.local_get(P).local_get(END).call(FN_LEAF_SKIP_WS_PTR).local_tee(P)
    f.local_get(END).i32_ge_s().br_if(1)
    f.local_get(P).i32_load8_u().i32_const(44).i32_ne().br_if(1)
    f.local_get(P).i32_const(1).i32_add().local_set(P)
    f.br(0)
    f.end().end()

    # Finalize array length and element cursor
    f.i32_const(ARR_LEN_BASE).local_get(AID).i32_const(2).i32_shl().i32_add().local_get(NLEN).i32_store()
    f.i32_const(ST_ARR_ELEM_N).local_get(OFF).local_get(NLEN).i32_add().i32_store()
    f.local_get(AID)
    return f
