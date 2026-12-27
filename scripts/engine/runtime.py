from .wasm_emit import WasmFunc, I32, F64
from .layout import *

# ============================================================
# DOD Runtime & Arena Helpers (stateful linear-memory ops)
# ============================================================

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
    """leaf_alloc_obj(proto_id: i32) -> i32 (allocates obj_id with given prototype, bounded 0..63)"""
    f = WasmFunc([I32], [I32], [(1, I32)])
    f.i32_const(ST_OBJ_COUNT).i32_load().i32_const(63).i32_and().local_set(1)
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
    f = WasmFunc([I32], [F64], [(5, I32), (2, F64)])
    SID, I, END, C, NEG, HDIG, VAL, FDIV = range(8)
    f.i32_const(STR_OFF_BASE).local_get(SID).i32_const(2).i32_shl().i32_add().i32_load().i32_const(STR_DATA_BASE).i32_add().local_set(I)
    f.local_get(I).i32_const(STR_LEN_BASE).local_get(SID).i32_const(2).i32_shl().i32_add().i32_load().i32_add().local_set(END)
    f.local_get(I).local_get(END).call(FN_LEAF_SKIP_WS_PTR).local_set(I)
    f.local_get(I).local_get(END).i32_ge_s().if_().f64_const(0.0).ret().end()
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
    f.block().loop()
    f.local_get(I).local_get(END).i32_ge_s().br_if(1)
    f.local_get(I).i32_load8_u().local_tee(C).call(FN_LEAF_IS_DIGIT).i32_eqz().br_if(1)
    f.i32_const(1).local_set(HDIG)
    f.local_get(VAL).f64_const(10.0).f64_mul().local_get(C).i32_const(48).i32_sub().f64_convert_i32_s().f64_add().local_set(VAL)
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()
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
    f.local_get(I).local_get(END).call(FN_LEAF_SKIP_WS_PTR).local_set(I)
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
    f = WasmFunc([I32, F64], [I32], [(4, I32)])
    TAG, VAL, N, NEG, POS, LEN = range(6)
    f.local_get(TAG).i32_const(TAG_STR).i32_eq().if_()
    f.local_get(VAL).i32_trunc_f64_s().ret()
    f.end()
    f.local_get(TAG).i32_const(TAG_UNDEF).i32_eq().if_().i32_const(0).ret().end()
    f.local_get(TAG).i32_const(TAG_NULL).i32_eq().if_().i32_const(5).ret().end()
    f.local_get(TAG).i32_const(TAG_BOOL).i32_eq().if_()
    f.local_get(VAL).f64_const(0.0).f64_ne().if_(I32).i32_const(6).else_().i32_const(7).end().ret()
    f.end()
    f.local_get(VAL).local_get(VAL).f64_ne()
    f.local_get(VAL).f64_const(2000000000.0).f64_ge().i32_or()
    f.local_get(VAL).f64_const(-2000000000.0).f64_le().i32_or().if_().i32_const(8).ret().end()
    f.i32_const(0).local_set(NEG)
    f.local_get(VAL).i32_trunc_f64_s().local_tee(N).i32_const(0).i32_lt_s().if_()
    f.i32_const(1).local_set(NEG)
    f.i32_const(0).local_get(N).i32_sub().local_set(N)
    f.end()
    f.i32_const(0x2F60).local_set(POS)
    f.local_get(N).i32_eqz().if_()
    f.local_get(POS).i32_const(1).i32_sub().local_tee(POS).i32_const(48).i32_store8()
    f.else_()
    f.block().loop()
    f.local_get(N).i32_eqz().br_if(1)
    f.local_get(POS).i32_const(1).i32_sub().local_tee(POS)
    f.local_get(N).i32_const(10).i32_rem_s().i32_const(48).i32_add().i32_store8()
    f.local_get(N).i32_const(10).op(0x6D).local_set(N)
    f.br(0)
    f.end().end()
    f.end()
    f.local_get(NEG).if_()
    f.local_get(POS).i32_const(1).i32_sub().local_tee(POS).i32_const(45).i32_store8()
    f.end()
    f.local_get(POS).i32_const(0x2F60).local_get(POS).i32_sub().call(FN_STR_ALLOC)
    return f

def build_gc_mark(atomic: bool = False) -> WasmFunc:
    """
    gc_mark() -> i32: Bitset mark-and-sweep pass.
    When atomic=True (shared memory build), uses work-stealing chunks of 32 slots via
    i32.atomic.rmw.add on ST_GC_CURSOR + i32.atomic.rmw.or on GC_*_MARK bitsets.
    """
    # locals: 0=i, 1=tag, 2=id, 3=live, 4=word_off, 5=bit, 6=end_i
    f = WasmFunc([], [I32], [(7, I32)])
    I, TAG, ID, LIVE, WOFF, BIT, ENDI = range(7)
    if not atomic:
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
        f.call(FN_LEAF_TAG_IS_HEAP_REF).if_()
        f.i32_const(VAR_VAL_BASE).local_get(I).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ID)
        f.local_get(ID).call(FN_LEAF_GC_WORD_OFF).local_set(WOFF)
        f.local_get(ID).call(FN_LEAF_GC_BIT_MASK).local_set(BIT)
        f.i32_const(GC_STR_MARK).local_get(TAG).i32_const(TAG_STR).i32_sub().i32_const(6).i32_shl().i32_add()
        f.local_get(WOFF).i32_add().local_tee(WOFF)
        f.local_get(WOFF).i32_load().local_get(BIT).i32_or().i32_store()
        f.local_get(LIVE).i32_const(1).i32_add().local_set(LIVE)
        f.end()
        f.local_get(I).i32_const(1).i32_add().local_set(I)
        f.br(0)
        f.end().end()
        # Transitive tracing pass: mark children of marked arrays & objects
        # 1. Marked arrays -> element refs
        f.i32_const(0).local_set(I)
        f.block().loop()
        f.local_get(I).i32_const(ST_ARR_COUNT).i32_load().i32_ge_s().br_if(1)
        f.i32_const(GC_ARR_MARK).local_get(I).call(FN_LEAF_GC_WORD_OFF).i32_add().i32_load()
        f.local_get(I).call(FN_LEAF_GC_BIT_MASK).i32_and().if_()
        f.i32_const(ARR_OFF_BASE).local_get(I).i32_const(2).i32_shl().i32_add().i32_load().local_set(WOFF)
        f.local_get(WOFF).i32_const(ARR_LEN_BASE).local_get(I).i32_const(2).i32_shl().i32_add().i32_load().i32_add().local_set(ENDI)
        f.block().loop()
        f.local_get(WOFF).local_get(ENDI).i32_ge_s().br_if(1)
        f.i32_const(ARR_ETAG_BASE).local_get(WOFF).i32_add().i32_load8_u().local_tee(TAG)
        f.call(FN_LEAF_TAG_IS_HEAP_REF).if_()
        f.i32_const(ARR_EVAL_BASE).local_get(WOFF).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ID)
        f.local_get(ID).call(FN_LEAF_GC_BIT_MASK).local_set(BIT)
        f.i32_const(GC_STR_MARK).local_get(TAG).i32_const(TAG_STR).i32_sub().i32_const(6).i32_shl().i32_add()
        f.local_get(ID).call(FN_LEAF_GC_WORD_OFF).i32_add().local_tee(ID)
        f.local_get(ID).i32_load().local_get(BIT).i32_or().i32_store()
        f.local_get(LIVE).i32_const(1).i32_add().local_set(LIVE)
        f.end()
        f.local_get(WOFF).i32_const(1).i32_add().local_set(WOFF)
        f.br(0)
        f.end().end()
        f.end()
        f.local_get(I).i32_const(1).i32_add().local_set(I)
        f.br(0)
        f.end().end()
        # 2. Marked objects -> property refs + prototype
        f.i32_const(0).local_set(I)
        f.block().loop()
        f.local_get(I).i32_const(ST_OBJ_COUNT).i32_load().i32_ge_s().br_if(1)
        f.i32_const(GC_OBJ_MARK).local_get(I).call(FN_LEAF_GC_WORD_OFF).i32_add().i32_load()
        f.local_get(I).call(FN_LEAF_GC_BIT_MASK).i32_and().if_()
        # Mark prototype if >= 0
        f.i32_const(OBJ_PROTO_BASE).local_get(I).i32_const(2).i32_shl().i32_add().i32_load().local_tee(ID)
        f.i32_const(0).i32_ge_s().if_()
        f.local_get(ID).call(FN_LEAF_GC_BIT_MASK).local_set(BIT)
        f.i32_const(GC_OBJ_MARK).local_get(ID).call(FN_LEAF_GC_WORD_OFF).i32_add().local_tee(ID)
        f.local_get(ID).i32_load().local_get(BIT).i32_or().i32_store()
        f.end()
        # Mark properties
        f.local_get(I).i32_const(4).i32_shl().local_set(WOFF)
        f.local_get(WOFF).i32_const(OBJ_LEN_BASE).local_get(I).i32_const(2).i32_shl().i32_add().i32_load().i32_add().local_set(ENDI)
        f.block().loop()
        f.local_get(WOFF).local_get(ENDI).i32_ge_s().br_if(1)
        f.i32_const(OBJ_PTAG_BASE).local_get(WOFF).i32_add().i32_load8_u().local_tee(TAG)
        f.call(FN_LEAF_TAG_IS_HEAP_REF).if_()
        f.i32_const(OBJ_PVAL_BASE).local_get(WOFF).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ID)
        f.local_get(ID).call(FN_LEAF_GC_BIT_MASK).local_set(BIT)
        f.i32_const(GC_STR_MARK).local_get(TAG).i32_const(TAG_STR).i32_sub().i32_const(6).i32_shl().i32_add()
        f.local_get(ID).call(FN_LEAF_GC_WORD_OFF).i32_add().local_tee(ID)
        f.local_get(ID).i32_load().local_get(BIT).i32_or().i32_store()
        f.local_get(LIVE).i32_const(1).i32_add().local_set(LIVE)
        f.end()
        f.local_get(WOFF).i32_const(1).i32_add().local_set(WOFF)
        f.br(0)
        f.end().end()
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

    # Atomic work-stealing parallel GC mark: each thread claims 32-slot chunks
    f.i32_const(0).local_set(LIVE)
    f.block().loop()
    f.i32_const(ST_GC_CURSOR).i32_const(32).op(0xFE, 0x1E, 0x02, 0x00).local_tee(I)  # i32.atomic.rmw.add
    f.i32_const(256).i32_ge_s().br_if(1)
    f.local_get(I).i32_const(32).i32_add().local_set(ENDI)
    f.block().loop()
    f.local_get(I).local_get(ENDI).i32_ge_s().br_if(1)
    f.i32_const(VAR_TAG_BASE).local_get(I).i32_add().i32_load8_u().local_tee(TAG)
    f.call(FN_LEAF_TAG_IS_HEAP_REF).if_()
    f.i32_const(VAR_VAL_BASE).local_get(I).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ID)
    f.local_get(ID).call(FN_LEAF_GC_WORD_OFF).local_set(WOFF)
    f.local_get(ID).call(FN_LEAF_GC_BIT_MASK).local_set(BIT)
    f.i32_const(GC_STR_MARK).local_get(TAG).i32_const(TAG_STR).i32_sub().i32_const(6).i32_shl().i32_add()
    f.local_get(WOFF).i32_add()
    f.local_get(BIT).op(0xFE, 0x33, 0x02, 0x00).drop()  # i32.atomic.rmw.or
    f.local_get(LIVE).i32_const(1).i32_add().local_set(LIVE)
    f.end()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()
    f.br(0)
    f.end().end()
    # Atomic transitive pass: mark children of marked arrays & objects via i32.atomic.rmw.or
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).i32_const(ST_ARR_COUNT).i32_load().i32_ge_s().br_if(1)
    f.i32_const(GC_ARR_MARK).local_get(I).call(FN_LEAF_GC_WORD_OFF).i32_add().i32_load()
    f.local_get(I).call(FN_LEAF_GC_BIT_MASK).i32_and().if_()
    f.i32_const(ARR_OFF_BASE).local_get(I).i32_const(2).i32_shl().i32_add().i32_load().local_set(WOFF)
    f.local_get(WOFF).i32_const(ARR_LEN_BASE).local_get(I).i32_const(2).i32_shl().i32_add().i32_load().i32_add().local_set(ENDI)
    f.block().loop()
    f.local_get(WOFF).local_get(ENDI).i32_ge_s().br_if(1)
    f.i32_const(ARR_ETAG_BASE).local_get(WOFF).i32_add().i32_load8_u().local_tee(TAG)
    f.call(FN_LEAF_TAG_IS_HEAP_REF).if_()
    f.i32_const(ARR_EVAL_BASE).local_get(WOFF).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ID)
    f.local_get(ID).call(FN_LEAF_GC_BIT_MASK).local_set(BIT)
    f.i32_const(GC_STR_MARK).local_get(TAG).i32_const(TAG_STR).i32_sub().i32_const(6).i32_shl().i32_add()
    f.local_get(ID).call(FN_LEAF_GC_WORD_OFF).i32_add()
    f.local_get(BIT).op(0xFE, 0x33, 0x02, 0x00).drop()  # i32.atomic.rmw.or
    f.end()
    f.local_get(WOFF).i32_const(1).i32_add().local_set(WOFF)
    f.br(0)
    f.end().end()
    f.end()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()
    f.local_get(LIVE)
    return f


def build_intern_ident() -> WasmFunc:
    """intern_ident(off: i32, len: i32) -> i32 (dense symbol ID 0..255, or -1 if full)"""
    f = WasmFunc([I32, I32], [I32], [(5, I32)])
    OFF, LEN, CNT, I, J, SOFF, MATCH = range(7)
    f.i32_const(ST_SYM_COUNT).i32_load().local_set(CNT)
    f.i32_const(0).local_set(I)
    f.block()
    f.loop()
    f.local_get(I).local_get(CNT).i32_ge_s().br_if(1)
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
    f.local_get(CNT).i32_const(255).i32_ge_s().if_().i32_const(-1).ret().end()
    f.i32_const(SYM_OFF_BASE).local_get(CNT).i32_const(2).i32_shl().i32_add().local_get(OFF).i32_store()
    f.i32_const(SYM_LEN_BASE).local_get(CNT).i32_const(2).i32_shl().i32_add().local_get(LEN).i32_store()
    f.i32_const(ST_SYM_COUNT).local_get(CNT).i32_const(1).i32_add().i32_store()
    f.local_get(CNT)
    return f


def build_str_alloc() -> WasmFunc:
    """str_alloc(src_ptr: i32, src_len: i32) -> i32 (str_id)"""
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
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(LA).i32_ge_s().br_if(1)
    f.i32_const(STR_DATA_BASE).local_get(PTR).i32_add().local_get(I).i32_add()
    f.i32_const(STR_DATA_BASE).local_get(OA).i32_add().local_get(I).i32_add().i32_load8_u().i32_store8()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()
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


def build_heap_grow() -> WasmFunc:
    """heap_grow(needed_end: i32) -> i32: grows Wasm linear memory via memory.grow up to 128 pages (8 MB)."""
    # params: 0=needed_end; locals: 1=cur_bytes, 2=delta_pages
    f = WasmFunc([I32], [I32], [(2, I32)])
    NEED, CUR, DELTA = 0, 1, 2
    f.memory_size().i32_const(16).i32_shl().local_tee(CUR)
    f.local_get(NEED).i32_ge_s().if_()
    f.local_get(CUR).ret()
    f.end()
    f.local_get(NEED).local_get(CUR).i32_sub().call(FN_LEAF_PAGES_FOR_BYTES).local_set(DELTA)
    f.local_get(DELTA).memory_grow().i32_const(0).i32_lt_s().if_()
    f.i32_const(-1).ret()
    f.end()
    f.memory_size().i32_const(16).i32_shl()
    return f


def build_heap_alloc() -> WasmFunc:
    """heap_alloc(nbytes: i32) -> i32: 8-byte aligned bump allocator in Page 4+ dynamic heap."""
    # params: 0=nbytes; locals: 1=ptr, 2=end
    f = WasmFunc([I32], [I32], [(2, I32)])
    N, PTR, END = 0, 1, 2
    f.local_get(N).call(FN_LEAF_ALIGN8).local_set(N)
    f.i32_const(ST_HEAP_PTR).i32_load().local_tee(PTR).i32_eqz().if_()
    f.i32_const(HEAP_BASE).local_set(PTR)
    f.end()
    f.local_get(PTR).local_get(N).i32_add().local_set(END)
    f.local_get(END).call(FN_HEAP_GROW).i32_const(0).i32_lt_s().if_()
    f.i32_const(-1).ret()
    f.end()
    f.i32_const(ST_HEAP_PTR).local_get(END).i32_store()
    f.local_get(PTR)
    return f


def build_rt_is_truthy() -> WasmFunc:
    """rt_is_truthy(tag: i32, val: f64) -> i32: full JS ToBoolean ('' is falsy; objects/arrays/fns always truthy)."""
    f = WasmFunc([I32, F64], [I32], [])
    f.local_get(0).i32_const(TAG_STR).i32_eq().if_()
    f.i32_const(STR_LEN_BASE).local_get(1).i32_trunc_f64_s().i32_const(2).i32_shl().i32_add().i32_load().i32_const(0).i32_ne().ret()
    f.end()
    f.local_get(0).i32_const(TAG_ARR).i32_ge_s().if_()
    f.i32_const(1).ret()
    f.end()
    f.local_get(0).local_get(1).call(FN_LEAF_IS_TRUTHY)
    return f


def build_str_alloc_esc() -> WasmFunc:
    """str_alloc_esc(src_ptr: i32, src_len: i32) -> i32: allocates string decoding JS escapes (\\n,\\t,\\r,\\xXX,\\uXXXX,\\<LF>)."""
    # params: 0=src, 1=len; locals: 2=id, 3=ptr, 4=i, 5=out_len, 6=c, 7=v, 8=k, 9=d
    f = WasmFunc([I32, I32], [I32], [(8, I32)])
    SRC, LEN, ID, PTR, I, OLEN, C, V, K, D = range(10)
    f.i32_const(ST_STR_COUNT).i32_load().local_set(ID)
    f.i32_const(ST_STR_PTR).i32_load().local_set(PTR)
    f.i32_const(STR_OFF_BASE).local_get(ID).i32_const(2).i32_shl().i32_add().local_get(PTR).i32_store()
    f.i32_const(0).local_set(I)
    f.i32_const(0).local_set(OLEN)

    def emit_byte(val_fn):
        f.i32_const(STR_DATA_BASE).local_get(PTR).i32_add().local_get(OLEN).i32_add()
        val_fn()
        f.i32_store8()
        f.local_get(OLEN).i32_const(1).i32_add().local_set(OLEN)

    def hex_digit_to_val(local_d):
        f.local_get(local_d).i32_const(48).i32_ge_s().local_get(local_d).i32_const(57).i32_le_s().i32_and().if_(I32)
        f.local_get(local_d).i32_const(48).i32_sub()
        f.else_()
        f.local_get(local_d).i32_const(97).i32_ge_s().local_get(local_d).i32_const(102).i32_le_s().i32_and().if_(I32)
        f.local_get(local_d).i32_const(87).i32_sub()
        f.else_()
        f.local_get(local_d).i32_const(55).i32_sub()
        f.end().end()

    f.block().loop()
    f.local_get(I).local_get(LEN).i32_ge_s().br_if(1)
    f.local_get(SRC).local_get(I).i32_add().i32_load8_u().local_tee(C)
    f.i32_const(92).i32_eq().local_get(I).i32_const(1).i32_add().local_get(LEN).i32_lt_s().i32_and().if_()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.local_get(SRC).local_get(I).i32_add().i32_load8_u().local_set(C)
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    # Line continuation \<LF> or \<CR>
    f.local_get(C).i32_const(10).i32_eq().local_get(C).i32_const(13).i32_eq().i32_or().if_()
    f.br(2)
    f.end()
    # \xXX (2 hex) or \uXXXX (4 hex)
    f.local_get(C).i32_const(120).i32_eq().local_get(C).i32_const(117).i32_eq().i32_or().if_()
    f.local_get(C).i32_const(117).i32_eq().if_(I32).i32_const(4).else_().i32_const(2).end().local_set(K)
    f.i32_const(0).local_set(V)
    f.block().loop()
    f.local_get(K).i32_eqz().local_get(I).local_get(LEN).i32_ge_s().i32_or().br_if(1)
    f.local_get(SRC).local_get(I).i32_add().i32_load8_u().local_set(D)
    f.local_get(V).i32_const(4).i32_shl()
    hex_digit_to_val(D)
    f.i32_or().local_set(V)
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.local_get(K).i32_const(1).i32_sub().local_set(K)
    f.br(0)
    f.end().end()
    emit_byte(lambda: f.local_get(V).i32_const(0xFF).i32_and())
    f.br(2)
    f.end()
    # Single-char escapes: n(10), t(9), r(13), b(8), f(12), v(11), 0(0)
    for ch, out_b in [(110, 10), (116, 9), (114, 13), (98, 8), (102, 12), (118, 11), (48, 0)]:
        f.local_get(C).i32_const(ch).i32_eq().if_()
        emit_byte(lambda b=out_b: f.i32_const(b))
        f.br(2)
        f.end()
    # Default: emit escaped char verbatim (\", \', \\, \A, \8)
    emit_byte(lambda: f.local_get(C))
    f.else_()
    emit_byte(lambda: f.local_get(C))
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.end()
    f.br(0)
    f.end().end()
    f.i32_const(STR_LEN_BASE).local_get(ID).i32_const(2).i32_shl().i32_add().local_get(OLEN).i32_store()
    f.i32_const(ST_STR_PTR).local_get(PTR).local_get(OLEN).i32_add().i32_store()
    f.i32_const(ST_STR_COUNT).local_get(ID).i32_const(1).i32_add().i32_store()
    f.local_get(ID)
    return f

