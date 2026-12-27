"""Register-Promoted Counted-Loop Executor (`FN_VM_RUN_FAST_LOOP = 243`).

Accelerates general counted numeric `for` loops (`1M for-loop`, `10M local loop`,
`100k arr loop`, `100k obj loop`, and local `for` loops inside JS functions and
`vm_exec_mt` `Parallel.for` workers) by hoisting induction variables, accumulators,
array pointers, and non-accessor object property values into WebAssembly hardware
`f64` locals (XMM/NEON registers) with ZERO `br_table` dispatches and exact
left-to-right IEEE-754 arithmetic semantics.

Soundness & Thread-Safety Guarantees:
  - Every loop entry validates all runtime invariants through Z3-proved leaves
    (`FN_LEAF_LOOP_CAN_FAST = 239`, `FN_LEAF_ARR_IDX_SAFE = 240`) and returns `0`
    with ZERO state mutated if any guard fails, letting the caller fall back
    cleanly to standard bytecode (including deopt, getters, Proxies, strings,
    `with` scopes, sparse/non-numeric arrays, NaN/Inf/stalling bounds, aliasing,
    and fuel exhaustion).
  - Exact IEEE-754 left-to-right evaluation order is preserved bit-for-bit across
    every 4x-unrolled body and scalar tail. Using `VLIM4 = VLIM - VSTEP * 8.0`
    under `max(|VI|, |VLIM|) < VSTEP * 2^50` mathematically proves `ulp(x) <=
    0.25 * VSTEP`, guaranteeing zero precision stalling and proving all 4 unrolled
    iterations satisfy `VI_k < VLIM` for every IEEE-754 `f64` (including fractional
    steps like `0.1` and subnormals).
  - Kind 2 (`LOC_ACC_I`) reads/writes ONLY `(VAL_BASE, TAG_BASE)` (plus read-only
    `LOOP_DESC_BASE`, `CONST_BASE`, and `ST_WITH_SP`) and NEVER writes `RES_TAG`,
    `RES_VAL`, `VAR_VAL_BASE`, or any other global memory, making it 100% safe for
    concurrent execution across all `vm_exec_mt` / `Parallel.for` worker threads.

Loop Descriptor Layout (`LOOP_DESC_BASE = 0x1EB20`, 32 x 32 B, slot `1..31` at
`DESC = LOOP_DESC_BASE + (slot << 5)`):
  +0  (u8)  kind:
        1 = VAR_ACC_I        : `for (; i < lim; i += step) { acc = acc OP (v_lim ? CONST[c_aux] : i); }`
        2 = LOC_ACC_I        : `for (; l_i < l_lim; l_i += step) { l_acc = l_acc OP l_i; }`
        3 = VAR_ARR_ACC      : `for (; i < lim; i += 1) { acc = acc + arr[c_aux!=0xFFFF ? i%mod : i]; }`
        4 = VAR_OBJ_PROP_ACC : `for (; i < lim; i += step) { acc = acc + obj.sym1 [+ obj.sym2]; }`
  +1  (u8)  op          (`OP_ADD=9`, `OP_SUB=10`, `OP_MUL=11`)
  +2  (u8)  v_i         (induction var/local slot)
  +3  (u8)  v_acc       (accumulator var/local slot)
  +4  (u8)  v_lim       (limit local slot for Kind 2; 0=`i` or 1=`CONST[c_aux]` in Kind 1)
  +5  (u8)  v_container (arr var for Kind 3; obj var for Kind 4)
  +6  (u8)  sym1        (prop1 sym_id for Kind 4)
  +7  (u8)  sym2        (prop2 sym_id for Kind 4, or 0xFF if single prop)
  +8  (u16) c_lim       (CONST index for limit in Kinds 1, 3, 4)
  +10 (u16) c_step      (CONST index for step in Kinds 1..4)
  +12 (u16) c_aux       (CONST index for `% mod` in Kind 3 or `0xFFFF` for `arr[i]`;
                         CONST index for rhs const in Kind 1 when `v_lim == 1`)
  +14 (u16) exit_pc
  +16 (u16) body_pc
  +18 (u16) step_pc

Wiring Instructions:
  1. `scripts/build-wasm.py`:
       from engine.vm_hot_loops import build_vm_run_fast_loop
       # Register at function index FN_VM_RUN_FAST_LOOP = 243 with type index 3
       # ([I32, I32, I32] -> [I32]):
       ("vm_run_fast_loop", build_vm_run_fast_loop(), 3),
  2. `scripts/engine/vm_superops.py`:
       from .vm_hot_loops import emit_vm_try_fast_var_loop, emit_vm_try_fast_loc_loop
       # Top of OP_S_LT_VN_JF (212), right after `f.end()` (exact nesting depth +1):
       emit_vm_try_fast_var_loop(f, L, lambda: f.br(num_ops - OP_S_LT_VN_JF + 1))
       # Top of OP_S_LT_LL_JF (223), right after `f.end()` (exact nesting depth +1):
       emit_vm_try_fast_loc_loop(f, L, lambda: f.br(num_ops - OP_S_LT_LL_JF + 1))
  3. `scripts/engine/vm_mt.py`:
       from .vm_hot_loops import emit_vm_mt_try_fast_loc_loop
       # Top of OP_S_LT_LL_JF (223) handler (exact nesting depth +1):
       emit_vm_mt_try_fast_loc_loop(f, PC, BP, TLS, K, lambda: br_dispatch(1))
"""

from .wasm_emit import WasmFunc, I32, F64
from .layout import (
    ARR_ETAG_BASE,
    ARR_EVAL_BASE,
    ARR_LEN_BASE,
    ARR_OFF_BASE,
    BC_BASE,
    CONST_BASE,
    FN_LEAF_ARR_IDX_SAFE,
    FN_LEAF_LOOP_CAN_FAST,
    FN_LEAF_PROTO_LOOKUP,
    FN_VM_RUN_FAST_LOOP,
    LOOP_DESC_BASE,
    MT_OFF_RES_TAG,
    MT_OFF_RES_VAL,
    MT_OFF_TAG_STK,
    MT_OFF_VAL_STK,
    OBJ_PTAG_BASE,
    OBJ_PVAL_BASE,
    OP_ADD,
    OP_MUL,
    OP_SUB,
    RES_TAG,
    RES_VAL,
    ST_WITH_SP,
    TAG_ARR,
    TAG_NUM,
    TAG_OBJ,
    TAG_STACK_BASE,
    VAL_STACK_BASE,
    VAR_TAG_BASE,
    VAR_VAL_BASE,
)

# Loop descriptor kinds
LOOP_KIND_VAR_ACC_I        = 1
LOOP_KIND_LOC_ACC_I        = 2
LOOP_KIND_VAR_ARR_ACC      = 3
LOOP_KIND_VAR_OBJ_PROP_ACC = 4

# Conservative trip-count ceiling (< 50_000_000 VM fuel) so infinite / huge loops
# always fall back to standard bytecode and trigger fuel exhaustion cleanly.
_MAX_FAST_TRIPS = 45_000_000.0
# 2^50: guarantees ulp(x) <= 0.25 * VSTEP for all x in [VI, VLIM] (even subnormals).
_STEP_SAFE_MAG_SCALE = 1125899906842624.0
_CONST_MAX = 1024
_ARR_MAX_IDS = 1024
_ARR_MAX_ELEMS = 8192
_OBJ_MAX_IDS = 512
_OBJ_MAX_SLOTS = 8192


def build_vm_run_fast_loop() -> WasmFunc:
    """vm_run_fast_loop(slot: i32, val_base: i32, tag_base: i32) -> i32.

    Type signature: ([I32, I32, I32], [I32]) (type index 3).
    Returns 1 if the counted loop executed to completion (with all updated
    variables/locals written back), or 0 if any safety guard failed (leaving
    all state untouched so the caller falls back to standard bytecode).
    """
    # Params:
    #   0 = SLOT      (loop descriptor index 1..31)
    #   1 = VAL_BASE  (0 for Kinds 1/3/4; VAL_STACK_BASE+(BP<<3) or TLS+MT_OFF_VAL_STK+(BP<<3) for Kind 2)
    #   2 = TAG_BASE  (0 for Kinds 1/3/4; TAG_STACK_BASE+BP or TLS+MT_OFF_TAG_STK+BP for Kind 2)
    # I32 locals (11):
    #   3 = DESC, 4 = KIND, 5 = OP, 6 = VI_SLOT, 7 = VACC_SLOT,
    #   8 = AUX_U8, 9 = TMP0, 10 = TMP1, 11 = TMP2, 12 = TMP3, 13 = TMP4
    # F64 locals (7):
    #   14 = VI, 15 = VACC, 16 = VLIM, 17 = VSTEP, 18 = VLIM4, 19 = VP1, 20 = VP2
    f = WasmFunc([I32, I32, I32], [I32], [(11, I32), (7, F64)])
    SLOT, VAL_BASE, TAG_BASE = 0, 1, 2
    DESC, KIND, OP, VI_SLOT, VACC_SLOT, AUX_U8, TMP0, TMP1, TMP2, TMP3, TMP4 = range(3, 14)
    VI, VACC, VLIM, VSTEP, VLIM4, VP1, VP2 = range(14, 21)

    def emit_f64_loop_range_ok() -> None:
        """Push i32 (0 or 1): proves finite positive step, >=1 iter, <=45M trips, zero stalling."""
        f.local_get(VSTEP).f64_const(0.0).f64_gt()
        f.local_get(VSTEP).local_get(VSTEP).f64_sub().f64_const(0.0).f64_eq().i32_and()
        f.local_get(VLIM).local_get(VLIM).f64_sub().f64_const(0.0).f64_eq().i32_and()
        f.local_get(VI).local_get(VI).f64_sub().f64_const(0.0).f64_eq().i32_and()
        f.local_get(VI).local_get(VLIM).f64_lt().i32_and()
        f.local_get(VLIM).local_get(VI).f64_sub()
        f.local_get(VSTEP).f64_const(_MAX_FAST_TRIPS).f64_mul().f64_le().i32_and()
        f.local_get(VI).f64_abs().local_get(VLIM).f64_abs().f64_max()
        f.local_get(VSTEP).f64_const(_STEP_SAFE_MAG_SCALE).f64_mul().f64_lt().i32_and()

    def emit_acc_i_inner_loop(op_emit) -> None:
        """Exact left-to-right 4x-unrolled + scalar-tail loop for `VACC = VACC OP VI; VI += VSTEP`."""
        # 4x unrolled fast loop (bottom-tested: 1 branch per 4 iterations)
        f.local_get(VI).local_get(VLIM4).f64_lt().if_()
        f.loop()
        f.local_get(VACC)
        # Iter 0: VACC OP VI_0
        f.local_get(VI)
        op_emit()
        # Iter 1: (..) OP (VI_1 = VI_0 + VSTEP)
        f.local_get(VI).local_get(VSTEP).f64_add().local_tee(VI)
        op_emit()
        # Iter 2: (..) OP (VI_2 = VI_1 + VSTEP)
        f.local_get(VI).local_get(VSTEP).f64_add().local_tee(VI)
        op_emit()
        # Iter 3: (..) OP (VI_3 = VI_2 + VSTEP)
        f.local_get(VI).local_get(VSTEP).f64_add().local_tee(VI)
        op_emit()
        f.local_set(VACC)
        # VI_4 = VI_3 + VSTEP
        f.local_get(VI).local_get(VSTEP).f64_add().local_tee(VI)
        f.local_get(VLIM4).f64_lt().br_if(0)
        f.end()
        f.end()
        # Exact 1-by-1 tail loop for remaining iterations while VI < VLIM
        f.local_get(VI).local_get(VLIM).f64_lt().if_()
        f.loop()
        f.local_get(VACC).local_get(VI)
        op_emit()
        f.local_set(VACC)
        f.local_get(VI).local_get(VSTEP).f64_add().local_tee(VI)
        f.local_get(VLIM).f64_lt().br_if(0)
        f.end()
        f.end()

    def emit_acc_const_inner_loop(op_emit) -> None:
        """Exact left-to-right 4x-unrolled + scalar-tail loop for `VACC = VACC OP VP1; VI += VSTEP`."""
        f.local_get(VI).local_get(VLIM4).f64_lt().if_()
        f.loop()
        f.local_get(VACC)
        for _ in range(4):
            f.local_get(VP1)
            op_emit()
        f.local_set(VACC)
        f.local_get(VI)
        for _ in range(4):
            f.local_get(VSTEP).f64_add()
        f.local_tee(VI)
        f.local_get(VLIM4).f64_lt().br_if(0)
        f.end()
        f.end()
        f.local_get(VI).local_get(VLIM).f64_lt().if_()
        f.loop()
        f.local_get(VACC).local_get(VP1)
        op_emit()
        f.local_set(VACC)
        f.local_get(VI).local_get(VSTEP).f64_add().local_tee(VI)
        f.local_get(VLIM).f64_lt().br_if(0)
        f.end()
        f.end()

    def emit_dispatch_op_acc_i() -> None:
        """Dispatch OP in {OP_ADD, OP_SUB, OP_MUL} for `acc = acc OP i` (else return 0)."""
        f.local_get(OP).i32_const(OP_ADD).i32_eq().if_()
        emit_acc_i_inner_loop(f.f64_add)
        f.else_()
        f.local_get(OP).i32_const(OP_SUB).i32_eq().if_()
        emit_acc_i_inner_loop(f.f64_sub)
        f.else_()
        f.local_get(OP).i32_const(OP_MUL).i32_eq().if_()
        emit_acc_i_inner_loop(f.f64_mul)
        f.else_()
        f.i32_const(0).ret()
        f.end().end().end()

    def emit_dispatch_op_acc_const() -> None:
        """Dispatch OP in {OP_ADD, OP_SUB, OP_MUL} for `acc = acc OP VP1` (else return 0)."""
        f.local_get(OP).i32_const(OP_ADD).i32_eq().if_()
        emit_acc_const_inner_loop(f.f64_add)
        f.else_()
        f.local_get(OP).i32_const(OP_SUB).i32_eq().if_()
        emit_acc_const_inner_loop(f.f64_sub)
        f.else_()
        f.local_get(OP).i32_const(OP_MUL).i32_eq().if_()
        emit_acc_const_inner_loop(f.f64_mul)
        f.else_()
        f.i32_const(0).ret()
        f.end().end().end()

    def emit_store_var_result_and_ret1() -> None:
        """Write back global VAR_VAL[v_i], VAR_VAL[v_acc], RES_TAG, RES_VAL and return 1."""
        f.local_get(VI_SLOT).i32_const(3).i32_shl().local_get(VI).f64_store(off=VAR_VAL_BASE, align=3)
        f.local_get(VACC_SLOT).i32_const(3).i32_shl().local_get(VACC).f64_store(off=VAR_VAL_BASE, align=3)
        f.i32_const(RES_TAG).i32_const(TAG_NUM).i32_store(align=2)
        f.i32_const(RES_VAL).local_get(VACC).f64_store(align=3)
        f.i32_const(1).ret()

    # ==================================================================
    # Prologue: validate slot in 1..31, decode descriptor header & step
    # ==================================================================
    f.local_get(SLOT).i32_const(1).i32_sub().i32_const(31).i32_ge_u().if_()
    f.i32_const(0).ret()
    f.end()

    f.local_get(SLOT).i32_const(5).i32_shl().i32_const(LOOP_DESC_BASE).i32_add().local_set(DESC)
    f.local_get(DESC).i32_load8_u(off=0, align=0).local_set(KIND)
    f.local_get(DESC).i32_load8_u(off=1, align=0).local_set(OP)
    f.local_get(DESC).i32_load8_u(off=2, align=0).local_set(VI_SLOT)
    f.local_get(DESC).i32_load8_u(off=3, align=0).local_set(VACC_SLOT)

    # Reject induction/accumulator slot aliasing (e.g. `i = i + i`)
    f.local_get(VI_SLOT).local_get(VACC_SLOT).i32_eq().if_()
    f.i32_const(0).ret()
    f.end()

    # Load VSTEP = CONST_BASE[u16[DESC + 10]] with bounds check
    f.local_get(DESC).i32_load16_u(off=10, align=1).local_tee(TMP1)
    f.i32_const(_CONST_MAX).i32_ge_u().if_()
    f.i32_const(0).ret()
    f.end()
    f.local_get(TMP1).i32_const(3).i32_shl().f64_load(off=CONST_BASE, align=3).local_set(VSTEP)

    # ==================================================================
    # Kind 1: VAR_ACC_I
    #   for (; i < lim; i += step) { acc = acc OP (v_lim ? CONST[c_aux] : i); }
    # ==================================================================
    f.local_get(KIND).i32_const(LOOP_KIND_VAR_ACC_I).i32_eq().if_()
    # Global var loops must only run from global var call site (VAL_BASE == 0, TAG_BASE == 0)
    f.local_get(VAL_BASE).local_get(TAG_BASE).i32_or().if_()
    f.i32_const(0).ret()
    f.end()

    # Validate c_lim < 1024 and load VLIM, VI, VACC
    f.local_get(DESC).i32_load16_u(off=8, align=1).local_tee(TMP0)
    f.i32_const(_CONST_MAX).i32_ge_u().if_()
    f.i32_const(0).ret()
    f.end()
    f.local_get(TMP0).i32_const(3).i32_shl().f64_load(off=CONST_BASE, align=3).local_set(VLIM)
    f.local_get(VI_SLOT).i32_const(3).i32_shl().f64_load(off=VAR_VAL_BASE, align=3).local_set(VI)
    f.local_get(VACC_SLOT).i32_const(3).i32_shl().f64_load(off=VAR_VAL_BASE, align=3).local_set(VACC)

    # Z3-proved guard: VAR_TAG[v_i] == TAG_NUM && VAR_TAG[v_acc] == TAG_NUM && cond_ok
    f.local_get(VI_SLOT).i32_load8_u(off=VAR_TAG_BASE, align=0)
    f.local_get(VACC_SLOT).i32_load8_u(off=VAR_TAG_BASE, align=0)
    f.i32_const(TAG_NUM)
    f.i32_const(ST_WITH_SP).i32_load(align=2).i32_eqz()
    emit_f64_loop_range_ok()
    f.i32_and()
    f.call(FN_LEAF_LOOP_CAN_FAST).i32_eqz().if_()
    f.i32_const(0).ret()
    f.end()

    # VLIM4 = VLIM - VSTEP * 8.0 (mathematically exact unroll threshold)
    f.local_get(VLIM).local_get(VSTEP).f64_const(8.0).f64_mul().f64_sub().local_set(VLIM4)

    # v_lim == 0 -> `acc = acc OP i`; v_lim == 1 -> `acc = acc OP CONST[c_aux]`
    f.local_get(DESC).i32_load8_u(off=4, align=0).local_tee(AUX_U8)
    f.i32_eqz().if_()
    emit_dispatch_op_acc_i()
    f.else_()
    f.local_get(AUX_U8).i32_const(1).i32_eq().if_()
    f.local_get(DESC).i32_load16_u(off=12, align=1).local_tee(TMP2)
    f.i32_const(_CONST_MAX).i32_ge_u().if_()
    f.i32_const(0).ret()
    f.end()
    f.local_get(TMP2).i32_const(3).i32_shl().f64_load(off=CONST_BASE, align=3).local_set(VP1)
    emit_dispatch_op_acc_const()
    f.else_()
    f.i32_const(0).ret()
    f.end()
    f.end()

    emit_store_var_result_and_ret1()
    f.end()  # end Kind 1

    # ==================================================================
    # Kind 2: LOC_ACC_I  (100% THREAD-SAFE — ZERO GLOBAL WRITES!)
    #   for (; l_i < l_lim; l_i += step) { l_acc = l_acc OP l_i; }
    # ==================================================================
    f.local_get(KIND).i32_const(LOOP_KIND_LOC_ACC_I).i32_eq().if_()
    # Require valid caller-supplied frame bases (VAL_BASE != 0 && TAG_BASE != 0)
    f.local_get(VAL_BASE).i32_eqz().local_get(TAG_BASE).i32_eqz().i32_or().if_()
    f.i32_const(0).ret()
    f.end()

    # Load v_lim local slot; reject accumulator aliasing with limit slot
    f.local_get(DESC).i32_load8_u(off=4, align=0).local_tee(AUX_U8)
    f.local_get(VACC_SLOT).i32_eq().if_()
    f.i32_const(0).ret()
    f.end()

    # Load VI, VACC, VLIM from caller's frame (VAL_STACK or thread-private TLS)
    f.local_get(VAL_BASE).local_get(VI_SLOT).i32_const(3).i32_shl().i32_add().f64_load(align=3).local_set(VI)
    f.local_get(VAL_BASE).local_get(VACC_SLOT).i32_const(3).i32_shl().i32_add().f64_load(align=3).local_set(VACC)
    f.local_get(VAL_BASE).local_get(AUX_U8).i32_const(3).i32_shl().i32_add().f64_load(align=3).local_set(VLIM)

    # Z3-proved guard: TAG[v_i]==NUM && TAG[v_acc]==NUM && TAG[v_lim]==NUM && cond_ok
    f.local_get(TAG_BASE).local_get(VI_SLOT).i32_add().i32_load8_u(align=0)
    f.local_get(TAG_BASE).local_get(VACC_SLOT).i32_add().i32_load8_u(align=0)
    f.local_get(TAG_BASE).local_get(AUX_U8).i32_add().i32_load8_u(align=0)
    f.i32_const(ST_WITH_SP).i32_load(align=2).i32_eqz()
    emit_f64_loop_range_ok()
    f.i32_and()
    f.call(FN_LEAF_LOOP_CAN_FAST).i32_eqz().if_()
    f.i32_const(0).ret()
    f.end()

    f.local_get(VLIM).local_get(VSTEP).f64_const(8.0).f64_mul().f64_sub().local_set(VLIM4)
    emit_dispatch_op_acc_i()

    # Write back ONLY to caller's frame VAL_BASE (NEVER touches RES_TAG/RES_VAL!)
    f.local_get(VAL_BASE).local_get(VI_SLOT).i32_const(3).i32_shl().i32_add()
    f.local_get(VI).f64_store(align=3)
    f.local_get(VAL_BASE).local_get(VACC_SLOT).i32_const(3).i32_shl().i32_add()
    f.local_get(VACC).f64_store(align=3)
    f.i32_const(1).ret()
    f.end()  # end Kind 2

    # ==================================================================
    # Kind 3: VAR_ARR_ACC
    #   3a (c_aux != 0xFFFF): for (; i < lim; i += 1) { acc = acc + arr[i % mod]; }
    #   3b (c_aux == 0xFFFF): for (; i < lim; i += 1) { acc = acc + arr[i]; }
    # ==================================================================
    f.local_get(KIND).i32_const(LOOP_KIND_VAR_ARR_ACC).i32_eq().if_()
    f.local_get(VAL_BASE).local_get(TAG_BASE).i32_or()
    f.local_get(OP).i32_const(OP_ADD).i32_ne().i32_or().if_()
    f.i32_const(0).ret()
    f.end()

    f.local_get(DESC).i32_load8_u(off=5, align=0).local_set(AUX_U8)  # v_arr
    f.local_get(DESC).i32_load16_u(off=8, align=1).local_tee(TMP0)   # c_lim
    f.i32_const(_CONST_MAX).i32_ge_u().if_()
    f.i32_const(0).ret()
    f.end()
    f.local_get(TMP0).i32_const(3).i32_shl().f64_load(off=CONST_BASE, align=3).local_set(VLIM)
    f.local_get(VI_SLOT).i32_const(3).i32_shl().f64_load(off=VAR_VAL_BASE, align=3).local_set(VI)
    f.local_get(VACC_SLOT).i32_const(3).i32_shl().f64_load(off=VAR_VAL_BASE, align=3).local_set(VACC)

    # Z3-proved guard via FN_LEAF_LOOP_CAN_FAST
    f.local_get(VI_SLOT).i32_load8_u(off=VAR_TAG_BASE, align=0)
    f.local_get(VACC_SLOT).i32_load8_u(off=VAR_TAG_BASE, align=0)
    f.i32_const(TAG_NUM)
    # cond_ok: v_arr is TAG_ARR, no `with`, step == 1.0, integer VI in [0, 2147483640),
    #          finite VLIM < 2147483640, VI < VLIM, trips <= 45M
    f.local_get(AUX_U8).i32_load8_u(off=VAR_TAG_BASE, align=0).i32_const(TAG_ARR).i32_eq()
    f.i32_const(ST_WITH_SP).i32_load(align=2).i32_eqz().i32_and()
    f.local_get(VSTEP).f64_const(1.0).f64_eq().i32_and()
    f.local_get(VI).f64_const(0.0).f64_ge().i32_and()
    f.local_get(VI).local_get(VI).f64_trunc().f64_eq().i32_and()
    f.local_get(VI).f64_const(2147483640.0).f64_lt().i32_and()
    f.local_get(VLIM).local_get(VLIM).f64_sub().f64_const(0.0).f64_eq().i32_and()
    f.local_get(VLIM).f64_const(2147483640.0).f64_lt().i32_and()
    f.local_get(VI).local_get(VLIM).f64_lt().i32_and()
    f.local_get(VLIM).local_get(VI).f64_sub().f64_const(_MAX_FAST_TRIPS).f64_le().i32_and()
    f.call(FN_LEAF_LOOP_CAN_FAST).i32_eqz().if_()
    f.i32_const(0).ret()
    f.end()

    # Load ARR_ID, ARR_LEN, ARR_OFF with arena bounds validation
    f.local_get(AUX_U8).i32_const(3).i32_shl().f64_load(off=VAR_VAL_BASE, align=3)
    f.i32_trunc_f64_s().local_tee(TMP0)  # TMP0 = ARR_ID
    f.i32_const(_ARR_MAX_IDS).i32_ge_u().if_()
    f.i32_const(0).ret()
    f.end()
    f.local_get(TMP0).i32_const(2).i32_shl().i32_load(off=ARR_LEN_BASE, align=2).local_set(TMP1)  # TMP1 = ARR_LEN
    f.local_get(TMP0).i32_const(2).i32_shl().i32_load(off=ARR_OFF_BASE, align=2).local_tee(TMP2)  # TMP2 = ARR_OFF
    f.i32_const(_ARR_MAX_ELEMS).i32_ge_u().if_()
    f.i32_const(0).ret()
    f.end()

    # Exact integer bounds: I_CUR = i32(VI), I_LIM = i32(ceil(VLIM))
    f.local_get(VI).i32_trunc_f64_s().local_set(TMP0)             # TMP0 = I_CUR
    f.local_get(VLIM).f64_ceil().i32_trunc_f64_s().local_set(TMP4)  # TMP4 = I_LIM
    f.local_get(TMP4).local_get(TMP0).i32_le_s().if_()
    f.i32_const(0).ret()
    f.end()

    # Branch on c_aux != 0xFFFF (Subcase 3a: arr[i % mod]) vs 0xFFFF (Subcase 3b: arr[i])
    f.local_get(DESC).i32_load16_u(off=12, align=1).local_tee(TMP3)
    f.i32_const(0xFFFF).i32_ne().if_()
    # --- Subcase 3a: arr[i % mod] ---
    f.local_get(TMP3).i32_const(_CONST_MAX).i32_ge_u().if_()
    f.i32_const(0).ret()
    f.end()
    f.local_get(TMP3).i32_const(3).i32_shl().f64_load(off=CONST_BASE, align=3).local_set(VP1)  # VMOD
    # Verify VMOD is an integer in [1.0, 65536.0]
    f.local_get(VP1).f64_const(1.0).f64_ge()
    f.local_get(VP1).local_get(VP1).f64_trunc().f64_eq().i32_and()
    f.local_get(VP1).f64_const(65536.0).f64_le().i32_and().i32_eqz().if_()
    f.i32_const(0).ret()
    f.end()
    f.local_get(VP1).i32_trunc_f64_s().local_set(TMP3)  # TMP3 = MOD_I
    # Z3-proved bounds check: 0 <= MOD_I - 1 < ARR_LEN -> every idx in 0..MOD_I-1 is in-bounds
    f.local_get(TMP3).i32_const(1).i32_sub().local_get(TMP1).call(FN_LEAF_ARR_IDX_SAFE).i32_eqz().if_()
    f.i32_const(0).ret()
    f.end()
    # Verify backing arena slice ARR_OFF + MOD_I <= 8192
    f.local_get(TMP2).local_get(TMP3).i32_add().i32_const(_ARR_MAX_ELEMS).i32_gt_u().if_()
    f.i32_const(0).ret()
    f.end()
    # Pre-loop element tag check: every element k in 0..MOD_I-1 must be TAG_NUM
    f.i32_const(0).local_set(AUX_U8)
    f.block().loop()
    f.local_get(AUX_U8).local_get(TMP3).i32_ge_s().br_if(1)
    f.local_get(TMP2).local_get(AUX_U8).i32_add().i32_load8_u(off=ARR_ETAG_BASE, align=0)
    f.i32_const(TAG_NUM).i32_ne().if_()
    f.i32_const(0).ret()
    f.end()
    f.local_get(AUX_U8).i32_const(1).i32_add().local_set(AUX_U8)
    f.br(0)
    f.end().end()
    # Setup tight loop registers:
    #   TMP0=I_CUR, TMP1=BASE_PTR, TMP2=IDX, TMP3=MOD_I, TMP4=I_LIM, AUX_U8=I_LIM4
    f.local_get(TMP2).i32_const(3).i32_shl().i32_const(ARR_EVAL_BASE).i32_add().local_set(TMP1)  # BASE_PTR
    f.local_get(TMP0).local_get(TMP3).i32_rem_s().local_set(TMP2)  # IDX = I_CUR % MOD_I
    f.local_get(TMP4).i32_const(3).i32_sub().local_set(AUX_U8)     # I_LIM4 = I_LIM - 3
    # 4x unrolled branchless-wrap loop
    f.local_get(TMP0).local_get(AUX_U8).i32_lt_s().if_()
    f.loop()
    f.local_get(VACC)
    for _ in range(4):
        f.local_get(TMP1).local_get(TMP2).i32_const(3).i32_shl().i32_add().f64_load(align=3).f64_add()
        # IDX = (IDX + 1 == MOD_I) ? 0 : (IDX + 1) via branchless WASM select (0x1B)
        f.i32_const(0)
        f.local_get(TMP2).i32_const(1).i32_add().local_tee(TMP2)
        f.local_get(TMP2).local_get(TMP3).i32_eq()
        f.op(0x1B)
        f.local_set(TMP2)
    f.local_set(VACC)
    f.local_get(TMP0).i32_const(4).i32_add().local_tee(TMP0)
    f.local_get(AUX_U8).i32_lt_s().br_if(0)
    f.end()
    f.end()
    # Scalar tail (0..3 iterations)
    f.local_get(TMP0).local_get(TMP4).i32_lt_s().if_()
    f.loop()
    f.local_get(VACC)
    f.local_get(TMP1).local_get(TMP2).i32_const(3).i32_shl().i32_add().f64_load(align=3).f64_add()
    f.local_set(VACC)
    f.i32_const(0)
    f.local_get(TMP2).i32_const(1).i32_add().local_tee(TMP2)
    f.local_get(TMP2).local_get(TMP3).i32_eq()
    f.op(0x1B)
    f.local_set(TMP2)
    f.local_get(TMP0).i32_const(1).i32_add().local_tee(TMP0)
    f.local_get(TMP4).i32_lt_s().br_if(0)
    f.end()
    f.end()
    f.local_get(TMP0).f64_convert_i32_s().local_set(VI)

    f.else_()
    # --- Subcase 3b: direct arr[i] ---
    # Z3-proved bounds check: 0 <= I_CUR <= I_LIM - 1 < ARR_LEN
    f.local_get(TMP4).i32_const(1).i32_sub().local_get(TMP1).call(FN_LEAF_ARR_IDX_SAFE).i32_eqz().if_()
    f.i32_const(0).ret()
    f.end()
    # Verify backing arena slice ARR_OFF + I_LIM <= 8192
    f.local_get(TMP2).local_get(TMP4).i32_add().i32_const(_ARR_MAX_ELEMS).i32_gt_u().if_()
    f.i32_const(0).ret()
    f.end()
    # Pre-loop element tag check: every element k in I_CUR..I_LIM-1 must be TAG_NUM
    f.local_get(TMP0).local_set(AUX_U8)
    f.block().loop()
    f.local_get(AUX_U8).local_get(TMP4).i32_ge_s().br_if(1)
    f.local_get(TMP2).local_get(AUX_U8).i32_add().i32_load8_u(off=ARR_ETAG_BASE, align=0)
    f.i32_const(TAG_NUM).i32_ne().if_()
    f.i32_const(0).ret()
    f.end()
    f.local_get(AUX_U8).i32_const(1).i32_add().local_set(AUX_U8)
    f.br(0)
    f.end().end()
    # Direct pointer-walking 4x-unrolled loop: TMP3 = PTR = ARR_EVAL_BASE + ((ARR_OFF + I_CUR) << 3)
    f.local_get(TMP2).local_get(TMP0).i32_add().i32_const(3).i32_shl().i32_const(ARR_EVAL_BASE).i32_add().local_set(TMP3)
    f.local_get(TMP4).i32_const(3).i32_sub().local_set(AUX_U8)  # I_LIM4 = I_LIM - 3
    f.local_get(TMP0).local_get(AUX_U8).i32_lt_s().if_()
    f.loop()
    f.local_get(VACC)
    f.local_get(TMP3).f64_load(off=0, align=3).f64_add()
    f.local_get(TMP3).f64_load(off=8, align=3).f64_add()
    f.local_get(TMP3).f64_load(off=16, align=3).f64_add()
    f.local_get(TMP3).f64_load(off=24, align=3).f64_add()
    f.local_set(VACC)
    f.local_get(TMP3).i32_const(32).i32_add().local_set(TMP3)
    f.local_get(TMP0).i32_const(4).i32_add().local_tee(TMP0)
    f.local_get(AUX_U8).i32_lt_s().br_if(0)
    f.end()
    f.end()
    # Scalar tail (0..3 iterations)
    f.local_get(TMP0).local_get(TMP4).i32_lt_s().if_()
    f.loop()
    f.local_get(VACC).local_get(TMP3).f64_load(off=0, align=3).f64_add().local_set(VACC)
    f.local_get(TMP3).i32_const(8).i32_add().local_set(TMP3)
    f.local_get(TMP0).i32_const(1).i32_add().local_tee(TMP0)
    f.local_get(TMP4).i32_lt_s().br_if(0)
    f.end()
    f.end()
    f.local_get(TMP0).f64_convert_i32_s().local_set(VI)
    f.end()  # end 3a/3b

    emit_store_var_result_and_ret1()
    f.end()  # end Kind 3

    # ==================================================================
    # Kind 4: VAR_OBJ_PROP_ACC
    #   for (; i < lim; i += step) { acc = acc + obj.sym1 [+ obj.sym2]; }
    # ==================================================================
    f.local_get(KIND).i32_const(LOOP_KIND_VAR_OBJ_PROP_ACC).i32_eq().if_()
    f.local_get(VAL_BASE).local_get(TAG_BASE).i32_or()
    f.local_get(OP).i32_const(OP_ADD).i32_ne().i32_or().if_()
    f.i32_const(0).ret()
    f.end()

    f.local_get(DESC).i32_load8_u(off=5, align=0).local_set(AUX_U8)  # v_obj
    f.local_get(DESC).i32_load16_u(off=8, align=1).local_tee(TMP0)   # c_lim
    f.i32_const(_CONST_MAX).i32_ge_u().if_()
    f.i32_const(0).ret()
    f.end()
    f.local_get(TMP0).i32_const(3).i32_shl().f64_load(off=CONST_BASE, align=3).local_set(VLIM)
    f.local_get(VI_SLOT).i32_const(3).i32_shl().f64_load(off=VAR_VAL_BASE, align=3).local_set(VI)
    f.local_get(VACC_SLOT).i32_const(3).i32_shl().f64_load(off=VAR_VAL_BASE, align=3).local_set(VACC)

    # Z3-proved guard: VAR_TAG[v_i]==NUM, VAR_TAG[v_acc]==NUM, VAR_TAG[v_obj]==OBJ, ST_WITH_SP==0, range ok
    f.local_get(VI_SLOT).i32_load8_u(off=VAR_TAG_BASE, align=0)
    f.local_get(VACC_SLOT).i32_load8_u(off=VAR_TAG_BASE, align=0)
    f.i32_const(TAG_NUM)
    f.local_get(AUX_U8).i32_load8_u(off=VAR_TAG_BASE, align=0).i32_const(TAG_OBJ).i32_eq()
    f.i32_const(ST_WITH_SP).i32_load(align=2).i32_eqz().i32_and()
    emit_f64_loop_range_ok()
    f.i32_and()
    f.call(FN_LEAF_LOOP_CAN_FAST).i32_eqz().if_()
    f.i32_const(0).ret()
    f.end()

    # Load OBJ_ID with arena bounds check
    f.local_get(AUX_U8).i32_const(3).i32_shl().f64_load(off=VAR_VAL_BASE, align=3)
    f.i32_trunc_f64_s().local_tee(TMP0)  # TMP0 = OBJ_ID
    f.i32_const(_OBJ_MAX_IDS).i32_ge_u().if_()
    f.i32_const(0).ret()
    f.end()

    f.local_get(DESC).i32_load8_u(off=6, align=0).local_set(TMP1)  # sym1
    f.local_get(DESC).i32_load8_u(off=7, align=0).local_set(TMP2)  # sym2 (or 0xFF)

    # Lookup sym1; unsigned >= 8192 rejects both -1 (missing) and OOB; TAG_NUM rejects getters (TAG_ACCESSOR)
    f.local_get(TMP0).local_get(TMP1).call(FN_LEAF_PROTO_LOOKUP).local_tee(TMP3)
    f.i32_const(_OBJ_MAX_SLOTS).i32_ge_u().if_()
    f.i32_const(0).ret()
    f.end()
    f.local_get(TMP3).i32_load8_u(off=OBJ_PTAG_BASE, align=0).i32_const(TAG_NUM).i32_ne().if_()
    f.i32_const(0).ret()
    f.end()
    f.local_get(TMP3).i32_const(3).i32_shl().f64_load(off=OBJ_PVAL_BASE, align=3).local_set(VP1)

    f.local_get(VLIM).local_get(VSTEP).f64_const(8.0).f64_mul().f64_sub().local_set(VLIM4)

    # Branch on sym2 != 0xFF (two props: (VACC + VP1) + VP2) vs sym2 == 0xFF (single prop: VACC + VP1)
    f.local_get(TMP2).i32_const(0xFF).i32_ne().if_()
    f.local_get(TMP0).local_get(TMP2).call(FN_LEAF_PROTO_LOOKUP).local_tee(TMP3)
    f.i32_const(_OBJ_MAX_SLOTS).i32_ge_u().if_()
    f.i32_const(0).ret()
    f.end()
    f.local_get(TMP3).i32_load8_u(off=OBJ_PTAG_BASE, align=0).i32_const(TAG_NUM).i32_ne().if_()
    f.i32_const(0).ret()
    f.end()
    f.local_get(TMP3).i32_const(3).i32_shl().f64_load(off=OBJ_PVAL_BASE, align=3).local_set(VP2)

    # 4x unrolled exact-order IEEE-754 loop: (VACC = (VACC + VP1) + VP2; VI += VSTEP;) x4
    f.local_get(VI).local_get(VLIM4).f64_lt().if_()
    f.loop()
    f.local_get(VACC)
    for _ in range(4):
        f.local_get(VP1).f64_add().local_get(VP2).f64_add()
    f.local_set(VACC)
    f.local_get(VI)
    for _ in range(4):
        f.local_get(VSTEP).f64_add()
    f.local_tee(VI)
    f.local_get(VLIM4).f64_lt().br_if(0)
    f.end()
    f.end()
    # Scalar tail
    f.local_get(VI).local_get(VLIM).f64_lt().if_()
    f.loop()
    f.local_get(VACC).local_get(VP1).f64_add().local_get(VP2).f64_add().local_set(VACC)
    f.local_get(VI).local_get(VSTEP).f64_add().local_tee(VI)
    f.local_get(VLIM).f64_lt().br_if(0)
    f.end()
    f.end()

    f.else_()
    # Single-property exact-order 4x-unrolled + scalar-tail loop: VACC = VACC + VP1; VI += VSTEP
    emit_acc_const_inner_loop(f.f64_add)
    f.end()

    emit_store_var_result_and_ret1()
    f.end()  # end Kind 4

    # Unknown descriptor kind -> clean fallback
    f.i32_const(0)
    return f


def emit_vm_try_fast_var_loop(f: WasmFunc, L: dict, br_dispatch) -> None:
    """Emit fast counted-loop hook at top of `OP_S_LT_VN_JF (212)` in `vm_superops.py`.

    Reads `slot = BC[PC + 7]` (byte 8 of the 9-byte instruction since dispatch
    already incremented `PC` by 1). If `slot != 0` and
    `FN_VM_RUN_FAST_LOOP(slot, 0, 0) != 0`, sets `PC = u16(BC[PC + 3..4])`
    (`exit_pc`) and invokes `br_dispatch()` at **exact nesting depth +1**.

    Callers in `vm_superops.py` must pass:
        `emit_vm_try_fast_var_loop(f, L, lambda: f.br(num_ops - OP_S_LT_VN_JF + 1))`
    """
    PC = L["PC"]
    K = L["K"]

    f.local_get(PC).i32_load8_u(off=BC_BASE + 7, align=0).local_tee(K)
    f.if_(I32)
    f.local_get(K).i32_const(0).i32_const(0).call(FN_VM_RUN_FAST_LOOP)
    f.else_()
    f.i32_const(0)
    f.end()
    f.if_()  # exact nesting depth +1
    f.local_get(PC).i32_load16_u(off=BC_BASE + 3, align=0).local_set(PC)
    br_dispatch()
    f.end()


def emit_vm_try_fast_loc_loop(f: WasmFunc, L: dict, br_dispatch) -> None:
    """Emit fast counted-loop hook at top of `OP_S_LT_LL_JF (223)` in `vm_superops.py`.

    Reads `slot = BC[PC + 6]` (byte 7 of the 8-byte instruction since dispatch
    already incremented `PC` by 1). If `slot != 0` and
    `FN_VM_RUN_FAST_LOOP(slot, VAL_STACK_BASE + (SSP << 3), TAG_STACK_BASE + SSP) != 0`,
    updates `(RES_TAG, RES_VAL)` with the final accumulator value (matching
    `OP_S_ADD_LL_RES`), sets `PC = u16(BC[PC + 2..3])` (`exit_pc`), and invokes
    `br_dispatch()` at **exact nesting depth +1**.

    Callers in `vm_superops.py` must pass:
        `emit_vm_try_fast_loc_loop(f, L, lambda: f.br(num_ops - OP_S_LT_LL_JF + 1))`
    """
    PC = L["PC"]
    SSP = L["SSP"]
    K = L["K"]

    f.local_get(PC).i32_load8_u(off=BC_BASE + 6, align=0).local_tee(K)
    f.if_(I32)
    f.local_get(K)
    f.local_get(SSP).i32_const(3).i32_shl().i32_const(VAL_STACK_BASE).i32_add()
    f.local_get(SSP).i32_const(TAG_STACK_BASE).i32_add()
    f.call(FN_VM_RUN_FAST_LOOP)
    f.else_()
    f.i32_const(0)
    f.end()
    f.if_()  # exact nesting depth +1
    # Keep single-threaded completion value (RES_TAG, RES_VAL) identical to OP_S_ADD_LL_RES
    f.i32_const(RES_TAG).i32_const(TAG_NUM).i32_store(align=2)
    f.i32_const(RES_VAL)
    f.local_get(SSP)
    f.local_get(K).i32_const(5).i32_shl().i32_load8_u(off=LOOP_DESC_BASE + 3, align=0)
    f.i32_add().i32_const(3).i32_shl().f64_load(off=VAL_STACK_BASE, align=3)
    f.f64_store(align=3)
    f.local_get(PC).i32_load16_u(off=BC_BASE + 2, align=0).local_set(PC)
    br_dispatch()
    f.end()


def emit_vm_mt_try_fast_loc_loop(
    f: WasmFunc, PC: int, BP: int, TLS: int, K: int, br_dispatch
) -> None:
    """Emit thread-safe fast counted-loop hook at top of `OP_S_LT_LL_JF (223)` in `vm_mt.py`.

    Reads `slot = BC[PC + 6]` (byte 7 of the 8-byte instruction). If `slot != 0` and
    `FN_VM_RUN_FAST_LOOP(slot, TLS + MT_OFF_VAL_STK + (BP << 3), TLS + MT_OFF_TAG_STK + BP) != 0`,
    updates ONLY thread-private `(TLS + MT_OFF_RES_TAG, TLS + MT_OFF_RES_VAL)`
    (NEVER writing global `RES_TAG`/`RES_VAL`), sets `PC = u16(BC[PC + 2..3])`
    (`exit_pc`), and invokes `br_dispatch()` at **exact nesting depth +1**.

    Callers in `vm_mt.py` must pass:
        `emit_vm_mt_try_fast_loc_loop(f, PC, BP, TLS, K, lambda: br_dispatch(1))`
    """
    f.local_get(PC).i32_load8_u(off=BC_BASE + 6, align=0).local_tee(K)
    f.if_(I32)
    f.local_get(K)
    f.local_get(TLS).local_get(BP).i32_const(3).i32_shl().i32_add()
    f.i32_const(MT_OFF_VAL_STK).i32_add()
    f.local_get(TLS).local_get(BP).i32_add()
    if MT_OFF_TAG_STK != 0:
        f.i32_const(MT_OFF_TAG_STK).i32_add()
    f.call(FN_VM_RUN_FAST_LOOP)
    f.else_()
    f.i32_const(0)
    f.end()
    f.if_()  # exact nesting depth +1
    # Update ONLY per-thread TLS result (100% thread-safe; zero global writes)
    f.local_get(TLS).i32_const(TAG_NUM).i32_store(off=MT_OFF_RES_TAG, align=2)
    f.local_get(TLS)
    f.local_get(TLS)
    f.local_get(BP)
    f.local_get(K).i32_const(5).i32_shl().i32_load8_u(off=LOOP_DESC_BASE + 3, align=0)
    f.i32_add().i32_const(3).i32_shl().i32_add()
    f.f64_load(off=MT_OFF_VAL_STK, align=3)
    f.f64_store(off=MT_OFF_RES_VAL, align=3)
    f.local_get(PC).i32_load16_u(off=BC_BASE + 2, align=0).local_set(PC)
    br_dispatch()
    f.end()
