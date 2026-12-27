"""ES6 Proper Tail Call Optimization (TCO) VM handler (`OP_TAIL_CALL = 233`).

Exports:
  - `emit_vm_tail_call(f: WasmFunc, L: dict, read_u8, num_ops: int) -> None`

Encoding of `OP_TAIL_CALL <u8 raw>` (2 bytes total, same width as `OP_CALL_VAL`):
  - bits 0..4 (`raw & 31`): `call_argc` (0..31 arguments)
  - bits 5..7 (`raw >> 5`): `fin_pop` (0..7 enclosing `finally` blocks within the
    current function being exited by this tail call, so `ST_PEND_SP` is popped
    without touching any outer call frame's pending completions)

Execution:
  1. **True O(1) Tail-Call Reuse Path** (when all preconditions hold):
       - `CSP > 0` (and `CSP - 1 < 64`)
       - Callee is `TAG_FN`, not bound (`< 256`), unwrapped `fn_id < 128`,
         not a generator (`FN_IS_GEN_BASE[fn_id] == 0`), and has no rest param
         (`FN_REST_BASE[fn_id] == 0`)
       - No active `with` scope (`ST_WITH_SP == 0`)
       - No active `try` handler for current `CSP` (`ESP == 0 || EXC_CSP_BASE[ESP-1] < CSP`)
       - No active un-entered `finally` handler for current `CSP`
         (`ST_FIN_SP == 0 || FIN_CSP_BASE[ST_FIN_SP-1] < CSP`)
       - If current frame `CSP - 1` is a slow frame (`CALL_FAST_BASE[CSP-1] == 0`):
         `CALL_IS_NEW == 0`, `GEN_CALL_ID == 0xFF`, `ITER_CSP_PHASE == 0`,
         `OREST_CSP_ACTIVE == 0`, and (if `CSP - 1 < 16`) `TOPRIM_PHASE_BASE == 0`
         and `LHS_SAVED_FLAG_BASE == 0`
     Reuses the active call frame in-place:
       - Pops `fin_pop` entries from `ST_PEND_SP` (if `fin_pop > 0`)
       - Promotes a fast frame to slow before updating `CLOS` if callee is a closure
       - Copies `call_argc` arguments forward from `SP - call_argc` down to `SSP`
       - Refreshes the `arguments` slab (`0x2FE00` / `0x2FE40` / `0x2FE50`) if `ST_HAS_ARGS != 0`
       - Zero-fills `SSP + call_argc .. SSP + fn_argc - 1` with `(TAG_UNDEF, 0.0)`
       - Sets `SP = SSP + max(fn_argc, call_argc)` and `PC = u16(FN_PC_BASE[fn_id])`
       - Leaves `CSP` and `CALL_*[CSP - 1]` unchanged (strict O(1) stack depth!)

  2. **Safe Fallback Path** (whenever any precondition fails):
       - Executes the exact standard `OP_CALL_VAL` frame push (including bound
         functions, closures, generator intercept, and rest-parameter packing).
"""

from .wasm_emit import WasmFunc, I32, uleb
from .layout import (
    ARR_ETAG_BASE,
    ARR_EVAL_BASE,
    ARR_LEN_BASE,
    ARR_OFF_BASE,
    BIND_FN_BASE,
    BIND_TTAG_BASE,
    BIND_TVAL_BASE,
    CALL_FAST_BASE,
    CALL_IS_NEW,
    CALL_OLD_BP,
    CALL_OLD_CLOS,
    CALL_OLD_SP,
    CALL_RET_PC,
    CALL_THIS_TAG,
    CALL_THIS_VAL,
    CLOS_FN_BASE,
    EXC_CSP_BASE,
    FN_ARGC_BASE,
    FN_IS_GEN_BASE,
    FN_PC_BASE,
    FN_REST_BASE,
    FN_STDLIB_FN_BIND_PREP,
    FN_STDLIB_GEN_NEW,
    GEN_CALL_ID,
    ITER_CSP_PHASE,
    OP_TAIL_CALL,
    OREST_CSP_ACTIVE,
    ST_ARR_COUNT,
    ST_ARR_ELEM_N,
    ST_HAS_ARGS,
    ST_WITH_SP,
    TAG_ARR,
    TAG_FN,
    TAG_GEN,
    TAG_STACK_BASE,
    TAG_UNDEF,
    VAL_STACK_BASE,
)
from .stmt_finally import (
    FIN_CSP_BASE,
    ST_FIN_SP,
    ST_PEND_SP,
)
from .vm_fast_call import emit_vm_mark_slow_call
from .vm_toprim_fallback import TOPRIM_PHASE_BASE
from .vm_toprim_lhs import LHS_SAVED_FLAG_BASE

# WASM MVP opcode for aligned little-endian u16 load (`i32.load16_u`)
_OP_I32_LOAD16_U = 0x2F


def emit_vm_tail_call(f: WasmFunc, L: dict, read_u8, num_ops: int) -> None:
    """Emit opcode 233 (`OP_TAIL_CALL <u8 raw>`) inside `build_vm_exec()`.

    Starts with `f.end()` (closing dispatch block 233) and terminates with
    `f.br(num_ops - OP_TAIL_CALL)` back to `$dispatch`.
    """
    PC = L["PC"]
    SP = L["SP"]
    CSP = L["CSP"]
    SSP = L["SSP"]
    ESP = L["ESP"]
    CLOS = L["CLOS"]
    THIST = L["THIST"]
    THISV = L["THISV"]
    TA = L["TA"]
    TB = L["TB"]
    ARGC = L["ARGC"]
    IDX = L["IDX"]
    RESI = L["RESI"]
    PSYM = L["PSYM"]
    K = L["K"]
    FUEL = L.get("FUEL", 15)

    disp = num_ops - OP_TAIL_CALL

    # 233: OP_TAIL_CALL <u8 (fin_pop << 5) | call_argc>
    f.end()
    read_u8()  # IDX = raw u8 operand
    f.local_get(IDX).i32_const(5).i32_shr_u().local_set(TA)    # TA = fin_pop (0..7)
    f.local_get(IDX).i32_const(31).i32_and().local_set(IDX)    # IDX = call_argc (0..31)

    f.local_get(SP).local_get(IDX).i32_sub().local_set(RESI)   # args_src / fallback new BP
    f.local_get(RESI).i32_const(1).i32_sub().local_set(PSYM)   # callee_slot / fallback old SP
    f.local_get(PSYM).i32_load8_u(off=TAG_STACK_BASE).i32_const(TAG_FN).i32_ne().if_()
    f.i32_const(-4).ret()
    f.end()
    f.local_get(PSYM).i32_const(3).i32_shl().f64_load(off=VAL_STACK_BASE).i32_trunc_f64_s().local_set(ARGC)

    # Fuel check (applies to both TCO reuse and fallback paths)
    f.local_get(FUEL).i32_const(1).i32_sub().local_tee(FUEL).i32_eqz().if_()
    f.i32_const(-6).ret()
    f.end()

    # ==================================================================
    # 1. True O(1) Tail-Call Reuse Path (breaks to $fallback if unsafe)
    #    Invariant before every br_if into $fallback:
    #      IDX, RESI, PSYM, ARGC, PC, SP, CSP, SSP, ESP, CLOS, THIST, THISV
    #      are completely unmodified; only TB and K are used as scratch.
    # ==================================================================
    f.block()  # $fallback (depth 0; $dispatch is at disp + 1)

    # (a) Must have an active call frame: 0 < CSP <= 64 -> TB = CSP - 1 in [0..63]
    f.local_get(CSP).i32_const(1).i32_sub().local_tee(TB)
    f.i32_const(64).i32_ge_u().br_if(0)

    # (b) Callee must not be bound (< 256), unwrapped fn_id K < 128, non-gen, non-rest
    f.local_get(ARGC).i32_const(256).i32_ge_u().br_if(0)
    f.local_get(ARGC).i32_const(128).i32_ge_s().if_(I32)
    f.local_get(ARGC).i32_const(128).i32_sub().i32_load8_u(off=CLOS_FN_BASE)
    f.else_()
    f.local_get(ARGC)
    f.end().local_tee(K)
    f.i32_const(128).i32_ge_u().br_if(0)
    f.local_get(K).i32_load8_u(off=FN_IS_GEN_BASE)
    f.local_get(K).i32_load8_u(off=FN_REST_BASE).i32_or()
    f.br_if(0)

    # (c)+(d)+(e) Fast combined check: active `with` scope (ST_WITH_SP in 1..4),
    #     active `try` for current CSP, or active un-entered `finally` for current CSP.
    f.i32_const(0).i32_load(off=ST_WITH_SP).i32_const(1).i32_sub().i32_const(4).i32_lt_u()
    f.local_get(ESP).i32_or()
    f.i32_const(0).i32_load(off=ST_FIN_SP).i32_or().if_()
    f.i32_const(0).i32_load(off=ST_WITH_SP).i32_const(1).i32_sub().i32_const(4).i32_lt_u().br_if(1)
    f.local_get(ESP).i32_const(0).i32_gt_s().if_()
    f.local_get(ESP).i32_const(1).i32_sub().i32_const(2).i32_shl().i32_load(off=EXC_CSP_BASE)
    f.local_get(CSP).i32_ge_s().br_if(2)
    f.end()
    f.i32_const(0).i32_load(off=ST_FIN_SP).i32_const(0).i32_gt_s().if_()
    f.i32_const(0).i32_load(off=ST_FIN_SP).i32_const(1).i32_sub().i32_const(2).i32_shl().i32_load(off=FIN_CSP_BASE)
    f.local_get(CSP).i32_ge_s().br_if(2)
    f.end()
    f.end()

    # (f) If current frame TB is slow (CALL_FAST_BASE[TB] == 0), verify no special
    #     return hooks (new/generator/iter/obj-rest/toPrimitive/lhs-saved) are active.
    #     (Fast frames never set any of these and may hold stale CALL_IS_NEW bytes.)
    f.local_get(TB).i32_load8_u(off=CALL_FAST_BASE).i32_eqz().if_()
    f.local_get(TB).i32_load8_u(off=CALL_IS_NEW)
    f.local_get(TB).i32_load8_u(off=GEN_CALL_ID).i32_const(0xFF).i32_xor().i32_or()
    f.local_get(TB).i32_load8_u(off=ITER_CSP_PHASE).i32_or()
    f.local_get(TB).i32_load8_u(off=OREST_CSP_ACTIVE).i32_const(1).i32_eq().i32_or()
    f.br_if(1)
    f.local_get(TB).i32_const(16).i32_lt_u().if_()
    f.local_get(TB).i32_load8_u(off=TOPRIM_PHASE_BASE)
    f.local_get(TB).i32_load8_u(off=LHS_SAVED_FLAG_BASE).i32_or()
    f.br_if(2)
    f.end()
    f.end()

    # --- All preconditions satisfied: commit O(1) in-place frame reuse! ---

    # (1) Pop `fin_pop` (TA) executing-finally pending completions from ST_PEND_SP
    f.local_get(TA).if_()
    f.i32_const(0).i32_load(off=ST_PEND_SP).local_get(TA).i32_sub().local_tee(PSYM)
    f.i32_const(0).i32_lt_s().if_()
    f.i32_const(0).local_set(PSYM)
    f.end()
    f.i32_const(0).local_get(PSYM).i32_store(off=ST_PEND_SP)
    f.end()

    # (2) If callee is a closure (ARGC >= 128), promote a fast frame to slow so
    #     OP_RET restores the caller's original CLOS/THIST/THISV, then switch CLOS.
    f.local_get(ARGC).i32_const(128).i32_ge_s().if_()
    f.local_get(TB).i32_load8_u(off=CALL_FAST_BASE).if_()
    f.local_get(TB).i32_const(0).i32_store8(off=CALL_IS_NEW)
    f.local_get(TB).local_get(CLOS).i32_store8(off=CALL_OLD_CLOS)
    f.local_get(TB).local_get(THIST).i32_store8(off=CALL_THIS_TAG)
    f.local_get(TB).i32_const(3).i32_shl().local_get(THISV).f64_store(off=CALL_THIS_VAL)
    f.local_get(TB).i32_const(0).i32_store8(off=CALL_FAST_BASE)
    f.end()
    f.local_get(ARGC).i32_const(128).i32_sub().local_set(CLOS)
    f.end()

    # (3) Copy `IDX` args forward from STACK[RESI + i] -> STACK[SSP + i]
    #     (Always overlap-safe because SSP < RESI strictly; fast 1-arg unroll.)
    f.local_get(IDX).i32_const(1).i32_eq().if_()
    f.local_get(SSP).local_get(RESI).i32_load8_u(off=TAG_STACK_BASE).i32_store8(off=TAG_STACK_BASE)
    f.local_get(SSP).i32_const(3).i32_shl()
    f.local_get(RESI).i32_const(3).i32_shl().f64_load(off=VAL_STACK_BASE)
    f.f64_store(off=VAL_STACK_BASE)
    f.else_()
    f.i32_const(0).local_set(PSYM)
    f.block().loop()
    f.local_get(PSYM).local_get(IDX).i32_ge_s().br_if(1)
    f.local_get(SSP).local_get(PSYM).i32_add().local_tee(TA)
    f.local_get(RESI).local_get(PSYM).i32_add().local_tee(ARGC).i32_load8_u(off=TAG_STACK_BASE)
    f.i32_store8(off=TAG_STACK_BASE)
    f.local_get(TA).i32_const(3).i32_shl()
    f.local_get(ARGC).i32_const(3).i32_shl().f64_load(off=VAL_STACK_BASE)
    f.f64_store(off=VAL_STACK_BASE)
    f.local_get(PSYM).i32_const(1).i32_add().local_set(PSYM)
    f.br(0)
    f.end().end()
    f.end()

    # (4) If program uses `arguments` (ST_HAS_ARGS != 0), refresh arguments slab for frame TB
    f.i32_const(0).i32_load(off=ST_HAS_ARGS).if_()
    f.local_get(TB).local_get(IDX).i32_store8(off=0x2FE00)
    f.i32_const(0).local_set(PSYM)
    f.block().loop()
    f.local_get(PSYM).local_get(IDX).i32_ge_s()
    f.local_get(PSYM).i32_const(16).i32_ge_s().i32_or().br_if(1)
    f.local_get(PSYM)
    f.local_get(SSP).local_get(PSYM).i32_add().local_tee(TA).i32_load8_u(off=TAG_STACK_BASE)
    f.i32_store8(off=0x2FE40)
    f.local_get(PSYM).i32_const(3).i32_shl()
    f.local_get(TA).i32_const(3).i32_shl().f64_load(off=VAL_STACK_BASE)
    f.f64_store(off=0x2FE50)
    f.local_get(PSYM).i32_const(1).i32_add().local_set(PSYM)
    f.br(0)
    f.end().end()
    f.end()

    # (5)+(6) Zero-fill omitted params / local slots [IDX .. fn_argc - 1] and set
    #         SP = SSP + max(fn_argc, call_argc) (skips loop when fn_argc <= call_argc).
    f.local_get(K).i32_load8_u(off=FN_ARGC_BASE).local_tee(ARGC)
    f.local_get(IDX).i32_gt_s().if_()
    f.local_get(IDX).local_set(PSYM)
    f.block().loop()
    f.local_get(PSYM).local_get(ARGC).i32_ge_s().br_if(1)
    f.local_get(SSP).local_get(PSYM).i32_add().local_tee(TA)
    f.i32_const(TAG_UNDEF).i32_store8(off=TAG_STACK_BASE)
    f.local_get(TA).i32_const(3).i32_shl().f64_const(0.0).f64_store(off=VAL_STACK_BASE)
    f.local_get(PSYM).i32_const(1).i32_add().local_set(PSYM)
    f.br(0)
    f.end().end()
    f.local_get(SSP).local_get(ARGC).i32_add().local_set(SP)
    f.else_()
    f.local_get(SSP).local_get(IDX).i32_add().local_set(SP)
    f.end()

    f.local_get(K).i32_const(1).i32_shl().op(_OP_I32_LOAD16_U, 1, *uleb(FN_PC_BASE)).local_set(PC)
    f.br(disp + 1)

    f.end()  # end $fallback

    # ==================================================================
    # 2. Safe Fallback Path: exact standard OP_CALL_VAL frame push
    # ==================================================================
    f.i32_const(CALL_RET_PC).local_get(CSP).i32_const(2).i32_shl().i32_add().local_get(PC).i32_store()
    f.i32_const(CALL_OLD_BP).local_get(CSP).i32_const(2).i32_shl().i32_add().local_get(SSP).i32_store()
    f.i32_const(CALL_OLD_SP).local_get(CSP).i32_const(2).i32_shl().i32_add().local_get(PSYM).i32_store()
    f.i32_const(CALL_OLD_CLOS).local_get(CSP).i32_add().local_get(CLOS).i32_store8()
    f.i32_const(CALL_IS_NEW).local_get(CSP).i32_add().i32_const(0).i32_store8()
    f.i32_const(CALL_THIS_TAG).local_get(CSP).i32_add().local_get(THIST).i32_store8()
    f.i32_const(CALL_THIS_VAL).local_get(CSP).i32_const(3).i32_shl().i32_add().local_get(THISV).f64_store()
    emit_vm_mark_slow_call(f, L)
    f.i32_const(0x2FE00).local_get(CSP).i32_add().local_get(IDX).i32_store8()
    f.i32_const(0).local_set(K)
    f.block().loop()
    f.local_get(K).local_get(IDX).i32_ge_s().local_get(K).i32_const(16).i32_ge_s().i32_or().br_if(1)
    f.i32_const(0x2FE40).local_get(K).i32_add()
    f.i32_const(TAG_STACK_BASE).local_get(RESI).local_get(K).i32_add().i32_add().i32_load8_u().i32_store8()
    f.i32_const(0x2FE50).local_get(K).i32_const(3).i32_shl().i32_add()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()
    f.local_get(CSP).i32_const(1).i32_add().local_set(CSP)

    # Unwrap bound functions (ARGC >= 256)
    f.block().loop()
    f.local_get(ARGC).i32_const(256).i32_lt_s().br_if(1)
    f.local_get(ARGC).i32_const(256).i32_sub().local_set(K)
    f.i32_const(BIND_TTAG_BASE).local_get(K).i32_add().i32_load8_u().local_set(THIST)
    f.i32_const(BIND_TVAL_BASE).local_get(K).i32_const(3).i32_shl().i32_add().f64_load().local_set(THISV)
    f.local_get(K).local_get(RESI).local_get(IDX).call(FN_STDLIB_FN_BIND_PREP).local_set(IDX)
    f.i32_const(BIND_FN_BASE).local_get(K).i32_const(2).i32_shl().i32_add().i32_load().local_set(ARGC)
    f.br(0)
    f.end().end()

    # Unwrap closure (ARGC >= 128)
    f.local_get(ARGC).i32_const(128).i32_ge_s().if_()
    f.local_get(ARGC).i32_const(128).i32_sub().local_tee(CLOS)
    f.i32_const(CLOS_FN_BASE).i32_add().i32_load8_u().local_set(ARGC)
    f.end()

    # Generator call intercept: if FN_IS_GEN_BASE[ARGC] != 0, unwind frame & return TAG_GEN
    f.i32_const(FN_IS_GEN_BASE).local_get(ARGC).i32_add().i32_load8_u().if_()
    f.local_get(CSP).i32_const(1).i32_sub().local_set(CSP)
    f.local_get(ARGC).local_get(CLOS).local_get(THIST).local_get(THISV)
    f.local_get(RESI).local_get(IDX).call(FN_STDLIB_GEN_NEW).local_set(K)
    f.i32_const(CALL_OLD_CLOS).local_get(CSP).i32_add().i32_load8_u().local_set(CLOS)
    f.i32_const(CALL_THIS_TAG).local_get(CSP).i32_add().i32_load8_u().local_set(THIST)
    f.i32_const(CALL_THIS_VAL).local_get(CSP).i32_const(3).i32_shl().i32_add().f64_load().local_set(THISV)
    f.local_get(RESI).i32_const(1).i32_sub().local_tee(SP)
    f.i32_const(TAG_GEN).i32_store8(off=TAG_STACK_BASE)
    f.local_get(SP).i32_const(3).i32_shl().local_get(K).f64_convert_i32_s().f64_store(off=VAL_STACK_BASE)
    f.local_get(SP).i32_const(1).i32_add().local_set(SP)
    f.br(disp + 1)
    f.end()

    f.local_get(RESI).local_set(SSP)  # BP = RESI

    # Rest parameter packing (FN_REST_BASE[ARGC] > 0)
    f.i32_const(FN_REST_BASE).local_get(ARGC).i32_add().i32_load8_u().local_tee(TB).if_()
    f.local_get(TB).i32_const(1).i32_sub().local_set(TB)  # rest_slot
    f.i32_const(ST_ARR_COUNT).i32_load().local_set(TA)    # new arr_id
    f.i32_const(ST_ARR_ELEM_N).i32_load().local_set(PSYM) # elem_off
    f.local_get(IDX).local_get(TB).i32_gt_s().if_(I32)
    f.local_get(IDX).local_get(TB).i32_sub()
    f.else_()
    f.i32_const(0)
    f.end().local_set(K)  # rest_len
    f.i32_const(ARR_LEN_BASE).local_get(TA).i32_const(2).i32_shl().i32_add().local_get(K).i32_store()
    f.i32_const(ARR_OFF_BASE).local_get(TA).i32_const(2).i32_shl().i32_add().local_get(PSYM).i32_store()
    f.i32_const(ST_ARR_COUNT).local_get(TA).i32_const(1).i32_add().i32_store()
    f.i32_const(ST_ARR_ELEM_N).local_get(PSYM).local_get(K).i32_add().i32_store()
    f.local_get(TB).local_set(K)
    f.block().loop()
    f.local_get(K).local_get(IDX).i32_ge_s().br_if(1)
    f.i32_const(ARR_ETAG_BASE).local_get(PSYM).local_get(K).local_get(TB).i32_sub().i32_add().i32_add()
    f.i32_const(TAG_STACK_BASE).local_get(RESI).local_get(K).i32_add().i32_add().i32_load8_u().i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(PSYM).local_get(K).local_get(TB).i32_sub().i32_add().i32_const(3).i32_shl().i32_add()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()
    f.i32_const(TAG_STACK_BASE).local_get(RESI).local_get(TB).i32_add().i32_add().i32_const(TAG_ARR).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).local_get(TB).i32_add().i32_const(3).i32_shl().i32_add().local_get(TA).f64_convert_i32_s().f64_store()
    f.local_get(TB).i32_const(1).i32_add().local_set(IDX)
    f.end()

    # Zero-fill omitted params / locals [IDX .. fn_argc - 1]
    f.i32_const(FN_ARGC_BASE).local_get(ARGC).i32_add().i32_load8_u().local_set(TB)
    f.local_get(IDX).local_set(K)
    f.block().loop()
    f.local_get(K).local_get(TB).i32_ge_s().br_if(1)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).local_get(K).i32_add().i32_add().i32_const(TAG_UNDEF).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_const(0.0).f64_store()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()

    f.local_get(RESI).local_get(TB).i32_add().local_set(SP)
    f.local_get(ARGC).i32_const(1).i32_shl().op(_OP_I32_LOAD16_U, 1, *uleb(FN_PC_BASE)).local_set(PC)
    f.br(disp)
