"""
`try / catch / finally` abrupt-completion unwinding helpers.

Provides standalone Python Wasm emitter helpers for:
  1. `scripts/engine/compiler_stmt.py`: `emit_try_finally_stmt(...)`
  2. `scripts/engine/vm.py`:
     - `emit_vm_fin_init(f)`
     - `emit_vm_throw_fin_hook(f, L, br_dispatch)`
     - `emit_vm_ret_fin_hook(f, L, br_dispatch)`
     - `emit_vm_op_fin_push(f, L, read_u16, br_dispatch)`
     - `emit_vm_op_fin_enter(f, L, br_dispatch)`
     - `emit_vm_op_fin_end(f, L, push_val, br_dispatch, br_halt)`

Semantics supported:
  - `try { throw 1; } finally { x = 2; }` -> runs `x = 2`, then re-throws `1`
    to any outer `try/catch` (or returns `-5` if uncaught).
  - `try { return 1; } finally { x = 2; }` -> runs `x = 2`, then returns `1`
    (also handles nested `try/finally` in the same function).
  - `try { throw 1; } catch (e) { throw 2; } finally { x = 3; }` -> runs
    `catch`, then runs `finally`, then re-throws `2`.
  - `try { return 1; } finally { return 2; }` -> `return 2` overrides `1`.
"""

from .wasm_emit import WasmFunc, I32
from .stmt_try_dstr import emit_catch_param_binding
from .layout import (
    OP_PUSH_UNDEF, OP_SET_RES, ST_IN_FN,
    FN_LEX_PUSH_SCOPE, FN_LEX_POP_SCOPE,
)
from .layout import (
    BC_BASE,
    CALL_IS_NEW,
    CALL_OLD_BP,
    CALL_OLD_CLOS,
    CALL_OLD_SP,
    CALL_RET_PC,
    CALL_THIS_TAG,
    CALL_THIS_VAL,
    EXC_BP_BASE,
    EXC_CSP_BASE,
    EXC_PC_BASE,
    EXC_SP_BASE,
    FN_LEAF_EMIT_U8,
    FN_LEAF_PATCH_U16,
    FN_PARSE_STMT,
    OP_JMP,
    OP_POP,
    OP_STORE_VAR,
    OP_THROW,
    OP_TRY_POP,
    OP_TRY_PUSH,
    RES_TAG,
    RES_VAL,
    ST_BC_LEN,
    TAG_OBJ,
    TK_CATCH,
    TK_FINALLY,
    TK_IDENT,
    TK_LPAREN,
    TK_RPAREN,
    TK_TRY,
    TOK_AUX_BASE,
)

# New opcodes (append after OP_INIT_PROP_DYN = 176 -> NUM_OPS = 180)
OP_FIN_PUSH  = 177  # + u16 fin_pc (0xFFFF = no finally clause -> no-op)
OP_FIN_ENTER = 178  # normal fallthrough into finally: pop FIN, push PEND_NORMAL
OP_FIN_END   = 179  # exit finally: pop PEND; resume normal / throw / return

FIN_NO_HANDLER = 0xFFFF

# Pending completion kinds
PEND_NORMAL = 0
PEND_THROW  = 1
PEND_RET    = 2

# DOD Finally & Pending-Completion Stack in free Page 3 space (0x2F720..0x2F91F)
# (MOD_DEFAULT_SCRATCH is 0x2F710..0x2F71F; PROXY_* starts at 0x2FA00 -> zero overlap)
ST_FIN_SP      = 0x2F720  # u32: active finally-handler stack depth (0..16)
ST_PEND_SP     = 0x2F724  # u32: pending completion stack depth (0..16)

FIN_PC_BASE    = 0x2F740  # u32[16] (64 B): finally block bytecode PC
FIN_SP_BASE    = 0x2F780  # u32[16] (64 B): saved value stack SP
FIN_CSP_BASE   = 0x2F7C0  # u32[16] (64 B): saved call stack CSP
FIN_BP_BASE    = 0x2F800  # u32[16] (64 B): saved frame base pointer SSP
FIN_ESP_BASE   = 0x2F840  # u32[16] (64 B): saved exception stack ESP

PEND_KIND_BASE = 0x2F880  # u8[16]  (16 B): 0=normal, 1=throw, 2=return
PEND_TAG_BASE  = 0x2F890  # u8[16]  (16 B): saved value tag
PEND_VAL_BASE  = 0x2F8A0  # f64[16] (128 B): saved f64 value payload


def _emit_u8_const(f: WasmFunc, v: int) -> None:
    f.i32_const(ST_BC_LEN).i32_const(BC_BASE).i32_const(v).call(FN_LEAF_EMIT_U8).drop()


def _emit_u8_local(f: WasmFunc, local_idx: int) -> None:
    f.i32_const(ST_BC_LEN).i32_const(BC_BASE).local_get(local_idx).call(FN_LEAF_EMIT_U8).drop()


def _emit_u16_placeholder(f: WasmFunc, save_local: int) -> None:
    f.i32_const(ST_BC_LEN).i32_const(BC_BASE).i32_const(0).call(FN_LEAF_EMIT_U8).local_set(save_local)
    _emit_u8_const(f, 0)


def _patch_u16_here(f: WasmFunc, patch_local: int) -> None:
    f.local_get(patch_local).i32_const(BC_BASE).i32_const(ST_BC_LEN).i32_load().call(FN_LEAF_PATCH_U16).drop()


def _patch_u16_const(f: WasmFunc, patch_local: int, value: int) -> None:
    f.local_get(patch_local).i32_const(BC_BASE).i32_const(value).call(FN_LEAF_PATCH_U16).drop()


# ---------------------------------------------------------------------------
# 1. Compiler emitter (drop-in replacement for TK_TRY in compiler_stmt.py)
# ---------------------------------------------------------------------------

def emit_try_finally_stmt(
    f: WasmFunc,
    TK: int,
    CUR: int,
    SYM: int,
    P1: int,
    P2: int,
    FIN_P: int,
    peek_tk,
    advance,
    BC: int = 5,
    ARGC: int = 7,
    PSYM: int = 8,
) -> None:
    """
    Emit `try { ... } [catch [(e)] { ... }] [finally { ... }]` inside `build_parse_stmt()`.

    Uses `FIN_P` (e.g. `LPC`, unused during `try`) to hold the u16 patch offset
    for `OP_FIN_PUSH <fin_pc>`.
      - If `finally` is present: patches `FIN_P` to the start of `finally`,
        emits `OP_FIN_ENTER` before it and `OP_FIN_END` after it.
      - If `finally` is absent: patches `FIN_P` to `FIN_NO_HANDLER` (0xFFFF),
        making `OP_FIN_PUSH` a zero-effect no-op.
      - If `catch` is absent: the `OP_TRY_PUSH` target immediately re-throws
        via `OP_THROW` (instead of `OP_POP`), allowing `OP_FIN_PUSH` or an
        outer `try/catch` to handle the exception.
    """
    f.local_get(TK).i32_const(TK_TRY).i32_eq().if_()
    advance()

    # Reserve finally handler slot (patched to fin_pc or 0xFFFF below)
    _emit_u8_const(f, OP_FIN_PUSH)
    _emit_u16_placeholder(f, FIN_P)

    # try { ... }
    _emit_u8_const(f, OP_TRY_PUSH)
    _emit_u16_placeholder(f, P1)  # catch_pc
    f.i32_const(ST_IN_FN).i32_load().i32_eqz().if_()
    _emit_u8_const(f, OP_PUSH_UNDEF)
    _emit_u8_const(f, OP_SET_RES)
    f.end()
    f.call(FN_PARSE_STMT).if_().i32_const(-2).ret().end()
    _emit_u8_const(f, OP_TRY_POP)
    _emit_u8_const(f, OP_JMP)
    _emit_u16_placeholder(f, P2)  # after_catch

    # Optional catch [(e)] { ... }
    peek_tk()
    f.local_get(TK).i32_const(TK_CATCH).i32_eq().if_()
    advance()
    _patch_u16_here(f, P1)
    # Push outer catch-parameter lexical scope (separate from catch-block's inner { ... } scope!)
    f.i32_const(ST_IN_FN).i32_load().i32_eqz().if_()
    f.call(FN_LEX_PUSH_SCOPE).drop()
    f.end()
    peek_tk()
    f.local_get(TK).i32_const(TK_LPAREN).i32_eq().if_()
    advance()
    emit_catch_param_binding(f, TK, CUR, SYM, BC, ARGC, PSYM, peek_tk, advance)
    f.else_()
    _emit_u8_const(f, OP_POP)
    f.end()
    f.i32_const(ST_IN_FN).i32_load().i32_eqz().if_()
    _emit_u8_const(f, OP_PUSH_UNDEF)
    _emit_u8_const(f, OP_SET_RES)
    f.end()
    f.call(FN_PARSE_STMT).if_().i32_const(-2).ret().end()
    f.i32_const(ST_IN_FN).i32_load().i32_eqz().if_()
    f.call(FN_LEX_POP_SCOPE).drop()
    f.end()
    _patch_u16_here(f, P2)
    f.else_()
    # No catch clause: re-throw so enclosing finally or outer catch runs!
    _patch_u16_here(f, P1)
    _emit_u8_const(f, OP_THROW)
    _patch_u16_here(f, P2)
    f.end()

    # Optional finally { ... }
    peek_tk()
    f.local_get(TK).i32_const(TK_FINALLY).i32_eq().if_()
    advance()
    _emit_u8_const(f, OP_FIN_ENTER)
    _patch_u16_here(f, FIN_P)
    f.i32_const(ST_IN_FN).i32_load().i32_eqz().if_()
    _emit_u8_const(f, OP_PUSH_UNDEF)
    _emit_u8_const(f, OP_SET_RES)
    f.end()
    f.call(FN_PARSE_STMT).if_().i32_const(-2).ret().end()
    _emit_u8_const(f, OP_FIN_END)
    f.else_()
    _patch_u16_const(f, FIN_P, FIN_NO_HANDLER)
    f.end()

    f.i32_const(0).ret()
    f.end()


# ---------------------------------------------------------------------------
# 2. VM helpers (for scripts/engine/vm.py)
# ---------------------------------------------------------------------------

def emit_vm_fin_init(f: WasmFunc) -> None:
    """Reset finally/pending stacks at VM entry (call alongside ESP=0 init)."""
    f.i32_const(ST_FIN_SP).i32_const(0).i32_store()
    f.i32_const(ST_PEND_SP).i32_const(0).i32_store()


def _emit_push_pend(f: WasmFunc, L: dict, kind: int) -> None:
    """Push (kind, TA, VA) onto the pending completion stack."""
    IDX, TA, VA = L["IDX"], L["TA"], L["VA"]
    f.i32_const(ST_PEND_SP).i32_load().local_set(IDX)
    f.i32_const(PEND_KIND_BASE).local_get(IDX).i32_add().i32_const(kind).i32_store8()
    f.i32_const(PEND_TAG_BASE).local_get(IDX).i32_add().local_get(TA).i32_store8()
    f.i32_const(PEND_VAL_BASE).local_get(IDX).i32_const(3).i32_shl().i32_add().local_get(VA).f64_store()
    f.i32_const(ST_PEND_SP).local_get(IDX).i32_const(1).i32_add().i32_store()


def _emit_pop_fin_and_jump(f: WasmFunc, L: dict, restore_esp: bool) -> None:
    """
    Pop top entry from FIN stack (index in RESI = ST_FIN_SP - 1),
    restore PC, SP, CSP, SSP (and optionally ESP).
    """
    PC, SP, CSP, SSP, ESP = L["PC"], L["SP"], L["CSP"], L["SSP"], L["ESP"]
    RESI, IDX = L["RESI"], L["IDX"]
    f.i32_const(ST_FIN_SP).local_get(RESI).i32_store()
    f.local_get(RESI).i32_const(2).i32_shl().local_set(IDX)
    f.i32_const(FIN_PC_BASE).local_get(IDX).i32_add().i32_load().local_set(PC)
    f.i32_const(FIN_SP_BASE).local_get(IDX).i32_add().i32_load().local_set(SP)
    f.i32_const(FIN_CSP_BASE).local_get(IDX).i32_add().i32_load().local_set(CSP)
    f.i32_const(FIN_BP_BASE).local_get(IDX).i32_add().i32_load().local_set(SSP)
    if restore_esp:
        f.i32_const(FIN_ESP_BASE).local_get(IDX).i32_add().i32_load().local_set(ESP)


def emit_vm_throw_fin_hook(f: WasmFunc, L: dict, br_dispatch_fn) -> None:
    """
    Insert in `OP_THROW` right after `pop_a()` (with thrown value in TA, VA),
    before the `ESP == 0` uncaught check.

    If an active `finally` handler is at least as inner as the top `catch`
    handler (`FIN_ESP[top] >= ESP`), intercepts the throw, saves `PEND_THROW`,
    restores the `finally` frame, and jumps to `fin_pc`.
    """
    ESP, RESI = L["ESP"], L["RESI"]
    f.i32_const(ST_FIN_SP).i32_load().local_tee(RESI).i32_const(0).i32_gt_s().if_()
    f.local_get(RESI).i32_const(1).i32_sub().local_tee(RESI)
    f.i32_const(2).i32_shl().i32_const(FIN_ESP_BASE).i32_add().i32_load()
    f.local_get(ESP).i32_ge_s().if_()
    _emit_push_pend(f, L, PEND_THROW)
    _emit_pop_fin_and_jump(f, L, restore_esp=True)
    br_dispatch_fn()
    f.end()
    f.end()


def emit_vm_ret_fin_hook(f: WasmFunc, L: dict, br_dispatch_fn) -> None:
    """
    Insert in `OP_RET` right after `pop_a()` (with return value in TA, VA),
    before the `CSP == 0` top-level return check.

    If an active `finally` handler belongs to the current call frame
    (`FIN_CSP[top] == CSP`), intercepts the return, saves `PEND_RET`,
    restores the `finally` frame (including `ESP`), and jumps to `fin_pc`.
    """
    CSP, RESI = L["CSP"], L["RESI"]
    f.i32_const(ST_FIN_SP).i32_load().local_tee(RESI).i32_const(0).i32_gt_s().if_()
    f.local_get(RESI).i32_const(1).i32_sub().local_tee(RESI)
    f.i32_const(2).i32_shl().i32_const(FIN_CSP_BASE).i32_add().i32_load()
    f.local_get(CSP).i32_eq().if_()
    _emit_push_pend(f, L, PEND_RET)
    _emit_pop_fin_and_jump(f, L, restore_esp=True)
    br_dispatch_fn()
    f.end()
    f.end()


def emit_vm_op_fin_push(f: WasmFunc, L: dict, read_u16, br_dispatch) -> None:
    """Opcode 177: OP_FIN_PUSH <u16 fin_pc>."""
    SP, CSP, SSP, ESP = L["SP"], L["CSP"], L["SSP"], L["ESP"]
    IDX, RESI = L["IDX"], L["RESI"]
    f.end()
    read_u16()  # IDX = fin_pc
    f.local_get(IDX).i32_const(FIN_NO_HANDLER).i32_ne().if_()
    f.i32_const(ST_FIN_SP).i32_load().local_set(RESI)
    f.i32_const(FIN_PC_BASE).local_get(RESI).i32_const(2).i32_shl().i32_add().local_get(IDX).i32_store()
    f.i32_const(FIN_SP_BASE).local_get(RESI).i32_const(2).i32_shl().i32_add().local_get(SP).i32_store()
    f.i32_const(FIN_CSP_BASE).local_get(RESI).i32_const(2).i32_shl().i32_add().local_get(CSP).i32_store()
    f.i32_const(FIN_BP_BASE).local_get(RESI).i32_const(2).i32_shl().i32_add().local_get(SSP).i32_store()
    f.i32_const(FIN_ESP_BASE).local_get(RESI).i32_const(2).i32_shl().i32_add().local_get(ESP).i32_store()
    f.i32_const(ST_FIN_SP).local_get(RESI).i32_const(1).i32_add().i32_store()
    f.end()
    br_dispatch(OP_FIN_PUSH)


def emit_vm_op_fin_enter(f: WasmFunc, L: dict, br_dispatch) -> None:
    """Opcode 178: OP_FIN_ENTER (normal fallthrough into finally)."""
    IDX = L["IDX"]
    f.end()
    # Pop active FIN handler
    f.i32_const(ST_FIN_SP).i32_const(ST_FIN_SP).i32_load().i32_const(1).i32_sub().i32_store()
    # Push PEND_NORMAL + save (RES_TAG, RES_VAL)
    f.i32_const(ST_PEND_SP).i32_load().local_set(IDX)
    f.i32_const(PEND_KIND_BASE).local_get(IDX).i32_add().i32_const(PEND_NORMAL).i32_store8()
    f.i32_const(PEND_TAG_BASE).local_get(IDX).i32_add().i32_const(RES_TAG).i32_load().i32_store8()
    f.i32_const(PEND_VAL_BASE).local_get(IDX).i32_const(3).i32_shl().i32_add().i32_const(RES_VAL).f64_load().f64_store()
    f.i32_const(ST_PEND_SP).local_get(IDX).i32_const(1).i32_add().i32_store()
    br_dispatch(OP_FIN_ENTER)


def emit_vm_op_fin_end(f: WasmFunc, L: dict, push_val, num_ops: int) -> None:
    """
    Opcode 179: OP_FIN_END (normal exit from finally block).

    Pops the pending completion record:
      - PEND_NORMAL (0): continue to next instruction.
      - PEND_THROW  (1): re-throw (TA, VA) — intercepts outer `finally` if
        present, otherwise unwinds to outer `catch` or returns `-5`.
      - PEND_RET    (2): resume returning (TA, VA) — intercepts outer `finally`
        in the same call frame if present, otherwise tears down the call frame.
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
    # If CALL_IS_NEW[csp] && TA != TAG_OBJ: return (THIST, THISV)
    f.i32_const(CALL_IS_NEW).local_get(CSP).i32_add().i32_load8_u()
    f.local_get(TA).i32_const(TAG_OBJ).i32_ne().i32_and().if_()
    f.local_get(THIST).local_set(TA)
    f.local_get(THISV).local_set(VA)
    f.end()
    f.i32_const(CALL_OLD_CLOS).local_get(CSP).i32_add().i32_load8_u().local_set(CLOS)
    f.i32_const(CALL_THIS_TAG).local_get(CSP).i32_add().i32_load8_u().local_set(THIST)
    f.i32_const(CALL_THIS_VAL).local_get(CSP).i32_const(3).i32_shl().i32_add().f64_load().local_set(THISV)
    f.local_get(CSP).i32_const(2).i32_shl().local_set(IDX)
    f.i32_const(CALL_RET_PC).local_get(IDX).i32_add().i32_load().local_set(PC)
    f.i32_const(CALL_OLD_BP).local_get(IDX).i32_add().i32_load().local_set(SSP)
    f.i32_const(CALL_OLD_SP).local_get(IDX).i32_add().i32_load().local_set(SP)
    push_val(lambda: f.local_get(TA), lambda: f.local_get(VA))
    f.end()
    f.end()

    f.br(disp)
