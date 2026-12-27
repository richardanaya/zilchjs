from .wasm_emit import WasmFunc, I32, F64
from .layout import *

# Max bytes in STR_DATA_BASE before PROM_TAG_BASE (0x17E00 - 0x11000 = 28160 B)
STR_DATA_CAP = 0x17E00 - STR_DATA_BASE

# GC live-count & dynamic-threshold metadata in verified-free Page 4 tail
# (0x45FE4..0x45FF7, after EVAL_SAVE_SYM 0x45FA4..0x45FC3 & EVAL_SAVE_CSP 0x45FC4..0x45FE3,
# and well before ARR_LEN_BASE = 0x46000)
ST_GC_STR_LIVE = 0x45FE4  # i32: live + newly-recycled string count in recycle mode
ST_GC_OBJ_LIVE = 0x45FE8  # i32: live + newly-recycled object count in recycle mode
ST_GC_STR_NEXT = 0x45FEC  # i32: next string GC trigger threshold in recycle mode
ST_GC_OBJ_NEXT = 0x45FF0  # i32: next object GC trigger threshold in recycle mode
ST_GC_PTR_NEXT = 0x45FF4  # i32: next STR_PTR GC trigger threshold in recycle mode
ST_GC_HWM_NEXT = 0x45FF8  # i32: next ST_STR_COUNT high-water trigger in recycle mode (catches direct-bump allocators)

# External runtime DOD table addresses (matching vm_fn_props, stmt_finally, stdlib_object, vm_toprim_lhs)
_FN_PLEN_BASE        = 0x1D300  # u8[128]
_FN_PTAG_BASE        = 0x1D580  # u8[512]
_FN_PVAL_BASE        = 0x1D800  # f64[512]
_ST_PEND_SP          = 0x2F724  # u32
_PEND_TAG_BASE       = 0x2F890  # u8[16]
_PEND_VAL_BASE       = 0x2F8A0  # f64[16]
_NON_EXT_MASK_ADDR   = 0x2F900  # u64 bitmask (obj 0..63)
_SEAL_MASK_ADDR      = 0x2F908  # u64 bitmask (obj 0..63)
_FREEZE_MASK_ADDR    = 0x2F914  # u64 bitmask (obj 0..63)
_LHS_SAVED_FLAG_BASE = 0x2F920  # u8[16]
_LHS_SAVED_RTAG_BASE = 0x2F930  # u8[16]
_LHS_SAVED_RVAL_BASE = 0x2F940  # f64[16]

# Exact bytecode instruction byte-length sets for opcodes 0..239 (matching opt_peephole.py + Wave 3)
_BC_OPS_LEN2 = frozenset({
    26, 27, 31, 36, 37, 38, 43, 44, 51, 52, 53, 54, 55, 56, 58, 60,
    62, 63, 64, 65, 68, 95, 96, 98, 116, 125, 127, 132, 134, 137, 141, 147,
    148, 149, 156, 167, 180, 181, 193, 199, 205, 208, 222, 228, 233,
})
_BC_OPS_LEN3_PLAIN = frozenset({
    5, 20, 21, 22, 23, 28, 39, 57, 61, 88, 113, 173, 177, 211,
})
_BC_OPS_LEN3_STR = frozenset({30, 234})  # OP_PUSH_STR, OP_NEW_REGEX (+ u16 str_id)
_BC_OPS_LEN4 = frozenset({85, 97})
_BC_OPS_LEN5 = frozenset({218})
_BC_OPS_LEN6 = frozenset({216, 217})
_BC_OPS_LEN8 = frozenset({214, 223, 225})
_BC_OPS_LEN9 = frozenset({212, 213, 215, 224})
_BC_OPS_LEN10 = frozenset({219})

# ============================================================
# DOD Runtime & Arena Helpers (stateful linear-memory ops)
# ============================================================

def build_leaf_strict_eq() -> WasmFunc:
    f = WasmFunc([I32, F64, I32, F64], [I32], [])
    f.local_get(0).local_get(2).i32_ne().if_().i32_const(0).ret().end()
    f.local_get(0).i32_const(TAG_STR).i32_eq().if_()
    f.local_get(1).i32_trunc_f64_s().local_get(3).i32_trunc_f64_s().call(FN_STR_EQ).ret()
    f.end()
    f.local_get(0).i32_const(TAG_BIGINT).i32_eq().if_()
    f.local_get(1).i32_trunc_f64_s().local_get(3).i32_trunc_f64_s().call(FN_BI_EQ).ret()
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
    """leaf_to_number(tag: i32, val: f64) -> f64 (ECMA-262 ToNumber for primitives + strings + obj/fn->NaN)"""
    f = WasmFunc([I32, F64], [F64], [])
    f.local_get(0).i32_const(TAG_UNDEF).i32_eq()
    f.local_get(0).i32_const(TAG_OBJ).i32_eq().i32_or()
    f.local_get(0).i32_const(TAG_FN).i32_eq().i32_or().if_(F64)
    f.f64_const(float("nan"))
    f.else_()
    f.local_get(0).i32_const(TAG_NULL).i32_eq().if_(F64)
    f.f64_const(0.0)
    f.else_()
    f.local_get(0).i32_const(TAG_STR).i32_eq().if_(F64)
    f.local_get(1).i32_trunc_f64_s().call(FN_LEAF_STR_TO_NUM)
    f.else_()
    f.local_get(0).i32_const(TAG_BIGINT).i32_eq().if_(F64)
    f.local_get(1).i32_trunc_f64_s().call(FN_BI_TO_F64)
    f.else_()
    f.local_get(1)
    f.end().end().end().end()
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
    f.local_get(TAG).i32_const(TAG_OBJ).i32_eq().if_()
    for idx, ch in enumerate(b"[object Object]"):
        f.i32_const(0x2F60 + idx).i32_const(ch).i32_store8()
    f.i32_const(0x2F60).i32_const(15).call(FN_STR_ALLOC).ret()
    f.end()
    f.local_get(TAG).i32_const(TAG_FN).i32_eq().if_()
    for idx, ch in enumerate(b"function() {}"):
        f.i32_const(0x2F60 + idx).i32_const(ch).i32_store8()
    f.i32_const(0x2F60).i32_const(13).call(FN_STR_ALLOC).ret()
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
    gc_mark() -> i32: Bitset mark pass over all GC roots + transitive arrays/objects.
    When atomic=True (shared memory build), uses work-stealing chunks via
    i32.atomic.rmw.add on ST_GC_CURSOR / MT_GC_ARR_CUR / MT_GC_OBJ_CUR and
    i32.atomic.rmw.or on GC_*_MARK bitsets (deterministic across 1, 2, 4 threads).
    """
    # locals: 0=i, 1=tag, 2=id, 3=live, 4=word_off, 5=bit, 6=end_i, 7=chunk_end,
    #         8=cnt, 9=j, 10=soff, 11=slen, 12=str_cnt
    f = WasmFunc([], [I32], [(13, I32)])
    I, TAG, ID, LIVE, WOFF, BIT, ENDI, CHUNK_END, CNT, J, SOFF, SLEN, STR_CNT = range(13)

    def emit_mark_bitset(base_addr: int, id_local: int) -> None:
        """Mark bit `id_local` (must already be validated `< 512` unsigned) in bitset `base_addr`."""
        if atomic:
            f.i32_const(base_addr).local_get(id_local).call(FN_LEAF_GC_WORD_OFF).i32_add()
            f.local_get(id_local).call(FN_LEAF_GC_BIT_MASK).i32_atomic_rmw_or().drop()
        else:
            f.local_get(id_local).call(FN_LEAF_GC_BIT_MASK).local_set(BIT)
            f.i32_const(base_addr).local_get(id_local).call(FN_LEAF_GC_WORD_OFF).i32_add().local_tee(WOFF)
            f.local_get(WOFF).i32_load().local_get(BIT).i32_or().i32_store()

    def emit_mark_tagged_id(tag_local: int, id_local: int, inc_live: bool = False) -> None:
        """Mark `id_local` in bitset selected by `tag_local` (TAG_STR..TAG_OBJ), guarded `< 512`."""
        f.local_get(id_local).i32_const(512).i32_lt_u().if_()
        if atomic:
            f.i32_const(GC_STR_MARK).local_get(tag_local).i32_const(TAG_STR).i32_sub().i32_const(6).i32_shl().i32_add()
            f.local_get(id_local).call(FN_LEAF_GC_WORD_OFF).i32_add()
            f.local_get(id_local).call(FN_LEAF_GC_BIT_MASK).i32_atomic_rmw_or().drop()
        else:
            f.local_get(id_local).call(FN_LEAF_GC_BIT_MASK).local_set(BIT)
            f.i32_const(GC_STR_MARK).local_get(tag_local).i32_const(TAG_STR).i32_sub().i32_const(6).i32_shl().i32_add()
            f.local_get(id_local).call(FN_LEAF_GC_WORD_OFF).i32_add().local_tee(WOFF)
            f.local_get(WOFF).i32_load().local_get(BIT).i32_or().i32_store()
        if inc_live:
            f.local_get(LIVE).i32_const(1).i32_add().local_set(LIVE)
        f.end()

    def emit_extra_phase1_roots() -> None:
        """Mark extra runtime roots (idempotent & zero-safe on zeroed memory)."""
        # 1. Static strings 0..14 (if < ST_STR_COUNT)
        f.i32_const(ST_STR_COUNT).i32_load().local_tee(CNT)
        f.i32_const(15).i32_gt_s().if_()
        f.i32_const(15).local_set(CNT)
        f.end()
        f.i32_const(0).local_set(I)
        f.block().loop()
        f.local_get(I).local_get(CNT).i32_ge_s().br_if(1)
        emit_mark_bitset(GC_STR_MARK, I)
        f.local_get(I).i32_const(1).i32_add().local_set(I)
        f.br(0)
        f.end().end()

        # 2. Completion value RES_TAG / RES_VAL
        f.i32_const(RES_TAG).i32_load().local_tee(TAG).call(FN_LEAF_TAG_IS_HEAP_REF).if_()
        f.i32_const(RES_VAL).f64_load().i32_trunc_f64_s().local_set(ID)
        emit_mark_tagged_id(TAG, ID, inc_live=False)
        f.end()

        # 3. Function name strings FN_NAME_STR_BASE[0..ST_FN_COUNT-1]
        f.i32_const(ST_FN_COUNT).i32_load().local_tee(CNT)
        f.i32_const(256).i32_gt_s().if_()
        f.i32_const(256).local_set(CNT)
        f.end()
        f.i32_const(ST_STR_COUNT).i32_load().local_tee(STR_CNT)
        f.i32_const(512).i32_gt_s().if_()
        f.i32_const(512).local_set(STR_CNT)
        f.end()
        f.i32_const(0).local_set(I)
        f.block().loop()
        f.local_get(I).local_get(CNT).i32_ge_s().br_if(1)
        f.i32_const(FN_NAME_STR_BASE).local_get(I).i32_const(2).i32_shl().i32_add().i32_load().local_tee(ID)
        f.local_get(STR_CNT).i32_lt_u().if_()
        emit_mark_bitset(GC_STR_MARK, ID)
        f.end()
        f.local_get(I).i32_const(1).i32_add().local_set(I)
        f.br(0)
        f.end().end()

        # 4. Global Symbol registry keys SYM_REG_KEY_BASE[0..ST_SYM_REG_COUNT-1]
        f.i32_const(ST_SYM_REG_COUNT).i32_load().local_tee(CNT)
        f.i32_const(32).i32_gt_s().if_()
        f.i32_const(32).local_set(CNT)
        f.end()
        f.i32_const(0).local_set(I)
        f.block().loop()
        f.local_get(I).local_get(CNT).i32_ge_s().br_if(1)
        f.i32_const(SYM_REG_KEY_BASE).local_get(I).i32_const(2).i32_shl().i32_add().i32_load().local_tee(ID)
        f.local_get(STR_CNT).i32_lt_u().if_()
        emit_mark_bitset(GC_STR_MARK, ID)
        f.end()
        f.local_get(I).i32_const(1).i32_add().local_set(I)
        f.br(0)
        f.end().end()

        # 5. Lazy Array.prototype & RegExp.prototype (guarded < min(ST_OBJ_COUNT, 512) so zeroed mem skips)
        f.i32_const(ST_OBJ_COUNT).i32_load().local_tee(CNT)
        f.i32_const(512).i32_gt_s().if_()
        f.i32_const(512).local_set(CNT)
        f.end()
        for proto_addr in (ST_ARR_PROTO_OBJ, ST_REGEXP_PROTO):
            f.i32_const(proto_addr).i32_load().local_tee(ID)
            f.local_get(CNT).i32_lt_u().if_()
            emit_mark_bitset(GC_OBJ_MARK, ID)
            f.end()

        # 6. Active `with` scope objects WITH_OBJ_BASE[0..ST_WITH_SP-1]
        f.i32_const(ST_WITH_SP).i32_load().local_tee(ENDI)
        f.i32_const(4).i32_gt_s().if_()
        f.i32_const(4).local_set(ENDI)
        f.end()
        f.i32_const(0).local_set(I)
        f.block().loop()
        f.local_get(I).local_get(ENDI).i32_ge_s().br_if(1)
        f.i32_const(WITH_OBJ_BASE).local_get(I).i32_const(2).i32_shl().i32_add().i32_load().local_tee(ID)
        f.local_get(CNT).i32_lt_u().if_()
        emit_mark_bitset(GC_OBJ_MARK, ID)
        f.end()
        f.local_get(I).i32_const(1).i32_add().local_set(I)
        f.br(0)
        f.end().end()

        # 7. Per-iteration `for (let)` closure cells CELL_TAG_BASE / CELL_VAL_BASE[0..ST_CELL_COUNT-1]
        f.i32_const(ST_CELL_COUNT).i32_load().local_tee(CNT)
        f.i32_const(64).i32_gt_s().if_()
        f.i32_const(64).local_set(CNT)
        f.end()
        f.i32_const(0).local_set(I)
        f.block().loop()
        f.local_get(I).local_get(CNT).i32_ge_s().br_if(1)
        f.i32_const(CELL_TAG_BASE).local_get(I).i32_add().i32_load8_u().local_tee(TAG)
        f.call(FN_LEAF_TAG_IS_HEAP_REF).if_()
        f.i32_const(CELL_VAL_BASE).local_get(I).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ID)
        emit_mark_tagged_id(TAG, ID, inc_live=False)
        f.end()
        f.local_get(I).i32_const(1).i32_add().local_set(I)
        f.br(0)
        f.end().end()

        # 8. Interned symbols SYM_OFF_BASE[0..ST_SYM_COUNT-1] pointing into [STR_DATA_BASE, STR_DATA_BASE + ST_STR_PTR)
        f.i32_const(ST_SYM_COUNT).i32_load().local_tee(CNT)
        f.i32_const(256).i32_gt_s().if_()
        f.i32_const(256).local_set(CNT)
        f.end()
        f.local_get(CNT).i32_const(0).i32_gt_s()
        f.local_get(STR_CNT).i32_const(0).i32_gt_s().i32_and()
        f.i32_const(ST_STR_PTR).i32_load().local_tee(CHUNK_END).i32_const(0).i32_gt_s().i32_and().if_()
        f.i32_const(STR_DATA_BASE).local_get(CHUNK_END).i32_add().local_set(CHUNK_END)
        f.i32_const(0).local_set(I)
        f.block().loop()
        f.local_get(I).local_get(CNT).i32_ge_s().br_if(1)
        f.i32_const(SYM_OFF_BASE).local_get(I).i32_const(2).i32_shl().i32_add().i32_load().local_tee(SOFF)
        f.i32_const(STR_DATA_BASE).i32_ge_u()
        f.local_get(SOFF).local_get(CHUNK_END).i32_lt_u().i32_and().if_()
        f.local_get(SOFF).i32_const(STR_DATA_BASE).i32_sub().local_set(SOFF)
        f.i32_const(SYM_LEN_BASE).local_get(I).i32_const(2).i32_shl().i32_add().i32_load().local_set(SLEN)
        f.i32_const(0).local_set(J)
        f.block().loop()
        f.local_get(J).local_get(STR_CNT).i32_ge_s().br_if(1)
        f.i32_const(STR_OFF_BASE).local_get(J).i32_const(2).i32_shl().i32_add().i32_load().local_set(WOFF)
        f.i32_const(STR_LEN_BASE).local_get(J).i32_const(2).i32_shl().i32_add().i32_load().local_set(ENDI)
        # Match if SOFF >= WOFF && SOFF + SLEN <= WOFF + ENDI && (ENDI > 0 || (SOFF == WOFF && SLEN == 0))
        f.local_get(SOFF).local_get(WOFF).i32_ge_s()
        f.local_get(SOFF).local_get(SLEN).i32_add().local_get(WOFF).local_get(ENDI).i32_add().i32_le_s().i32_and()
        f.local_get(ENDI).i32_const(0).i32_gt_s()
        f.local_get(SOFF).local_get(WOFF).i32_eq().local_get(SLEN).i32_eqz().i32_and().i32_or().i32_and().if_()
        emit_mark_bitset(GC_STR_MARK, J)
        f.end()
        f.local_get(J).i32_const(1).i32_add().local_set(J)
        f.br(0)
        f.end().end()
        f.end()
        f.local_get(I).i32_const(1).i32_add().local_set(I)
        f.br(0)
        f.end().end()
        f.end()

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
        emit_mark_tagged_id(TAG, ID, inc_live=True)
        f.end()
        f.local_get(I).i32_const(1).i32_add().local_set(I)
        f.br(0)
        f.end().end()
        # Extra Phase 1 roots
        emit_extra_phase1_roots()
        # Transitive tracing pass: mark children of marked arrays & objects
        # 1. Marked arrays -> element refs
        f.i32_const(ST_ARR_COUNT).i32_load().local_tee(CNT)
        f.i32_const(512).i32_gt_s().if_()
        f.i32_const(512).local_set(CNT)
        f.end()
        f.i32_const(0).local_set(I)
        f.block().loop()
        f.local_get(I).local_get(CNT).i32_ge_s().br_if(1)
        f.i32_const(GC_ARR_MARK).local_get(I).call(FN_LEAF_GC_WORD_OFF).i32_add().i32_load()
        f.local_get(I).call(FN_LEAF_GC_BIT_MASK).i32_and().if_()
        f.i32_const(ARR_OFF_BASE).local_get(I).i32_const(2).i32_shl().i32_add().i32_load().local_set(J)
        f.local_get(J).i32_const(ARR_LEN_BASE).local_get(I).i32_const(2).i32_shl().i32_add().i32_load().i32_add().local_tee(ENDI)
        f.i32_const(8192).i32_gt_s().if_()
        f.i32_const(8192).local_set(ENDI)
        f.end()
        f.block().loop()
        f.local_get(J).local_get(ENDI).i32_ge_s().br_if(1)
        f.i32_const(ARR_ETAG_BASE).local_get(J).i32_add().i32_load8_u().local_tee(TAG)
        f.call(FN_LEAF_TAG_IS_HEAP_REF).if_()
        f.i32_const(ARR_EVAL_BASE).local_get(J).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ID)
        emit_mark_tagged_id(TAG, ID, inc_live=True)
        f.end()
        f.local_get(J).i32_const(1).i32_add().local_set(J)
        f.br(0)
        f.end().end()
        f.end()
        f.local_get(I).i32_const(1).i32_add().local_set(I)
        f.br(0)
        f.end().end()
        # 2. Marked objects -> prototype + boxed RegExp pattern string + property refs
        f.i32_const(ST_OBJ_COUNT).i32_load().local_tee(CNT)
        f.i32_const(512).i32_gt_s().if_()
        f.i32_const(512).local_set(CNT)
        f.end()
        f.i32_const(ST_STR_COUNT).i32_load().local_tee(STR_CNT)
        f.i32_const(512).i32_gt_s().if_()
        f.i32_const(512).local_set(STR_CNT)
        f.end()
        f.i32_const(0).local_set(I)
        f.block().loop()
        f.local_get(I).local_get(CNT).i32_ge_s().br_if(1)
        f.i32_const(GC_OBJ_MARK).local_get(I).call(FN_LEAF_GC_WORD_OFF).i32_add().i32_load()
        f.local_get(I).call(FN_LEAF_GC_BIT_MASK).i32_and().if_()
        # Mark prototype if valid obj_id
        f.i32_const(OBJ_PROTO_BASE).local_get(I).i32_const(2).i32_shl().i32_add().i32_load().local_tee(ID)
        f.local_get(CNT).i32_lt_u().if_()
        emit_mark_bitset(GC_OBJ_MARK, ID)
        f.end()
        # Mark boxed RegExp pattern string OBJ_RE_STR_BASE[I] if != 0xFFFF and < STR_CNT
        f.i32_const(OBJ_RE_STR_BASE).local_get(I).i32_const(1).i32_shl().i32_add().i32_load16_u().local_tee(ID)
        f.local_get(STR_CNT).i32_lt_u().if_()
        emit_mark_bitset(GC_STR_MARK, ID)
        f.end()
        # Mark properties
        f.local_get(I).i32_const(4).i32_shl().local_set(J)
        f.i32_const(OBJ_LEN_BASE).local_get(I).i32_const(2).i32_shl().i32_add().i32_load().local_tee(ENDI)
        f.i32_const(16).i32_gt_s().if_()
        f.i32_const(16).local_set(ENDI)
        f.end()
        f.local_get(J).local_get(ENDI).i32_add().local_set(ENDI)
        f.block().loop()
        f.local_get(J).local_get(ENDI).i32_ge_s().br_if(1)
        f.i32_const(OBJ_PTAG_BASE).local_get(J).i32_add().i32_load8_u().local_tee(TAG)
        f.call(FN_LEAF_TAG_IS_HEAP_REF).if_()
        f.i32_const(OBJ_PVAL_BASE).local_get(J).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ID)
        emit_mark_tagged_id(TAG, ID, inc_live=True)
        f.end()
        f.local_get(J).i32_const(1).i32_add().local_set(J)
        f.br(0)
        f.end().end()
        f.end()
        f.local_get(I).i32_const(1).i32_add().local_set(I)
        f.br(0)
        f.end().end()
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
    emit_mark_tagged_id(TAG, ID, inc_live=True)
    f.end()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()
    f.br(0)
    f.end().end()
    # Extra Phase 1 roots (atomic.rmw.or, 100% deterministic & idempotent across 1, 2, 4 threads)
    emit_extra_phase1_roots()
    # Phase 2: Atomic work-stealing transitive pass over marked arrays (chunks of 16 via MT_GC_ARR_CUR)
    f.i32_const(ST_ARR_COUNT).i32_load().local_tee(CNT)
    f.i32_const(512).i32_gt_s().if_()
    f.i32_const(512).local_set(CNT)
    f.end()
    f.local_get(CNT).i32_const(0).i32_gt_s().if_()
    f.block().loop()
    f.i32_const(MT_GC_ARR_CUR).i32_const(16).i32_atomic_rmw_add().local_tee(I)
    f.local_get(CNT).i32_ge_s().br_if(1)
    f.local_get(I).i32_const(16).local_get(CNT).call(FN_LEAF_MT_CHUNK_END).local_set(CHUNK_END)
    f.block().loop()
    f.local_get(I).local_get(CHUNK_END).i32_ge_s().br_if(1)
    f.i32_const(GC_ARR_MARK).local_get(I).call(FN_LEAF_GC_WORD_OFF).i32_add().i32_atomic_load()
    f.local_get(I).call(FN_LEAF_GC_BIT_MASK).i32_and().if_()
    f.i32_const(ARR_OFF_BASE).local_get(I).i32_const(2).i32_shl().i32_add().i32_load().local_set(WOFF)
    f.local_get(WOFF).i32_const(ARR_LEN_BASE).local_get(I).i32_const(2).i32_shl().i32_add().i32_load().i32_add().local_tee(ENDI)
    f.i32_const(8192).i32_gt_s().if_()
    f.i32_const(8192).local_set(ENDI)
    f.end()
    f.block().loop()
    f.local_get(WOFF).local_get(ENDI).i32_ge_s().br_if(1)
    f.i32_const(ARR_ETAG_BASE).local_get(WOFF).i32_add().i32_load8_u().local_tee(TAG)
    f.call(FN_LEAF_TAG_IS_HEAP_REF).if_()
    f.i32_const(ARR_EVAL_BASE).local_get(WOFF).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ID)
    emit_mark_tagged_id(TAG, ID, inc_live=False)
    f.end()
    f.local_get(WOFF).i32_const(1).i32_add().local_set(WOFF)
    f.br(0)
    f.end().end()
    f.end()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()
    f.br(0)
    f.end().end()
    f.end()
    # Phase 3: Atomic work-stealing transitive object + prototype + RegExp pattern marking (chunks of 16 via MT_GC_OBJ_CUR)
    f.i32_const(ST_OBJ_COUNT).i32_load().local_tee(CNT)
    f.i32_const(512).i32_gt_s().if_()
    f.i32_const(512).local_set(CNT)
    f.end()
    f.i32_const(ST_STR_COUNT).i32_load().local_tee(STR_CNT)
    f.i32_const(512).i32_gt_s().if_()
    f.i32_const(512).local_set(STR_CNT)
    f.end()
    f.local_get(CNT).i32_const(0).i32_gt_s().if_()
    f.block().loop()
    f.i32_const(MT_GC_OBJ_CUR).i32_const(16).i32_atomic_rmw_add().local_tee(I)
    f.local_get(CNT).i32_ge_s().br_if(1)
    f.local_get(I).i32_const(16).local_get(CNT).call(FN_LEAF_MT_CHUNK_END).local_set(CHUNK_END)
    f.block().loop()
    f.local_get(I).local_get(CHUNK_END).i32_ge_s().br_if(1)
    f.i32_const(GC_OBJ_MARK).local_get(I).call(FN_LEAF_GC_WORD_OFF).i32_add().i32_atomic_load()
    f.local_get(I).call(FN_LEAF_GC_BIT_MASK).i32_and().if_()
    f.i32_const(OBJ_PROTO_BASE).local_get(I).i32_const(2).i32_shl().i32_add().i32_load().local_tee(ID)
    f.local_get(CNT).i32_lt_u().if_()
    emit_mark_bitset(GC_OBJ_MARK, ID)
    f.end()
    f.i32_const(OBJ_RE_STR_BASE).local_get(I).i32_const(1).i32_shl().i32_add().i32_load16_u().local_tee(ID)
    f.local_get(STR_CNT).i32_lt_u().if_()
    emit_mark_bitset(GC_STR_MARK, ID)
    f.end()
    f.local_get(I).i32_const(4).i32_shl().local_set(WOFF)
    f.i32_const(OBJ_LEN_BASE).local_get(I).i32_const(2).i32_shl().i32_add().i32_load().local_tee(ENDI)
    f.i32_const(16).i32_gt_s().if_()
    f.i32_const(16).local_set(ENDI)
    f.end()
    f.local_get(WOFF).local_get(ENDI).i32_add().local_set(ENDI)
    f.block().loop()
    f.local_get(WOFF).local_get(ENDI).i32_ge_s().br_if(1)
    f.i32_const(OBJ_PTAG_BASE).local_get(WOFF).i32_add().i32_load8_u().local_tee(TAG)
    f.call(FN_LEAF_TAG_IS_HEAP_REF).if_()
    f.i32_const(OBJ_PVAL_BASE).local_get(WOFF).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ID)
    emit_mark_tagged_id(TAG, ID, inc_live=False)
    f.end()
    f.local_get(WOFF).i32_const(1).i32_add().local_set(WOFF)
    f.br(0)
    f.end().end()
    f.end()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()
    f.br(0)
    f.end().end()
    f.end()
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


def _emit_alloc_str_slot(f: WasmFunc, ID: int, CUR: int, TRIES: int, WADDR: int, BIT: int) -> None:
    """Select next string ID (0..511): fast bump when ST_GC_STR_MODE == 0 or ST_STR_COUNT < 15,
    else circular free-slot scan over 15..511 from GC_STR_MARK starting at ST_GC_SCAN_STR.
    Returns `-1` immediately via `ret` if no free slot exists.
    On success, leaves allocated slot in `ID` and clears `STR_REGEX_FLAGS[ID] = 0`.
    """
    f.i32_const(ST_GC_STR_MODE).i32_load().i32_eqz()
    f.i32_const(ST_STR_COUNT).i32_load().i32_const(15).i32_lt_s().i32_or().if_()
    # Fast bump path
    f.i32_const(ST_STR_COUNT).i32_load().local_tee(ID)
    f.i32_const(512).i32_ge_s().if_().i32_const(-1).ret().end()
    f.i32_const(ST_STR_COUNT).local_get(ID).i32_const(1).i32_add().i32_store()
    f.else_()
    # Free-slot recycle path over 15..511 (497 slots)
    f.i32_const(ST_GC_SCAN_STR).i32_load().local_tee(CUR)
    f.i32_const(15).i32_lt_s().local_get(CUR).i32_const(512).i32_ge_s().i32_or().if_()
    f.i32_const(15).local_set(CUR)
    f.end()
    f.i32_const(-1).local_set(ID)
    f.i32_const(0).local_set(TRIES)
    f.block().loop()
    f.local_get(TRIES).i32_const(497).i32_ge_s().br_if(1)
    f.i32_const(GC_STR_MARK).local_get(CUR).call(FN_LEAF_GC_WORD_OFF).i32_add().local_tee(WADDR)
    f.i32_load()
    f.local_get(CUR).call(FN_LEAF_GC_BIT_MASK).local_tee(BIT)
    f.i32_and().i32_eqz().if_()
    # Claim free slot: mark bit in GC_STR_MARK so subsequent allocs before next GC keep it
    f.local_get(WADDR).local_get(WADDR).i32_load().local_get(BIT).i32_or().i32_store()
    f.local_get(CUR).local_set(ID)
    f.local_get(CUR).i32_const(1).i32_add().local_tee(CUR)
    f.i32_const(512).i32_ge_s().if_()
    f.i32_const(15).local_set(CUR)
    f.end()
    f.i32_const(ST_GC_SCAN_STR).local_get(CUR).i32_store()
    f.local_get(ID).i32_const(ST_STR_COUNT).i32_load().i32_ge_s().if_()
    f.i32_const(ST_STR_COUNT).local_get(ID).i32_const(1).i32_add().i32_store()
    f.end()
    f.i32_const(ST_GC_STR_LIVE).i32_const(ST_GC_STR_LIVE).i32_load().i32_const(1).i32_add().i32_store()
    f.br(2)
    f.end()
    f.local_get(CUR).i32_const(1).i32_add().local_tee(CUR)
    f.i32_const(512).i32_ge_s().if_()
    f.i32_const(15).local_set(CUR)
    f.end()
    f.local_get(TRIES).i32_const(1).i32_add().local_set(TRIES)
    f.br(0)
    f.end().end()
    f.local_get(ID).i32_const(0).i32_lt_s().if_().i32_const(-1).ret().end()
    f.end()
    # Clear RegExp flags sidecar on newly allocated/recycled string slot
    f.i32_const(STR_REGEX_FLAGS).local_get(ID).i32_add().i32_const(0).i32_store8()


def build_str_alloc() -> WasmFunc:
    """str_alloc(src_ptr: i32, src_len: i32) -> i32 (str_id, or -1 if arena full)"""
    f = WasmFunc([I32, I32], [I32], [(7, I32)])
    SRC, LEN, ID, PTR, I, CUR, TRIES, WADDR, BIT = range(9)
    # Defensive per-eval reset when static string 0 is registered at ST_STR_COUNT == 0
    f.i32_const(ST_STR_COUNT).i32_load().i32_eqz().if_()
    f.i32_const(ST_GC_STR_MODE).i32_const(0).i32_store()
    f.i32_const(ST_GC_SCAN_STR).i32_const(15).i32_store()
    f.i32_const(ST_GC_STR_LIVE).i32_const(0).i32_store()
    f.i32_const(ST_EVAL_DEPTH).i32_const(0).i32_store()
    f.i32_const(ST_OBJ_COUNT).i32_load().i32_eqz().if_()
    f.i32_const(ST_GC_OBJ_MODE).i32_const(0).i32_store()
    f.i32_const(ST_GC_SCAN_OBJ).i32_const(0).i32_store()
    f.i32_const(ST_GC_OBJ_LIVE).i32_const(0).i32_store()
    f.end()
    f.end()
    # Bounds check against STR_DATA_CAP (28160 B before PROM_TAG_BASE)
    f.i32_const(ST_STR_PTR).i32_load().local_set(PTR)
    f.local_get(LEN).i32_const(0).i32_lt_s()
    f.local_get(PTR).local_get(LEN).i32_add().i32_const(STR_DATA_CAP).i32_gt_s().i32_or().if_()
    f.i32_const(-1).ret()
    f.end()
    _emit_alloc_str_slot(f, ID, CUR, TRIES, WADDR, BIT)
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
    f.local_get(ID)
    return f


def build_str_concat() -> WasmFunc:
    """str_concat(id_a: i32, id_b: i32) -> i32 (new str_id, or -1 if arena full)"""
    f = WasmFunc([I32, I32], [I32], [(11, I32)])
    IDA, IDB, ID, PTR, OA, LA, OB, LB, I, CUR, TRIES, WADDR, BIT = range(13)
    f.local_get(IDA).i32_const(512).i32_ge_u()
    f.local_get(IDB).i32_const(512).i32_ge_u().i32_or().if_().i32_const(-1).ret().end()
    f.i32_const(ST_STR_PTR).i32_load().local_set(PTR)
    f.i32_const(STR_OFF_BASE).local_get(IDA).i32_const(2).i32_shl().i32_add().i32_load().local_set(OA)
    f.i32_const(STR_LEN_BASE).local_get(IDA).i32_const(2).i32_shl().i32_add().i32_load().local_set(LA)
    f.i32_const(STR_OFF_BASE).local_get(IDB).i32_const(2).i32_shl().i32_add().i32_load().local_set(OB)
    f.i32_const(STR_LEN_BASE).local_get(IDB).i32_const(2).i32_shl().i32_add().i32_load().local_set(LB)
    # Bounds check against STR_DATA_CAP
    f.local_get(LA).local_get(LB).i32_add().local_tee(I).i32_const(0).i32_lt_s()
    f.local_get(PTR).local_get(I).i32_add().i32_const(STR_DATA_CAP).i32_gt_s().i32_or().if_()
    f.i32_const(-1).ret()
    f.end()
    _emit_alloc_str_slot(f, ID, CUR, TRIES, WADDR, BIT)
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
    """rt_is_truthy(tag: i32, val: f64) -> i32: full JS ToBoolean ('' and 0n are falsy; objects/arrays/fns always truthy)."""
    f = WasmFunc([I32, F64], [I32], [(1, I32)])
    f.local_get(0).i32_const(TAG_STR).i32_eq().if_()
    f.i32_const(STR_LEN_BASE).local_get(1).i32_trunc_f64_s().i32_const(2).i32_shl().i32_add().i32_load().i32_const(0).i32_ne().ret()
    f.end()
    f.local_get(0).i32_const(TAG_BIGINT).i32_eq().if_()
    f.local_get(1).i32_trunc_f64_s().i32_const(3).i32_shl().local_tee(2)
    f.i64_load(off=BI_LO_BASE).local_get(2).i64_load(off=BI_HI_BASE).i64_or().i64_eqz().i32_eqz().ret()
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
    f.i32_const(ST_STR_PTR).i32_load().local_set(PTR)
    f.local_get(LEN).i32_const(0).i32_lt_s()
    f.local_get(PTR).local_get(LEN).i32_add().i32_const(STR_DATA_CAP).i32_gt_s().i32_or().if_()
    f.i32_const(-1).ret()
    f.end()
    _emit_alloc_str_slot(f, ID, C, V, K, D)
    f.i32_const(STR_OFF_BASE).local_get(ID).i32_const(2).i32_shl().i32_add().local_get(PTR).i32_store()
    f.i32_const(0).local_set(I)
    f.i32_const(0).local_set(OLEN)

    def emit_byte(val_fn):
        f.i32_const(STR_DATA_BASE).local_get(PTR).i32_add().local_get(OLEN).i32_add()
        val_fn()
        f.i32_store8()
        f.local_get(OLEN).i32_const(1).i32_add().local_set(OLEN)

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
    f.local_get(D).call(FN_LEAF_HEX_VAL)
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
    f.local_get(ID)
    return f


def build_gc_collect() -> WasmFunc:
    """gc_collect(sp: i32, bp: i32) -> i32 (FN_GC_COLLECT = 236).

    Full mark-and-compact GC pass:
      1. Clears GC_*_MARK bitsets & parallel cursors, invokes FN_GC_MARK().
      2. Marks all VM-stack, closure, function-prototype/property, promise/job,
         proxy, bind, generator, iterator, pending-finally, LHS-ToPrimitive, and
         bytecode-embedded (OP_PUSH_STR / OP_NEW_REGEX) roots.
      3. Runs a fixed-point transitive mark closure over marked arrays & objects
         (including OBJ_PROTO_BASE and boxed RegExp OBJ_RE_STR_BASE).
      4. Compacts all live strings through GC_COMPACT_BUF (0x1B000..0x1D1FF, <= 8192 B),
         relocating any SYM_OFF_BASE[s] pointers (exact or substring inside eval source)
         without aliasing, and updates ST_STR_PTR.
      5. Enables free-slot recycling (ST_GC_STR_MODE=1, ST_GC_OBJ_MODE=1), resets scan
         cursors (ST_GC_SCAN_STR=15, ST_GC_SCAN_OBJ=0), shrinks high-water counts to
         max_live_id + 1, and computes dynamic next-GC thresholds.
    """
    # params: 0=SP, 1=BP
    # locals: 2=I, 3=J, 4=K, 5=TAG, 6=ID, 7=WADDR, 8=BIT, 9=CNT, 10=ENDI,
    #         11=CHANGED, 12=PASS, 13=LIVE_STR, 14=LIVE_OBJ, 15=MAX_STR, 16=MAX_OBJ,
    #         17=TOT_BYTES, 18=DST, 19=OLD_OFF, 20=LN, 21=SOFF, 22=SLEN
    f = WasmFunc([I32, I32], [I32], [(21, I32)])
    (
        SP, BP, I, J, K, TAG, ID, WADDR, BIT, CNT, ENDI,
        CHANGED, PASS, LIVE_STR, LIVE_OBJ, MAX_STR, MAX_OBJ,
        TOT_BYTES, DST, OLD_OFF, LN, SOFF, SLEN,
    ) = range(23)

    def mark_bit(base_addr: int, id_local: int, track_changed: bool = False) -> None:
        """Mark bit `id_local` (must already be validated `< 512` u32) in `base_addr`."""
        f.i32_const(base_addr).local_get(id_local).call(FN_LEAF_GC_WORD_OFF).i32_add().local_tee(WADDR)
        f.i32_load().local_set(OLD_OFF)
        f.local_get(id_local).call(FN_LEAF_GC_BIT_MASK).local_set(BIT)
        if track_changed:
            f.local_get(OLD_OFF).local_get(BIT).i32_and().i32_eqz().if_()
            f.local_get(WADDR).local_get(OLD_OFF).local_get(BIT).i32_or().i32_store()
            f.i32_const(1).local_set(CHANGED)
            f.end()
        else:
            f.local_get(WADDR).local_get(OLD_OFF).local_get(BIT).i32_or().i32_store()

    def mark_tagged_id(tag_local: int, id_local: int, track_changed: bool = False) -> None:
        """Mark `id_local` in bitset for `tag_local` (TAG_STR..TAG_OBJ), guarded `< 512`."""
        f.local_get(id_local).i32_const(512).i32_lt_u().if_()
        f.i32_const(GC_STR_MARK).local_get(tag_local).i32_const(TAG_STR).i32_sub().i32_const(6).i32_shl().i32_add()
        f.local_get(id_local).call(FN_LEAF_GC_WORD_OFF).i32_add().local_tee(WADDR)
        f.i32_load().local_set(OLD_OFF)
        f.local_get(id_local).call(FN_LEAF_GC_BIT_MASK).local_set(BIT)
        if track_changed:
            f.local_get(OLD_OFF).local_get(BIT).i32_and().i32_eqz().if_()
            f.local_get(WADDR).local_get(OLD_OFF).local_get(BIT).i32_or().i32_store()
            # Only newly-marked arrays or objects can introduce transitive children
            f.local_get(tag_local).i32_const(TAG_STR).i32_ne().if_()
            f.i32_const(1).local_set(CHANGED)
            f.end()
            f.end()
        else:
            f.local_get(WADDR).local_get(OLD_OFF).local_get(BIT).i32_or().i32_store()
        f.end()

    def mark_tagged_table(tag_base: int, val_base: int, count_emit_fn, max_cnt: int) -> None:
        count_emit_fn()
        f.local_tee(CNT).i32_const(max_cnt).i32_gt_s().if_()
        f.i32_const(max_cnt).local_set(CNT)
        f.end()
        f.i32_const(0).local_set(I)
        f.block().loop()
        f.local_get(I).local_get(CNT).i32_ge_s().br_if(1)
        f.i32_const(tag_base).local_get(I).i32_add().i32_load8_u().local_tee(TAG)
        f.call(FN_LEAF_TAG_IS_HEAP_REF).if_()
        f.i32_const(val_base).local_get(I).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ID)
        mark_tagged_id(TAG, ID)
        f.end()
        f.local_get(I).i32_const(1).i32_add().local_set(I)
        f.br(0)
        f.end().end()

    # ------------------------------------------------------------------
    # 1. Clear GC_*_MARK (192 B = 24 x i64) & parallel cursors, run FN_GC_MARK()
    # ------------------------------------------------------------------
    for off in range(0, 192, 8):
        f.i32_const(GC_STR_MARK + off).i64_const(0).i64_store()
    f.i32_const(ST_GC_CURSOR).i32_const(0).i32_store()
    f.memory_size().i32_const(17).i32_ge_s().if_()
    f.i32_const(MT_GC_ARR_CUR).i32_const(0).i32_store()
    f.i32_const(MT_GC_OBJ_CUR).i32_const(0).i32_store()
    f.end()
    f.call(FN_GC_MARK).drop()

    # Clamp ST_STR_COUNT, ST_OBJ_COUNT, ST_ARR_COUNT bounds into locals
    f.i32_const(ST_STR_COUNT).i32_load().local_tee(LIVE_STR)
    f.i32_const(512).i32_gt_s().if_()
    f.i32_const(512).local_set(LIVE_STR)
    f.end()
    f.i32_const(ST_OBJ_COUNT).i32_load().local_tee(LIVE_OBJ)
    f.i32_const(512).i32_gt_s().if_()
    f.i32_const(512).local_set(LIVE_OBJ)
    f.end()

    # ------------------------------------------------------------------
    # 2. Mark VM stack + locals + runtime tables + bytecode string literals
    # ------------------------------------------------------------------
    # 2a. VM operand stack & call-frame locals [0 .. max(SP, BP) - 1]
    f.local_get(SP).local_get(BP).i32_gt_s().if_(I32).local_get(SP).else_().local_get(BP).end()
    mark_tagged_table(TAG_STACK_BASE, VAL_STACK_BASE, lambda: None, 512)

    # 2b. Global `this` object (obj_id 0 allocated at vm_exec entry) + active OP_OBJ_REST dst
    f.local_get(LIVE_OBJ).i32_const(0).i32_gt_s().if_()
    f.i32_const(0).local_set(ID)
    mark_bit(GC_OBJ_MARK, ID)
    f.end()
    f.i32_const(OREST_DST).i32_load().local_tee(ID)
    f.local_get(LIVE_OBJ).i32_lt_u().if_()
    mark_bit(GC_OBJ_MARK, ID)
    f.end()

    # 2c. Function prototypes FN_PROTO_BASE[0..63]
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).i32_const(64).i32_ge_s().br_if(1)
    f.i32_const(FN_PROTO_BASE).local_get(I).i32_const(2).i32_shl().i32_add().i32_load().local_tee(ID)
    f.local_get(LIVE_OBJ).i32_lt_u().if_()
    mark_bit(GC_OBJ_MARK, ID)
    f.end()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    # 2d. Function own properties FN_PLEN_BASE / FN_PTAG_BASE / FN_PVAL_BASE
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).i32_const(128).i32_ge_s().br_if(1)
    f.i32_const(_FN_PLEN_BASE).local_get(I).i32_add().i32_load8_u().local_tee(CNT)
    f.i32_const(4).i32_gt_s().if_()
    f.i32_const(4).local_set(CNT)
    f.end()
    f.local_get(I).i32_const(2).i32_shl().local_set(J)
    f.local_get(J).local_get(CNT).i32_add().local_set(ENDI)
    f.block().loop()
    f.local_get(J).local_get(ENDI).i32_ge_s().br_if(1)
    f.i32_const(_FN_PTAG_BASE).local_get(J).i32_add().i32_load8_u().local_tee(TAG)
    f.call(FN_LEAF_TAG_IS_HEAP_REF).if_()
    f.i32_const(_FN_PVAL_BASE).local_get(J).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ID)
    mark_tagged_id(TAG, ID)
    f.end()
    f.local_get(J).i32_const(1).i32_add().local_set(J)
    f.br(0)
    f.end().end()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    # 2e. Closure captured upvalues CLOS_ETAG_BASE / CLOS_EVAL_BASE (up to 27 * 4 = 108)
    mark_tagged_table(
        CLOS_ETAG_BASE, CLOS_EVAL_BASE,
        lambda: f.i32_const(ST_CLOS_COUNT).i32_load().i32_const(2).i32_shl(),
        108,
    )

    # 2f. Promises, Microtask Queue, Proxies, Pending Finally, LHS ToPrimitive saved RHS
    mark_tagged_table(PROM_TAG_BASE, PROM_VAL_BASE, lambda: f.i32_const(ST_PROM_COUNT).i32_load(), 16)
    f.i32_const(ST_JOB_TAIL).i32_load().local_tee(ENDI)
    f.i32_const(16).i32_gt_s().if_().i32_const(16).local_set(ENDI).end()
    f.i32_const(ST_JOB_HEAD).i32_load().local_tee(I)
    f.i32_const(0).i32_lt_s().if_().i32_const(0).local_set(I).end()
    f.block().loop()
    f.local_get(I).local_get(ENDI).i32_ge_s().br_if(1)
    f.i32_const(JOB_TAG_BASE).local_get(I).i32_add().i32_load8_u().local_tee(TAG)
    f.call(FN_LEAF_TAG_IS_HEAP_REF).if_()
    f.i32_const(JOB_VAL_BASE).local_get(I).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ID)
    mark_tagged_id(TAG, ID)
    f.end()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    mark_tagged_table(PROXY_TTAG_BASE, PROXY_TVAL_BASE, lambda: f.i32_const(ST_PROXY_COUNT).i32_load(), 32)
    mark_tagged_table(PROXY_HTAG_BASE, PROXY_HVAL_BASE, lambda: f.i32_const(ST_PROXY_COUNT).i32_load(), 32)
    mark_tagged_table(_PEND_TAG_BASE, _PEND_VAL_BASE, lambda: f.i32_const(_ST_PEND_SP).i32_load(), 16)

    # 2g. Bound functions (this + bound args)
    f.i32_const(ST_BIND_COUNT).i32_load().local_tee(CNT)
    f.i32_const(16).i32_gt_s().if_().i32_const(16).local_set(CNT).end()
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(CNT).i32_ge_s().br_if(1)
    f.i32_const(BIND_TTAG_BASE).local_get(I).i32_add().i32_load8_u().local_tee(TAG)
    f.call(FN_LEAF_TAG_IS_HEAP_REF).if_()
    f.i32_const(BIND_TVAL_BASE).local_get(I).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ID)
    mark_tagged_id(TAG, ID)
    f.end()
    f.i32_const(BIND_ARGC_BASE).local_get(I).i32_add().i32_load8_u().local_tee(ENDI)
    f.i32_const(8).i32_gt_s().if_().i32_const(8).local_set(ENDI).end()
    f.local_get(I).i32_const(3).i32_shl().local_set(J)
    f.local_get(J).local_get(ENDI).i32_add().local_set(ENDI)
    f.block().loop()
    f.local_get(J).local_get(ENDI).i32_ge_s().br_if(1)
    f.i32_const(BIND_ATAG_BASE).local_get(J).i32_add().i32_load8_u().local_tee(TAG)
    f.call(FN_LEAF_TAG_IS_HEAP_REF).if_()
    f.i32_const(BIND_AVAL_BASE).local_get(J).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ID)
    mark_tagged_id(TAG, ID)
    f.end()
    f.local_get(J).i32_const(1).i32_add().local_set(J)
    f.br(0)
    f.end().end()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    # 2h. Generators (saved this + saved operand stack)
    f.i32_const(ST_GEN_COUNT).i32_load().local_tee(CNT)
    f.i32_const(8).i32_gt_s().if_().i32_const(8).local_set(CNT).end()
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(CNT).i32_ge_s().br_if(1)
    f.i32_const(GEN_TTAG_BASE).local_get(I).i32_add().i32_load8_u().local_tee(TAG)
    f.call(FN_LEAF_TAG_IS_HEAP_REF).if_()
    f.i32_const(GEN_TVAL_BASE).local_get(I).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ID)
    mark_tagged_id(TAG, ID)
    f.end()
    f.i32_const(GEN_SLEN_BASE).local_get(I).i32_const(2).i32_shl().i32_add().i32_load().local_tee(ENDI)
    f.i32_const(32).i32_gt_s().if_().i32_const(32).local_set(ENDI).end()
    f.local_get(I).i32_const(5).i32_shl().local_set(J)
    f.local_get(J).local_get(ENDI).i32_add().local_set(ENDI)
    f.block().loop()
    f.local_get(J).local_get(ENDI).i32_ge_s().br_if(1)
    f.i32_const(GEN_STAG_BASE).local_get(J).i32_add().i32_load8_u().local_tee(TAG)
    f.call(FN_LEAF_TAG_IS_HEAP_REF).if_()
    f.i32_const(GEN_SVAL_BASE).local_get(J).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ID)
    mark_tagged_id(TAG, ID)
    f.end()
    f.local_get(J).i32_const(1).i32_add().local_set(J)
    f.br(0)
    f.end().end()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    # 2i. Destructuring iterators + LHS ToPrimitive saved RHS
    f.i32_const(ST_ITER_SP).i32_load().local_tee(CNT)
    f.i32_const(16).i32_gt_s().if_().i32_const(16).local_set(CNT).end()
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(CNT).i32_ge_s().br_if(1)
    f.i32_const(ITER_TAG_BASE).local_get(I).i32_add().i32_load8_u().local_tee(TAG)
    f.call(FN_LEAF_TAG_IS_HEAP_REF).if_()
    f.i32_const(ITER_VAL_BASE).local_get(I).i32_const(2).i32_shl().i32_add().i32_load().local_set(ID)
    mark_tagged_id(TAG, ID)
    f.end()
    f.i32_const(ITER_RES_BASE).local_get(I).i32_const(2).i32_shl().i32_add().i32_load().local_tee(ID)
    f.i32_const(ST_ARR_COUNT).i32_load().i32_lt_u().local_get(ID).i32_const(512).i32_lt_u().i32_and().if_()
    mark_bit(GC_ARR_MARK, ID)
    f.end()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).i32_const(16).i32_ge_s().br_if(1)
    f.i32_const(_LHS_SAVED_FLAG_BASE).local_get(I).i32_add().i32_load8_u().if_()
    f.i32_const(_LHS_SAVED_RTAG_BASE).local_get(I).i32_add().i32_load8_u().local_tee(TAG)
    f.call(FN_LEAF_TAG_IS_HEAP_REF).if_()
    f.i32_const(_LHS_SAVED_RVAL_BASE).local_get(I).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ID)
    mark_tagged_id(TAG, ID)
    f.end()
    f.end()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    # 2j. Bytecode embedded string & regex literals (OP_PUSH_STR / OP_NEW_REGEX in BC_BASE[0..ST_BC_LEN-1])
    f.i32_const(ST_BC_LEN).i32_load().local_tee(ENDI)
    f.i32_const(8192).i32_gt_s().if_().i32_const(8192).local_set(ENDI).end()
    bc_targets = [0] * 240
    for op in _BC_OPS_LEN2:
        bc_targets[op] = 1
    for op in _BC_OPS_LEN3_PLAIN:
        bc_targets[op] = 2
    for op in _BC_OPS_LEN3_STR:
        bc_targets[op] = 3
    for op in _BC_OPS_LEN4:
        bc_targets[op] = 4
    for op in _BC_OPS_LEN5:
        bc_targets[op] = 5
    for op in _BC_OPS_LEN6:
        bc_targets[op] = 6
    for op in _BC_OPS_LEN8:
        bc_targets[op] = 7
    for op in _BC_OPS_LEN9:
        bc_targets[op] = 8
    for op in _BC_OPS_LEN10:
        bc_targets[op] = 9

    def _bc_adv(n: int) -> None:
        f.local_get(I).i32_const(n).i32_add().local_set(I)

    def _bc_mark_str_u16() -> None:
        f.local_get(I).i32_const(3).i32_add().local_get(ENDI).i32_le_s().if_()
        f.i32_const(BC_BASE + 1).local_get(I).i32_add().i32_load8_u()
        f.i32_const(BC_BASE + 2).local_get(I).i32_add().i32_load8_u().i32_const(8).i32_shl().i32_or()
        f.local_tee(ID).local_get(LIVE_STR).i32_lt_u().if_()
        mark_bit(GC_STR_MARK, ID)
        f.end()
        f.end()
        _bc_adv(3)

    bc_handlers = [
        lambda: _bc_adv(1),
        lambda: _bc_adv(2),
        lambda: _bc_adv(3),
        _bc_mark_str_u16,
        lambda: _bc_adv(4),
        lambda: _bc_adv(5),
        lambda: _bc_adv(6),
        lambda: _bc_adv(8),
        lambda: _bc_adv(9),
        lambda: _bc_adv(10),
    ]
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(ENDI).i32_ge_s().br_if(1)
    f.i32_const(BC_BASE).local_get(I).i32_add().i32_load8_u().local_set(K)
    f.block()  # $bc_done
    for _ in range(len(bc_handlers)):
        f.block()
    f.local_get(K).br_table(bc_targets, 0)
    for h_idx, h_fn in enumerate(bc_handlers):
        f.end()
        h_fn()
        rem = len(bc_handlers) - 1 - h_idx
        if rem > 0:
            f.br(rem)
    f.end()  # $bc_done
    f.br(0)
    f.end().end()

    # ------------------------------------------------------------------
    # 3. Fixed-point transitive closure over marked Arrays & Objects (max 16 passes)
    # ------------------------------------------------------------------
    f.i32_const(ST_ARR_COUNT).i32_load().local_tee(CNT)
    f.i32_const(512).i32_gt_s().if_().i32_const(512).local_set(CNT).end()
    f.i32_const(0).local_set(PASS)
    f.block().loop()
    f.i32_const(0).local_set(CHANGED)
    # 3a. Marked arrays -> element refs
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(CNT).i32_ge_s().br_if(1)
    f.i32_const(GC_ARR_MARK).local_get(I).call(FN_LEAF_GC_WORD_OFF).i32_add().i32_load()
    f.local_get(I).call(FN_LEAF_GC_BIT_MASK).i32_and().if_()
    f.i32_const(ARR_OFF_BASE).local_get(I).i32_const(2).i32_shl().i32_add().i32_load().local_set(J)
    f.local_get(J).i32_const(ARR_LEN_BASE).local_get(I).i32_const(2).i32_shl().i32_add().i32_load().i32_add().local_tee(ENDI)
    f.i32_const(8192).i32_gt_s().if_().i32_const(8192).local_set(ENDI).end()
    f.block().loop()
    f.local_get(J).local_get(ENDI).i32_ge_s().br_if(1)
    f.i32_const(ARR_ETAG_BASE).local_get(J).i32_add().i32_load8_u().local_tee(TAG)
    f.call(FN_LEAF_TAG_IS_HEAP_REF).if_()
    f.i32_const(ARR_EVAL_BASE).local_get(J).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ID)
    mark_tagged_id(TAG, ID, track_changed=True)
    f.end()
    f.local_get(J).i32_const(1).i32_add().local_set(J)
    f.br(0)
    f.end().end()
    f.end()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    # 3b. Marked objects -> prototype + OBJ_RE_STR_BASE + properties
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(LIVE_OBJ).i32_ge_s().br_if(1)
    f.i32_const(GC_OBJ_MARK).local_get(I).call(FN_LEAF_GC_WORD_OFF).i32_add().i32_load()
    f.local_get(I).call(FN_LEAF_GC_BIT_MASK).i32_and().if_()
    f.i32_const(OBJ_PROTO_BASE).local_get(I).i32_const(2).i32_shl().i32_add().i32_load().local_tee(ID)
    f.local_get(LIVE_OBJ).i32_lt_u().if_()
    mark_bit(GC_OBJ_MARK, ID, track_changed=True)
    f.end()
    f.i32_const(OBJ_RE_STR_BASE).local_get(I).i32_const(1).i32_shl().i32_add().i32_load16_u().local_tee(ID)
    f.local_get(LIVE_STR).i32_lt_u().if_()
    mark_bit(GC_STR_MARK, ID, track_changed=False)
    f.end()
    f.local_get(I).i32_const(4).i32_shl().local_set(J)
    f.i32_const(OBJ_LEN_BASE).local_get(I).i32_const(2).i32_shl().i32_add().i32_load().local_tee(ENDI)
    f.i32_const(16).i32_gt_s().if_().i32_const(16).local_set(ENDI).end()
    f.local_get(J).local_get(ENDI).i32_add().local_set(ENDI)
    f.block().loop()
    f.local_get(J).local_get(ENDI).i32_ge_s().br_if(1)
    f.i32_const(OBJ_PTAG_BASE).local_get(J).i32_add().i32_load8_u().local_tee(TAG)
    f.call(FN_LEAF_TAG_IS_HEAP_REF).if_()
    f.i32_const(OBJ_PVAL_BASE).local_get(J).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ID)
    mark_tagged_id(TAG, ID, track_changed=True)
    f.end()
    f.local_get(J).i32_const(1).i32_add().local_set(J)
    f.br(0)
    f.end().end()
    f.end()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.local_get(CHANGED).i32_eqz().br_if(1)
    f.local_get(PASS).i32_const(1).i32_add().local_tee(PASS).i32_const(16).i32_ge_s().br_if(1)
    f.br(0)
    f.end().end()

    # ------------------------------------------------------------------
    # 4. Count live strings/objects + total live string bytes
    # ------------------------------------------------------------------
    # Note: LIVE_STR currently holds clamped old ST_STR_COUNT; save into CNT!
    f.local_get(LIVE_STR).local_set(CNT)
    f.i32_const(0).local_set(LIVE_STR)
    f.i32_const(-1).local_set(MAX_STR)
    f.i32_const(0).local_set(TOT_BYTES)
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(CNT).i32_ge_s().br_if(1)
    f.i32_const(GC_STR_MARK).local_get(I).call(FN_LEAF_GC_WORD_OFF).i32_add().i32_load()
    f.local_get(I).call(FN_LEAF_GC_BIT_MASK).i32_and().if_()
    f.local_get(LIVE_STR).i32_const(1).i32_add().local_set(LIVE_STR)
    f.local_get(I).local_set(MAX_STR)
    f.i32_const(STR_LEN_BASE).local_get(I).i32_const(2).i32_shl().i32_add().i32_load().local_tee(LN)
    f.i32_const(0).i32_gt_s().local_get(LN).i32_const(STR_DATA_CAP).i32_le_s().i32_and().if_()
    f.local_get(TOT_BYTES).local_get(LN).i32_add().local_set(TOT_BYTES)
    f.end()
    f.end()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    # Count live objects & max live obj_id (LIVE_OBJ currently holds clamped old ST_OBJ_COUNT -> ENDI)
    f.local_get(LIVE_OBJ).local_set(ENDI)
    f.i32_const(0).local_set(LIVE_OBJ)
    f.i32_const(-1).local_set(MAX_OBJ)
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(ENDI).i32_ge_s().br_if(1)
    f.i32_const(GC_OBJ_MARK).local_get(I).call(FN_LEAF_GC_WORD_OFF).i32_add().i32_load()
    f.local_get(I).call(FN_LEAF_GC_BIT_MASK).i32_and().if_()
    f.local_get(LIVE_OBJ).i32_const(1).i32_add().local_set(LIVE_OBJ)
    f.local_get(I).local_set(MAX_OBJ)
    f.end()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    # ------------------------------------------------------------------
    # 5. Live String Data Compaction (through GC_COMPACT_BUF when TOT_BYTES <= 8192)
    # ------------------------------------------------------------------
    f.local_get(TOT_BYTES).i32_const(8192).i32_le_s().if_()
    f.i32_const(ST_SYM_COUNT).i32_load().local_tee(ENDI)
    f.i32_const(256).i32_gt_s().if_().i32_const(256).local_set(ENDI).end()
    f.i32_const(0).local_set(DST)
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(CNT).i32_ge_s().br_if(1)
    f.i32_const(GC_STR_MARK).local_get(I).call(FN_LEAF_GC_WORD_OFF).i32_add().i32_load()
    f.local_get(I).call(FN_LEAF_GC_BIT_MASK).i32_and().if_()
    f.i32_const(STR_OFF_BASE).local_get(I).i32_const(2).i32_shl().i32_add().i32_load().local_set(OLD_OFF)
    f.i32_const(STR_LEN_BASE).local_get(I).i32_const(2).i32_shl().i32_add().i32_load().local_set(LN)
    # Guard bounds against STR_DATA_CAP and GC_COMPACT_BUF (8192 B)
    f.local_get(LN).i32_const(0).i32_lt_s()
    f.local_get(OLD_OFF).i32_const(0).i32_lt_s().i32_or()
    f.local_get(OLD_OFF).local_get(LN).i32_add().i32_const(STR_DATA_CAP).i32_gt_s().i32_or()
    f.local_get(DST).local_get(LN).i32_add().i32_const(8192).i32_gt_s().i32_or().if_()
    f.i32_const(0).local_set(LN)
    f.end()
    # Copy LN bytes from STR_DATA_BASE + OLD_OFF -> GC_COMPACT_BUF + DST
    f.i32_const(0).local_set(J)
    f.block().loop()
    f.local_get(J).local_get(LN).i32_ge_s().br_if(1)
    f.i32_const(GC_COMPACT_BUF).local_get(DST).i32_add().local_get(J).i32_add()
    f.i32_const(STR_DATA_BASE).local_get(OLD_OFF).i32_add().local_get(J).i32_add().i32_load8_u()
    f.i32_store8()
    f.local_get(J).i32_const(1).i32_add().local_set(J)
    f.br(0)
    f.end().end()
    # Relocate any SYM_OFF_BASE[s] pointing inside [STR_DATA_BASE + OLD_OFF, +LN] to temporary
    # GC_COMPACT_BUF + DST + delta (disjoint from STR_DATA_BASE so zero double-relocation!)
    f.i32_const(STR_DATA_BASE).local_get(OLD_OFF).i32_add().local_set(WADDR)
    f.i32_const(0).local_set(K)
    f.block().loop()
    f.local_get(K).local_get(ENDI).i32_ge_s().br_if(1)
    f.i32_const(SYM_OFF_BASE).local_get(K).i32_const(2).i32_shl().i32_add().i32_load().local_set(SOFF)
    f.i32_const(SYM_LEN_BASE).local_get(K).i32_const(2).i32_shl().i32_add().i32_load().local_set(SLEN)
    f.local_get(SOFF).local_get(WADDR).i32_ge_u()
    f.local_get(SOFF).local_get(SLEN).i32_add().local_get(WADDR).local_get(LN).i32_add().i32_le_u().i32_and()
    f.local_get(LN).i32_const(0).i32_gt_s()
    f.local_get(SOFF).local_get(WADDR).i32_eq().local_get(SLEN).i32_eqz().i32_and().i32_or().i32_and().if_()
    f.i32_const(SYM_OFF_BASE).local_get(K).i32_const(2).i32_shl().i32_add()
    f.i32_const(GC_COMPACT_BUF).local_get(DST).i32_add().local_get(SOFF).local_get(WADDR).i32_sub().i32_add()
    f.i32_store()
    f.end()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()
    # Record compacted offset for string I and advance DST
    f.i32_const(STR_OFF_BASE).local_get(I).i32_const(2).i32_shl().i32_add().local_get(DST).i32_store()
    f.local_get(DST).local_get(LN).i32_add().local_set(DST)
    f.end()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    # Copy compacted bytes GC_COMPACT_BUF[0..DST-1] back into STR_DATA_BASE[0..DST-1]
    f.i32_const(0).local_set(J)
    f.block().loop()
    f.local_get(J).local_get(DST).i32_ge_s().br_if(1)
    f.i32_const(STR_DATA_BASE).local_get(J).i32_add()
    f.i32_const(GC_COMPACT_BUF).local_get(J).i32_add().i32_load8_u()
    f.i32_store8()
    f.local_get(J).i32_const(1).i32_add().local_set(J)
    f.br(0)
    f.end().end()
    f.i32_const(ST_STR_PTR).local_get(DST).i32_store()

    # Finalize relocated SYM_OFF_BASE pointers: shift [GC_COMPACT_BUF, GC_COMPACT_BUF + DST] -> STR_DATA_BASE
    f.i32_const(GC_COMPACT_BUF).local_get(DST).i32_add().local_set(WADDR)
    f.i32_const(0).local_set(K)
    f.block().loop()
    f.local_get(K).local_get(ENDI).i32_ge_s().br_if(1)
    f.i32_const(SYM_OFF_BASE).local_get(K).i32_const(2).i32_shl().i32_add().i32_load().local_tee(SOFF)
    f.i32_const(GC_COMPACT_BUF).i32_ge_u()
    f.local_get(SOFF).local_get(WADDR).i32_le_u().i32_and().if_()
    f.i32_const(SYM_OFF_BASE).local_get(K).i32_const(2).i32_shl().i32_add()
    f.local_get(SOFF).i32_const(GC_COMPACT_BUF - STR_DATA_BASE).i32_sub().i32_store()
    f.end()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()

    f.i32_const(ST_GC_PTR_NEXT).i32_const(18000).i32_store()
    f.else_()
    # Compaction skipped (live string bytes > 8192): set next ptr threshold above current ptr
    f.i32_const(ST_STR_PTR).i32_load().i32_const(4096).i32_add().local_tee(DST)
    f.i32_const(26000).i32_gt_s().if_().i32_const(26000).local_set(DST).end()
    f.i32_const(ST_GC_PTR_NEXT).local_get(DST).i32_store()
    f.end()

    # ------------------------------------------------------------------
    # 6. Enable free-slot recycling & update high-water / dynamic thresholds
    # ------------------------------------------------------------------
    f.local_get(MAX_STR).i32_const(1).i32_add().local_set(MAX_STR)
    f.i32_const(ST_STR_COUNT).local_get(MAX_STR).i32_store()
    f.local_get(MAX_OBJ).i32_const(1).i32_add().local_set(MAX_OBJ)
    f.i32_const(ST_OBJ_COUNT).local_get(MAX_OBJ).i32_store()

    f.i32_const(ST_GC_STR_MODE).i32_const(1).i32_store()
    f.i32_const(ST_GC_SCAN_STR).i32_const(15).i32_store()
    f.i32_const(ST_GC_OBJ_MODE).i32_const(1).i32_store()
    f.i32_const(ST_GC_SCAN_OBJ).i32_const(0).i32_store()
    f.i32_const(ST_GC_STR_LIVE).local_get(LIVE_STR).i32_store()
    f.i32_const(ST_GC_OBJ_LIVE).local_get(LIVE_OBJ).i32_store()

    # Dynamic next-GC thresholds: clamp(live + 32, 420, 504) so high-live heaps never thrash
    f.local_get(LIVE_STR).i32_const(32).i32_add().local_tee(DST)
    f.i32_const(420).i32_lt_s().if_().i32_const(420).local_set(DST).end()
    f.local_get(DST).i32_const(504).i32_gt_s().if_().i32_const(504).local_set(DST).end()
    f.i32_const(ST_GC_STR_NEXT).local_get(DST).i32_store()

    f.local_get(LIVE_OBJ).i32_const(32).i32_add().local_tee(DST)
    f.i32_const(420).i32_lt_s().if_().i32_const(420).local_set(DST).end()
    f.local_get(DST).i32_const(504).i32_gt_s().if_().i32_const(504).local_set(DST).end()
    f.i32_const(ST_GC_OBJ_NEXT).local_get(DST).i32_store()

    # High-water mark threshold for direct-bump string allocators (e.g. str_esc_unicode)
    f.local_get(MAX_STR).i32_const(32).i32_add().local_tee(DST)
    f.i32_const(420).i32_lt_s().if_().i32_const(420).local_set(DST).end()
    f.local_get(DST).i32_const(500).i32_gt_s().if_().i32_const(500).local_set(DST).end()
    f.i32_const(ST_GC_HWM_NEXT).local_get(DST).i32_store()

    f.i32_const(0)
    return f


def build_alloc_obj_gc() -> WasmFunc:
    """alloc_obj_gc(proto: i32) -> i32 (FN_ALLOC_OBJ_GC = 237).

    GC-aware object allocator over the full 512-object arena (0..511):
      - Fast path (ST_GC_OBJ_MODE == 0): calls FN_LEAF_ALLOC_OBJ(proto) for 0..63
        (preserving verified leaf usage without 64-object wrap) and bumps directly
        for 64..511.
      - Recycle path (ST_GC_OBJ_MODE != 0): circularly scans GC_OBJ_MARK over 0..511
        starting from ST_GC_SCAN_OBJ, marks the claimed bit, updates ST_GC_SCAN_OBJ
        and ST_GC_OBJ_LIVE, resets OBJ_LEN_BASE / OBJ_PROTO_BASE, and clears legacy
        freeze/seal/non-extensible bits for recycled ids < 64.
      - Always initializes OBJ_RE_STR_BASE[id] = 0xFFFF and zeros the 16-byte
        OBJ_PFLAGS_BASE[id << 4 .. +15] descriptor flags via 2 i64.store(0) ops.
    """
    # params: 0=PROTO; locals: 1=ID, 2=CUR, 3=TRIES, 4=WADDR, 5=BIT
    f = WasmFunc([I32], [I32], [(5, I32)])
    PROTO, ID, CUR, TRIES, WADDR, BIT = range(6)

    # Defensive per-eval reset when first object (id 0) is allocated at ST_OBJ_COUNT == 0
    f.i32_const(ST_OBJ_COUNT).i32_load().i32_eqz().if_()
    f.i32_const(ST_GC_OBJ_MODE).i32_const(0).i32_store()
    f.i32_const(ST_GC_SCAN_OBJ).i32_const(0).i32_store()
    f.i32_const(ST_GC_OBJ_LIVE).i32_const(0).i32_store()
    f.end()

    f.i32_const(ST_GC_OBJ_MODE).i32_load().i32_eqz().if_()
    # Fast bump path over 0..511
    f.i32_const(ST_OBJ_COUNT).i32_load().local_tee(ID)
    f.i32_const(64).i32_lt_s().if_()
    f.local_get(PROTO).call(FN_LEAF_ALLOC_OBJ).local_set(ID)
    f.else_()
    f.local_get(ID).i32_const(512).i32_ge_s().if_().i32_const(0).ret().end()
    f.i32_const(OBJ_LEN_BASE).local_get(ID).i32_const(2).i32_shl().i32_add().i32_const(0).i32_store()
    f.i32_const(OBJ_PROTO_BASE).local_get(ID).i32_const(2).i32_shl().i32_add().local_get(PROTO).i32_store()
    f.i32_const(ST_OBJ_COUNT).local_get(ID).i32_const(1).i32_add().i32_store()
    f.end()
    f.else_()
    # Recycle path: circular scan over 0..511 starting from ST_GC_SCAN_OBJ
    f.i32_const(ST_GC_SCAN_OBJ).i32_load().local_tee(CUR)
    f.i32_const(512).i32_ge_u().if_().i32_const(0).local_set(CUR).end()
    f.i32_const(-1).local_set(ID)
    f.i32_const(0).local_set(TRIES)
    f.block().loop()
    f.local_get(TRIES).i32_const(512).i32_ge_s().br_if(1)
    f.i32_const(GC_OBJ_MARK).local_get(CUR).call(FN_LEAF_GC_WORD_OFF).i32_add().local_tee(WADDR)
    f.i32_load()
    f.local_get(CUR).call(FN_LEAF_GC_BIT_MASK).local_tee(BIT)
    f.i32_and().i32_eqz().if_()
    f.local_get(WADDR).local_get(WADDR).i32_load().local_get(BIT).i32_or().i32_store()
    f.local_get(CUR).local_set(ID)
    f.i32_const(ST_GC_SCAN_OBJ).local_get(CUR).i32_const(1).i32_add().i32_const(511).i32_and().i32_store()
    f.local_get(ID).i32_const(ST_OBJ_COUNT).i32_load().i32_ge_s().if_()
    f.i32_const(ST_OBJ_COUNT).local_get(ID).i32_const(1).i32_add().i32_store()
    f.end()
    f.i32_const(ST_GC_OBJ_LIVE).i32_const(ST_GC_OBJ_LIVE).i32_load().i32_const(1).i32_add().i32_store()
    f.br(2)
    f.end()
    f.local_get(CUR).i32_const(1).i32_add().i32_const(511).i32_and().local_set(CUR)
    f.local_get(TRIES).i32_const(1).i32_add().local_set(TRIES)
    f.br(0)
    f.end().end()
    f.local_get(ID).i32_const(0).i32_lt_s().if_().i32_const(0).ret().end()
    # Reset recycled object header + clear legacy freeze/seal/non-extensible bits for id < 64
    f.i32_const(OBJ_LEN_BASE).local_get(ID).i32_const(2).i32_shl().i32_add().i32_const(0).i32_store()
    f.i32_const(OBJ_PROTO_BASE).local_get(ID).i32_const(2).i32_shl().i32_add().local_get(PROTO).i32_store()
    f.local_get(ID).i32_const(64).i32_lt_s().if_()
    f.local_get(ID).call(FN_LEAF_GC_WORD_OFF).local_set(WADDR)
    f.local_get(ID).call(FN_LEAF_GC_BIT_MASK).i32_const(-1).i32_xor().local_set(BIT)
    for mask_base in (_NON_EXT_MASK_ADDR, _SEAL_MASK_ADDR, _FREEZE_MASK_ADDR):
        f.i32_const(mask_base).local_get(WADDR).i32_add()
        f.i32_const(mask_base).local_get(WADDR).i32_add().i32_load().local_get(BIT).i32_and().i32_store()
    f.end()
    f.end()

    # Always reset OBJ_RE_STR_BASE[id] = 0xFFFF and zero OBJ_PFLAGS_BASE[id<<4 .. +15]
    f.i32_const(OBJ_RE_STR_BASE).local_get(ID).i32_const(1).i32_shl().i32_add().i32_const(0xFFFF).i32_store16()
    f.i32_const(OBJ_PFLAGS_BASE).local_get(ID).i32_const(4).i32_shl().i32_add().local_tee(WADDR)
    f.i64_const(0).i64_store()
    f.local_get(WADDR).i32_const(8).i32_add().i64_const(0).i64_store()
    f.local_get(ID)
    return f

