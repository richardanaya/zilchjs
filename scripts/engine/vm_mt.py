"""Lock-free, superinstruction-accelerated, shared-memory parallel JS bytecode VM.

Exports:
  build_vm_exec_mt(atomic: bool = False) -> WasmFunc
    Signature: ([I32, I32, I32, F64, F64], [F64])
               (tid, fn_id, argc, arg0, arg1) -> f64

Concurrency & Isolation Guarantee:
  - Computes per-thread 16 KB TLS arena via Z3-proved `FN_LEAF_MT_TLS_BASE(tid)`.
  - NEVER writes to any global VM table (`TAG_STACK_BASE`, `VAL_STACK_BASE`,
    `CALL_RET_PC`, `CALL_OLD_BP`, `CALL_OLD_SP`, `VAR_TAG_BASE`, `VAR_VAL_BASE`,
    `RES_TAG`, `RES_VAL`, `BC_BASE`, `IC_BASE`, or any allocator counter).
  - Snapshots `VAR_TAG_BASE[0..sym_cnt-1]` and `VAR_VAL_BASE[0..sym_cnt-1]`
    into private `TLS + MT_OFF_VAR_TAG` / `TLS + MT_OFF_VAR_VAL` on entry so
    compiled top-level functions, constants, arrays, objects, and SharedArrayBuffer
    views are visible to every worker while mutable variables remain thread-private.
  - Supports all 8 jump-threaded superinstructions (`212..219`) completely
    read-only (never mutating `BC_BASE` or `IC_BASE`).
  - Only shared writes are explicit TypedArray/SharedArrayBuffer/pre-sized Array
    element writes (`OP_SET_ELEM`) and hardware Atomics (`208`, `209`, `220`, `221`).
"""

from .wasm_emit import WasmFunc, I32, F64, VOID
from .layout import *

# Private per-thread saved closure-id stack inside the 16 KB TLS arena (0x0000..0x3FFF),
# strictly disjoint from MT_OFF_TAG_STK..MT_OFF_ERR (0x0000..0x2117).
_MT_OFF_OLD_CLOS = 0x2200  # u8[128] (0x2200..0x227F)
_MT_MAX_CALL_DEPTH = 128
_MT_MAX_STK_GUARD = 500
_MT_FUEL_INIT = 50_000_000
_MT_NUM_OPS = 234  # opcodes 0..233 (+ OP_TAIL_CALL)


def build_vm_exec_mt(atomic: bool = False) -> WasmFunc:
    """vm_exec_mt(tid: i32, fn_id: i32, argc: i32, arg0: f64, arg1: f64) -> f64."""
    # Params: 0=TID, 1=FN_ID, 2=IN_ARGC, 3=ARG0, 4=ARG1
    # I32 locals (15): 5=TLS, 6=PC, 7=SP, 8=BP, 9=CSP, 10=OP, 11=IDX, 12=TA,
    #                  13=TB, 14=RESI, 15=ARGC, 16=K, 17=PSYM, 18=CLOS, 19=FUEL
    # F64 locals (2):  20=VA, 21=VB
    f = WasmFunc([I32, I32, I32, F64, F64], [F64], [(15, I32), (2, F64)])
    TID, FN_ID, IN_ARGC, ARG0, ARG1 = 0, 1, 2, 3, 4
    TLS, PC, SP, BP, CSP, OP, IDX, TA, TB, RESI, ARGC, K, PSYM, CLOS, FUEL = range(5, 20)
    VA, VB = 20, 21

    # ------------------------------------------------------------------
    # TLS memory access helpers (every write targets ONLY TLS + MT_OFF_*)
    # ------------------------------------------------------------------
    def tls_stk_tag_load(idx_local: int):
        f.local_get(TLS).local_get(idx_local).i32_add().i32_load8_u(off=MT_OFF_TAG_STK, align=0)

    def tls_stk_tag_store(idx_local: int, val_fn):
        f.local_get(TLS).local_get(idx_local).i32_add()
        val_fn()
        f.i32_store8(off=MT_OFF_TAG_STK, align=0)

    def tls_stk_val_load(idx_local: int):
        f.local_get(TLS).local_get(idx_local).i32_const(3).i32_shl().i32_add().f64_load(off=MT_OFF_VAL_STK, align=3)

    def tls_stk_val_store(idx_local: int, val_fn):
        f.local_get(TLS).local_get(idx_local).i32_const(3).i32_shl().i32_add()
        val_fn()
        f.f64_store(off=MT_OFF_VAL_STK, align=3)

    def tls_var_tag_load(sym_local: int):
        f.local_get(TLS).local_get(sym_local).i32_add().i32_load8_u(off=MT_OFF_VAR_TAG, align=0)

    def tls_var_tag_store(sym_local: int, val_fn):
        f.local_get(TLS).local_get(sym_local).i32_add()
        val_fn()
        f.i32_store8(off=MT_OFF_VAR_TAG, align=0)

    def tls_var_val_load(sym_local: int):
        f.local_get(TLS).local_get(sym_local).i32_const(3).i32_shl().i32_add().f64_load(off=MT_OFF_VAR_VAL, align=3)

    def tls_var_val_store(sym_local: int, val_fn):
        f.local_get(TLS).local_get(sym_local).i32_const(3).i32_shl().i32_add()
        val_fn()
        f.f64_store(off=MT_OFF_VAR_VAL, align=3)

    def push_val(tag_fn, val_fn):
        tls_stk_tag_store(SP, tag_fn)
        tls_stk_val_store(SP, val_fn)
        f.local_get(SP).i32_const(1).i32_add().local_set(SP)

    def pop_a():
        f.local_get(SP).i32_const(1).i32_sub().local_set(SP)
        tls_stk_tag_load(SP)
        f.local_set(TA)
        tls_stk_val_load(SP)
        f.local_set(VA)

    def load_bin_f64():
        # Pop B into (TB, VB), peek A at RESI = SP - 1 into (TA, VA), coerce non-NUM via ToNumber
        f.local_get(SP).i32_const(1).i32_sub().local_set(SP)
        tls_stk_tag_load(SP)
        f.local_set(TB)
        tls_stk_val_load(SP)
        f.local_set(VB)
        f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
        tls_stk_tag_load(RESI)
        f.local_set(TA)
        tls_stk_val_load(RESI)
        f.local_set(VA)
        # 3-instruction fast path when both operands are TAG_NUM
        f.local_get(TA).i32_const(TAG_NUM).i32_sub()
        f.local_get(TB).i32_const(TAG_NUM).i32_sub().i32_or().if_()
        f.local_get(TA).i32_const(TAG_NUM).i32_ne().if_()
        f.local_get(TA).local_get(VA).call(FN_LEAF_TO_NUMBER).local_set(VA)
        f.end()
        f.local_get(TB).i32_const(TAG_NUM).i32_ne().if_()
        f.local_get(TB).local_get(VB).call(FN_LEAF_TO_NUMBER).local_set(VB)
        f.end()
        f.end()

    def read_u8():
        f.local_get(PC).i32_load8_u(off=BC_BASE, align=0).local_set(IDX)
        f.local_get(PC).i32_const(1).i32_add().local_set(PC)

    def read_u16():
        f.local_get(PC).i32_load16_u(off=BC_BASE, align=0).local_set(IDX)
        f.local_get(PC).i32_const(2).i32_add().local_set(PC)

    def emit_error_ret(code: int):
        f.local_get(TLS).i32_const(code).i32_store(off=MT_OFF_ERR, align=2)
        f.f64_const(0.0).ret()

    def emit_fuel_tick():
        f.local_get(FUEL).i32_const(1).i32_sub().local_tee(FUEL).i32_eqz().if_()
        emit_error_ret(-6)
        f.end()

    def emit_jmp_to(tgt_local: int):
        f.local_get(tgt_local).local_get(PC).i32_lt_s().if_()
        emit_fuel_tick()
        f.end()
        f.local_get(tgt_local).local_set(PC)

    def emit_is_truthy():
        """Leave i32 (0 or 1) on stack for (TA, VA) with inline fast path for NUM/BOOL."""
        f.local_get(TA).i32_const(TAG_NUM).i32_eq()
        f.local_get(TA).i32_const(TAG_BOOL).i32_eq().i32_or().if_(I32)
        f.local_get(VA).f64_const(0.0).f64_ne()
        f.local_get(VA).local_get(VA).f64_eq().i32_and()
        f.else_()
        f.local_get(TA).local_get(VA).call(FN_RT_IS_TRUTHY)
        f.end()

    def emit_to_i32(val_local: int):
        """Compact trap-free ECMA-262 ToInt32 (handles full u32 0..0xFFFFFFFF, NaN, Inf)."""
        f.local_get(val_local).f64_abs().f64_const(9007199254740992.0).f64_lt().if_(I32)
        f.local_get(val_local).i64_trunc_f64_s().op(0xA7)  # i32.wrap_i64
        f.else_()
        f.i32_const(0)
        f.end()

    def emit_f64_mod():
        """Leave (VA % VB) f64 on stack with trap-free i32.rem_s fast path."""
        f.local_get(VA).local_get(VA).f64_trunc().f64_eq()
        f.local_get(VB).local_get(VB).f64_trunc().f64_eq().i32_and()
        f.local_get(VB).f64_const(0.0).f64_ne().i32_and()
        f.local_get(VA).f64_abs().f64_const(2000000000.0).f64_lt().i32_and()
        f.local_get(VB).f64_abs().f64_const(2000000000.0).f64_lt().i32_and().if_(F64)
        f.local_get(VA).i32_trunc_f64_s().local_get(VB).i32_trunc_f64_s()
        f.i32_rem_s().f64_convert_i32_s()
        f.else_()
        f.local_get(VA).local_get(VA).local_get(VB).f64_div().f64_trunc()
        f.local_get(VB).f64_mul().f64_sub()
        f.end()

    def emit_load_var_num(sym_local: int, dst_f64: int):
        """Load TLS_VAR[sym_local] as f64 into dst_f64 (fast path when TAG_NUM)."""
        tls_var_tag_load(sym_local)
        f.local_tee(TA).i32_const(TAG_NUM).i32_eq().if_()
        tls_var_val_load(sym_local)
        f.local_set(dst_f64)
        f.else_()
        f.local_get(TA)
        tls_var_val_load(sym_local)
        f.call(FN_LEAF_TO_NUMBER).local_set(dst_f64)
        f.end()

    def emit_load_stk_num(slot_local: int, dst_f64: int):
        """Load TLS_STK[slot_local] as f64 into dst_f64 (fast path when TAG_NUM)."""
        tls_stk_tag_load(slot_local)
        f.local_tee(TA).i32_const(TAG_NUM).i32_eq().if_()
        tls_stk_val_load(slot_local)
        f.local_set(dst_f64)
        f.else_()
        f.local_get(TA)
        tls_stk_val_load(slot_local)
        f.call(FN_LEAF_TO_NUMBER).local_set(dst_f64)
        f.end()

    def emit_zero_init_locals(start_local: int, end_local: int):
        """Initialize TLS stack slots [BP + start_local .. BP + end_local - 1] to (TAG_UNDEF, 0.0)."""
        f.local_get(start_local).local_set(K)
        f.block().loop()
        f.local_get(K).local_get(end_local).i32_ge_s().br_if(1)
        f.local_get(BP).local_get(K).i32_add().local_set(PSYM)
        tls_stk_tag_store(PSYM, lambda: f.i32_const(TAG_UNDEF))
        tls_stk_val_store(PSYM, lambda: f.f64_const(0.0))
        f.local_get(K).i32_const(1).i32_add().local_set(K)
        f.br(0)
        f.end().end()

    # ==================================================================
    # 1. Entry: Z3-proved TLS arena setup & global variable snapshot
    # ==================================================================
    f.local_get(TID).call(FN_LEAF_MT_TLS_BASE).local_set(TLS)
    f.local_get(TLS).i32_const(0).i32_store(off=MT_OFF_ERR, align=2)
    f.local_get(TLS).i32_const(TAG_UNDEF).i32_store(off=MT_OFF_RES_TAG, align=2)
    f.local_get(TLS).f64_const(0.0).f64_store(off=MT_OFF_RES_VAL, align=3)
    f.i32_const(_MT_FUEL_INIT).local_set(FUEL)

    # Validate fn_id in [0, 255] and unwrap closure if fn_id >= 128
    f.local_get(FN_ID).i32_const(256).i32_ge_u().if_()
    emit_error_ret(-4)
    f.end()
    f.i32_const(0).local_set(CLOS)
    f.local_get(FN_ID).i32_const(128).i32_ge_s().if_()
    f.local_get(FN_ID).i32_const(128).i32_sub().i32_const(31).i32_and().local_tee(CLOS)
    f.i32_load8_u(off=CLOS_FN_BASE, align=0).local_set(FN_ID)
    f.end()

    # Copy VAR_TAG_BASE / VAR_VAL_BASE [0 .. min(ST_SYM_COUNT, 256) - 1] into private TLS snapshot
    f.i32_const(0).i32_load(off=ST_SYM_COUNT, align=2).local_tee(ARGC)
    f.i32_const(256).i32_gt_s().if_()
    f.i32_const(256).local_set(ARGC)
    f.end()
    f.i32_const(0).local_set(K)
    f.block().loop()
    f.local_get(K).local_get(ARGC).i32_ge_s().br_if(1)
    tls_var_tag_store(K, lambda: f.local_get(K).i32_load8_u(off=VAR_TAG_BASE, align=0))
    tls_var_val_store(K, lambda: f.local_get(K).i32_const(3).i32_shl().f64_load(off=VAR_VAL_BASE, align=3))
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()

    # ==================================================================
    # 2. Initial function frame setup on TLS stack
    # ==================================================================
    f.i32_const(0).local_set(BP)
    f.i32_const(0).local_set(CSP)

    # Clamp IN_ARGC to [0, 2]
    f.local_get(IN_ARGC).i32_const(0).i32_lt_s().if_()
    f.i32_const(0).local_set(IN_ARGC)
    f.end()
    f.local_get(IN_ARGC).i32_const(2).i32_gt_s().if_()
    f.i32_const(2).local_set(IN_ARGC)
    f.end()

    # Slot 0 <- arg0 if argc >= 1
    f.local_get(IN_ARGC).i32_const(1).i32_ge_s().if_()
    f.local_get(TLS).i32_const(TAG_NUM).i32_store8(off=MT_OFF_TAG_STK, align=0)
    f.local_get(TLS).local_get(ARG0).f64_store(off=MT_OFF_VAL_STK, align=3)
    f.end()

    # Slot 1 <- arg1 if argc >= 2
    f.local_get(IN_ARGC).i32_const(2).i32_ge_s().if_()
    f.local_get(TLS).i32_const(TAG_NUM).i32_store8(off=MT_OFF_TAG_STK + 1, align=0)
    f.local_get(TLS).local_get(ARG1).f64_store(off=MT_OFF_VAL_STK + 8, align=3)
    f.end()

    # TB = nlocs = FN_ARGC_BASE[fn_id]; init slots [IN_ARGC .. TB - 1] to TAG_UNDEF
    f.local_get(FN_ID).i32_load8_u(off=FN_ARGC_BASE, align=0).local_set(TB)
    emit_zero_init_locals(IN_ARGC, TB)

    # SP = max(IN_ARGC, nlocs)
    f.local_get(IN_ARGC).local_get(TB).i32_gt_s().if_(I32)
    f.local_get(IN_ARGC)
    f.else_()
    f.local_get(TB)
    f.end().local_set(SP)

    # PC = u16(FN_PC_BASE[fn_id])
    f.local_get(FN_ID).i32_const(1).i32_shl().i32_load16_u(off=FN_PC_BASE, align=1).local_set(PC)

    # ==================================================================
    # 3. Opcode handler definitions (compact br_table over 0..222)
    # ==================================================================
    handlers = []  # list of (tuple_of_op_ids, builder_fn)

    def reg(*op_ids: int):
        def deco(fn):
            handlers.append((op_ids, fn))
            return fn
        return deco

    # --- 0: OP_HALT ---
    @reg(OP_HALT)
    def _(br_dispatch, br_halt):
        br_halt()

    # --- 1..4, 49, 50: Constant primitive pushes ---
    @reg(OP_PUSH_UNDEF)
    def _(br_dispatch, br_halt):
        push_val(lambda: f.i32_const(TAG_UNDEF), lambda: f.f64_const(0.0))
        br_dispatch()

    @reg(OP_PUSH_NULL)
    def _(br_dispatch, br_halt):
        push_val(lambda: f.i32_const(TAG_NULL), lambda: f.f64_const(0.0))
        br_dispatch()

    @reg(OP_PUSH_TRUE, OP_PUSH_FALSE)
    def _(br_dispatch, br_halt):
        push_val(
            lambda: f.i32_const(TAG_BOOL),
            lambda: f.local_get(OP).i32_const(OP_PUSH_TRUE).i32_eq().f64_convert_i32_s(),
        )
        br_dispatch()

    @reg(OP_PUSH_NUM)
    def _(br_dispatch, br_halt):
        read_u16()
        push_val(
            lambda: f.i32_const(TAG_NUM),
            lambda: f.local_get(IDX).i32_const(3).i32_shl().f64_load(off=CONST_BASE, align=3),
        )
        br_dispatch()

    @reg(OP_PUSH_STR)
    def _(br_dispatch, br_halt):
        read_u16()
        push_val(lambda: f.i32_const(TAG_STR), lambda: f.local_get(IDX).f64_convert_i32_s())
        br_dispatch()

    @reg(OP_PUSH_NAN, OP_PUSH_INF)
    def _(br_dispatch, br_halt):
        push_val(
            lambda: f.i32_const(TAG_NUM),
            lambda: f.local_get(OP).i32_const(OP_PUSH_NAN).i32_eq().if_(F64).f64_const(float("nan")).else_().f64_const(float("inf")).end(),
        )
        br_dispatch()

    @reg(OP_PUSH_FN)
    def _(br_dispatch, br_halt):
        read_u8()
        push_val(lambda: f.i32_const(TAG_FN), lambda: f.local_get(IDX).f64_convert_i32_s())
        br_dispatch()

    @reg(OP_PUSH_BIGINT)
    def _(br_dispatch, br_halt):
        read_u16()
        push_val(
            lambda: f.i32_const(TAG_BIGINT),
            lambda: f.local_get(IDX).i32_const(3).i32_shl().f64_load(off=CONST_BASE, align=3),
        )
        br_dispatch()

    # --- 6, 7, 8, 105: Unary ops ---
    @reg(OP_NEG)
    def _(br_dispatch, br_halt):
        f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
        emit_load_stk_num(RESI, VA)  # sets TA to original tag
        tls_stk_tag_store(
            RESI,
            lambda: f.local_get(TA).i32_const(TAG_BIGINT).i32_eq().if_(I32).i32_const(TAG_BIGINT).else_().i32_const(TAG_NUM).end(),
        )
        tls_stk_val_store(RESI, lambda: f.local_get(VA).f64_neg())
        br_dispatch()

    @reg(OP_POS, OP_TO_NUM)
    def _(br_dispatch, br_halt):
        f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
        emit_load_stk_num(RESI, VA)
        tls_stk_tag_store(RESI, lambda: f.i32_const(TAG_NUM))
        tls_stk_val_store(RESI, lambda: f.local_get(VA))
        br_dispatch()

    @reg(OP_NOT, OP_TO_BOOL)
    def _(br_dispatch, br_halt):
        f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
        tls_stk_tag_load(RESI)
        f.local_set(TA)
        tls_stk_val_load(RESI)
        f.local_set(VA)
        emit_is_truthy()
        f.local_get(OP).i32_const(OP_NOT).i32_eq().i32_xor().f64_convert_i32_s().local_set(VA)
        tls_stk_tag_store(RESI, lambda: f.i32_const(TAG_BOOL))
        tls_stk_val_store(RESI, lambda: f.local_get(VA))
        br_dispatch()

    @reg(OP_BIT_NOT)
    def _(br_dispatch, br_halt):
        f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
        emit_load_stk_num(RESI, VA)
        emit_to_i32(VA)
        f.i32_const(-1).i32_xor().f64_convert_i32_s().local_set(VA)
        tls_stk_tag_store(RESI, lambda: f.i32_const(TAG_NUM))
        tls_stk_val_store(RESI, lambda: f.local_get(VA))
        br_dispatch()

    # --- 9..13, 112: Binary arithmetic (OP_ADD dedicated hot path; SUB/MUL/DIV share load_bin_f64) ---
    @reg(OP_ADD)
    def _(br_dispatch, br_halt):
        load_bin_f64()
        tls_stk_tag_store(RESI, lambda: f.i32_const(TAG_NUM))
        tls_stk_val_store(RESI, lambda: f.local_get(VA).local_get(VB).f64_add())
        br_dispatch()

    @reg(OP_SUB, OP_MUL, OP_DIV)
    def _(br_dispatch, br_halt):
        load_bin_f64()
        tls_stk_tag_store(RESI, lambda: f.i32_const(TAG_NUM))
        def _arith():
            f.local_get(OP).i32_const(OP_SUB).i32_eq().if_(F64)
            f.local_get(VA).local_get(VB).f64_sub()
            f.else_()
            f.local_get(OP).i32_const(OP_MUL).i32_eq().if_(F64)
            f.local_get(VA).local_get(VB).f64_mul()
            f.else_()
            f.local_get(VA).local_get(VB).f64_div()
            f.end().end()
        tls_stk_val_store(RESI, _arith)
        br_dispatch()

    @reg(OP_MOD)
    def _(br_dispatch, br_halt):
        load_bin_f64()
        tls_stk_tag_store(RESI, lambda: f.i32_const(TAG_NUM))
        tls_stk_val_store(RESI, emit_f64_mod)
        br_dispatch()

    @reg(OP_POW)
    def _(br_dispatch, br_halt):
        load_bin_f64()
        f.local_get(VB).f64_const(0.0).f64_eq().if_()
        f.f64_const(1.0).local_set(VB)
        f.else_()
        # Integer exponent fast path via exponentiation by squaring (exact for negative base!)
        f.local_get(VB).local_get(VB).f64_trunc().f64_eq()
        f.local_get(VB).f64_abs().f64_const(1000000.0).f64_le().i32_and().if_()
        f.local_get(VB).i32_trunc_f64_s().local_set(K)
        f.f64_const(1.0).local_set(VB)
        f.local_get(K).i32_const(0).i32_lt_s().if_()
        f.f64_const(1.0).local_get(VA).f64_div().local_set(VA)
        f.i32_const(0).local_get(K).i32_sub().local_set(K)
        f.end()
        f.block().loop()
        f.local_get(K).i32_eqz().br_if(1)
        f.local_get(K).i32_const(1).i32_and().if_()
        f.local_get(VB).local_get(VA).f64_mul().local_set(VB)
        f.end()
        f.local_get(VA).local_get(VA).f64_mul().local_set(VA)
        f.local_get(K).i32_const(1).i32_shr_u().local_set(K)
        f.br(0)
        f.end().end()
        f.else_()
        # Fractional / large exponent via exp(VB * log(VA))
        f.local_get(VA).f64_const(0.0).f64_eq().if_()
        f.local_get(VB).f64_const(0.0).f64_gt().if_(F64)
        f.f64_const(0.0)
        f.else_()
        f.f64_const(float("inf"))
        f.end().local_set(VB)
        f.else_()
        f.local_get(VB).local_get(VA).call(FN_LEAF_MATH_LOG).f64_mul().call(FN_LEAF_MATH_EXP).local_set(VB)
        f.end()
        f.end()
        f.end()
        tls_stk_tag_store(RESI, lambda: f.i32_const(TAG_NUM))
        tls_stk_val_store(RESI, lambda: f.local_get(VB))
        br_dispatch()

    # --- 106..111: Binary bitwise (shared load_bin_f64 + ToInt32) ---
    @reg(OP_BAND, OP_BOR, OP_BXOR, OP_SHL, OP_SHR, OP_USHR)
    def _(br_dispatch, br_halt):
        load_bin_f64()
        emit_to_i32(VA)
        f.local_set(TA)
        emit_to_i32(VB)
        f.local_set(TB)
        f.local_get(OP).i32_const(OP_USHR).i32_eq().if_(F64)
        f.local_get(TA).local_get(TB).i32_shr_u().op(0xB8)  # f64.convert_i32_u
        f.else_()
        f.local_get(OP).i32_const(OP_BAND).i32_eq().if_(I32)
        f.local_get(TA).local_get(TB).i32_and()
        f.else_()
        f.local_get(OP).i32_const(OP_BOR).i32_eq().if_(I32)
        f.local_get(TA).local_get(TB).i32_or()
        f.else_()
        f.local_get(OP).i32_const(OP_BXOR).i32_eq().if_(I32)
        f.local_get(TA).local_get(TB).i32_xor()
        f.else_()
        f.local_get(OP).i32_const(OP_SHL).i32_eq().if_(I32)
        f.local_get(TA).local_get(TB).i32_shl()
        f.else_()
        f.local_get(TA).local_get(TB).i32_shr_s()
        f.end().end().end().end().f64_convert_i32_s()
        f.end().local_set(VA)
        tls_stk_tag_store(RESI, lambda: f.i32_const(TAG_NUM))
        tls_stk_val_store(RESI, lambda: f.local_get(VA))
        br_dispatch()

    # --- 14, 15, 45, 46: Equality comparisons (calls FN_LEAF_STRICT_EQ/LOOSE_EQ -> FN_STR_EQ) ---
    @reg(OP_SEQ, OP_SNE, OP_EQ, OP_NE)
    def _(br_dispatch, br_halt):
        f.local_get(SP).i32_const(1).i32_sub().local_set(SP)
        tls_stk_tag_load(SP)
        f.local_set(TB)
        tls_stk_val_load(SP)
        f.local_set(VB)
        f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
        tls_stk_tag_load(RESI)
        f.local_set(TA)
        tls_stk_val_load(RESI)
        f.local_set(VA)
        f.local_get(TA).i32_const(TAG_NUM).i32_sub()
        f.local_get(TB).i32_const(TAG_NUM).i32_sub().i32_or().i32_eqz().if_(I32)
        f.local_get(VA).local_get(VB).f64_eq()
        f.else_()
        f.local_get(OP).i32_const(OP_EQ).i32_lt_s().if_(I32)
        f.local_get(TA).local_get(VA).local_get(TB).local_get(VB).call(FN_LEAF_STRICT_EQ)
        f.else_()
        f.local_get(TA).local_get(VA).local_get(TB).local_get(VB).call(FN_LEAF_LOOSE_EQ)
        f.end()
        f.end()
        # Invert for OP_SNE (15) or OP_NE (46)
        f.local_get(OP).i32_const(OP_SNE).i32_eq()
        f.local_get(OP).i32_const(OP_NE).i32_eq().i32_or().i32_xor()
        f.f64_convert_i32_s().local_set(VA)
        tls_stk_tag_store(RESI, lambda: f.i32_const(TAG_BOOL))
        tls_stk_val_store(RESI, lambda: f.local_get(VA))
        br_dispatch()

    # --- 16..19: Relational comparisons ---
    @reg(OP_LT, OP_LE, OP_GT, OP_GE)
    def _(br_dispatch, br_halt):
        load_bin_f64()
        tls_stk_tag_store(RESI, lambda: f.i32_const(TAG_BOOL))
        def _cmp():
            f.local_get(OP).i32_const(OP_LT).i32_eq().if_(I32)
            f.local_get(VA).local_get(VB).f64_lt()
            f.else_()
            f.local_get(OP).i32_const(OP_LE).i32_eq().if_(I32)
            f.local_get(VA).local_get(VB).f64_le()
            f.else_()
            f.local_get(OP).i32_const(OP_GT).i32_eq().if_(I32)
            f.local_get(VA).local_get(VB).f64_gt()
            f.else_()
            f.local_get(VA).local_get(VB).f64_ge()
            f.end().end().end().f64_convert_i32_s()
        tls_stk_val_store(RESI, _cmp)
        br_dispatch()

    # --- 20..23, 113: Jumps ---
    @reg(OP_JMP)
    def _(br_dispatch, br_halt):
        read_u16()
        emit_jmp_to(IDX)
        br_dispatch()

    @reg(OP_JMP_IF_FALSE, OP_JMP_IF_TRUE)
    def _(br_dispatch, br_halt):
        read_u16()
        f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
        tls_stk_tag_load(RESI)
        f.local_set(TA)
        tls_stk_val_load(RESI)
        f.local_set(VA)
        emit_is_truthy()
        f.local_get(OP).i32_const(OP_JMP_IF_FALSE).i32_eq().i32_xor().if_()
        emit_jmp_to(IDX)
        f.else_()
        f.local_get(RESI).local_set(SP)
        f.end()
        br_dispatch()

    @reg(OP_JMP_FALSE_POP)
    def _(br_dispatch, br_halt):
        read_u16()
        pop_a()
        emit_is_truthy()
        f.i32_eqz().if_()
        emit_jmp_to(IDX)
        f.end()
        br_dispatch()

    @reg(OP_JMP_NNULL)
    def _(br_dispatch, br_halt):
        read_u16()
        f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
        tls_stk_tag_load(RESI)
        f.i32_const(TAG_NULL).i32_gt_s().if_()
        emit_jmp_to(IDX)
        f.else_()
        f.local_get(RESI).local_set(SP)
        f.end()
        br_dispatch()

    # --- 24, 25, 75, 210: Stack & thread result ---
    @reg(OP_POP)
    def _(br_dispatch, br_halt):
        f.local_get(SP).i32_const(1).i32_sub().local_set(SP)
        br_dispatch()

    @reg(OP_SET_RES)
    def _(br_dispatch, br_halt):
        pop_a()
        f.local_get(TLS).local_get(TA).i32_store(off=MT_OFF_RES_TAG, align=2)
        f.local_get(TLS).local_get(VA).f64_store(off=MT_OFF_RES_VAL, align=3)
        br_dispatch()

    @reg(OP_DUP)
    def _(br_dispatch, br_halt):
        f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
        push_val(lambda: tls_stk_tag_load(RESI), lambda: tls_stk_val_load(RESI))
        br_dispatch()

    @reg(OP_PUSH_RES)
    def _(br_dispatch, br_halt):
        push_val(
            lambda: f.local_get(TLS).i32_load(off=MT_OFF_RES_TAG, align=2),
            lambda: f.local_get(TLS).f64_load(off=MT_OFF_RES_VAL, align=3),
        )
        br_dispatch()

    # --- 26, 27, 43, 44: Thread-private variable snapshot ---
    @reg(OP_LOAD_VAR)
    def _(br_dispatch, br_halt):
        read_u8()
        push_val(lambda: tls_var_tag_load(IDX), lambda: tls_var_val_load(IDX))
        br_dispatch()

    @reg(OP_STORE_VAR)
    def _(br_dispatch, br_halt):
        read_u8()
        f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
        tls_var_tag_store(IDX, lambda: tls_stk_tag_load(RESI))
        tls_var_val_store(IDX, lambda: tls_stk_val_load(RESI))
        br_dispatch()

    @reg(OP_POST_INC, OP_POST_DEC)
    def _(br_dispatch, br_halt):
        read_u8()
        emit_load_var_num(IDX, VA)
        push_val(lambda: f.i32_const(TAG_NUM), lambda: f.local_get(VA))
        tls_var_tag_store(IDX, lambda: f.i32_const(TAG_NUM))
        tls_var_val_store(
            IDX,
            lambda: f.local_get(VA).local_get(OP).i32_const(OP_POST_INC).i32_eq().if_(F64).f64_const(1.0).else_().f64_const(-1.0).end().f64_add(),
        )
        br_dispatch()

    # --- 51..54, 58: Frame-relative locals & read-only upvalues ---
    @reg(OP_LOAD_LOC)
    def _(br_dispatch, br_halt):
        read_u8()
        f.local_get(BP).local_get(IDX).i32_add().local_set(RESI)
        push_val(lambda: tls_stk_tag_load(RESI), lambda: tls_stk_val_load(RESI))
        br_dispatch()

    @reg(OP_STORE_LOC)
    def _(br_dispatch, br_halt):
        read_u8()
        f.local_get(BP).local_get(IDX).i32_add().local_set(PSYM)
        f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
        tls_stk_tag_store(PSYM, lambda: tls_stk_tag_load(RESI))
        tls_stk_val_store(PSYM, lambda: tls_stk_val_load(RESI))
        br_dispatch()

    @reg(OP_INC_LOC, OP_DEC_LOC)
    def _(br_dispatch, br_halt):
        read_u8()
        f.local_get(BP).local_get(IDX).i32_add().local_set(PSYM)
        emit_load_stk_num(PSYM, VA)
        push_val(lambda: f.i32_const(TAG_NUM), lambda: f.local_get(VA))
        tls_stk_tag_store(PSYM, lambda: f.i32_const(TAG_NUM))
        tls_stk_val_store(
            PSYM,
            lambda: f.local_get(VA).local_get(OP).i32_const(OP_INC_LOC).i32_eq().if_(F64).f64_const(1.0).else_().f64_const(-1.0).end().f64_add(),
        )
        br_dispatch()

    @reg(OP_LOAD_UPV)
    def _(br_dispatch, br_halt):
        read_u8()
        f.local_get(CLOS).i32_const(2).i32_shl().local_get(IDX).i32_add().local_set(RESI)
        push_val(
            lambda: f.local_get(RESI).i32_load8_u(off=CLOS_ETAG_BASE, align=0),
            lambda: f.local_get(RESI).i32_const(3).i32_shl().f64_load(off=CLOS_EVAL_BASE, align=3),
        )
        br_dispatch()

    # --- 28, 56, 233, 29: Calls & Return ---
    @reg(OP_CALL, OP_CALL_VAL, OP_TAIL_CALL)
    def _(br_dispatch, br_halt):
        f.local_get(OP).i32_const(OP_CALL).i32_eq().if_()
        # OP_CALL <u8 fn_id> <u8 call_argc>
        f.local_get(PC).i32_load8_u(off=BC_BASE, align=0).local_set(ARGC)     # fn_id
        f.local_get(PC).i32_load8_u(off=BC_BASE + 1, align=0).local_set(IDX)  # call_argc
        f.local_get(PC).i32_const(2).i32_add().local_set(PC)
        f.local_get(SP).local_get(IDX).i32_sub().local_tee(RESI).local_set(PSYM)  # new BP == old SP
        f.else_()
        # OP_CALL_VAL <u8 call_argc> / OP_TAIL_CALL <u8 (fin_pop<<5)|call_argc>
        read_u8()  # IDX = call_argc (mask low 5 bits for OP_TAIL_CALL)
        f.local_get(OP).i32_const(OP_TAIL_CALL).i32_eq().if_()
        f.local_get(IDX).i32_const(31).i32_and().local_set(IDX)
        f.end()
        f.local_get(SP).local_get(IDX).i32_sub().local_set(RESI)              # new BP
        f.local_get(RESI).i32_const(1).i32_sub().local_set(PSYM)              # callee slot = old SP
        tls_stk_tag_load(PSYM)
        f.i32_const(TAG_FN).i32_ne().if_()
        emit_error_ret(-4)
        f.end()
        tls_stk_val_load(PSYM)
        f.i32_trunc_f64_s().local_set(ARGC)
        f.end()
        # Validate callee, call depth, stack headroom, fuel
        f.local_get(ARGC).i32_const(256).i32_ge_u().if_()
        emit_error_ret(-4)
        f.end()
        f.local_get(CSP).i32_const(_MT_MAX_CALL_DEPTH).i32_ge_s()
        f.local_get(SP).i32_const(_MT_MAX_STK_GUARD).i32_ge_s().i32_or().if_()
        emit_error_ret(-7)
        f.end()
        emit_fuel_tick()
        # Push TLS call frame (ret_pc, old_bp, old_sp, old_clos)
        f.local_get(TLS).local_get(CSP).i32_const(2).i32_shl().i32_add().local_tee(K)
        f.local_get(PC).i32_store(off=MT_OFF_RET_PC, align=2)
        f.local_get(K).local_get(BP).i32_store(off=MT_OFF_OLD_BP, align=2)
        f.local_get(K).local_get(PSYM).i32_store(off=MT_OFF_OLD_SP, align=2)
        f.local_get(TLS).local_get(CSP).i32_add().local_get(CLOS).i32_store8(off=_MT_OFF_OLD_CLOS, align=0)
        f.local_get(CSP).i32_const(1).i32_add().local_set(CSP)
        # Unwrap closure if callee >= 128
        f.local_get(ARGC).i32_const(128).i32_ge_s().if_()
        f.local_get(ARGC).i32_const(128).i32_sub().i32_const(31).i32_and().local_tee(CLOS)
        f.i32_load8_u(off=CLOS_FN_BASE, align=0).local_set(ARGC)
        f.end()
        f.local_get(RESI).local_set(BP)
        f.local_get(ARGC).i32_load8_u(off=FN_ARGC_BASE, align=0).local_set(TB)
        f.local_get(IDX).local_get(TB).i32_lt_s().if_()
        emit_zero_init_locals(IDX, TB)
        f.local_get(BP).local_get(TB).i32_add().local_set(SP)
        f.else_()
        f.local_get(BP).local_get(IDX).i32_add().local_set(SP)
        f.end()
        f.local_get(ARGC).i32_const(1).i32_shl().i32_load16_u(off=FN_PC_BASE, align=1).local_set(PC)
        br_dispatch()

    @reg(OP_RET)
    def _(br_dispatch, br_halt):
        pop_a()
        f.local_get(CSP).i32_eqz().if_()
        f.local_get(TLS).local_get(TA).i32_store(off=MT_OFF_RES_TAG, align=2)
        f.local_get(TLS).local_get(VA).f64_store(off=MT_OFF_RES_VAL, align=3)
        f.local_get(VA).ret()
        f.end()
        f.local_get(CSP).i32_const(1).i32_sub().local_tee(CSP)
        f.i32_const(2).i32_shl().local_get(TLS).i32_add().local_tee(K)
        f.i32_load(off=MT_OFF_RET_PC, align=2).local_set(PC)
        f.local_get(K).i32_load(off=MT_OFF_OLD_BP, align=2).local_set(BP)
        f.local_get(K).i32_load(off=MT_OFF_OLD_SP, align=2).local_set(SP)
        f.local_get(TLS).local_get(CSP).i32_add().i32_load8_u(off=_MT_OFF_OLD_CLOS, align=0).local_set(CLOS)
        push_val(lambda: f.local_get(TA), lambda: f.local_get(VA))
        br_dispatch()

    # --- 32, 33, 34, 36, 77: Arrays, TypedArrays/SAB, Read-Only Props ---
    @reg(OP_GET_ELEM)
    def _(br_dispatch, br_halt):
        f.local_get(SP).i32_const(1).i32_sub().local_set(SP)
        tls_stk_val_load(SP)
        f.local_set(VA)
        emit_to_i32(VA)
        f.local_set(K)
        f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
        tls_stk_tag_load(RESI)
        f.local_set(TA)
        tls_stk_val_load(RESI)
        f.i32_trunc_f64_s().local_set(ARGC)
        # TypedArray / SharedArrayBuffer view (TAG_F32ARR)
        f.local_get(TA).i32_const(TAG_F32ARR).i32_eq().if_()
        f.local_get(K).local_get(ARGC).i32_const(2).i32_shl().i32_load(off=F32_LEN_BASE, align=2).i32_lt_u().if_()
        f.local_get(ARGC).i32_const(2).i32_shl().i32_load(off=F32_OFF_BASE, align=2)
        f.i32_const(F32_DATA_BASE).i32_add().local_set(PSYM)
        f.local_get(ARGC).i32_load8_u(off=TA_KIND_BASE, align=0).local_set(TB)
        tls_stk_tag_store(RESI, lambda: f.i32_const(TAG_NUM))
        def _emit_ta_load():
            f.local_get(TB).i32_eqz().if_(F64)
            f.local_get(PSYM).local_get(K).i32_const(2).i32_shl().i32_add().f32_load(align=2).f64_promote_f32()
            f.else_()
            f.local_get(TB).i32_const(1).i32_eq()
            f.local_get(TB).i32_const(5).i32_eq().i32_or().if_(F64)
            f.local_get(PSYM).local_get(K).i32_add().i32_load8_u(align=0).f64_convert_i32_s()
            f.else_()
            f.local_get(TB).i32_const(2).i32_eq().if_(F64)
            f.local_get(PSYM).local_get(K).i32_const(2).i32_shl().i32_add().i32_load(align=2).f64_convert_i32_s()
            f.else_()
            f.local_get(PSYM).local_get(K).i32_const(3).i32_shl().i32_add().f64_load(align=3)
            f.end().end().end()
        tls_stk_val_store(RESI, _emit_ta_load)
        br_dispatch(2)
        f.end()
        f.else_()
        # JS Array (TAG_ARR)
        f.local_get(TA).i32_const(TAG_ARR).i32_eq().if_()
        f.local_get(K).local_get(ARGC).i32_const(2).i32_shl().i32_load(off=ARR_LEN_BASE, align=2).i32_lt_u().if_()
        f.local_get(ARGC).i32_const(2).i32_shl().i32_load(off=ARR_OFF_BASE, align=2)
        f.local_get(K).i32_add().local_set(PSYM)
        tls_stk_tag_store(RESI, lambda: f.local_get(PSYM).i32_load8_u(off=ARR_ETAG_BASE, align=0))
        tls_stk_val_store(RESI, lambda: f.local_get(PSYM).i32_const(3).i32_shl().f64_load(off=ARR_EVAL_BASE, align=3))
        br_dispatch(3)
        f.end()
        f.end()
        f.end()
        # Out-of-bounds or non-indexable -> undefined
        tls_stk_tag_store(RESI, lambda: f.i32_const(TAG_UNDEF))
        tls_stk_val_store(RESI, lambda: f.f64_const(0.0))
        br_dispatch()

    @reg(OP_SET_ELEM)
    def _(br_dispatch, br_halt):
        pop_a()  # (TA, VA) = value
        f.local_get(SP).i32_const(1).i32_sub().local_set(SP)
        tls_stk_val_load(SP)
        f.local_set(VB)
        emit_to_i32(VB)
        f.local_set(K)
        f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
        tls_stk_tag_load(RESI)
        f.local_set(TB)
        tls_stk_val_load(RESI)
        f.i32_trunc_f64_s().local_set(ARGC)
        # Parallel disjoint-slice writes to TypedArray / SharedArrayBuffer
        f.local_get(TB).i32_const(TAG_F32ARR).i32_eq().if_()
        f.local_get(K).local_get(ARGC).i32_const(2).i32_shl().i32_load(off=F32_LEN_BASE, align=2).i32_lt_u().if_()
        f.local_get(ARGC).i32_const(2).i32_shl().i32_load(off=F32_OFF_BASE, align=2)
        f.i32_const(F32_DATA_BASE).i32_add().local_set(PSYM)
        f.local_get(ARGC).i32_load8_u(off=TA_KIND_BASE, align=0).local_set(IDX)
        f.local_get(IDX).i32_eqz().if_()
        f.local_get(PSYM).local_get(K).i32_const(2).i32_shl().i32_add().local_get(VA).f32_demote_f64().f32_store(align=2)
        f.else_()
        f.local_get(IDX).i32_const(1).i32_eq()
        f.local_get(IDX).i32_const(5).i32_eq().i32_or().if_()
        f.local_get(PSYM).local_get(K).i32_add()
        emit_to_i32(VA)
        f.i32_store8(align=0)
        f.else_()
        f.local_get(IDX).i32_const(2).i32_eq().if_()
        f.local_get(PSYM).local_get(K).i32_const(2).i32_shl().i32_add()
        emit_to_i32(VA)
        f.i32_store(align=2)
        f.else_()
        f.local_get(PSYM).local_get(K).i32_const(3).i32_shl().i32_add().local_get(VA).f64_store(align=3)
        f.end().end().end()
        f.end()
        f.else_()
        # Fixed-length pre-allocated JS Array disjoint-slice write (never modifies ARR_LEN_BASE or ST_ARR_ELEM_N)
        f.local_get(TB).i32_const(TAG_ARR).i32_eq().if_()
        f.local_get(K).local_get(ARGC).i32_const(2).i32_shl().i32_load(off=ARR_LEN_BASE, align=2).i32_lt_u().if_()
        f.local_get(ARGC).i32_const(2).i32_shl().i32_load(off=ARR_OFF_BASE, align=2)
        f.local_get(K).i32_add().local_set(PSYM)
        f.local_get(PSYM).local_get(TA).i32_store8(off=ARR_ETAG_BASE, align=0)
        f.local_get(PSYM).i32_const(3).i32_shl().local_get(VA).f64_store(off=ARR_EVAL_BASE, align=3)
        f.end()
        f.end()
        f.end()
        tls_stk_tag_store(RESI, lambda: f.local_get(TA))
        tls_stk_val_store(RESI, lambda: f.local_get(VA))
        br_dispatch()

    def _emit_len_for_tag(tag_local: int, id_local: int, sym_local: int | None = None):
        """Leave f64 length of STR/F32ARR/FN/ARR on stack."""
        f.local_get(tag_local).i32_const(TAG_STR).i32_eq().if_(F64)
        f.local_get(id_local).i32_const(2).i32_shl().i32_load(off=STR_LEN_BASE, align=2).f64_convert_i32_s()
        f.else_()
        f.local_get(tag_local).i32_const(TAG_F32ARR).i32_eq().if_(F64)
        if sym_local is not None:
            f.local_get(sym_local).i32_const(2).i32_shl().i32_load(off=SYM_LEN_BASE, align=2).i32_const(10).i32_eq().if_(F64)
            f.local_get(id_local).call(FN_STDLIB_TA_BYTE_LEN).f64_convert_i32_s()
            f.else_()
            f.local_get(id_local).i32_const(2).i32_shl().i32_load(off=F32_LEN_BASE, align=2).f64_convert_i32_s()
            f.end()
        else:
            f.local_get(id_local).i32_const(2).i32_shl().i32_load(off=F32_LEN_BASE, align=2).f64_convert_i32_s()
        f.else_()
        f.local_get(tag_local).i32_const(TAG_FN).i32_eq().if_(F64)
        f.local_get(id_local).i32_const(128).i32_ge_s().if_(I32)
        f.local_get(id_local).i32_const(128).i32_sub().i32_const(31).i32_and().i32_load8_u(off=CLOS_FN_BASE, align=0)
        f.else_()
        f.local_get(id_local)
        f.end()
        f.i32_load8_u(off=FN_ARGC_BASE, align=0).f64_convert_i32_s()
        f.else_()
        f.local_get(id_local).i32_const(2).i32_shl().i32_load(off=ARR_LEN_BASE, align=2).f64_convert_i32_s()
        f.end().end().end()

    @reg(OP_GET_LEN)
    def _(br_dispatch, br_halt):
        f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
        tls_stk_tag_load(RESI)
        f.local_set(TA)
        tls_stk_val_load(RESI)
        f.i32_trunc_f64_s().local_set(IDX)
        tls_stk_tag_store(RESI, lambda: f.i32_const(TAG_NUM))
        tls_stk_val_store(RESI, lambda: _emit_len_for_tag(TA, IDX))
        br_dispatch()

    @reg(OP_GET_PROP)
    def _(br_dispatch, br_halt):
        # Strictly read-only: NEVER writes IC_BASE!
        read_u8()  # IDX = sym_id
        f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
        tls_stk_tag_load(RESI)
        f.local_set(TA)
        tls_stk_val_load(RESI)
        f.i32_trunc_f64_s().local_set(ARGC)
        f.local_get(TA).i32_const(TAG_OBJ).i32_eq().if_()
        f.local_get(ARGC).local_get(IDX).call(FN_LEAF_PROTO_LOOKUP).local_tee(PSYM)
        f.i32_const(0).i32_ge_s().if_()
        tls_stk_tag_store(RESI, lambda: f.local_get(PSYM).i32_load8_u(off=OBJ_PTAG_BASE, align=0))
        tls_stk_val_store(RESI, lambda: f.local_get(PSYM).i32_const(3).i32_shl().f64_load(off=OBJ_PVAL_BASE, align=3))
        f.else_()
        tls_stk_tag_store(RESI, lambda: f.i32_const(TAG_UNDEF))
        tls_stk_val_store(RESI, lambda: f.f64_const(0.0))
        f.end()
        f.else_()
        tls_stk_tag_store(RESI, lambda: f.i32_const(TAG_NUM))
        tls_stk_val_store(RESI, lambda: _emit_len_for_tag(TA, ARGC, IDX))
        f.end()
        br_dispatch()

    @reg(OP_CHARCODE)
    def _(br_dispatch, br_halt):
        pop_a()  # VA = idx
        emit_to_i32(VA)
        f.local_set(K)
        f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
        tls_stk_val_load(RESI)
        f.i32_trunc_f64_s().local_set(ARGC)
        tls_stk_tag_store(RESI, lambda: f.i32_const(TAG_NUM))
        def _cc():
            f.local_get(K).local_get(ARGC).i32_const(2).i32_shl().i32_load(off=STR_LEN_BASE, align=2).i32_lt_u().if_(F64)
            f.local_get(ARGC).i32_const(2).i32_shl().i32_load(off=STR_OFF_BASE, align=2)
            f.local_get(K).i32_add().i32_load8_u(off=STR_DATA_BASE, align=0).f64_convert_i32_s()
            f.else_()
            f.f64_const(float("nan"))
            f.end()
        tls_stk_val_store(RESI, _cc)
        br_dispatch()

    # --- 42, 73, 102, 103, 122, 149, 167: Pure/read-only type & predicate ops ---
    @reg(OP_TYPEOF, OP_TYPEOF_VAR)
    def _(br_dispatch, br_halt):
        f.local_get(OP).i32_const(OP_TYPEOF_VAR).i32_eq().if_()
        read_u8()
        tls_var_tag_load(IDX)
        f.local_set(TA)
        f.local_get(SP).local_set(RESI)
        f.local_get(SP).i32_const(1).i32_add().local_set(SP)
        f.else_()
        f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
        tls_stk_tag_load(RESI)
        f.local_set(TA)
        f.end()
        tls_stk_tag_store(RESI, lambda: f.i32_const(TAG_STR))
        def _ty():
            f.local_get(TA).i32_const(TAG_TDZ).i32_eq().if_(I32).i32_const(0)
            f.else_().local_get(TA).i32_const(TAG_FN).i32_eq().if_(I32).i32_const(10)
            f.else_().local_get(TA).i32_const(TAG_SYM).i32_eq().if_(I32).i32_const(9)
            f.else_().local_get(TA).i32_const(TAG_BIGINT).i32_eq().if_(I32).i32_const(11)
            f.else_().local_get(TA).i32_const(TAG_ARR).i32_ge_s().if_(I32).i32_const(1)
            f.else_().local_get(TA)
            f.end().end().end().end().end().f64_convert_i32_s()
        tls_stk_val_store(RESI, _ty)
        br_dispatch()

    @reg(OP_IS_ARR)
    def _(br_dispatch, br_halt):
        f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
        tls_stk_tag_load(RESI)
        f.i32_const(TAG_ARR).i32_eq().f64_convert_i32_s().local_set(VA)
        tls_stk_tag_store(RESI, lambda: f.i32_const(TAG_BOOL))
        tls_stk_val_store(RESI, lambda: f.local_get(VA))
        br_dispatch()

    @reg(OP_IS_NAN, OP_IS_FINITE)
    def _(br_dispatch, br_halt):
        f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
        emit_load_stk_num(RESI, VA)
        f.local_get(OP).i32_const(OP_IS_NAN).i32_eq().if_(I32)
        f.local_get(VA).local_get(VA).f64_ne()
        f.else_()
        f.local_get(VA).f64_abs().f64_const(float("inf")).f64_lt()
        f.end().f64_convert_i32_s().local_set(VA)
        tls_stk_tag_store(RESI, lambda: f.i32_const(TAG_BOOL))
        tls_stk_val_store(RESI, lambda: f.local_get(VA))
        br_dispatch()

    @reg(OP_OBJ_IS)
    def _(br_dispatch, br_halt):
        pop_a()
        f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
        tls_stk_tag_load(RESI)
        f.local_set(TB)
        tls_stk_val_load(RESI)
        f.local_set(VB)
        f.local_get(TA).i32_const(TAG_NUM).i32_eq().local_get(TB).i32_const(TAG_NUM).i32_eq().i32_and()
        f.local_get(VA).local_get(VA).f64_ne().local_get(VB).local_get(VB).f64_ne().i32_and().i32_and().if_(I32)
        f.i32_const(1)
        f.else_()
        f.local_get(TB).local_get(VB).local_get(TA).local_get(VA).call(FN_LEAF_STRICT_EQ)
        f.end().f64_convert_i32_s().local_set(VA)
        tls_stk_tag_store(RESI, lambda: f.i32_const(TAG_BOOL))
        tls_stk_val_store(RESI, lambda: f.local_get(VA))
        br_dispatch()

    @reg(OP_NUM_PRED)
    def _(br_dispatch, br_halt):
        read_u8()
        f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
        tls_stk_tag_load(RESI)
        f.local_set(TA)
        tls_stk_val_load(RESI)
        f.local_set(VA)
        f.local_get(IDX).if_(I32)
        f.local_get(TA).local_get(VA).call(FN_LEAF_NUM_IS_SAFE)
        f.else_()
        f.local_get(TA).local_get(VA).call(FN_LEAF_NUM_IS_INT)
        f.end().f64_convert_i32_s().local_set(VA)
        tls_stk_tag_store(RESI, lambda: f.i32_const(TAG_BOOL))
        tls_stk_val_store(RESI, lambda: f.local_get(VA))
        br_dispatch()

    # --- 64, 65, 134, 135, 140, 146: Pure Math opcodes ---
    @reg(OP_MATH1)
    def _(br_dispatch, br_halt):
        read_u8()  # 0=abs,1=floor,2=ceil,3=sqrt,4=trunc,5=round,6=sign
        f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
        emit_load_stk_num(RESI, VA)
        tls_stk_tag_store(RESI, lambda: f.i32_const(TAG_NUM))
        def _m1():
            f.local_get(IDX).i32_eqz().if_(F64).local_get(VA).f64_abs()
            f.else_().local_get(IDX).i32_const(1).i32_eq().if_(F64).local_get(VA).f64_floor()
            f.else_().local_get(IDX).i32_const(2).i32_eq().if_(F64).local_get(VA).f64_ceil()
            f.else_().local_get(IDX).i32_const(4).i32_eq().if_(F64).local_get(VA).f64_trunc()
            f.else_().local_get(IDX).i32_const(5).i32_eq().if_(F64).local_get(VA).f64_const(0.5).f64_add().f64_floor()
            f.else_().local_get(IDX).i32_const(6).i32_eq().if_(F64)
            f.local_get(VA).f64_const(0.0).f64_gt().if_(F64).f64_const(1.0).else_()
            f.local_get(VA).f64_const(0.0).f64_lt().if_(F64).f64_const(-1.0).else_().f64_const(0.0).end().end()
            f.else_().local_get(VA).f64_sqrt()
            f.end().end().end().end().end().end()
        tls_stk_val_store(RESI, _m1)
        br_dispatch()

    @reg(OP_MATH2, OP_MATH_IMUL, OP_MATH_HYPOT, OP_MATH_ATAN2)
    def _(br_dispatch, br_halt):
        f.local_get(OP).i32_const(OP_MATH2).i32_eq().if_()
        read_u8()  # 0=min, 1=max
        f.end()
        load_bin_f64()
        tls_stk_tag_store(RESI, lambda: f.i32_const(TAG_NUM))
        def _m2():
            f.local_get(OP).i32_const(OP_MATH2).i32_eq().if_(F64)
            f.local_get(IDX).i32_eqz().if_(F64).local_get(VA).local_get(VB).f64_min()
            f.else_().local_get(VA).local_get(VB).f64_max().end()
            f.else_().local_get(OP).i32_const(OP_MATH_IMUL).i32_eq().if_(F64)
            emit_to_i32(VA)
            emit_to_i32(VB)
            f.call(FN_LEAF_MATH_IMUL).f64_convert_i32_s()
            f.else_().local_get(OP).i32_const(OP_MATH_HYPOT).i32_eq().if_(F64)
            f.local_get(VA).local_get(VB).call(FN_LEAF_MATH_HYPOT)
            f.else_()
            f.local_get(VA).local_get(VB).call(FN_LEAF_MATH_ATAN2)
            f.end().end().end()
        tls_stk_val_store(RESI, _m2)
        br_dispatch()

    @reg(OP_MATH_UNARY)
    def _(br_dispatch, br_halt):
        read_u8()
        f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
        emit_load_stk_num(RESI, VA)
        tls_stk_tag_store(RESI, lambda: f.i32_const(TAG_NUM))
        def _mu():
            f.local_get(IDX).i32_const(21).i32_eq().if_(F64).local_get(VA).call(FN_LEAF_MATH_F16ROUND)
            f.else_().local_get(IDX).i32_eqz().if_(F64)
            emit_to_i32(VA)
            f.call(FN_LEAF_MATH_CLZ32).f64_convert_i32_s()
            f.else_().local_get(IDX).i32_const(1).i32_eq().if_(F64).local_get(VA).call(FN_LEAF_MATH_FROUND)
            f.else_().local_get(IDX).i32_const(2).i32_eq().if_(F64).local_get(VA).call(FN_LEAF_MATH_SIN)
            f.else_().local_get(IDX).i32_const(3).i32_eq().if_(F64).local_get(VA).call(FN_LEAF_MATH_COS)
            f.else_().local_get(IDX).i32_const(4).i32_eq().if_(F64).local_get(VA).call(FN_LEAF_MATH_EXP)
            f.else_().local_get(IDX).i32_const(5).i32_eq().if_(F64).local_get(VA).call(FN_LEAF_MATH_LOG)
            f.else_().local_get(IDX).i32_const(6).i32_eq().if_(F64).local_get(VA).call(FN_LEAF_MATH_SIN).local_get(VA).call(FN_LEAF_MATH_COS).f64_div()
            f.else_().local_get(IDX).i32_const(7).i32_eq().if_(F64).local_get(VA).call(FN_LEAF_MATH_LOG2)
            f.else_().local_get(IDX).i32_const(8).i32_eq().if_(F64).local_get(VA).call(FN_LEAF_MATH_LOG10)
            f.else_().local_get(IDX).i32_const(9).i32_eq().if_(F64).local_get(VA).call(FN_LEAF_MATH_CBRT)
            f.else_().local_get(IDX).i32_const(10).i32_eq().if_(F64).local_get(VA).call(FN_LEAF_MATH_ATAN)
            f.else_().local_get(IDX).i32_const(11).i32_eq().if_(F64).local_get(VA).call(FN_LEAF_MATH_SINH)
            f.else_().local_get(IDX).i32_const(12).i32_eq().if_(F64).local_get(VA).call(FN_LEAF_MATH_COSH)
            f.else_().local_get(IDX).i32_const(13).i32_eq().if_(F64).local_get(VA).call(FN_LEAF_MATH_TANH)
            f.else_().local_get(IDX).i32_const(14).i32_eq().if_(F64).local_get(VA).call(FN_LEAF_MATH_EXPM1)
            f.else_().local_get(IDX).i32_const(15).i32_eq().if_(F64).local_get(VA).call(FN_LEAF_MATH_LOG1P)
            f.else_().local_get(IDX).i32_const(16).i32_eq().if_(F64).local_get(VA).call(FN_LEAF_MATH_ASIN)
            f.else_().local_get(IDX).i32_const(17).i32_eq().if_(F64).local_get(VA).call(FN_LEAF_MATH_ACOS)
            f.else_().local_get(IDX).i32_const(18).i32_eq().if_(F64).local_get(VA).call(FN_LEAF_MATH_ASINH)
            f.else_().local_get(IDX).i32_const(19).i32_eq().if_(F64).local_get(VA).call(FN_LEAF_MATH_ACOSH)
            f.else_().local_get(VA).call(FN_LEAF_MATH_ATANH)
            f.end().end().end().end().end().end().end().end().end().end().end()
            f.end().end().end().end().end().end().end().end().end().end()
        tls_stk_val_store(RESI, _mu)
        br_dispatch()

    # --- 208, 209, 220, 221: Hardware Atomics & Futexes ---
    @reg(OP_ATOMICS_OP)
    def _(br_dispatch, br_halt):
        read_u8()  # IDX = op_kind (0..7)
        pop_a()    # VA = val (0.0 for load's OP_PUSH_UNDEF)
        emit_to_i32(VA)
        f.local_set(TB)
        pop_a()    # VA = idx
        emit_to_i32(VA)
        f.local_set(K)
        f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
        tls_stk_val_load(RESI)
        f.i32_trunc_f64_s()
        f.local_get(K).local_get(TB).local_get(IDX).call(FN_STDLIB_ATOMICS_OP).local_set(ARGC)
        tls_stk_tag_store(RESI, lambda: f.i32_const(TAG_NUM))
        tls_stk_val_store(RESI, lambda: f.local_get(ARGC).f64_convert_i32_s())
        br_dispatch()

    @reg(OP_ATOMICS_CAS)
    def _(br_dispatch, br_halt):
        pop_a()  # replacement
        emit_to_i32(VA)
        f.local_set(ARGC)
        pop_a()  # expected
        emit_to_i32(VA)
        f.local_set(TB)
        pop_a()  # idx
        emit_to_i32(VA)
        f.local_set(K)
        f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
        tls_stk_val_load(RESI)
        f.i32_trunc_f64_s()
        f.local_get(K).local_get(TB).local_get(ARGC).call(FN_STDLIB_ATOMICS_CAS).local_set(IDX)
        tls_stk_tag_store(RESI, lambda: f.i32_const(TAG_NUM))
        tls_stk_val_store(RESI, lambda: f.local_get(IDX).f64_convert_i32_s())
        br_dispatch()

    @reg(OP_ATOMICS_WAIT)
    def _(br_dispatch, br_halt):
        # Stack: [ta, idx, expected, timeout_ms] -> TAG_STR(12 + status)
        pop_a()  # (TA, VA) = timeout_ms
        f.local_get(TA).i32_const(TAG_NUM).i32_eq().if_()
        f.local_get(VA).local_set(VB)
        f.else_()
        f.local_get(TA).local_get(VA).call(FN_LEAF_TO_NUMBER).local_set(VB)
        f.end()
        pop_a()  # expected
        emit_to_i32(VA)
        f.local_set(TB)
        pop_a()  # idx
        emit_to_i32(VA)
        f.local_set(K)
        f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
        tls_stk_val_load(RESI)
        f.i32_trunc_f64_s()
        f.local_get(K).local_get(TB).local_get(VB).call(FN_STDLIB_ATOMICS_WAIT).local_set(IDX)
        tls_stk_tag_store(RESI, lambda: f.i32_const(TAG_STR))
        tls_stk_val_store(RESI, lambda: f.i32_const(12).local_get(IDX).i32_add().f64_convert_i32_s())
        br_dispatch()

    @reg(OP_ATOMICS_NOTIFY)
    def _(br_dispatch, br_halt):
        # Stack: [ta, idx, count] -> TAG_NUM(woken)
        pop_a()  # (TA, VA) = count (OP_PUSH_UNDEF when omitted -> wake all via -1)
        f.local_get(TA).i32_const(TAG_UNDEF).i32_eq()
        f.local_get(VA).local_get(VA).f64_ne().i32_or()
        f.local_get(VA).f64_const(2147483647.0).f64_ge().i32_or().if_()
        f.i32_const(-1).local_set(TB)
        f.else_()
        f.local_get(VA).f64_const(0.0).f64_le().if_()
        f.i32_const(0).local_set(TB)
        f.else_()
        f.local_get(VA).i32_trunc_f64_s().local_set(TB)
        f.end()
        f.end()
        pop_a()  # idx
        emit_to_i32(VA)
        f.local_set(K)
        f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
        tls_stk_val_load(RESI)
        f.i32_trunc_f64_s()
        f.local_get(K).local_get(TB).call(FN_STDLIB_ATOMICS_NOTIFY).local_set(IDX)
        tls_stk_tag_store(RESI, lambda: f.i32_const(TAG_NUM))
        tls_stk_val_store(RESI, lambda: f.local_get(IDX).f64_convert_i32_s())
        br_dispatch()

    # --- 222: OP_PARALLEL (support Atomics.isLockFree mode 5 inside workers) ---
    @reg(OP_PARALLEL)
    def _(br_dispatch, br_halt):
        read_u8()  # mode
        f.local_get(IDX).i32_const(5).i32_eq().if_()
        f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
        emit_load_stk_num(RESI, VA)
        emit_to_i32(VA)
        f.local_tee(K).i32_const(1).i32_eq()
        f.local_get(K).i32_const(2).i32_eq().i32_or()
        f.local_get(K).i32_const(4).i32_eq().i32_or().f64_convert_i32_s().local_set(VA)
        tls_stk_tag_store(RESI, lambda: f.i32_const(TAG_BOOL))
        tls_stk_val_store(RESI, lambda: f.local_get(VA))
        br_dispatch(1)
        f.end()
        emit_error_ret(-4)

    # ==================================================================
    # 4. ALL 8 SUPERINSTRUCTIONS (212..219) — ZERO BC_BASE / IC_BASE WRITES!
    # ==================================================================

    # 212: OP_S_LT_VN_JF <v> <c:u16> <tgt:u16> <fallthrough:u16> (span 9B, start = PC - 1)
    @reg(OP_S_LT_VN_JF)
    def _(br_dispatch, br_halt):
        f.local_get(PC).i32_load8_u(off=BC_BASE, align=0).local_set(IDX)       # v
        f.local_get(PC).i32_load16_u(off=BC_BASE + 1, align=0).local_set(K)    # c
        emit_load_var_num(IDX, VA)
        f.local_get(VA)
        f.local_get(K).i32_const(3).i32_shl().f64_load(off=CONST_BASE, align=3)
        f.f64_lt().if_()
        f.local_get(PC).i32_load16_u(off=BC_BASE + 5, align=0).local_set(K)    # threaded fallthrough
        f.else_()
        f.local_get(PC).i32_load16_u(off=BC_BASE + 3, align=0).local_set(K)    # tgt
        f.end()
        emit_jmp_to(K)
        br_dispatch()

    # 213: OP_S_INC_VN <v> <c:u16> <next_pc:u16> (span 9B, start = PC - 1)
    @reg(OP_S_INC_VN)
    def _(br_dispatch, br_halt):
        f.local_get(PC).i32_load8_u(off=BC_BASE, align=0).local_set(IDX)       # v
        f.local_get(PC).i32_load16_u(off=BC_BASE + 1, align=0).local_set(K)    # c
        emit_load_var_num(IDX, VA)
        tls_var_tag_store(IDX, lambda: f.i32_const(TAG_NUM))
        tls_var_val_store(
            IDX,
            lambda: f.local_get(VA).local_get(K).i32_const(3).i32_shl().f64_load(off=CONST_BASE, align=3).f64_add(),
        )
        f.local_get(PC).i32_load16_u(off=BC_BASE + 3, align=0).local_set(K)    # threaded next_pc
        emit_jmp_to(K)
        br_dispatch()

    # 214: OP_S_ADD_VV_RES <dst> <a> <b> <next_pc:u16> (span 8B, start = PC - 1)
    @reg(OP_S_ADD_VV_RES)
    def _(br_dispatch, br_halt):
        f.local_get(PC).i32_load8_u(off=BC_BASE, align=0).local_set(IDX)       # dst
        f.local_get(PC).i32_load8_u(off=BC_BASE + 1, align=0).local_set(ARGC)  # a
        f.local_get(PC).i32_load8_u(off=BC_BASE + 2, align=0).local_set(K)     # b
        emit_load_var_num(ARGC, VA)
        emit_load_var_num(K, VB)
        f.local_get(VA).local_get(VB).f64_add().local_set(VA)
        tls_var_tag_store(IDX, lambda: f.i32_const(TAG_NUM))
        tls_var_val_store(IDX, lambda: f.local_get(VA))
        f.local_get(TLS).i32_const(TAG_NUM).i32_store(off=MT_OFF_RES_TAG, align=2)
        f.local_get(TLS).local_get(VA).f64_store(off=MT_OFF_RES_VAL, align=3)
        f.local_get(PC).i32_load16_u(off=BC_BASE + 3, align=0).local_set(K)    # threaded next_pc
        emit_jmp_to(K)
        br_dispatch()

    # 215: OP_S_LOC_LE_JF <l> <c:u16> <tgt:u16> (span 9B, fallthrough = PC + 8)
    @reg(OP_S_LOC_LE_JF)
    def _(br_dispatch, br_halt):
        f.local_get(PC).i32_load8_u(off=BC_BASE, align=0).local_get(BP).i32_add().local_set(PSYM)
        f.local_get(PC).i32_load16_u(off=BC_BASE + 1, align=0).local_set(K)    # c
        emit_load_stk_num(PSYM, VA)
        f.local_get(VA)
        f.local_get(K).i32_const(3).i32_shl().f64_load(off=CONST_BASE, align=3)
        f.f64_le().if_()
        f.local_get(PC).i32_const(8).i32_add().local_set(PC)
        f.else_()
        f.local_get(PC).i32_load16_u(off=BC_BASE + 3, align=0).local_set(K)    # tgt
        emit_jmp_to(K)
        f.end()
        br_dispatch()

    # 216: OP_S_LOC_SUB_N <l> <c:u16> (span 6B, next_pc = PC + 5)
    @reg(OP_S_LOC_SUB_N)
    def _(br_dispatch, br_halt):
        f.local_get(PC).i32_load8_u(off=BC_BASE, align=0).local_get(BP).i32_add().local_set(PSYM)
        f.local_get(PC).i32_load16_u(off=BC_BASE + 1, align=0).local_set(K)    # c
        emit_load_stk_num(PSYM, VA)
        push_val(
            lambda: f.i32_const(TAG_NUM),
            lambda: f.local_get(VA).local_get(K).i32_const(3).i32_shl().f64_load(off=CONST_BASE, align=3).f64_sub(),
        )
        f.local_get(PC).i32_const(5).i32_add().local_set(PC)
        br_dispatch()

    # 217: OP_S_VAR_MOD_N <v> <c:u16> (span 6B, next_pc = PC + 5)
    @reg(OP_S_VAR_MOD_N)
    def _(br_dispatch, br_halt):
        f.local_get(PC).i32_load8_u(off=BC_BASE, align=0).local_set(IDX)       # v
        f.local_get(PC).i32_load16_u(off=BC_BASE + 1, align=0).local_set(K)    # c
        emit_load_var_num(IDX, VA)
        f.local_get(K).i32_const(3).i32_shl().f64_load(off=CONST_BASE, align=3).local_set(VB)
        push_val(lambda: f.i32_const(TAG_NUM), emit_f64_mod)
        f.local_get(PC).i32_const(5).i32_add().local_set(PC)
        br_dispatch()

    # 218: OP_S_ADD_VAR_PROP <v> <sym> (span 5B, next_pc = PC + 4; strictly read-only, no IC)
    @reg(OP_S_ADD_VAR_PROP)
    def _(br_dispatch, br_halt):
        f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
        f.local_get(PC).i32_load8_u(off=BC_BASE, align=0).local_set(TB)        # v
        f.local_get(PC).i32_load8_u(off=BC_BASE + 1, align=0).local_set(IDX)   # sym
        emit_load_stk_num(RESI, VA)
        tls_var_tag_load(TB)
        f.local_set(TA)
        tls_var_val_load(TB)
        f.i32_trunc_f64_s().local_set(ARGC)
        f.local_get(TA).i32_const(TAG_OBJ).i32_eq().if_()
        f.local_get(ARGC).local_get(IDX).call(FN_LEAF_PROTO_LOOKUP).local_tee(PSYM)
        f.i32_const(0).i32_ge_s().if_()
        f.local_get(PSYM).i32_load8_u(off=OBJ_PTAG_BASE, align=0).local_tee(TA)
        f.i32_const(TAG_NUM).i32_eq().if_()
        f.local_get(PSYM).i32_const(3).i32_shl().f64_load(off=OBJ_PVAL_BASE, align=3).local_set(VB)
        f.else_()
        f.local_get(TA)
        f.local_get(PSYM).i32_const(3).i32_shl().f64_load(off=OBJ_PVAL_BASE, align=3)
        f.call(FN_LEAF_TO_NUMBER).local_set(VB)
        f.end()
        f.else_()
        f.f64_const(float("nan")).local_set(VB)
        f.end()
        f.else_()
        _emit_len_for_tag(TA, ARGC, IDX)
        f.local_set(VB)
        f.end()
        tls_stk_tag_store(RESI, lambda: f.i32_const(TAG_NUM))
        tls_stk_val_store(RESI, lambda: f.local_get(VA).local_get(VB).f64_add())
        f.local_get(PC).i32_const(4).i32_add().local_set(PC)
        br_dispatch()

    # 219: OP_S_CALL1_SUB <fv> <l> <c:u16> (span 10B, ret_pc = PC + 9)
    @reg(OP_S_CALL1_SUB)
    def _(br_dispatch, br_halt):
        f.local_get(PC).i32_load8_u(off=BC_BASE, align=0).local_set(TB)        # fv
        f.local_get(PC).i32_load8_u(off=BC_BASE + 1, align=0).local_set(IDX)   # l
        f.local_get(PC).i32_load16_u(off=BC_BASE + 2, align=0).local_set(K)    # c
        tls_var_tag_load(TB)
        f.i32_const(TAG_FN).i32_ne().if_()
        emit_error_ret(-4)
        f.end()
        tls_var_val_load(TB)
        f.i32_trunc_f64_s().local_tee(ARGC)
        f.i32_const(256).i32_ge_u().if_()
        emit_error_ret(-4)
        f.end()
        f.local_get(CSP).i32_const(_MT_MAX_CALL_DEPTH).i32_ge_s()
        f.local_get(SP).i32_const(_MT_MAX_STK_GUARD).i32_ge_s().i32_or().if_()
        emit_error_ret(-7)
        f.end()
        emit_fuel_tick()
        # Compute arg0 = TLS_STK[BP + l] - CONST[c]
        f.local_get(BP).local_get(IDX).i32_add().local_set(PSYM)
        emit_load_stk_num(PSYM, VA)
        f.local_get(VA).local_get(K).i32_const(3).i32_shl().f64_load(off=CONST_BASE, align=3).f64_sub().local_set(VA)
        # Push call frame (ret_pc = PC + 9, old_bp = BP, old_sp = SP, old_clos = CLOS)
        f.local_get(TLS).local_get(CSP).i32_const(2).i32_shl().i32_add().local_tee(RESI)
        f.local_get(PC).i32_const(9).i32_add().i32_store(off=MT_OFF_RET_PC, align=2)
        f.local_get(RESI).local_get(BP).i32_store(off=MT_OFF_OLD_BP, align=2)
        f.local_get(RESI).local_get(SP).i32_store(off=MT_OFF_OLD_SP, align=2)
        f.local_get(TLS).local_get(CSP).i32_add().local_get(CLOS).i32_store8(off=_MT_OFF_OLD_CLOS, align=0)
        f.local_get(CSP).i32_const(1).i32_add().local_set(CSP)
        # Unwrap closure if callee >= 128
        f.local_get(ARGC).i32_const(128).i32_ge_s().if_()
        f.local_get(ARGC).i32_const(128).i32_sub().i32_const(31).i32_and().local_tee(CLOS)
        f.i32_load8_u(off=CLOS_FN_BASE, align=0).local_set(ARGC)
        f.end()
        # Write arg0 at new BP = SP, initialize extra locals [1..nlocs-1] if any
        f.local_get(SP).local_set(BP)
        tls_stk_tag_store(BP, lambda: f.i32_const(TAG_NUM))
        tls_stk_val_store(BP, lambda: f.local_get(VA))
        f.local_get(ARGC).i32_load8_u(off=FN_ARGC_BASE, align=0).local_set(TB)
        f.local_get(TB).i32_const(1).i32_gt_s().if_()
        f.i32_const(1).local_set(IDX)
        emit_zero_init_locals(IDX, TB)
        f.local_get(BP).local_get(TB).i32_add().local_set(SP)
        f.else_()
        f.local_get(BP).i32_const(1).i32_add().local_set(SP)
        f.end()
        f.local_get(ARGC).i32_const(1).i32_shl().i32_load16_u(off=FN_PC_BASE, align=1).local_set(PC)
        br_dispatch()

    # 223: OP_S_LT_LL_JF <l1> <l2> <t0> <t1> <f0> <f1> (span 8B, read-only, jump-threaded)
    @reg(OP_S_LT_LL_JF)
    def _(br_dispatch, br_halt):
        f.local_get(PC).i32_load8_u(off=BC_BASE, align=0).local_get(BP).i32_add().local_set(PSYM)
        f.local_get(PC).i32_load8_u(off=BC_BASE + 1, align=0).local_get(BP).i32_add().local_set(RESI)
        f.local_get(TLS).local_get(PSYM).i32_const(3).i32_shl().i32_add().f64_load(off=MT_OFF_VAL_STK, align=3)
        f.local_get(TLS).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load(off=MT_OFF_VAL_STK, align=3)
        f.f64_lt().if_()
        f.local_get(PC).i32_load16_u(off=BC_BASE + 4, align=0).local_set(K)
        f.else_()
        f.local_get(PC).i32_load16_u(off=BC_BASE + 2, align=0).local_set(K)
        f.end()
        emit_jmp_to(K)
        br_dispatch()

    # 224: OP_S_INC_LN <l> <c0> <c1> <n0> <n1> (span 9B, read-only, jump-threaded)
    @reg(OP_S_INC_LN)
    def _(br_dispatch, br_halt):
        f.local_get(PC).i32_load8_u(off=BC_BASE, align=0).local_get(BP).i32_add().local_set(PSYM)
        f.local_get(PC).i32_load16_u(off=BC_BASE + 1, align=0).local_set(K)
        f.local_get(TLS).local_get(PSYM).i32_const(3).i32_shl().i32_add().local_tee(RESI)
        f.local_get(RESI).f64_load(off=MT_OFF_VAL_STK, align=3)
        f.local_get(K).i32_const(3).i32_shl().f64_load(off=CONST_BASE, align=3)
        f.f64_add().f64_store(off=MT_OFF_VAL_STK, align=3)
        f.local_get(PC).i32_load16_u(off=BC_BASE + 3, align=0).local_set(K)
        emit_jmp_to(K)
        br_dispatch()

    # 225: OP_S_ADD_LL_RES <dst> <a> <b> <n0> <n1> (span 8B, read-only, jump-threaded)
    @reg(OP_S_ADD_LL_RES)
    def _(br_dispatch, br_halt):
        f.local_get(PC).i32_load8_u(off=BC_BASE, align=0).local_get(BP).i32_add().local_set(IDX)
        f.local_get(PC).i32_load8_u(off=BC_BASE + 1, align=0).local_get(BP).i32_add().local_set(PSYM)
        f.local_get(PC).i32_load8_u(off=BC_BASE + 2, align=0).local_get(BP).i32_add().local_set(RESI)
        f.local_get(TLS).local_get(PSYM).i32_const(3).i32_shl().i32_add().f64_load(off=MT_OFF_VAL_STK, align=3)
        f.local_get(TLS).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load(off=MT_OFF_VAL_STK, align=3)
        f.f64_add().local_set(VA)
        f.local_get(TLS).local_get(IDX).i32_add().i32_const(TAG_NUM).i32_store8(off=MT_OFF_TAG_STK, align=0)
        f.local_get(TLS).local_get(IDX).i32_const(3).i32_shl().i32_add().local_get(VA).f64_store(off=MT_OFF_VAL_STK, align=3)
        f.local_get(TLS).i32_const(TAG_NUM).i32_store(off=MT_OFF_RES_TAG, align=2)
        f.local_get(TLS).local_get(VA).f64_store(off=MT_OFF_RES_VAL, align=3)
        f.local_get(PC).i32_load16_u(off=BC_BASE + 3, align=0).local_set(K)
        emit_jmp_to(K)
        br_dispatch()

    # ==================================================================
    # 5. Emit compact br_table dispatch structure (0..222 -> 0..N-1, default=N)
    # ==================================================================
    n_handlers = len(handlers)
    targets = [n_handlers] * _MT_NUM_OPS
    seen = set()
    for k, (op_ids, _) in enumerate(handlers):
        for op_id in op_ids:
            assert 0 <= op_id < _MT_NUM_OPS, f"Invalid opcode {op_id}"
            assert op_id not in seen, f"Duplicate handler for opcode {op_id}"
            seen.add(op_id)
            targets[op_id] = k

    f.block(VOID)  # $halt
    f.loop(VOID)   # $dispatch
    for _ in range(n_handlers + 1):  # $default + $h_{N-1} .. $h_0
        f.block(VOID)

    # Fetch opcode and dispatch O(1)
    f.local_get(PC).i32_load8_u(off=BC_BASE, align=0).local_set(OP)
    f.local_get(PC).i32_const(1).i32_add().local_set(PC)
    f.local_get(OP).br_table(targets, n_handlers)

    for k, (_, emit_handler) in enumerate(handlers):
        f.end()  # close $h_k
        emit_handler(
            lambda extra=0, _k=k: f.br(n_handlers - _k + extra),
            lambda extra=0, _k=k: f.br(n_handlers - _k + 1 + extra),
        )

    # $default (unimplemented / unknown opcode)
    f.end()  # close $default
    emit_error_ret(-4)

    f.end()  # end $dispatch
    f.end()  # end $halt

    # Return thread-local result value on OP_HALT
    f.local_get(TLS).f64_load(off=MT_OFF_RES_VAL, align=3)
    return f
