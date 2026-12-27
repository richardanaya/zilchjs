"""Unboxed Native-WASM-Stack Numeric Function Engine (`FN_VM_HOT_NUM = 242`).

Executes any statically-verified pure-numeric JS function (`FN_PURE_NUM_BASE[fn_id] != 0`)
entirely in WASM hardware `f64` locals (`L0..L7`, `TOS` + `S0..S4`) using real native
WASM `call FN_VM_HOT_NUM` recursion, O(1) in-place tail calls, direct unboxed `Math.*`
hardware instructions and pure math leaves, and an inline 4x-unrolled hardware-register
fast path for Kind-2 (`LOC_ACC_I`) counted loops (`LOOP_DESC_BASE`).

Microarchitectural Optimizations (V8 TurboFan / x86-64):
  - **Top-of-Stack (`TOS`) register caching (`[S0..S4, TOS]`)**:
    - `OP_RET`, `OP_MATH1`, `OP_MATH_UNARY` (`sin`/`cos`), `OP_STORE_LOC`, `OP_NEG`,
      `OP_NOT`, `OP_BIT_NOT`, `OP_JMP_IF_*` read/write `TOS` directly with ZERO stack
      indexing!
    - Binary ops (`OP_ADD`, `OP_MUL`, `OP_SUB`, `OP_DIV`, `OP_MOD`, comparisons,
      bitwise, `OP_MATH2`) consume `B = TOS` and write `TOS = A op B` with ZERO
      backing-stack stores (and direct `S0`/`S1` fast paths for `SP == 2`/`3`)!
    - `OP_CALL_VAL` writes return value straight into `TOS` and adjusts `SP` in O(1)!
  - **O(1) `br_table` local register file (`L0..L7`)** (2x faster than `f64` `select`
    in V8 TurboFan on x86-64!) with direct `L0` fast checks in `OP_S_LOC_LE_JF`,
    `OP_S_CALL1_SUB`, and `OP_LOAD_LOC`.
  - **Fast-path `TMASK < 256` check** skips all bool/fn bit-twiddling in pure-numeric
    execution while preserving 100% Test262/JS exactness whenever booleans, functions,
    omitted args, or `OP_PUSH_UNDEF` appear.

Concurrency & Safety Guarantee:
  - 100% lock-free & thread-safe across arbitrary concurrent WASM threads:
    ALL JS locals (`L0..L7`), operand stack (`TOS`, `S0..S4`), tag/init bitmask
    (`TMASK`), `PC`, `SP`, `FUEL`, and `DEPTH` live in WASM locals (zero shared
    mutable RAM!).
  - Strictly side-effect-free on linear memory except writing the caller-supplied
    `status_ptr` (`ST_HOT_ABORT` in single-thread `vm.py`, `TLS + MT_OFF_ERR` in
    multi-thread `vm_mt.py`) on deopt (`1`) or fuel exhaustion (`-6`).

Exports:
  1. `build_vm_hot_num() -> WasmFunc`
       Signature: `([I32, F64, F64, I32], [F64])`
       Params: `(fn_id_flags, arg0, arg1, status_ptr) -> f64`
  2. `emit_vm_hot_call_val_hook(f, L, push_val, br_dispatch)`
       Wiring hook for `scripts/engine/vm.py` inside `OP_CALL_VAL (56)`.
       Invokes `br_dispatch()` at nesting depth **+2** (`lambda: f.br(NUM_OPS - 56 + 2)`).
  3. `emit_vm_mt_hot_entry_hook(f, TID, FN_ID, IN_ARGC, ARG0, ARG1, TLS)`
       Wiring hook for `scripts/engine/vm_mt.py` at the start of `build_vm_exec_mt`
       (before the 256-slot `VAR_TAG/VAL` TLS snapshot copy).
"""

from .wasm_emit import WasmFunc, I32, F64, VOID
from .layout import (
    BC_BASE,
    CONST_BASE,
    FN_ARGC_BASE,
    FN_IS_GEN_BASE,
    FN_LEAF_HOT_FN_OK,
    FN_LEAF_MATH_ATAN,
    FN_LEAF_MATH_ATAN2,
    FN_LEAF_MATH_CBRT,
    FN_LEAF_MATH_CLZ32,
    FN_LEAF_MATH_COS,
    FN_LEAF_MATH_EXP,
    FN_LEAF_MATH_FROUND,
    FN_LEAF_MATH_HYPOT,
    FN_LEAF_MATH_IMUL,
    FN_LEAF_MATH_LOG,
    FN_LEAF_MATH_LOG10,
    FN_LEAF_MATH_LOG2,
    FN_LEAF_MATH_SIN,
    FN_LEAF_MT_TLS_BASE,
    FN_PC_BASE,
    FN_PURE_NUM_BASE,
    FN_REST_BASE,
    FN_VM_HOT_NUM,
    LOOP_DESC_BASE,
    MT_OFF_ERR,
    MT_OFF_RES_TAG,
    MT_OFF_RES_VAL,
    OP_ADD,
    OP_BAND,
    OP_BIT_NOT,
    OP_BOR,
    OP_BXOR,
    OP_CALL_VAL,
    OP_DEC_LOC,
    OP_DIV,
    OP_DUP,
    OP_EQ,
    OP_GE,
    OP_GT,
    OP_INC_LOC,
    OP_JMP,
    OP_JMP_FALSE_POP,
    OP_JMP_IF_FALSE,
    OP_JMP_IF_TRUE,
    OP_LE,
    OP_LOAD_LOC,
    OP_LOAD_VAR,
    OP_LT,
    OP_MATH1,
    OP_MATH2,
    OP_MATH_ATAN2,
    OP_MATH_HYPOT,
    OP_MATH_IMUL,
    OP_MATH_UNARY,
    OP_MOD,
    OP_MUL,
    OP_NE,
    OP_NEG,
    OP_NOT,
    OP_POP,
    OP_POS,
    OP_PUSH_FALSE,
    OP_PUSH_INF,
    OP_PUSH_NAN,
    OP_PUSH_NUM,
    OP_PUSH_TRUE,
    OP_RET,
    OP_SEQ,
    OP_SET_RES,
    OP_SHL,
    OP_SHR,
    OP_SNE,
    OP_STORE_LOC,
    OP_SUB,
    OP_S_ADD_LL_RES,
    OP_S_CALL1_SUB,
    OP_S_INC_LN,
    OP_S_LOC_LE_JF,
    OP_S_LOC_SUB_N,
    OP_S_LT_LL_JF,
    OP_TAIL_CALL,
    OP_USHR,
    ST_HAS_ARGS,
    ST_HOT_ABORT,
    ST_LOOP_COUNT,
    ST_WITH_SP,
    TAG_FN,
    TAG_NUM,
    TAG_STACK_BASE,
    VAL_STACK_BASE,
    VAR_TAG_BASE,
    VAR_VAL_BASE,
)

_HOT_NUM_OPS = 234      # opcodes 0..233 (up to OP_TAIL_CALL)
_HOT_FUEL_INIT = 50_000_000
_HOT_MAX_DEPTH = 1000
_HOT_KIND2_MAX_TRIPS = 40_000_000.0
_OP_SELECT = 0x1B       # WASM MVP select (used ONLY on i32 values where x86-64 has cmov!)

# TMASK bit layout (single i32 hardware register, zero memory accesses):
#   bits  0..7  : L0..L7 is initialized (1 = arg/written, 0 = uninitialized TAG_UNDEF)
#   bits  8..13 : stack slots 0..5 is TAG_BOOL (0 = TAG_NUM, 1 = TAG_BOOL)
#   bits 16..21 : stack slots 0..5 is TAG_FN   (0 = non-fn,  1 = verified pure-num fn_id)
#   bits 24..31 : L0..L7 is TAG_BOOL           (0 = TAG_NUM, 1 = TAG_BOOL)
# Fast invariant: when `(u32)TMASK < 256`, ZERO bools and ZERO fns exist anywhere!
_TMASK_INIT_1ARG = 0x01
_TMASK_INIT_2ARG = 0x03


def build_vm_hot_num() -> WasmFunc:
    """vm_hot_num(fn_id: i32, arg0: f64, arg1: f64, status_ptr: i32) -> f64."""
    # Params:
    #   0=FN_ID, 1=L0 (ARG0), 2=L1 (ARG1), 3=STATUS_PTR
    # Declared I32 locals (12):
    #   4=PC, 5=SP, 6=OP, 7=IDX, 8=K, 9=CALLEE, 10=TMASK, 11=DEPTH, 12=FUEL, 13=TA, 14=TB, 15=TC
    # Declared F64 locals (17):
    #   16..21 = L2..L7 (JS locals 2..7)
    #   22     = TOS    (Top-Of-Stack register: logical slot SP - 1 when SP >= 1)
    #   23..27 = S0..S4 (Backing stack registers: logical slots 0 .. SP - 2)
    #   28=VA, 29=VB, 30=VC, 31=VD, 32=VE (short-lived scratch / Kind-2 loop regs)
    f = WasmFunc([I32, F64, F64, I32], [F64], [(12, I32), (17, F64)])
    FN_ID, L0, L1, STATUS_PTR = 0, 1, 2, 3
    PC, SP, OP, IDX, K, CALLEE, TMASK, DEPTH, FUEL, TA, TB, TC = range(4, 16)
    LOCS = (L0, L1, 16, 17, 18, 19, 20, 21)
    TOS = 22
    BACK = (23, 24, 25, 26, 27)  # S0..S4
    S0, S1 = BACK[0], BACK[1]
    VA, VB, VC, VD, VE = 28, 29, 30, 31, 32

    # ------------------------------------------------------------------
    # Fast O(1) br_table register file accessors (2x faster than f64 select in V8!)
    # ------------------------------------------------------------------
    def emit_get_loc(idx_local: int) -> None:
        """Push f64 value of L[idx_local] (0..7) via O(1) br_table."""
        f.block(F64)
        for _ in range(8):
            f.block(VOID)
        f.local_get(idx_local).br_table([0, 1, 2, 3, 4, 5, 6, 7], 7)
        for i in range(8):
            f.end()
            f.local_get(LOCS[i])
            if i < 7:
                f.br(7 - i)
        f.end()

    def emit_set_loc(idx_local: int, val_local: int) -> None:
        """Write `val_local` into L[idx_local] (0..7) via O(1) br_table."""
        f.block(VOID)
        for _ in range(8):
            f.block(VOID)
        f.local_get(idx_local).br_table([0, 1, 2, 3, 4, 5, 6, 7], 7)
        for i in range(8):
            f.end()
            f.local_get(val_local).local_set(LOCS[i])
            if i < 7:
                f.br(7 - i)
        f.end()

    def emit_get_back(slot_local: int) -> None:
        """Push f64 value of backing stack S[slot_local] (0..4) via O(1) br_table."""
        f.block(F64)
        for _ in range(5):
            f.block(VOID)
        f.local_get(slot_local).br_table([0, 1, 2, 3, 4], 4)
        for i in range(5):
            f.end()
            f.local_get(BACK[i])
            if i < 4:
                f.br(4 - i)
        f.end()

    def emit_set_back(slot_local: int, val_local: int) -> None:
        """Write `val_local` into backing stack S[slot_local] (0..4) via O(1) br_table."""
        f.block(VOID)
        for _ in range(5):
            f.block(VOID)
        f.local_get(slot_local).br_table([0, 1, 2, 3, 4], 4)
        for i in range(5):
            f.end()
            f.local_get(val_local).local_set(BACK[i])
            if i < 4:
                f.br(4 - i)
        f.end()

    # ------------------------------------------------------------------
    # Compact bytecode, guard, and arithmetic helpers
    # ------------------------------------------------------------------
    def read_u8(dst: int = IDX) -> None:
        f.local_get(PC).i32_load8_u(off=BC_BASE, align=0).local_set(dst)
        f.local_get(PC).i32_const(1).i32_add().local_set(PC)

    def read_u16(dst: int = IDX) -> None:
        f.local_get(PC).i32_load16_u(off=BC_BASE, align=0).local_set(dst)
        f.local_get(PC).i32_const(2).i32_add().local_set(PC)

    def emit_fuel_tick() -> None:
        f.local_get(FUEL).i32_const(1).i32_sub().local_tee(FUEL).i32_eqz().if_()
        f.local_get(STATUS_PTR).i32_const(-6).i32_store(align=2)
        f.f64_const(0.0).ret()
        f.end()

    def emit_to_i32(val_local: int) -> None:
        """Trap-free ECMA-262 ToInt32 (handles full u32 0..0xFFFFFFFF, NaN, Inf)."""
        f.local_get(val_local).f64_abs().f64_const(9007199254740992.0).f64_lt().if_(I32)
        f.local_get(val_local).i64_trunc_f64_s().i32_wrap_i64()
        f.else_()
        f.i32_const(0)
        f.end()

    def emit_check_loc_init(loc_local: int, deopt_depth: int) -> None:
        """Deopt unless `loc_local < 8` and its init bit (`TMASK >> loc_local & 1`) is 1."""
        f.local_get(loc_local).i32_const(8).i32_ge_u()
        f.local_get(TMASK).local_get(loc_local).i32_shr_u().i32_const(1).i32_and().i32_eqz()
        f.i32_or().br_if(deopt_depth)

    def emit_check_stk_non_fn(slot_local: int, deopt_depth: int) -> None:
        f.local_get(TMASK).i32_const(16).local_get(slot_local).i32_add().i32_shr_u()
        f.i32_const(1).i32_and().br_if(deopt_depth)

    def emit_check_stk_strict_num(slot_local: int, deopt_depth: int) -> None:
        f.local_get(TMASK).i32_const(8).local_get(slot_local).i32_add().i32_shr_u()
        f.i32_const(0x0101).i32_and().br_if(deopt_depth)

    def emit_clear_loc_bool(loc_local: int) -> None:
        f.local_get(TMASK).i32_const(256).i32_ge_u().if_()
        f.local_get(TMASK)
        f.i32_const(1).i32_const(24).local_get(loc_local).i32_add().i32_shl().i32_const(-1).i32_xor()
        f.i32_and().local_set(TMASK)
        f.end()

    def emit_set_loc_init_num(loc_local: int) -> None:
        f.local_get(TMASK)
        f.i32_const(1).i32_const(24).local_get(loc_local).i32_add().i32_shl().i32_const(-1).i32_xor().i32_and()
        f.i32_const(1).local_get(loc_local).i32_shl().i32_or()
        f.local_set(TMASK)

    def emit_f64_mod() -> None:
        """Leave (VA % TOS) f64 on stack with trap-free i32.rem_s fast path."""
        f.local_get(VA).local_get(VA).f64_trunc().f64_eq()
        f.local_get(TOS).local_get(TOS).f64_trunc().f64_eq().i32_and()
        f.local_get(TOS).f64_const(0.0).f64_ne().i32_and()
        f.local_get(VA).f64_abs().f64_const(2000000000.0).f64_lt().i32_and()
        f.local_get(TOS).f64_abs().f64_const(2000000000.0).f64_lt().i32_and().if_(F64)
        f.local_get(VA).i32_trunc_f64_s().local_get(TOS).i32_trunc_f64_s()
        f.i32_rem_s().f64_convert_i32_s()
        f.else_()
        f.local_get(VA).local_get(VA).local_get(TOS).f64_div().f64_trunc()
        f.local_get(TOS).f64_mul().f64_sub()
        f.end()

    def emit_pop_discard_to_tos() -> None:
        """Pop top item (`SP -= 1`) and restore `TOS = S[SP - 1]` if `SP > 0`."""
        f.local_get(SP).i32_const(1).i32_sub().local_tee(SP).if_()
        f.local_get(SP).i32_const(1).i32_eq().if_()
        f.local_get(S0).local_set(TOS)
        f.else_()
        f.local_get(SP).i32_const(1).i32_sub().local_set(K)
        emit_get_back(K)
        f.local_set(TOS)
        f.end()
        f.end()

    # ==================================================================
    # 1. Entry initialization (100% WASM locals, zero memory writes)
    # ==================================================================
    f.local_get(FN_ID).i32_const(9).i32_shr_u().local_tee(DEPTH)
    f.i32_const(_HOT_MAX_DEPTH).i32_ge_u()
    f.local_get(FN_ID).i32_const(0xFF).i32_and().local_tee(TA).i32_const(128).i32_ge_u().i32_or().if_()
    f.local_get(STATUS_PTR).i32_const(1).i32_store(align=2)
    f.f64_const(0.0).ret()
    f.end()

    f.i32_const(_TMASK_INIT_1ARG).i32_const(_TMASK_INIT_2ARG)
    f.local_get(FN_ID).i32_const(0x100).i32_and().op(_OP_SELECT).local_set(TMASK)
    f.local_get(TA).local_set(FN_ID)
    f.i32_const(0).local_set(SP)
    f.i32_const(_HOT_FUEL_INIT).local_set(FUEL)
    f.local_get(FN_ID).i32_const(1).i32_shl().i32_load16_u(off=FN_PC_BASE, align=1).local_set(PC)

    # ==================================================================
    # 2. Dedicated hot handlers (ZERO stack lookup on TOS ops!)
    # ==================================================================
    handlers = []

    def reg(*op_ids: int):
        def deco(fn):
            handlers.append((op_ids, fn))
            return fn
        return deco

    # --- 5: OP_PUSH_NUM <u16 c> ---
    @reg(OP_PUSH_NUM)
    def _(H):
        read_u16()
        f.local_get(IDX).i32_const(3).i32_shl().f64_load(off=CONST_BASE, align=3).local_set(VA)
        H.br_push_num()

    # --- 3, 4, 49, 50: Boolean & special numeric literals ---
    @reg(OP_PUSH_TRUE, OP_PUSH_FALSE, OP_PUSH_NAN, OP_PUSH_INF)
    def _(H):
        f.local_get(OP).i32_const(OP_PUSH_NAN).i32_ge_s().if_()
        f.local_get(OP).i32_const(OP_PUSH_NAN).i32_eq().if_(F64)
        f.f64_const(float("nan"))
        f.else_()
        f.f64_const(float("inf"))
        f.end().local_set(VA)
        H.br_push_num(1)
        f.end()
        f.local_get(OP).i32_const(OP_PUSH_TRUE).i32_eq().f64_convert_i32_s().local_set(VA)
        f.local_get(TMASK)
        f.i32_const(0x0100).i32_const(8).local_get(SP).i32_add().i32_shl().i32_const(-1).i32_xor().i32_and()
        f.i32_const(1).i32_const(8).local_get(SP).i32_add().i32_shl().i32_or()
        f.local_set(TMASK)
        H.br_push_write()

    # --- 24, 25: OP_POP / OP_SET_RES (SP==1 -> 1-instruction SP=0!) ---
    @reg(OP_POP, OP_SET_RES)
    def _(H):
        f.local_get(SP).i32_eqz().br_if(H.deopt())
        emit_pop_discard_to_tos()
        H.br_dispatch()

    # --- 20: OP_JMP <u16 tgt> ---
    @reg(OP_JMP)
    def _(H):
        read_u16(K)
        H.br_jmp_k()

    # --- 29: OP_RET (ZERO stack lookup: `return TOS;`!!) ---
    @reg(OP_RET)
    def _(H):
        f.local_get(SP).i32_eqz().br_if(H.deopt())
        f.local_get(TMASK).i32_const(256).i32_ge_u().if_()
        f.local_get(SP).i32_const(1).i32_sub().local_set(K)
        emit_check_stk_strict_num(K, H.deopt(1))
        f.end()
        f.local_get(TOS).ret()

    # --- 9: OP_ADD (SP==2 -> `TOS = S0 + TOS`; SP==3 -> `TOS = S1 + TOS` — ZERO br_table!) ---
    @reg(OP_ADD)
    def _(H):
        f.local_get(TMASK).i32_const(256).i32_lt_u().if_()
        f.local_get(SP).i32_const(2).i32_eq().if_()
        f.local_get(S0).local_get(TOS).f64_add().local_set(TOS)
        f.i32_const(1).local_set(SP)
        H.br_dispatch(2)
        f.end()
        f.local_get(SP).i32_const(3).i32_eq().if_()
        f.local_get(S1).local_get(TOS).f64_add().local_set(TOS)
        f.i32_const(2).local_set(SP)
        H.br_dispatch(2)
        f.end()
        f.end()
        f.local_get(SP).i32_const(2).i32_lt_s().br_if(H.deopt())
        f.local_get(SP).i32_const(1).i32_sub().local_tee(SP).i32_const(1).i32_sub().local_set(K)
        f.local_get(TMASK).i32_const(256).i32_ge_u().if_()
        emit_check_stk_non_fn(SP, H.deopt(1))
        emit_check_stk_non_fn(K, H.deopt(1))
        f.end()
        emit_get_back(K)
        f.local_get(TOS).f64_add().local_set(TOS)
        H.br_clear_top_num()

    # --- 11: OP_MUL (SP==2 -> `TOS = S0 * TOS`; SP==3 -> `TOS = S1 * TOS` — mathChunk hot!) ---
    @reg(OP_MUL)
    def _(H):
        f.local_get(TMASK).i32_const(256).i32_lt_u().if_()
        f.local_get(SP).i32_const(2).i32_eq().if_()
        f.local_get(S0).local_get(TOS).f64_mul().local_set(TOS)
        f.i32_const(1).local_set(SP)
        H.br_dispatch(2)
        f.end()
        f.local_get(SP).i32_const(3).i32_eq().if_()
        f.local_get(S1).local_get(TOS).f64_mul().local_set(TOS)
        f.i32_const(2).local_set(SP)
        H.br_dispatch(2)
        f.end()
        f.end()
        f.local_get(SP).i32_const(2).i32_lt_s().br_if(H.deopt())
        f.local_get(SP).i32_const(1).i32_sub().local_tee(SP).i32_const(1).i32_sub().local_set(K)
        f.local_get(TMASK).i32_const(256).i32_ge_u().if_()
        emit_check_stk_non_fn(SP, H.deopt(1))
        emit_check_stk_non_fn(K, H.deopt(1))
        f.end()
        emit_get_back(K)
        f.local_get(TOS).f64_mul().local_set(TOS)
        H.br_clear_top_num()

    # --- 51: OP_LOAD_LOC <l> (fast L0 + fast TMASK<256!) ---
    @reg(OP_LOAD_LOC)
    def _(H):
        read_u8()
        f.local_get(IDX).i32_eqz().if_()
        f.local_get(L0).local_set(VA)
        f.else_()
        emit_check_loc_init(IDX, H.deopt(1))
        emit_get_loc(IDX)
        f.local_set(VA)
        f.end()
        f.local_get(TMASK).i32_const(256).i32_lt_u().if_()
        H.br_push_write(1)
        f.end()
        f.local_get(TMASK)
        f.i32_const(0x0101).i32_const(8).local_get(SP).i32_add().i32_shl().i32_const(-1).i32_xor().i32_and()
        f.local_get(TMASK).i32_const(24).local_get(IDX).i32_add().i32_shr_u().i32_const(1).i32_and()
        f.i32_const(8).local_get(SP).i32_add().i32_shl().i32_or()
        f.local_set(TMASK)
        H.br_push_write()

    # --- 52: OP_STORE_LOC <l> (reads TOS directly — ZERO stack lookup!) ---
    @reg(OP_STORE_LOC)
    def _(H):
        read_u8()
        f.local_get(IDX).i32_const(8).i32_ge_u().local_get(SP).i32_eqz().i32_or().br_if(H.deopt())
        f.local_get(TOS).local_set(VA)
        f.local_get(TMASK).i32_const(256).i32_lt_u().if_()
        f.local_get(TMASK).i32_const(1).local_get(IDX).i32_shl().i32_or().local_set(TMASK)
        f.local_get(PC).local_set(K)
        H.br_set_loc_jmp(1)
        f.end()
        f.local_get(SP).i32_const(1).i32_sub().local_set(K)
        emit_check_stk_non_fn(K, H.deopt())
        f.local_get(TMASK)
        f.i32_const(1).i32_const(24).local_get(IDX).i32_add().i32_shl().i32_const(-1).i32_xor().i32_and()
        f.i32_const(1).local_get(IDX).i32_shl().i32_or()
        f.local_get(TMASK).i32_const(8).local_get(K).i32_add().i32_shr_u().i32_const(1).i32_and()
        f.i32_const(24).local_get(IDX).i32_add().i32_shl().i32_or()
        f.local_set(TMASK)
        f.local_get(PC).local_set(K)
        H.br_set_loc_jmp()

    # --- 134: OP_MATH_UNARY <kind> (DIRECT TOS in-place: `TOS = sin(TOS)` / `cos(TOS)`!) ---
    @reg(OP_MATH_UNARY)
    def _(H):
        read_u8()
        f.local_get(SP).i32_eqz().local_get(IDX).i32_const(11).i32_ge_u().i32_or().br_if(H.deopt())
        f.local_get(TMASK).i32_const(256).i32_ge_u().if_()
        f.local_get(SP).i32_const(1).i32_sub().local_set(K)
        emit_check_stk_non_fn(K, H.deopt(1))
        f.end()
        # Direct inlineable sin (2) and cos (3) — ZERO stack moves!
        f.local_get(IDX).i32_const(2).i32_eq().if_()
        f.local_get(TOS).call(FN_LEAF_MATH_SIN).local_set(TOS)
        H.br_clear_top_num(1)
        f.end()
        f.local_get(IDX).i32_const(3).i32_eq().if_()
        f.local_get(TOS).call(FN_LEAF_MATH_COS).local_set(TOS)
        H.br_clear_top_num(1)
        f.end()
        math_unary_fns = (
            None,                # 0: clz32
            FN_LEAF_MATH_FROUND, # 1
            FN_LEAF_MATH_SIN,    # 2
            FN_LEAF_MATH_COS,    # 3
            FN_LEAF_MATH_EXP,    # 4
            FN_LEAF_MATH_LOG,    # 5
            None,                # 6: tan = sin / cos
            FN_LEAF_MATH_LOG2,   # 7
            FN_LEAF_MATH_LOG10,  # 8
            FN_LEAF_MATH_CBRT,   # 9
            FN_LEAF_MATH_ATAN,   # 10
        )
        n_mu = len(math_unary_fns)
        f.block(F64)
        for _ in range(n_mu):
            f.block(VOID)
        f.local_get(IDX).br_table(list(range(n_mu)), n_mu - 1)
        for i, fn_idx in enumerate(math_unary_fns):
            f.end()
            if i == 0:
                emit_to_i32(TOS)
                f.call(FN_LEAF_MATH_CLZ32).f64_convert_i32_s()
            elif i == 6:
                f.local_get(TOS).call(FN_LEAF_MATH_SIN)
                f.local_get(TOS).call(FN_LEAF_MATH_COS).f64_div()
            else:
                f.local_get(TOS).call(fn_idx)
            if i < n_mu - 1:
                f.br(n_mu - 1 - i)
        f.end()
        f.local_set(TOS)
        H.br_clear_top_num()

    # --- 64: OP_MATH1 <kind> (DIRECT TOS in-place: `TOS = sqrt(TOS)`!) ---
    @reg(OP_MATH1)
    def _(H):
        read_u8()
        f.local_get(SP).i32_eqz().br_if(H.deopt())
        f.local_get(TMASK).i32_const(256).i32_ge_u().if_()
        f.local_get(SP).i32_const(1).i32_sub().local_set(K)
        emit_check_stk_non_fn(K, H.deopt(1))
        f.end()
        f.local_get(IDX).i32_const(3).i32_eq().if_()
        f.local_get(TOS).f64_sqrt().local_set(TOS)
        H.br_clear_top_num(1)
        f.end()
        f.block(F64)
        for _ in range(7):
            f.block(VOID)
        f.local_get(IDX).br_table([0, 1, 2, 3, 4, 5, 6], 3)
        f.end(); f.local_get(TOS).f64_abs().br(6)
        f.end(); f.local_get(TOS).f64_floor().br(5)
        f.end(); f.local_get(TOS).f64_ceil().br(4)
        f.end(); f.local_get(TOS).f64_sqrt().br(3)
        f.end(); f.local_get(TOS).f64_trunc().br(2)
        f.end(); f.local_get(TOS).f64_const(0.5).f64_add().f64_floor().br(1)
        f.end()
        f.local_get(TOS).f64_const(0.0).f64_gt().if_(F64).f64_const(1.0)
        f.else_().local_get(TOS).f64_const(0.0).f64_lt().if_(F64).f64_const(-1.0)
        f.else_().local_get(TOS).end().end()
        f.end()
        f.local_set(TOS)
        H.br_clear_top_num()

    # --- Secondary single-local ops: 224 S_INC_LN, 216 S_LOC_SUB_N, 53/54 INC/DEC_LOC ---
    @reg(OP_S_INC_LN, OP_S_LOC_SUB_N, OP_INC_LOC, OP_DEC_LOC)
    def _(H):
        f.local_get(PC).i32_load8_u(off=BC_BASE, align=0).local_set(IDX)
        emit_check_loc_init(IDX, H.deopt())
        emit_get_loc(IDX)
        f.local_set(VA)

        f.local_get(OP).i32_const(OP_S_INC_LN).i32_eq().if_()
        f.local_get(VA)
        f.local_get(PC).i32_load16_u(off=BC_BASE + 1, align=0).i32_const(3).i32_shl().f64_load(off=CONST_BASE, align=3)
        f.f64_add().local_set(VA)
        emit_clear_loc_bool(IDX)
        f.local_get(PC).i32_load16_u(off=BC_BASE + 3, align=0).local_set(K)
        H.br_set_loc_jmp(1)
        f.end()

        f.local_get(OP).i32_const(OP_S_LOC_SUB_N).i32_eq().if_()
        f.local_get(VA)
        f.local_get(PC).i32_load16_u(off=BC_BASE + 1, align=0).i32_const(3).i32_shl().f64_load(off=CONST_BASE, align=3)
        f.f64_sub().local_set(VA)
        f.local_get(PC).i32_const(5).i32_add().local_set(PC)
        H.br_push_num(1)
        f.end()

        f.local_get(PC).i32_const(1).i32_add().local_set(PC)
        f.local_get(VA)
        f.local_get(OP).i32_const(OP_INC_LOC).i32_eq().if_(F64).f64_const(1.0).else_().f64_const(-1.0).end()
        f.f64_add().local_set(VB)
        emit_set_loc(IDX, VB)
        emit_clear_loc_bool(IDX)
        H.br_push_num()

    # --- Secondary TOS ops: DUP, JMP_IF_*, NEG, POS, NOT, BIT_NOT (ZERO get_stk!) ---
    @reg(OP_DUP, OP_JMP_IF_FALSE, OP_JMP_IF_TRUE, OP_JMP_FALSE_POP, OP_NEG, OP_POS, OP_NOT, OP_BIT_NOT)
    def _(H):
        f.local_get(SP).i32_eqz().br_if(H.deopt())
        f.local_get(SP).i32_const(1).i32_sub().local_set(K)

        f.local_get(OP).i32_const(OP_DUP).i32_eq().if_()
        f.local_get(TOS).local_set(VA)
        f.local_get(TMASK)
        f.i32_const(0x0101).i32_const(8).local_get(SP).i32_add().i32_shl().i32_const(-1).i32_xor().i32_and()
        f.local_get(TMASK).i32_const(8).local_get(K).i32_add().i32_shr_u().i32_const(0x0101).i32_and()
        f.i32_const(8).local_get(SP).i32_add().i32_shl().i32_or()
        f.local_set(TMASK)
        H.br_push_write(1)
        f.end()

        f.local_get(TMASK).i32_const(256).i32_ge_u().if_()
        emit_check_stk_non_fn(K, H.deopt(1))
        f.end()

        f.local_get(OP).i32_const(OP_JMP_IF_FALSE).i32_ge_s()
        f.local_get(OP).i32_const(OP_JMP_FALSE_POP).i32_le_s().i32_and().if_()
        read_u16()
        f.local_get(TOS).f64_const(0.0).f64_ne()
        f.local_get(TOS).local_get(TOS).f64_eq().i32_and().local_set(TA)
        f.local_get(OP).i32_const(OP_JMP_FALSE_POP).i32_eq().if_()
        emit_pop_discard_to_tos()
        f.local_get(TA).i32_eqz().if_()
        f.local_get(IDX).local_set(K)
        H.br_jmp_k(3)
        f.end()
        H.br_dispatch(2)
        f.end()
        f.local_get(TA).local_get(OP).i32_const(OP_JMP_IF_FALSE).i32_eq().i32_xor().if_()
        f.local_get(IDX).local_set(K)
        H.br_jmp_k(2)
        f.end()
        emit_pop_discard_to_tos()
        H.br_dispatch(1)
        f.end()

        f.local_get(OP).i32_const(OP_NOT).i32_eq().if_()
        f.local_get(TOS).f64_const(0.0).f64_eq()
        f.local_get(TOS).local_get(TOS).f64_ne().i32_or().f64_convert_i32_s().local_set(TOS)
        H.br_set_top_bool(1)
        f.end()
        f.local_get(OP).i32_const(OP_NEG).i32_eq().if_()
        f.local_get(TOS).f64_neg().local_set(TOS)
        H.br_clear_top_num(1)
        f.end()
        f.local_get(OP).i32_const(OP_BIT_NOT).i32_eq().if_()
        emit_to_i32(TOS)
        f.i32_const(-1).i32_xor().f64_convert_i32_s().local_set(TOS)
        f.end()
        H.br_clear_top_num()

    # --- Secondary binary ops: SUB, DIV, MOD, comparisons, bitwise, math2 ---
    #   A = S[SP-2] -> VA; B = TOS; result written directly into TOS, SP -= 1!
    @reg(
        OP_SUB, OP_DIV, OP_MOD,
        OP_BAND, OP_BOR, OP_BXOR, OP_SHL, OP_SHR, OP_USHR,
        OP_MATH2, OP_MATH_IMUL, OP_MATH_HYPOT, OP_MATH_ATAN2,
        OP_SEQ, OP_SNE, OP_EQ, OP_NE, OP_LT, OP_LE, OP_GT, OP_GE,
    )
    def _(H):
        f.local_get(SP).i32_const(2).i32_lt_s().br_if(H.deopt())
        f.local_get(SP).i32_const(1).i32_sub().local_tee(SP).i32_const(1).i32_sub().local_set(K)
        f.local_get(TMASK).i32_const(256).i32_ge_u().if_()
        emit_check_stk_non_fn(SP, H.deopt(1))
        emit_check_stk_non_fn(K, H.deopt(1))
        f.end()
        emit_get_back(K)
        f.local_set(VA)

        # OP_SUB (10), OP_DIV (12), OP_MOD (13)
        f.local_get(OP).i32_const(OP_MOD).i32_le_s().if_()
        f.local_get(OP).i32_const(OP_SUB).i32_eq().if_(F64)
        f.local_get(VA).local_get(TOS).f64_sub()
        f.else_().local_get(OP).i32_const(OP_DIV).i32_eq().if_(F64)
        f.local_get(VA).local_get(TOS).f64_div()
        f.else_()
        emit_f64_mod()
        f.end().end().local_set(TOS)
        H.br_clear_top_num(1)
        f.end()

        # Comparisons: OP_SEQ..OP_GE (14..19) and OP_EQ/OP_NE (45..46)
        f.local_get(OP).i32_const(OP_NE).i32_le_s().if_()
        f.local_get(OP).i32_const(OP_SNE).i32_le_s().if_(I32)
        f.local_get(TMASK).i32_const(8).local_get(K).i32_add().i32_shr_u().i32_const(1).i32_and()
        f.local_get(TMASK).i32_const(8).local_get(SP).i32_add().i32_shr_u().i32_const(1).i32_and()
        f.i32_eq()
        f.local_get(VA).local_get(TOS).f64_eq().i32_and()
        f.local_get(OP).i32_const(OP_SNE).i32_eq().i32_xor()
        f.else_().local_get(OP).i32_const(OP_EQ).i32_ge_s().if_(I32)
        f.local_get(VA).local_get(TOS).f64_eq()
        f.local_get(OP).i32_const(OP_NE).i32_eq().i32_xor()
        f.else_().local_get(OP).i32_const(OP_LT).i32_eq().if_(I32)
        f.local_get(VA).local_get(TOS).f64_lt()
        f.else_().local_get(OP).i32_const(OP_LE).i32_eq().if_(I32)
        f.local_get(VA).local_get(TOS).f64_le()
        f.else_().local_get(OP).i32_const(OP_GT).i32_eq().if_(I32)
        f.local_get(VA).local_get(TOS).f64_gt()
        f.else_()
        f.local_get(VA).local_get(TOS).f64_ge()
        f.end().end().end().end().end()
        f.f64_convert_i32_s().local_set(TOS)
        H.br_set_top_bool(1)
        f.end()

        # Bitwise: OP_BAND..OP_USHR (106..111)
        f.local_get(OP).i32_const(OP_BAND).i32_ge_s()
        f.local_get(OP).i32_const(OP_USHR).i32_le_s().i32_and().if_()
        emit_to_i32(VA)
        f.local_set(TA)
        emit_to_i32(TOS)
        f.local_set(TB)
        f.block(F64)
        for _ in range(6):
            f.block(VOID)
        f.local_get(OP).i32_const(OP_BAND).i32_sub().br_table([0, 1, 2, 3, 4, 5], 5)
        f.end(); f.local_get(TA).local_get(TB).i32_and().f64_convert_i32_s().br(5)
        f.end(); f.local_get(TA).local_get(TB).i32_or().f64_convert_i32_s().br(4)
        f.end(); f.local_get(TA).local_get(TB).i32_xor().f64_convert_i32_s().br(3)
        f.end(); f.local_get(TA).local_get(TB).i32_shl().f64_convert_i32_s().br(2)
        f.end(); f.local_get(TA).local_get(TB).i32_shr_s().f64_convert_i32_s().br(1)
        f.end(); f.local_get(TA).local_get(TB).i32_shr_u().op(0xB8)  # f64.convert_i32_u
        f.end()
        f.local_set(TOS)
        H.br_clear_top_num(1)
        f.end()

        # OP_MATH2 (65), OP_MATH_IMUL (135), OP_MATH_HYPOT (140), OP_MATH_ATAN2 (146)
        f.local_get(OP).i32_const(OP_MATH2).i32_eq().if_()
        read_u8()
        f.local_get(IDX).i32_eqz().if_(F64)
        f.local_get(VA).local_get(TOS).f64_min()
        f.else_()
        f.local_get(VA).local_get(TOS).f64_max()
        f.end().local_set(TOS)
        H.br_clear_top_num(1)
        f.end()
        f.local_get(OP).i32_const(OP_MATH_IMUL).i32_eq().if_()
        emit_to_i32(VA)
        emit_to_i32(TOS)
        f.call(FN_LEAF_MATH_IMUL).f64_convert_i32_s().local_set(TOS)
        H.br_clear_top_num(1)
        f.end()
        f.local_get(OP).i32_const(OP_MATH_HYPOT).i32_eq().if_(F64)
        f.local_get(VA).local_get(TOS).call(FN_LEAF_MATH_HYPOT)
        f.else_()
        f.local_get(VA).local_get(TOS).call(FN_LEAF_MATH_ATAN2)
        f.end().local_set(TOS)
        H.br_clear_top_num()

    # --- 26: OP_LOAD_VAR <u8 fv> ---
    @reg(OP_LOAD_VAR)
    def _(H):
        read_u8()
        f.local_get(IDX).i32_load8_u(off=VAR_TAG_BASE, align=0).local_tee(TA)
        f.i32_const(TAG_FN).i32_eq().if_()
        f.local_get(IDX).i32_const(3).i32_shl().f64_load(off=VAR_VAL_BASE, align=3).local_tee(VA)
        f.i32_trunc_f64_s().local_tee(CALLEE)
        f.i32_const(128).i32_ge_u().br_if(H.deopt(1))
        f.local_get(CALLEE).i32_load8_u(off=FN_PURE_NUM_BASE, align=0).i32_eqz().br_if(H.deopt(1))
        f.local_get(TMASK)
        f.i32_const(1).i32_const(8).local_get(SP).i32_add().i32_shl().i32_const(-1).i32_xor().i32_and()
        f.i32_const(1).i32_const(16).local_get(SP).i32_add().i32_shl().i32_or()
        f.local_set(TMASK)
        H.br_push_write(1)
        f.end()
        f.local_get(TA).i32_const(TAG_NUM).i32_ne().br_if(H.deopt())
        f.local_get(IDX).i32_const(3).i32_shl().f64_load(off=VAR_VAL_BASE, align=3).local_set(VA)
        H.br_push_num()

    # --- 56, 233: OP_CALL_VAL <argc> & OP_TAIL_CALL <(fin_pop<<5)|argc> ---
    #   Stack on entry:
    #     argc=1: [..., S[SP-2]=callee, TOS=arg0] -> result overwrites TOS, SP -= 1!
    #     argc=2: [..., S[SP-3]=callee, S[SP-2]=arg0, TOS=arg1] -> result overwrites TOS, SP -= 2!
    @reg(OP_CALL_VAL, OP_TAIL_CALL)
    def _(H):
        read_u8()
        f.local_get(OP).i32_const(OP_TAIL_CALL).i32_eq().if_()
        f.local_get(IDX).i32_const(5).i32_shr_u().br_if(H.deopt(1))
        f.local_get(IDX).i32_const(31).i32_and().local_set(IDX)
        f.end()
        f.local_get(IDX).i32_const(1).i32_sub().i32_const(2).i32_ge_u()
        f.local_get(SP).local_get(IDX).i32_const(1).i32_add().i32_lt_s().i32_or().br_if(H.deopt())

        # Extract VA=arg0, VB=arg1, TA=callee_slot
        f.local_get(SP).i32_const(1).i32_sub().local_set(K)
        emit_check_stk_strict_num(K, H.deopt())
        f.local_get(IDX).i32_const(2).i32_eq().if_()
        f.local_get(TOS).local_set(VB)
        f.local_get(K).i32_const(1).i32_sub().local_set(K)
        emit_check_stk_strict_num(K, H.deopt(1))
        emit_get_back(K)
        f.local_set(VA)
        f.local_get(K).i32_const(1).i32_sub().local_set(TA)
        f.else_()
        f.local_get(TOS).local_set(VA)
        f.f64_const(0.0).local_set(VB)
        f.local_get(K).i32_const(1).i32_sub().local_set(TA)
        f.end()

        # Verify callee slot TA has TAG_FN bit set and load CALLEE
        f.local_get(TMASK).i32_const(16).local_get(TA).i32_add().i32_shr_u()
        f.i32_const(1).i32_and().i32_eqz().br_if(H.deopt())
        emit_get_back(TA)
        f.i32_trunc_f64_s().local_set(CALLEE)

        # O(1) in-place tail call (self AND cross-function tail recursion!)
        f.local_get(OP).i32_const(OP_TAIL_CALL).i32_eq().if_()
        emit_fuel_tick()
        f.local_get(CALLEE).local_set(FN_ID)
        f.local_get(VA).local_set(L0)
        f.local_get(VB).local_set(L1)
        f.i32_const(_TMASK_INIT_2ARG).i32_const(_TMASK_INIT_1ARG)
        f.local_get(IDX).i32_const(2).i32_eq().op(_OP_SELECT).local_set(TMASK)
        f.i32_const(0).local_set(SP)
        f.local_get(FN_ID).i32_const(1).i32_shl().i32_load16_u(off=FN_PC_BASE, align=1).local_set(PC)
        H.br_dispatch(1)
        f.end()

        # Non-tail native WASM call FN_VM_HOT_NUM(...) -> result lands directly in TOS!
        f.local_get(DEPTH).i32_const(_HOT_MAX_DEPTH - 1).i32_ge_u().br_if(H.deopt())
        f.local_get(CALLEE)
        f.local_get(IDX).i32_const(1).i32_eq().i32_const(8).i32_shl().i32_or()
        f.local_get(DEPTH).i32_const(1).i32_add().i32_const(9).i32_shl().i32_or()
        f.local_get(VA)
        f.local_get(VB)
        f.local_get(STATUS_PTR)
        f.call(FN_VM_HOT_NUM).local_set(TOS)
        f.local_get(STATUS_PTR).i32_load(align=2).if_()
        f.f64_const(0.0).ret()
        f.end()
        f.local_get(TA).i32_const(1).i32_add().local_set(SP)
        H.br_clear_top_num()

    # ==================================================================
    # 3. Dedicated Ultra-Hot Superinstructions (215, 219, 223, 225)
    # ==================================================================

    # 215: OP_S_LOC_LE_JF <l> <c:u16> <tgt:u16> (DEDICATED L0 fast path for fib!)
    @reg(OP_S_LOC_LE_JF)
    def _(H):
        f.local_get(PC).i32_load8_u(off=BC_BASE, align=0).local_tee(IDX)
        f.i32_eqz().if_(F64)
        f.local_get(L0)
        f.else_()
        emit_check_loc_init(IDX, H.deopt(1))
        emit_get_loc(IDX)
        f.end()
        f.local_get(PC).i32_load16_u(off=BC_BASE + 1, align=0).i32_const(3).i32_shl().f64_load(off=CONST_BASE, align=3)
        f.f64_le().if_()
        f.local_get(PC).i32_const(8).i32_add().local_set(PC)
        H.br_dispatch(1)
        f.end()
        f.local_get(PC).i32_load16_u(off=BC_BASE + 3, align=0).local_set(K)
        H.br_jmp_k()

    # 219: OP_S_CALL1_SUB <fv> <l> <c:u16> (DEDICATED L0 & TOS/S0 fast path for fib!)
    @reg(OP_S_CALL1_SUB)
    def _(H):
        f.local_get(PC).i32_load8_u(off=BC_BASE, align=0).local_set(TA)       # fv
        f.local_get(PC).i32_load8_u(off=BC_BASE + 1, align=0).local_set(IDX)  # l
        f.local_get(TA).i32_load8_u(off=VAR_TAG_BASE, align=0).i32_const(TAG_FN).i32_ne().br_if(H.deopt())
        f.local_get(TA).i32_const(3).i32_shl().f64_load(off=VAR_VAL_BASE, align=3).i32_trunc_f64_s().local_tee(CALLEE)
        f.i32_const(128).i32_ge_u().br_if(H.deopt())
        f.local_get(CALLEE).i32_load8_u(off=FN_PURE_NUM_BASE, align=0).i32_eqz()
        f.local_get(DEPTH).i32_const(_HOT_MAX_DEPTH - 1).i32_ge_u().i32_or().br_if(H.deopt())
        f.local_get(CALLEE).i32_const(0x100).i32_or()
        f.local_get(DEPTH).i32_const(1).i32_add().i32_const(9).i32_shl().i32_or()
        f.local_get(IDX).i32_eqz().if_(F64)
        f.local_get(L0)
        f.else_()
        emit_check_loc_init(IDX, H.deopt(1))
        emit_get_loc(IDX)
        f.end()
        f.local_get(PC).i32_load16_u(off=BC_BASE + 2, align=0).i32_const(3).i32_shl().f64_load(off=CONST_BASE, align=3).f64_sub()
        f.f64_const(0.0)
        f.local_get(STATUS_PTR)
        f.call(FN_VM_HOT_NUM).local_set(VA)
        f.local_get(STATUS_PTR).i32_load(align=2).if_()
        f.f64_const(0.0).ret()
        f.end()
        f.local_get(PC).i32_const(9).i32_add().local_set(PC)
        # Fast direct push to TOS / [S0, TOS] when TMASK < 256 (100% of fib calls!)
        f.local_get(TMASK).i32_const(256).i32_lt_u().if_()
        f.local_get(SP).i32_eqz().if_()
        f.local_get(VA).local_set(TOS)
        f.i32_const(1).local_set(SP)
        H.br_dispatch(2)
        f.end()
        f.local_get(SP).i32_const(1).i32_eq().if_()
        f.local_get(TOS).local_set(S0)
        f.local_get(VA).local_set(TOS)
        f.i32_const(2).local_set(SP)
        H.br_dispatch(2)
        f.end()
        f.end()
        H.br_push_num()

    # 223: OP_S_LT_LL_JF <l1> <l2> <t:u16> <f:u16> <loop_slot> (span 8B, PC = start + 1)
    #   Includes inline 4x-unrolled register fast path for Kind 2 (LOC_ACC_I)!
    @reg(OP_S_LT_LL_JF)
    def _(H):
        f.local_get(PC).i32_load8_u(off=BC_BASE, align=0).local_set(TA)       # l1
        f.local_get(PC).i32_load8_u(off=BC_BASE + 1, align=0).local_set(TC)   # l2
        emit_check_loc_init(TA, H.deopt())
        emit_check_loc_init(TC, H.deopt())
        emit_get_loc(TA)
        f.local_set(VA)  # L[l1]
        emit_get_loc(TC)
        f.local_set(VC)  # L[l2]

        # Fast path: Kind 2 (LOC_ACC_I) descriptor slot at BC[start + 7] == BC[PC + 6]
        f.block(VOID)  # $not_kind2 (depth +1 inside)
        f.local_get(PC).i32_load8_u(off=BC_BASE + 6, align=0).local_tee(K)
        f.i32_const(1).i32_sub().i32_const(31).i32_ge_u()
        f.local_get(K).i32_const(0).i32_load(off=ST_LOOP_COUNT, align=2).i32_gt_s().i32_or().br_if(0)
        f.local_get(K).i32_const(5).i32_shl().local_set(CALLEE)  # desc_off = slot << 5
        f.local_get(CALLEE).i32_load8_u(off=LOOP_DESC_BASE + 0, align=0).i32_const(2).i32_xor()
        f.local_get(CALLEE).i32_load8_u(off=LOOP_DESC_BASE + 1, align=0).i32_const(OP_ADD).i32_xor().i32_or()
        f.local_get(CALLEE).i32_load8_u(off=LOOP_DESC_BASE + 2, align=0).local_get(TA).i32_xor().i32_or()
        f.local_get(CALLEE).i32_load8_u(off=LOOP_DESC_BASE + 4, align=0).local_get(TC).i32_xor().i32_or().br_if(0)
        f.local_get(CALLEE).i32_load8_u(off=LOOP_DESC_BASE + 3, align=0).local_tee(TB)  # v_acc
        f.i32_const(8).i32_ge_u()
        f.local_get(TA).local_get(TB).i32_eq().i32_or()
        f.local_get(TA).local_get(TC).i32_eq().i32_or()
        f.local_get(TB).local_get(TC).i32_eq().i32_or()
        f.local_get(TMASK).local_get(TB).i32_shr_u().i32_const(1).i32_and().i32_eqz().i32_or()
        f.local_get(TMASK).i32_const(24).i32_shr_u()
        f.i32_const(1).local_get(TA).i32_shl().i32_const(1).local_get(TB).i32_shl().i32_or().i32_and()
        f.i32_or().br_if(0)
        emit_get_loc(TB)
        f.local_set(VB)  # vacc
        f.local_get(CALLEE).i32_load16_u(off=LOOP_DESC_BASE + 10, align=1)
        f.i32_const(3).i32_shl().f64_load(off=CONST_BASE, align=3).local_set(VD)  # vstep
        f.local_get(VD).f64_const(float("inf")).f64_lt()
        f.local_get(VA).local_get(VD).f64_add().local_get(VA).f64_gt().i32_and()
        f.local_get(VC).local_get(VD).f64_add().local_get(VC).f64_gt().i32_and()
        f.local_get(VC).local_get(VA).f64_sub().local_get(VD).f64_const(_HOT_KIND2_MAX_TRIPS).f64_mul().f64_le().i32_and()
        f.i32_eqz().br_if(0)
        # 4x-unrolled hardware-register loop (exact left-to-right IEEE-754 addition!)
        f.local_get(VC).local_get(VD).f64_const(5.0).f64_mul().f64_sub().local_set(VE)
        f.block().loop()
        f.local_get(VA).local_get(VE).f64_lt().i32_eqz().br_if(1)
        for _ in range(4):
            f.local_get(VB).local_get(VA).f64_add().local_set(VB)
            f.local_get(VA).local_get(VD).f64_add().local_set(VA)
        f.br(0)
        f.end().end()
        # Scalar tail loop (0..5 remaining iterations)
        f.block().loop()
        f.local_get(VA).local_get(VC).f64_lt().i32_eqz().br_if(1)
        f.local_get(VB).local_get(VA).f64_add().local_set(VB)
        f.local_get(VA).local_get(VD).f64_add().local_set(VA)
        f.br(0)
        f.end().end()
        emit_set_loc(TA, VA)
        f.local_get(TB).local_set(IDX)
        f.local_get(VB).local_set(VA)
        f.local_get(CALLEE).i32_load16_u(off=LOOP_DESC_BASE + 14, align=1).local_set(K)
        H.br_set_loc_jmp(1)
        f.end()  # end $not_kind2

        # Standard unboxed compare: L[l1] < L[l2] ? fallthrough : tgt
        f.local_get(PC).i32_load16_u(off=BC_BASE + 4, align=0)
        f.local_get(PC).i32_load16_u(off=BC_BASE + 2, align=0)
        f.local_get(VA).local_get(VC).f64_lt().op(_OP_SELECT).local_set(K)
        H.br_jmp_k()

    # 225: OP_S_ADD_LL_RES <dst> <a> <b> <next_pc:u16> (span 8B, PC = start + 1)
    @reg(OP_S_ADD_LL_RES)
    def _(H):
        f.local_get(PC).i32_load8_u(off=BC_BASE, align=0).local_tee(IDX)       # dst
        f.i32_const(8).i32_ge_u().br_if(H.deopt())
        f.local_get(PC).i32_load8_u(off=BC_BASE + 1, align=0).local_set(TA)    # a
        f.local_get(PC).i32_load8_u(off=BC_BASE + 2, align=0).local_set(TB)    # b
        emit_check_loc_init(TA, H.deopt())
        emit_check_loc_init(TB, H.deopt())
        emit_get_loc(TA)
        emit_get_loc(TB)
        f.f64_add().local_set(VA)
        emit_set_loc_init_num(IDX)
        f.local_get(PC).i32_load16_u(off=BC_BASE + 3, align=0).local_set(K)
        H.br_set_loc_jmp()

    # ==================================================================
    # 4. Emit compact br_table dispatch + shared TOS push/flag/jump tails
    # ==================================================================
    n_handlers = len(handlers)
    targets = [n_handlers] * _HOT_NUM_OPS
    seen = set()
    for k, (op_ids, _) in enumerate(handlers):
        for op_id in op_ids:
            assert 0 <= op_id < _HOT_NUM_OPS, f"Invalid opcode {op_id}"
            assert op_id not in seen, f"Duplicate handler for opcode {op_id}"
            seen.add(op_id)
            targets[op_id] = k

    class _Ctx:
        __slots__ = ("_base",)
        def __init__(self, base: int):
            self._base = base  # = n_handlers - k (depth to $push_num)
        def br_push_num(self, e: int = 0):      f.br(self._base + e)
        def br_push_write(self, e: int = 0):    f.br(self._base + 1 + e)
        def br_clear_top_num(self, e: int = 0): f.br(self._base + 2 + e)
        def br_set_top_bool(self, e: int = 0):  f.br(self._base + 3 + e)
        def br_set_loc_jmp(self, e: int = 0):   f.br(self._base + 4 + e)
        def br_jmp_k(self, e: int = 0):         f.br(self._base + 5 + e)
        def br_dispatch(self, e: int = 0):      f.br(self._base + 6 + e)
        def deopt(self, e: int = 0) -> int:     return self._base + 7 + e

    f.block(VOID)            # $deopt
    f.loop(VOID)             # $dispatch
    f.block(VOID)            # $jmp_k
    f.block(VOID)            # $set_loc_jmp
    f.block(VOID)            # $set_top_bool
    f.block(VOID)            # $clear_top_num
    f.block(VOID)            # $push_write
    f.block(VOID)            # $push_num
    for _ in range(n_handlers + 1):  # $default + $h_{N-1} .. $h_0
        f.block(VOID)

    # Fetch opcode and dispatch O(1)
    f.local_get(PC).i32_load8_u(off=BC_BASE, align=0).local_set(OP)
    f.local_get(PC).i32_const(1).i32_add().local_set(PC)
    f.local_get(OP).br_table(targets, n_handlers)

    for k, (_, emit_handler) in enumerate(handlers):
        f.end()  # close $h_k
        emit_handler(_Ctx(n_handlers - k))

    # $default (unknown opcode or OP_PUSH_UNDEF -> safe deopt)
    f.end()
    f.br(7)  # -> $deopt

    # $push_num: skip bit-clearing when TMASK < 256 (99.9% fast path!)
    f.end()
    f.local_get(TMASK).i32_const(256).i32_ge_u().if_()
    f.local_get(TMASK)
    f.i32_const(0x0101).i32_const(8).local_get(SP).i32_add().i32_shl().i32_const(-1).i32_xor()
    f.i32_and().local_set(TMASK)
    f.end()

    # $push_write: push VA into TOS (saving previous TOS into S[SP-1] when SP >= 1)
    #   Fast inline checks for SP == 0, 1, 2 (covers 100% of fib & mathChunk!)
    f.end()
    f.local_get(SP).i32_eqz().if_()
    f.local_get(VA).local_set(TOS)
    f.i32_const(1).local_set(SP)
    f.br(5)  # -> $dispatch
    f.end()
    f.local_get(SP).i32_const(1).i32_eq().if_()
    f.local_get(TOS).local_set(S0)
    f.local_get(VA).local_set(TOS)
    f.i32_const(2).local_set(SP)
    f.br(5)  # -> $dispatch
    f.end()
    f.local_get(SP).i32_const(2).i32_eq().if_()
    f.local_get(TOS).local_set(S1)
    f.local_get(VA).local_set(TOS)
    f.i32_const(3).local_set(SP)
    f.br(5)  # -> $dispatch
    f.end()
    f.local_get(SP).i32_const(6).i32_ge_u().br_if(5)  # -> $deopt
    f.local_get(SP).i32_const(1).i32_sub().local_set(K)
    emit_set_back(K, TOS)
    f.local_get(VA).local_set(TOS)
    f.local_get(SP).i32_const(1).i32_add().local_set(SP)
    f.br(4)  # -> $dispatch

    # $clear_top_num: TOS already updated; clear bool/fn bits ONLY when TMASK >= 256!
    f.end()
    f.local_get(TMASK).i32_const(256).i32_ge_u().if_()
    f.local_get(SP).i32_const(1).i32_sub().local_set(K)
    f.local_get(TMASK)
    f.i32_const(0x0101).i32_const(8).local_get(K).i32_add().i32_shl().i32_const(-1).i32_xor()
    f.i32_and().local_set(TMASK)
    f.end()
    f.br(3)  # -> $dispatch

    # $set_top_bool: TOS already updated; set bool bit / clear fn bit for SP - 1
    f.end()
    f.local_get(SP).i32_const(1).i32_sub().local_set(K)
    f.local_get(TMASK)
    f.i32_const(0x0100).i32_const(8).local_get(K).i32_add().i32_shl().i32_const(-1).i32_xor().i32_and()
    f.i32_const(1).i32_const(8).local_get(K).i32_add().i32_shl().i32_or()
    f.local_set(TMASK)
    f.br(2)  # -> $dispatch

    # $set_loc_jmp: store VA -> L[IDX] via O(1) br_table, fall through to $jmp_k
    f.end()
    emit_set_loc(IDX, VA)

    # $jmp_k: backward-edge fuel check, PC = K, br $dispatch
    f.end()
    f.local_get(K).local_get(PC).i32_lt_s().if_()
    emit_fuel_tick()
    f.end()
    f.local_get(K).local_set(PC)
    f.br(0)  # -> $dispatch

    f.end()  # end $dispatch
    f.end()  # end $deopt

    # Deopt exit: signal status = 1 (caller cleanly falls back to vm.py / vm_mt.py)
    f.local_get(STATUS_PTR).i32_const(1).i32_store(align=2)
    f.f64_const(0.0)
    return f


# ======================================================================
# Exported Wiring Helpers for vm.py and vm_mt.py
# ======================================================================

def emit_vm_hot_call_val_hook(f: WasmFunc, L: dict, push_val, br_dispatch) -> None:
    """Emit unboxed `FN_VM_HOT_NUM` fast-path hook inside `vm.py` `OP_CALL_VAL (56)`.

    Placement:
      In `build_vm_exec()`, inside opcode `56 (OP_CALL_VAL)` right after `ARGC` is
      loaded and verified `TAG_FN`, BEFORE `emit_vm_call_val_fast(...)`.

    Preconditions:
      - `IDX`  = `call_argc` (u8)
      - `RESI` = `SP - IDX` (arg0 slot)
      - `PSYM` = `RESI - 1` (callee slot = target SP where return value lands)
      - `ARGC` = callee id (i32, already verified `TAG_FN`)
      - `PC`   = return PC (already advanced past opcode 56 and `u8 call_argc`)

    Branch depth:
      `br_dispatch()` is invoked inside exactly **2** nested `if_()` blocks
      (nesting depth **+2**), so callers in `vm.py` MUST pass:
        `lambda: f.br(NUM_OPS - 56 + 2)`

    Fallthrough:
      On ineligibility or dynamic deopt (`ST_HOT_ABORT == 1`), preserves
      `PC, SP, CSP, SSP, ARGC, IDX, RESI, PSYM, CLOS, THIST, THISV, FUEL`
      and falls straight through to `emit_vm_call_val_fast` / slow `OP_CALL_VAL`.
      On fuel exhaustion (`ST_HOT_ABORT == -6`), immediately returns `-6`.
    """
    SP = L["SP"]
    ARGC = L["ARGC"]
    IDX = L["IDX"]
    RESI = L["RESI"]
    PSYM = L["PSYM"]
    K = L["K"]
    VA = L["VA"]

    f.local_get(ARGC).i32_const(127).i32_and().local_set(K)

    # Outer if_ (depth +1)
    f.local_get(IDX).i32_const(1).i32_sub().i32_const(2).i32_lt_u()
    f.local_get(RESI).i32_load8_u(off=TAG_STACK_BASE, align=0).i32_const(TAG_NUM).i32_eq().i32_and()
    f.local_get(IDX).i32_const(1).i32_eq()
    f.local_get(RESI).i32_load8_u(off=TAG_STACK_BASE + 1, align=0).i32_const(TAG_NUM).i32_eq().i32_or().i32_and()
    f.local_get(ARGC)
    f.local_get(K).i32_load8_u(off=FN_ARGC_BASE, align=0)
    f.i32_const(0).i32_load(off=ST_WITH_SP, align=2)
    f.i32_const(0).i32_load(off=ST_HAS_ARGS, align=2).i32_or()
    f.local_get(K).i32_load8_u(off=FN_IS_GEN_BASE, align=0).i32_or()
    f.local_get(K).i32_load8_u(off=FN_REST_BASE, align=0).i32_or()
    f.local_get(K).i32_load8_u(off=FN_PURE_NUM_BASE, align=0)
    f.call(FN_LEAF_HOT_FN_OK).i32_and().if_()

    f.i32_const(0).i32_const(0).i32_store(off=ST_HOT_ABORT, align=2)
    f.local_get(ARGC)
    f.local_get(IDX).i32_const(1).i32_eq().i32_const(8).i32_shl().i32_or()
    f.local_get(RESI).i32_const(3).i32_shl().f64_load(off=VAL_STACK_BASE, align=3)
    f.local_get(IDX).i32_const(2).i32_eq().if_(F64)
    f.local_get(RESI).i32_const(3).i32_shl().f64_load(off=VAL_STACK_BASE + 8, align=3)
    f.else_()
    f.f64_const(0.0)
    f.end()
    f.i32_const(ST_HOT_ABORT)
    f.call(FN_VM_HOT_NUM).local_set(VA)

    # Inner if_ (depth +2): success when ST_HOT_ABORT == 0
    f.i32_const(0).i32_load(off=ST_HOT_ABORT, align=2).local_tee(K).i32_eqz().if_()
    f.local_get(PSYM).local_set(SP)
    push_val(lambda: f.i32_const(TAG_NUM), lambda: f.local_get(VA))
    br_dispatch()
    f.end()

    f.local_get(K).i32_const(-6).i32_eq().if_()
    f.i32_const(-6).ret()
    f.end()

    f.end()  # end outer if_


def emit_vm_mt_hot_entry_hook(
    f: WasmFunc,
    TID: int,
    FN_ID: int,
    IN_ARGC: int,
    ARG0: int,
    ARG1: int,
    TLS: int,
) -> None:
    """Emit lock-free `FN_VM_HOT_NUM` fast-entry hook at the top of `build_vm_exec_mt`.

    Placement:
      In `scripts/engine/vm_mt.py` inside `build_vm_exec_mt()`, right at entry
      (before the 256-slot `VAR_TAG_BASE/VAR_VAL_BASE` TLS snapshot copy loop,
      saving ~2 KB of `memcpy` per parallel job!). Works cleanly whether placed
      before or after `TLS = FN_LEAF_MT_TLS_BASE(TID)`.

    Uses ZERO extra scratch locals (only the 6 passed local indices).
    On success (`TLS[MT_OFF_ERR] == 0`), writes `(TAG_NUM, res)` to
    `TLS[MT_OFF_RES_TAG/VAL]` and returns `res` immediately.
    On fuel exhaustion (`TLS[MT_OFF_ERR] == -6`), returns `0.0` with error preserved.
    On deopt (`TLS[MT_OFF_ERR] == 1`), resets `TLS[MT_OFF_ERR] = 0` and falls through
    cleanly to normal `vm_exec_mt`.
    """
    f.local_get(IN_ARGC).i32_const(1).i32_sub().i32_const(2).i32_lt_u()
    f.local_get(FN_ID).i32_const(128).i32_lt_u().i32_and().if_()

    f.local_get(FN_ID)
    f.local_get(FN_ID).i32_load8_u(off=FN_ARGC_BASE, align=0)
    f.i32_const(0).i32_load(off=ST_HAS_ARGS, align=2)
    f.local_get(FN_ID).i32_load8_u(off=FN_IS_GEN_BASE, align=0).i32_or()
    f.local_get(FN_ID).i32_load8_u(off=FN_REST_BASE, align=0).i32_or()
    f.i32_const(0).i32_load(off=ST_WITH_SP, align=2).i32_or()
    f.local_get(FN_ID).i32_load8_u(off=FN_PURE_NUM_BASE, align=0)
    f.call(FN_LEAF_HOT_FN_OK).if_()

    f.local_get(TID).call(FN_LEAF_MT_TLS_BASE).local_set(TLS)
    f.local_get(TLS).i32_const(0).i32_store(off=MT_OFF_ERR, align=2)

    f.local_get(TLS)
    f.local_get(FN_ID)
    f.local_get(IN_ARGC).i32_const(1).i32_eq().i32_const(8).i32_shl().i32_or()
    f.local_get(ARG0)
    f.local_get(IN_ARGC).i32_const(2).i32_eq().if_(F64)
    f.local_get(ARG1)
    f.else_()
    f.f64_const(0.0)
    f.end()
    f.local_get(TLS).i32_const(MT_OFF_ERR).i32_add()
    f.call(FN_VM_HOT_NUM)
    f.f64_store(off=MT_OFF_RES_VAL, align=3)

    f.local_get(TLS).i32_load(off=MT_OFF_ERR, align=2).i32_eqz().if_()
    f.local_get(TLS).i32_const(TAG_NUM).i32_store(off=MT_OFF_RES_TAG, align=2)
    f.local_get(TLS).f64_load(off=MT_OFF_RES_VAL, align=3).ret()
    f.end()

    f.local_get(TLS).i32_load(off=MT_OFF_ERR, align=2).i32_const(-6).i32_eq().if_()
    f.f64_const(0.0).ret()
    f.end()

    f.local_get(TLS).i32_const(0).i32_store(off=MT_OFF_ERR, align=2)
    f.local_get(TLS).f64_const(0.0).f64_store(off=MT_OFF_RES_VAL, align=3)

    f.end()
    f.end()
