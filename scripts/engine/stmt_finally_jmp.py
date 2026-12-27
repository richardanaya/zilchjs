"""
`try / finally` abrupt-completion unwinding for `break` and `continue` (`PEND_JMP = 3`).

Provides standalone Python Wasm emitter helpers for wiring `break`/`continue`
through active `finally` blocks without editing existing files:
  1. `PEND_JMP = 3` (jump target PC stored as f64 in `PEND_VAL_BASE[idx]`).
  2. `emit_vm_jmp_fin_hook(f, L, target_local, br_dispatch_fn)`:
     Intercepts a `break` (forward jump) or `continue` (backward jump) when
     `ST_FIN_SP > 0`, `FIN_CSP_BASE[top] == CSP`, and the top `FIN_PC` lies
     in the jump's path (`FIN_PC < target_pc` for forward `break`, or
     `FIN_PC > target_pc` for backward `continue`). Pushes `PEND_JMP` with
     `target_pc` in `PEND_VAL_BASE[idx]`, pops the `FIN` entry, and jumps to
     `FIN_PC`.
  3. `emit_vm_op_jmp_fin(f, L, read_u16, num_ops, op_code)`:
     Standalone VM opcode handler for a `finally`-aware `break`/`continue` jump.
  4. `emit_vm_op_fin_end_jmp(f, L, push_val, num_ops)`:
     Drop-in replacement for `emit_vm_op_fin_end` that handles `PEND_NORMAL (0)`,
     `PEND_THROW (1)`, `PEND_RET (2)`, and `PEND_JMP (3)` (chaining to any next
     enclosing `finally` between `PC` and `target_pc`, or setting `PC = target_pc`).
"""

from .wasm_emit import WasmFunc
from .layout import (
    CALL_IS_NEW,
    CALL_OLD_BP,
    CALL_OLD_CLOS,
    CALL_OLD_SP,
    CALL_RET_PC,
    CALL_THIS_TAG,
    CALL_THIS_VAL,
    CALL_FAST_BASE,
    EXC_BP_BASE,
    EXC_CSP_BASE,
    EXC_PC_BASE,
    EXC_SP_BASE,
)
from .stmt_with_forlet import emit_vm_with_try_unwind
from .stdlib_eval import emit_vm_eval_clear_phase
from .layout import (
    EXC_PC_BASE as _EXC_PC_BASE_DUP,
    EXC_SP_BASE as _EXC_SP_BASE_DUP,
    RES_TAG,
    RES_VAL,
    TAG_OBJ,
)
from .stmt_finally import (
    FIN_CSP_BASE,
    FIN_PC_BASE,
    OP_FIN_END,
    PEND_KIND_BASE,
    PEND_NORMAL,
    PEND_RET,
    PEND_TAG_BASE,
    PEND_THROW,
    PEND_VAL_BASE,
    ST_FIN_SP,
    ST_PEND_SP,
    _emit_pop_fin_and_jump,
    emit_vm_ret_fin_hook,
    emit_vm_throw_fin_hook,
)

# Pending completion kind for `break` / `continue` jumps
PEND_JMP = 3


def _emit_push_pend_jmp(f: WasmFunc, L: dict, target_local: int) -> None:
    """Push (PEND_JMP, tag=0, val=f64(target_pc)) onto the pending completion stack."""
    IDX, VA = L["IDX"], L["VA"]
    # Convert target_local to f64 first so target_local may safely be IDX
    f.local_get(target_local).f64_convert_i32_s().local_set(VA)
    f.i32_const(ST_PEND_SP).i32_load().local_set(IDX)
    f.i32_const(PEND_KIND_BASE).local_get(IDX).i32_add().i32_const(PEND_JMP).i32_store8()
    f.i32_const(PEND_TAG_BASE).local_get(IDX).i32_add().i32_const(0).i32_store8()
    f.i32_const(PEND_VAL_BASE).local_get(IDX).i32_const(3).i32_shl().i32_add().local_get(VA).f64_store()
    f.i32_const(ST_PEND_SP).local_get(IDX).i32_const(1).i32_add().i32_store()


def emit_vm_jmp_fin_hook(
    f: WasmFunc,
    L: dict,
    target_local: int,
    br_dispatch_fn,
) -> None:
    """
    Intercept a `break` or `continue` jump to `target_local` if an active
    `finally` handler in the current call frame is crossed:
      - Forward `break` (`target_pc > PC`): `FIN_PC < target_pc`
      - Backward `continue` (`target_pc < PC`): `FIN_PC > target_pc`

    When triggered, pushes `PEND_JMP` with `target_pc` in `PEND_VAL_BASE[idx]`,
    pops the top `FIN` frame (restoring `PC = FIN_PC`, `SP`, `CSP`, `SSP`, `ESP`),
    and branches via `br_dispatch_fn()` (note: emits 3 nested `if_()` blocks).
    """
    PC, CSP, TA, RESI = L["PC"], L["CSP"], L["TA"], L["RESI"]
    f.i32_const(ST_FIN_SP).i32_load().local_tee(RESI).i32_const(0).i32_gt_s().if_()
    f.local_get(RESI).i32_const(1).i32_sub().local_tee(RESI)
    # Only intercept finally handlers belonging to the current call frame
    f.i32_const(2).i32_shl().i32_const(FIN_CSP_BASE).i32_add().i32_load()
    f.local_get(CSP).i32_eq().if_()
    # TA = FIN_PC_BASE[RESI]
    f.i32_const(FIN_PC_BASE).local_get(RESI).i32_const(2).i32_shl().i32_add().i32_load().local_set(TA)
    # Forward break: (target_pc > PC && FIN_PC < target_pc)
    f.local_get(target_local).local_get(PC).i32_gt_s()
    f.local_get(TA).local_get(target_local).i32_lt_s().i32_and()
    # Backward continue: (target_pc < PC && FIN_PC > target_pc)
    f.local_get(target_local).local_get(PC).i32_lt_s()
    f.local_get(TA).local_get(target_local).i32_gt_s().i32_and()
    f.i32_or().if_()
    _emit_push_pend_jmp(f, L, target_local)
    _emit_pop_fin_and_jump(f, L, restore_esp=True)
    br_dispatch_fn()
    f.end()
    f.end()
    f.end()


def emit_vm_op_jmp_fin(
    f: WasmFunc,
    L: dict,
    read_u16,
    num_ops: int,
    op_code: int,
) -> None:
    """
    VM opcode handler for a `finally`-aware `break`/`continue` jump `<u16 target_pc>`.
    Runs `emit_vm_jmp_fin_hook` first; if no `finally` intercepts, sets `PC = target_pc`.
    """
    PC, IDX = L["PC"], L["IDX"]
    disp = num_ops - op_code
    f.end()
    read_u16()  # IDX = target_pc
    emit_vm_jmp_fin_hook(f, L, IDX, lambda: f.br(disp + 3))  # 3 hook ifs
    f.local_get(IDX).local_get(PC).i32_lt_s().if_()
    f.local_get(L.get("FUEL", 15)).i32_const(1).i32_sub().local_tee(L.get("FUEL", 15)).i32_eqz().if_().i32_const(-6).ret().end()
    f.end()
    f.local_get(IDX).local_set(PC)
    f.br(disp)


def emit_vm_op_fin_end_jmp(f: WasmFunc, L: dict, push_val, num_ops: int) -> None:
    """
    Opcode 179: OP_FIN_END (normal exit from finally block), extended with `PEND_JMP (3)`.

    Pops the pending completion record:
      - PEND_NORMAL (0): continue to next instruction.
      - PEND_THROW  (1): re-throw (TA, VA).
      - PEND_RET    (2): resume returning (TA, VA).
      - PEND_JMP    (3): resume `break`/`continue` to `target_pc = i32(VA)`,
        chaining to the next enclosing `finally` if another `finally` is
        between `PC` and `target_pc`, otherwise setting `PC = target_pc`.
    """
    PC, SP, CSP, SSP, ESP = L["PC"], L["SP"], L["CSP"], L["SSP"], L["ESP"]
    CLOS, THIST, THISV = L["CLOS"], L["THIST"], L["THISV"]
    TA, VA, TB, IDX = L["TA"], L["VA"], L["TB"], L["IDX"]
    disp = num_ops - OP_FIN_END
    f.end()

    # Pop pending completion into TB (kind), TA (tag), VA (val)
    f.i32_const(ST_PEND_SP).i32_load().i32_const(1).i32_sub().local_set(IDX)
    f.i32_const(ST_PEND_SP).local_get(IDX).i32_store()
    f.i32_const(PEND_KIND_BASE).local_get(IDX).i32_add().i32_load8_u().local_set(TB)
    f.i32_const(PEND_TAG_BASE).local_get(IDX).i32_add().i32_load8_u().local_set(TA)
    f.i32_const(PEND_VAL_BASE).local_get(IDX).i32_const(3).i32_shl().i32_add().f64_load().local_set(VA)

    # Case 1: PEND_THROW -> re-throw (TA, VA)
    f.local_get(TB).i32_const(PEND_THROW).i32_eq().if_()
    emit_vm_throw_fin_hook(f, L, lambda: f.br(disp + 3))  # 1 outer if + 2 hook ifs
    f.local_get(ESP).i32_eqz().if_().i32_const(-5).ret().end()
    f.local_get(ESP).i32_const(1).i32_sub().local_tee(ESP)
    f.i32_const(2).i32_shl().local_set(IDX)
    f.i32_const(EXC_PC_BASE).local_get(IDX).i32_add().i32_load().local_set(PC)
    f.i32_const(EXC_SP_BASE).local_get(IDX).i32_add().i32_load().local_set(SP)
    f.i32_const(EXC_CSP_BASE).local_get(IDX).i32_add().i32_load().local_set(CSP)
    f.i32_const(EXC_BP_BASE).local_get(IDX).i32_add().i32_load().local_set(SSP)
    emit_vm_with_try_unwind(f, L)
    emit_vm_eval_clear_phase(f, L)
    push_val(lambda: f.local_get(TA), lambda: f.local_get(VA))
    f.else_()

    # Case 2: PEND_RET -> resume return (TA, VA)
    f.local_get(TB).i32_const(PEND_RET).i32_eq().if_()
    emit_vm_ret_fin_hook(f, L, lambda: f.br(disp + 4))  # 2 outer ifs + 2 hook ifs
    f.local_get(CSP).i32_eqz().if_()
    f.i32_const(RES_TAG).local_get(TA).i32_store()
    f.i32_const(RES_VAL).local_get(VA).f64_store()
    f.br(disp + 1 + 3)  # $halt = disp + 1, plus 3 enclosing ifs
    f.end()
    f.local_get(CSP).i32_const(1).i32_sub().local_set(CSP)
    f.i32_const(CALL_FAST_BASE).local_get(CSP).i32_add().i32_load8_u().i32_eqz().if_()
    # If CALL_IS_NEW[csp] && TA != TAG_OBJ: return (THIST, THISV)
    f.i32_const(CALL_IS_NEW).local_get(CSP).i32_add().i32_load8_u()
    f.local_get(TA).i32_const(TAG_OBJ).i32_ne().i32_and().if_()
    f.local_get(THIST).local_set(TA)
    f.local_get(THISV).local_set(VA)
    f.end()
    f.i32_const(CALL_OLD_CLOS).local_get(CSP).i32_add().i32_load8_u().local_set(CLOS)
    f.i32_const(CALL_THIS_TAG).local_get(CSP).i32_add().i32_load8_u().local_set(THIST)
    f.i32_const(CALL_THIS_VAL).local_get(CSP).i32_const(3).i32_shl().i32_add().f64_load().local_set(THISV)
    f.end()
    f.local_get(CSP).i32_const(2).i32_shl().local_set(IDX)
    f.i32_const(CALL_RET_PC).local_get(IDX).i32_add().i32_load().local_set(PC)
    f.i32_const(CALL_OLD_BP).local_get(IDX).i32_add().i32_load().local_set(SSP)
    f.i32_const(CALL_OLD_SP).local_get(IDX).i32_add().i32_load().local_set(SP)
    push_val(lambda: f.local_get(TA), lambda: f.local_get(VA))
    f.else_()

    # Case 3: PEND_JMP -> resume break/continue jump to target_pc in VA
    f.local_get(TB).i32_const(PEND_JMP).i32_eq().if_()
    f.local_get(VA).i32_trunc_f64_s().local_set(IDX)
    # Chain to next enclosing finally if another finally is between PC and target_pc
    emit_vm_jmp_fin_hook(f, L, IDX, lambda: f.br(disp + 6))  # 3 outer ifs + 3 hook ifs
    f.local_get(IDX).local_set(PC)
    f.else_()
    # Case 0: PEND_NORMAL -> restore saved (RES_TAG, RES_VAL)
    f.i32_const(RES_TAG).local_get(TA).i32_store()
    f.i32_const(RES_VAL).local_get(VA).f64_store()
    f.end()

    f.end()
    f.end()

    f.br(disp)
