from .wasm_emit import WasmFunc, I32, F64
from .layout import *

# ============================================================
# Shared ZeroLang Leaves (pure / bounded, <= 256 bytes each)
# ============================================================

def build_leaf_is_ws() -> WasmFunc:
    f = WasmFunc([I32], [I32], [])
    f.local_get(0).i32_const(32).i32_eq()
    f.local_get(0).i32_const(9).i32_eq().i32_or()
    f.local_get(0).i32_const(10).i32_eq().i32_or()
    f.local_get(0).i32_const(13).i32_eq().i32_or()
    return f

def build_leaf_is_digit() -> WasmFunc:
    f = WasmFunc([I32], [I32], [])
    f.local_get(0).i32_const(48).i32_ge_s()
    f.local_get(0).i32_const(57).i32_le_s().i32_and()
    return f

def build_leaf_is_ident_start() -> WasmFunc:
    """a-z | A-Z | _ (95) | $ (36)"""
    f = WasmFunc([I32], [I32], [])
    f.local_get(0).i32_const(97).i32_ge_s().local_get(0).i32_const(122).i32_le_s().i32_and()
    f.local_get(0).i32_const(65).i32_ge_s().local_get(0).i32_const(90).i32_le_s().i32_and().i32_or()
    f.local_get(0).i32_const(95).i32_eq().i32_or()
    f.local_get(0).i32_const(36).i32_eq().i32_or()
    return f

def build_leaf_is_ident_part() -> WasmFunc:
    """a-z | A-Z | 0-9 | _ (95) | $ (36) — self-contained pure leaf"""
    f = WasmFunc([I32], [I32], [])
    f.local_get(0).i32_const(97).i32_ge_s().local_get(0).i32_const(122).i32_le_s().i32_and()
    f.local_get(0).i32_const(65).i32_ge_s().local_get(0).i32_const(90).i32_le_s().i32_and().i32_or()
    f.local_get(0).i32_const(48).i32_ge_s().local_get(0).i32_const(57).i32_le_s().i32_and().i32_or()
    f.local_get(0).i32_const(95).i32_eq().i32_or()
    f.local_get(0).i32_const(36).i32_eq().i32_or()
    return f

def build_leaf_is_truthy() -> WasmFunc:
    f = WasmFunc([I32, F64], [I32], [])
    f.local_get(0).i32_const(TAG_BOOL).i32_ge_s()
    f.local_get(1).f64_const(0.0).f64_ne()
    f.local_get(1).local_get(1).f64_eq()
    f.i32_and().i32_and()
    return f

def build_leaf_strict_eq() -> WasmFunc:
    f = WasmFunc([I32, F64, I32, F64], [I32], [])
    f.local_get(0).local_get(2).i32_ne().if_().i32_const(0).ret().end()
    f.local_get(0).i32_const(TAG_STR).i32_eq().if_()
    f.local_get(1).i32_trunc_f64_s().local_get(3).i32_trunc_f64_s().call(FN_STR_EQ).ret()
    f.end()
    f.local_get(1).local_get(3).f64_eq()
    return f

def build_leaf_emit_u8() -> WasmFunc:
    f = WasmFunc([I32, I32, I32], [I32], [(1, I32)])
    f.local_get(0).i32_load().local_tee(3)
    f.local_get(1).i32_add().local_get(2).i32_store8()
    f.local_get(0).local_get(3).i32_const(1).i32_add().i32_store()
    f.local_get(3)
    return f

def build_leaf_to_number() -> WasmFunc:
    """leaf_to_number(tag: i32, val: f64) -> f64 (ECMA-262 ToNumber for primitives + strings)"""
    f = WasmFunc([I32, F64], [F64], [])
    f.local_get(0).i32_const(TAG_UNDEF).i32_eq().if_(F64)
    f.f64_const(float("nan"))
    f.else_()
    f.local_get(0).i32_const(TAG_NULL).i32_eq().if_(F64)
    f.f64_const(0.0)
    f.else_()
    f.local_get(0).i32_const(TAG_STR).i32_eq().if_(F64)
    f.local_get(1).i32_trunc_f64_s().call(FN_LEAF_STR_TO_NUM)
    f.else_()
    f.local_get(1)
    f.end().end().end()
    return f

def build_leaf_loose_eq() -> WasmFunc:
    """leaf_loose_eq(ta: i32, va: f64, tb: i32, vb: f64) -> i32 (shared by == and !=)"""
    f = WasmFunc([I32, F64, I32, F64], [I32], [])
    f.local_get(0).local_get(2).i32_eq().if_(I32)
    f.local_get(0).local_get(1).local_get(2).local_get(3).call(FN_LEAF_STRICT_EQ)
    f.else_()
    f.local_get(0).i32_const(TAG_NULL).i32_le_s().local_get(2).i32_const(TAG_NULL).i32_le_s().i32_and().if_(I32)
    f.i32_const(1)
    f.else_()
    f.local_get(0).i32_const(TAG_BOOL).i32_ge_s().local_get(0).i32_const(TAG_NUM).i32_le_s().i32_and()
    f.local_get(2).i32_const(TAG_BOOL).i32_ge_s().local_get(2).i32_const(TAG_NUM).i32_le_s().i32_and().i32_and().if_(I32)
    f.local_get(1).local_get(3).f64_eq()
    f.else_()
    f.i32_const(0)
    f.end().end().end()
    return f

def build_leaf_patch_u16() -> WasmFunc:
    """leaf_patch_u16(patch_pos: i32, bc_base: i32, target: i32) -> i32 (shared by parse_expr & parse_stmt)"""
    f = WasmFunc([I32, I32, I32], [I32], [])
    f.local_get(0).local_get(1).i32_add()
    f.local_get(2).i32_const(0xFF).i32_and().i32_store8()
    f.local_get(0).local_get(1).i32_add().i32_const(1).i32_add()
    f.local_get(2).i32_const(8).i32_shr_u().i32_const(0xFF).i32_and().i32_store8()
    f.i32_const(0)
    return f

def build_leaf_find_local() -> WasmFunc:
    """leaf_find_local(sym_id: i32) -> i32 (returns local slot 0..31 if in fn, else -1)"""
    f = WasmFunc([I32], [I32], [(2, I32)])  # local 1=i, 2=cnt
    f.i32_const(ST_IN_FN).i32_load().i32_eqz().if_().i32_const(-1).ret().end()
    f.i32_const(ST_LOC_COUNT).i32_load().local_set(2)
    f.i32_const(0).local_set(1)
    f.block().loop()
    f.local_get(1).local_get(2).i32_ge_s().br_if(1)
    f.i32_const(LOC_SYM_BASE).local_get(1).i32_add().i32_load8_u()
    f.local_get(0).i32_eq().if_().local_get(1).ret().end()
    f.local_get(1).i32_const(1).i32_add().local_set(1)
    f.br(0)
    f.end().end()
    f.i32_const(-1)
    return f

def build_leaf_find_upval() -> WasmFunc:
    """leaf_find_upval(sym_id: i32) -> i32 (returns outer slot 0..3 if captured, else -1)"""
    f = WasmFunc([I32], [I32], [(2, I32)])
    f.i32_const(ST_OUTER_LOC).i32_load().local_tee(2).i32_eqz().if_().i32_const(-1).ret().end()
    f.i32_const(0).local_set(1)
    f.block().loop()
    f.local_get(1).local_get(2).i32_ge_s().br_if(1)
    f.i32_const(OUTER_LOC_SYM).local_get(1).i32_add().i32_load8_u()
    f.local_get(0).i32_eq().if_().local_get(1).ret().end()
    f.local_get(1).i32_const(1).i32_add().local_set(1)
    f.br(0)
    f.end().end()
    f.i32_const(-1)
    return f

def build_leaf_proto_lookup() -> WasmFunc:
    """leaf_proto_lookup(obj_id: i32, sym_id: i32) -> i32 (returns flat prop slot obj*16+k, or -1)"""
    # params: 0=obj_id, 1=sym_id; locals: 2=len, 3=base, 4=k
    f = WasmFunc([I32, I32], [I32], [(3, I32)])
    f.block().loop()
    f.local_get(0).i32_const(0).i32_lt_s().br_if(1)
    f.i32_const(OBJ_LEN_BASE).local_get(0).i32_const(2).i32_shl().i32_add().i32_load().local_set(2)
    f.local_get(0).i32_const(4).i32_shl().local_set(3)
    f.i32_const(0).local_set(4)
    f.block().loop()
    f.local_get(4).local_get(2).i32_ge_s().br_if(1)
    f.i32_const(OBJ_PKEY_BASE).local_get(3).local_get(4).i32_add().i32_add().i32_load8_u()
    f.local_get(1).i32_eq().if_()
    f.local_get(3).local_get(4).i32_add().ret()
    f.end()
    f.local_get(4).i32_const(1).i32_add().local_set(4)
    f.br(0)
    f.end().end()
    f.i32_const(OBJ_PROTO_BASE).local_get(0).i32_const(2).i32_shl().i32_add().i32_load().local_set(0)
    f.br(0)
    f.end().end()
    f.i32_const(-1)
    return f

def build_leaf_alloc_obj() -> WasmFunc:
    """leaf_alloc_obj(proto_id: i32) -> i32 (allocates obj_id with given prototype)"""
    f = WasmFunc([I32], [I32], [(1, I32)])  # local 1 = obj_id
    f.i32_const(ST_OBJ_COUNT).i32_load().local_set(1)
    f.i32_const(OBJ_LEN_BASE).local_get(1).i32_const(2).i32_shl().i32_add().i32_const(0).i32_store()
    f.i32_const(OBJ_PROTO_BASE).local_get(1).i32_const(2).i32_shl().i32_add().local_get(0).i32_store()
    f.i32_const(ST_OBJ_COUNT).local_get(1).i32_const(1).i32_add().i32_store()
    f.local_get(1)
    return f

def build_leaf_set_fn_pc() -> WasmFunc:
    """leaf_set_fn_pc(fn_idx: i32, pc: i32) -> i32 (writes u16 entry PC to FN_PC_BASE[fn_idx])"""
    f = WasmFunc([I32, I32], [I32], [])
    f.i32_const(FN_PC_BASE).local_get(0).i32_const(1).i32_shl().i32_add()
    f.local_get(1).i32_const(0xFF).i32_and().i32_store8()
    f.i32_const(FN_PC_BASE + 1).local_get(0).i32_const(1).i32_shl().i32_add()
    f.local_get(1).i32_const(8).i32_shr_u().i32_const(0xFF).i32_and().i32_store8()
    f.i32_const(0)
    return f

def build_leaf_skip_ws_ptr() -> WasmFunc:
    """leaf_skip_ws_ptr(ptr: i32, end: i32) -> i32 (advances ptr past ASCII whitespace)"""
    f = WasmFunc([I32, I32], [I32], [])
    f.block().loop()
    f.local_get(0).local_get(1).i32_ge_s().br_if(1)
    f.local_get(0).i32_load8_u().call(FN_LEAF_IS_WS).i32_eqz().br_if(1)
    f.local_get(0).i32_const(1).i32_add().local_set(0)
    f.br(0)
    f.end().end()
    f.local_get(0)
    return f

def build_leaf_str_to_num() -> WasmFunc:
    """leaf_str_to_num(str_id: i32) -> f64 (ECMA-262 StringToNumber: ws, sign, int.frac)"""
    # params: 0=str_id; locals: 1=i, 2=end, 3=c, 4=neg, 5=has_dig; f64: 6=val, 7=fdiv
    f = WasmFunc([I32], [F64], [(5, I32), (2, F64)])
    SID, I, END, C, NEG, HDIG, VAL, FDIV = range(8)
    f.i32_const(STR_OFF_BASE).local_get(SID).i32_const(2).i32_shl().i32_add().i32_load().i32_const(STR_DATA_BASE).i32_add().local_set(I)
    f.local_get(I).i32_const(STR_LEN_BASE).local_get(SID).i32_const(2).i32_shl().i32_add().i32_load().i32_add().local_set(END)
    # Skip leading ws via shared leaf_skip_ws_ptr
    f.local_get(I).local_get(END).call(FN_LEAF_SKIP_WS_PTR).local_set(I)
    # Empty / ws-only -> 0.0
    f.local_get(I).local_get(END).i32_ge_s().if_().f64_const(0.0).ret().end()
    # Optional sign
    f.i32_const(0).local_set(NEG)
    f.local_get(I).i32_load8_u().local_tee(C).i32_const(45).i32_eq().if_()
    f.i32_const(1).local_set(NEG)
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.else_()
    f.local_get(C).i32_const(43).i32_eq().if_()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.end().end()
    f.f64_const(0.0).local_set(VAL)
    f.i32_const(0).local_set(HDIG)
    # Integer digits
    f.block().loop()
    f.local_get(I).local_get(END).i32_ge_s().br_if(1)
    f.local_get(I).i32_load8_u().local_tee(C).call(FN_LEAF_IS_DIGIT).i32_eqz().br_if(1)
    f.i32_const(1).local_set(HDIG)
    f.local_get(VAL).f64_const(10.0).f64_mul().local_get(C).i32_const(48).i32_sub().f64_convert_i32_s().f64_add().local_set(VAL)
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()
    # Optional fractional digits
    f.local_get(I).local_get(END).i32_lt_s().if_()
    f.local_get(I).i32_load8_u().i32_const(46).i32_eq().if_()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.f64_const(10.0).local_set(FDIV)
    f.block().loop()
    f.local_get(I).local_get(END).i32_ge_s().br_if(1)
    f.local_get(I).i32_load8_u().local_tee(C).call(FN_LEAF_IS_DIGIT).i32_eqz().br_if(1)
    f.i32_const(1).local_set(HDIG)
    f.local_get(VAL).local_get(C).i32_const(48).i32_sub().f64_convert_i32_s().local_get(FDIV).f64_div().f64_add().local_set(VAL)
    f.local_get(FDIV).f64_const(10.0).f64_mul().local_set(FDIV)
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()
    f.end().end()
    # Skip trailing ws via shared leaf_skip_ws_ptr
    f.local_get(I).local_get(END).call(FN_LEAF_SKIP_WS_PTR).local_set(I)
    # If trailing junk or no digits -> NaN
    f.local_get(I).local_get(END).i32_lt_s().local_get(HDIG).i32_eqz().i32_or().if_()
    f.f64_const(float("nan")).ret()
    f.end()
    f.local_get(NEG).if_(F64)
    f.local_get(VAL).f64_neg()
    f.else_()
    f.local_get(VAL)
    f.end()
    return f

def build_leaf_to_string() -> WasmFunc:
    """leaf_to_string(tag: i32, val: f64) -> i32 (str_id for undef/null/bool/int-num/str)"""
    # params: 0=tag, 1=val; locals: 2=n, 3=neg, 4=pos, 5=len
    f = WasmFunc([I32, F64], [I32], [(4, I32)])
    TAG, VAL, N, NEG, POS, LEN = range(6)
    # TAG_STR -> return str_id directly
    f.local_get(TAG).i32_const(TAG_STR).i32_eq().if_()
    f.local_get(VAL).i32_trunc_f64_s().ret()
    f.end()
    # TAG_UNDEF -> static str_id 0 ("undefined")
    f.local_get(TAG).i32_const(TAG_UNDEF).i32_eq().if_().i32_const(0).ret().end()
    # TAG_NULL -> static str_id 5 ("null")
    f.local_get(TAG).i32_const(TAG_NULL).i32_eq().if_().i32_const(5).ret().end()
    # TAG_BOOL -> static str_id 6 ("true") or 7 ("false")
    f.local_get(TAG).i32_const(TAG_BOOL).i32_eq().if_()
    f.local_get(VAL).f64_const(0.0).f64_ne().if_(I32).i32_const(6).else_().i32_const(7).end().ret()
    f.end()
    # TAG_NUM: NaN -> 8 ("NaN"), out-of-i32-range -> 8, integer -> format into scratch 0x2F40..0x2F5F
    f.local_get(VAL).local_get(VAL).f64_ne()
    f.local_get(VAL).f64_const(2000000000.0).f64_ge().i32_or()
    f.local_get(VAL).f64_const(-2000000000.0).f64_le().i32_or().if_().i32_const(8).ret().end()
    f.i32_const(0).local_set(NEG)
    f.local_get(VAL).i32_trunc_f64_s().local_tee(N).i32_const(0).i32_lt_s().if_()
    f.i32_const(1).local_set(NEG)
    f.i32_const(0).local_get(N).i32_sub().local_set(N)
    f.end()
    # Format digits backwards from 0x2F60
    f.i32_const(0x2F60).local_set(POS)
    f.local_get(N).i32_eqz().if_()
    f.local_get(POS).i32_const(1).i32_sub().local_tee(POS).i32_const(48).i32_store8()
    f.else_()
    f.block().loop()
    f.local_get(N).i32_eqz().br_if(1)
    f.local_get(POS).i32_const(1).i32_sub().local_tee(POS)
    f.local_get(N).i32_const(10).i32_rem_s().i32_const(48).i32_add().i32_store8()
    f.local_get(N).i32_const(10).op(0x6D).local_set(N)  # i32.div_s
    f.br(0)
    f.end().end()
    f.end()
    f.local_get(NEG).if_()
    f.local_get(POS).i32_const(1).i32_sub().local_tee(POS).i32_const(45).i32_store8()
    f.end()
    f.local_get(POS).i32_const(0x2F60).local_get(POS).i32_sub().call(FN_STR_ALLOC)
    return f

def build_gc_mark(atomic: bool = False) -> WasmFunc:
    """gc_mark() -> i32: Bitset mark-and-sweep pass (uses i32.atomic.rmw.or when atomic=True)."""
    # locals: 0=i, 1=tag, 2=id, 3=live, 4=word_off, 5=bit
    f = WasmFunc([], [I32], [(6, I32)])
    I, TAG, ID, LIVE, WOFF, BIT = range(6)
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).i32_const(48).i32_ge_s().br_if(1)
    f.i32_const(GC_STR_MARK).local_get(I).i32_const(2).i32_shl().i32_add().i32_const(0).i32_store()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()
    f.i32_const(0).local_set(I)
    f.i32_const(0).local_set(LIVE)
    f.block().loop()
    f.local_get(I).i32_const(256).i32_ge_s().br_if(1)
    f.i32_const(VAR_TAG_BASE).local_get(I).i32_add().i32_load8_u().local_tee(TAG)
    f.i32_const(TAG_STR).i32_ge_s().local_get(TAG).i32_const(TAG_OBJ).i32_le_s().i32_and().if_()
    f.i32_const(VAR_VAL_BASE).local_get(I).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ID)
    f.local_get(ID).i32_const(5).i32_shr_u().i32_const(2).i32_shl().local_set(WOFF)
    f.i32_const(1).local_get(ID).i32_const(31).i32_and().i32_shl().local_set(BIT)
    f.i32_const(GC_STR_MARK).local_get(TAG).i32_const(TAG_STR).i32_sub().i32_const(6).i32_shl().i32_add()
    f.local_get(WOFF).i32_add().local_tee(WOFF)
    if atomic:
        f.local_get(BIT).op(0xFE, 0x33, 0x02, 0x00).drop()  # i32.atomic.rmw.or
    else:
        f.local_get(WOFF).i32_load().local_get(BIT).i32_or().i32_store()
    f.local_get(LIVE).i32_const(1).i32_add().local_set(LIVE)
    f.end()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()
    f.local_get(LIVE).i32_eqz().if_()
    f.i32_const(ST_ARR_COUNT).i32_const(0).i32_store()
    f.i32_const(ST_ARR_ELEM_N).i32_const(0).i32_store()
    f.i32_const(ST_OBJ_COUNT).i32_const(0).i32_store()
    f.end()
    f.local_get(LIVE)
    return f


# ============================================================
# DOD Interned Symbol Table
# ============================================================

def build_intern_ident() -> WasmFunc:
    """
    intern_ident(off: i32, len: i32) -> i32
    Returns dense symbol ID (0..255), or -1 if symbol table full.
    """
    # params: 0=off, 1=len
    # locals: 2=cnt, 3=i, 4=j, 5=soff, 6=match
    f = WasmFunc([I32, I32], [I32], [(5, I32)])
    OFF, LEN, CNT, I, J, SOFF, MATCH = range(7)

    f.i32_const(ST_SYM_COUNT).i32_load().local_set(CNT)
    f.i32_const(0).local_set(I)

    f.block()
    f.loop()
    f.local_get(I).local_get(CNT).i32_ge_s().br_if(1)
    # Check length
    f.i32_const(SYM_LEN_BASE).local_get(I).i32_const(2).i32_shl().i32_add().i32_load()
    f.local_get(LEN).i32_eq().if_()
    f.i32_const(SYM_OFF_BASE).local_get(I).i32_const(2).i32_shl().i32_add().i32_load().local_set(SOFF)
    f.i32_const(0).local_set(J)
    f.i32_const(1).local_set(MATCH)
    f.block()
    f.loop()
    f.local_get(J).local_get(LEN).i32_ge_s().br_if(1)
    f.local_get(OFF).local_get(J).i32_add().i32_load8_u()
    f.local_get(SOFF).local_get(J).i32_add().i32_load8_u()
    f.i32_ne().if_()
    f.i32_const(0).local_set(MATCH)
    f.br(2)
    f.end()
    f.local_get(J).i32_const(1).i32_add().local_set(J)
    f.br(0)
    f.end().end()
    f.local_get(MATCH).if_()
    f.local_get(I).ret()
    f.end()
    f.end()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    # Not found -> insert
    f.local_get(CNT).i32_const(255).i32_ge_s().if_().i32_const(-1).ret().end()
    f.i32_const(SYM_OFF_BASE).local_get(CNT).i32_const(2).i32_shl().i32_add().local_get(OFF).i32_store()
    f.i32_const(SYM_LEN_BASE).local_get(CNT).i32_const(2).i32_shl().i32_add().local_get(LEN).i32_store()
    f.i32_const(ST_SYM_COUNT).local_get(CNT).i32_const(1).i32_add().i32_store()
    f.local_get(CNT)
    return f


def build_str_alloc() -> WasmFunc:
    """str_alloc(src_ptr: i32, src_len: i32) -> i32 (str_id)"""
    # locals: 2=id, 3=ptr, 4=i
    f = WasmFunc([I32, I32], [I32], [(3, I32)])
    SRC, LEN, ID, PTR, I = range(5)
    f.i32_const(ST_STR_COUNT).i32_load().local_set(ID)
    f.i32_const(ST_STR_PTR).i32_load().local_set(PTR)
    f.i32_const(STR_OFF_BASE).local_get(ID).i32_const(2).i32_shl().i32_add().local_get(PTR).i32_store()
    f.i32_const(STR_LEN_BASE).local_get(ID).i32_const(2).i32_shl().i32_add().local_get(LEN).i32_store()
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(LEN).i32_ge_s().br_if(1)
    f.i32_const(STR_DATA_BASE).local_get(PTR).i32_add().local_get(I).i32_add()
    f.local_get(SRC).local_get(I).i32_add().i32_load8_u().i32_store8()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()
    f.i32_const(ST_STR_PTR).local_get(PTR).local_get(LEN).i32_add().i32_store()
    f.i32_const(ST_STR_COUNT).local_get(ID).i32_const(1).i32_add().i32_store()
    f.local_get(ID)
    return f


def build_str_concat() -> WasmFunc:
    """str_concat(id_a: i32, id_b: i32) -> i32 (new str_id)"""
    # locals: 2=id, 3=ptr, 4=oa, 5=la, 6=ob, 7=lb, 8=i
    f = WasmFunc([I32, I32], [I32], [(7, I32)])
    IDA, IDB, ID, PTR, OA, LA, OB, LB, I = range(9)
    f.i32_const(ST_STR_COUNT).i32_load().local_set(ID)
    f.i32_const(ST_STR_PTR).i32_load().local_set(PTR)
    f.i32_const(STR_OFF_BASE).local_get(IDA).i32_const(2).i32_shl().i32_add().i32_load().local_set(OA)
    f.i32_const(STR_LEN_BASE).local_get(IDA).i32_const(2).i32_shl().i32_add().i32_load().local_set(LA)
    f.i32_const(STR_OFF_BASE).local_get(IDB).i32_const(2).i32_shl().i32_add().i32_load().local_set(OB)
    f.i32_const(STR_LEN_BASE).local_get(IDB).i32_const(2).i32_shl().i32_add().i32_load().local_set(LB)
    f.i32_const(STR_OFF_BASE).local_get(ID).i32_const(2).i32_shl().i32_add().local_get(PTR).i32_store()
    f.i32_const(STR_LEN_BASE).local_get(ID).i32_const(2).i32_shl().i32_add().local_get(LA).local_get(LB).i32_add().i32_store()
    # Copy A
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(LA).i32_ge_s().br_if(1)
    f.i32_const(STR_DATA_BASE).local_get(PTR).i32_add().local_get(I).i32_add()
    f.i32_const(STR_DATA_BASE).local_get(OA).i32_add().local_get(I).i32_add().i32_load8_u().i32_store8()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()
    # Copy B
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(LB).i32_ge_s().br_if(1)
    f.i32_const(STR_DATA_BASE).local_get(PTR).i32_add().local_get(LA).i32_add().local_get(I).i32_add()
    f.i32_const(STR_DATA_BASE).local_get(OB).i32_add().local_get(I).i32_add().i32_load8_u().i32_store8()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()
    f.i32_const(ST_STR_PTR).local_get(PTR).local_get(LA).i32_add().local_get(LB).i32_add().i32_store()
    f.i32_const(ST_STR_COUNT).local_get(ID).i32_const(1).i32_add().i32_store()
    f.local_get(ID)
    return f


def build_str_eq() -> WasmFunc:
    """str_eq(id_a: i32, id_b: i32) -> i32"""
    # locals: 2=la, 3=oa, 4=ob, 5=i
    f = WasmFunc([I32, I32], [I32], [(4, I32)])
    IDA, IDB, LA, OA, OB, I = range(6)
    f.i32_const(STR_LEN_BASE).local_get(IDA).i32_const(2).i32_shl().i32_add().i32_load().local_tee(LA)
    f.i32_const(STR_LEN_BASE).local_get(IDB).i32_const(2).i32_shl().i32_add().i32_load().i32_ne().if_()
    f.i32_const(0).ret()
    f.end()
    f.i32_const(STR_OFF_BASE).local_get(IDA).i32_const(2).i32_shl().i32_add().i32_load().local_set(OA)
    f.i32_const(STR_OFF_BASE).local_get(IDB).i32_const(2).i32_shl().i32_add().i32_load().local_set(OB)
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(LA).i32_ge_s().br_if(1)
    f.i32_const(STR_DATA_BASE).local_get(OA).i32_add().local_get(I).i32_add().i32_load8_u()
    f.i32_const(STR_DATA_BASE).local_get(OB).i32_add().local_get(I).i32_add().i32_load8_u()
    f.i32_ne().if_().i32_const(0).ret().end()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()
    f.i32_const(1)
    return f


