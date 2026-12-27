"""Built-in eval(str) support: dynamic lex/parse/compile into bytecode, transient
eval() bytecode/const/strict-mode reclamation, and GC safepoint triggers.

Opcode & Function indices (locked in layout.py):
  OP_EVAL                 = 175  # (val) -> evaluated result (or passthrough if non-string)
  FN_STDLIB_EVAL_COMPILE  = 141  # (str_id: i32) -> entry_pc or -1
  FN_GC_COLLECT           = 236  # (sp: i32, bp: i32) -> 0

VM wiring hooks exported for `scripts/engine/vm.py`:
  - `emit_vm_eval(f, L, pop_a, push_val, br_dispatch_fn)` — OP_EVAL (175) handler
  - `emit_vm_eval_ret_hook(f, L)` — place in slow OP_RET right after `CSP -= 1` / frame restore
  - `emit_vm_eval_clear_phase(f, L)` — place in OP_THROW right after `CSP` is restored from `EXC_CSP_BASE`
  - `emit_vm_gc_safepoint(f, L)` — place on backward `OP_JMP` (20) edge
"""

from .wasm_emit import WasmFunc, I32, F64
from .layout import *
from .runtime import (
    ST_GC_STR_LIVE,
    ST_GC_OBJ_LIVE,
    ST_GC_STR_NEXT,
    ST_GC_OBJ_NEXT,
    ST_GC_PTR_NEXT,
    ST_GC_HWM_NEXT,
)
from .stmt_finally import emit_vm_throw_fin_hook
from .stmt_with_forlet import emit_vm_with_try_unwind

# Error kind constant matching build_stdlib_new_error() in stdlib_object.py:
# 0="Error", 1="TypeError", 2="RangeError", 3="ReferenceError", 4="SyntaxError", 5="URIError"
ERR_KIND_SYNTAX_ERROR = 4

# Per-eval-frame caller CSP stack in verified-free Page 4 tail right after EVAL_SAVE_SYM (0x45FA4..0x45FC3)
EVAL_SAVE_CSP = 0x45FC4  # i32[8] (0x45FC4..0x45FE3): caller CSP for each active eval frame

# Standalone defaults so this module can be imported before layout.py is patched.
OP_EVAL                = globals().get("OP_EVAL",                175)
FN_STDLIB_EVAL_COMPILE = globals().get("FN_STDLIB_EVAL_COMPILE", 141)
FN_GC_COLLECT          = globals().get("FN_GC_COLLECT",          236)


def _emit_gc_check(f: WasmFunc, L: dict, cnt_thresh: int, ptr_thresh: int) -> None:
    """Stack-neutral, zero-local-clobber GC trigger check calling FN_GC_COLLECT(SP, SSP)."""
    SP, SSP = L["SP"], L["SSP"]

    # Condition 1: string slot pressure
    #   bump mode:    ST_STR_COUNT >= cnt_thresh
    #   recycle mode: ST_GC_STR_LIVE >= ST_GC_STR_NEXT || ST_STR_COUNT >= ST_GC_HWM_NEXT
    f.i32_const(ST_GC_STR_MODE).i32_load().if_(I32)
    f.i32_const(ST_GC_STR_LIVE).i32_load().i32_const(ST_GC_STR_NEXT).i32_load().i32_ge_s()
    f.i32_const(ST_STR_COUNT).i32_load().i32_const(ST_GC_HWM_NEXT).i32_load().i32_ge_s().i32_or()
    f.else_()
    f.i32_const(ST_STR_COUNT).i32_load().i32_const(cnt_thresh).i32_ge_s()
    f.end()

    # Condition 2: string byte-arena pressure (bump: ST_STR_PTR >= ptr_thresh; recycle: ST_STR_PTR >= ST_GC_PTR_NEXT)
    f.i32_const(ST_STR_PTR).i32_load()
    f.i32_const(ST_GC_STR_MODE).i32_load().if_(I32)
    f.i32_const(ST_GC_PTR_NEXT).i32_load()
    f.else_()
    f.i32_const(ptr_thresh)
    f.end()
    f.i32_ge_s().i32_or()

    # Condition 3: object slot pressure (bump: ST_OBJ_COUNT >= cnt_thresh; recycle: ST_GC_OBJ_LIVE >= ST_GC_OBJ_NEXT)
    f.i32_const(ST_GC_OBJ_MODE).i32_load().if_(I32)
    f.i32_const(ST_GC_OBJ_LIVE).i32_load().i32_const(ST_GC_OBJ_NEXT).i32_load().i32_ge_s()
    f.else_()
    f.i32_const(ST_OBJ_COUNT).i32_load().i32_const(cnt_thresh).i32_ge_s()
    f.end()
    f.i32_or()

    f.if_()
    f.local_get(SP).local_get(SSP).call(FN_GC_COLLECT).drop()
    f.end()


def emit_vm_gc_safepoint(f: WasmFunc, L: dict) -> None:
    """Compact inline GC safepoint for backward `OP_JMP` edges (clobbers zero locals).

    Triggers `FN_GC_COLLECT(SP, SSP)` when string/object count >= 440 (or dynamic
    recycle threshold) or `ST_STR_PTR >= 20000`.
    """
    _emit_gc_check(f, L, cnt_thresh=440, ptr_thresh=20000)


def emit_vm_eval_ret_hook(f: WasmFunc, L: dict) -> None:
    """OP_RET cleanup hook for returning out of an `eval()` call frame.

    Place inside slow `OP_RET` right after `CSP` has been decremented (e.g., right
    after restoring `PC`, `SSP`, `SP` and before `emit_vm_toprim_ret_hook` / `push_val`).
    Clobbers ONLY `K`; leaves `TA`, `VA`, `PC`, `SP`, `SSP`, `CSP`, `IDX` intact.
      - Fast path when `ST_EVAL_DEPTH == 0`: 1 load + branch not taken.
      - Only pops when `EVAL_SAVE_CSP[depth - 1] == CSP` (so function returns inside
        `eval()` never prematurely pop the enclosing eval frame).
      - Restores `ST_STRICT_MODE = EVAL_SAVE_STRICT[depth]`.
      - If `ST_FN_COUNT == EVAL_SAVE_FN[depth]` (no function declared inside eval),
        reclaims `ST_BC_LEN = EVAL_SAVE_BC[depth]` and `ST_CONST_COUNT = EVAL_SAVE_CONST[depth]`.
    """
    CSP, K = L["CSP"], L["K"]

    f.i32_const(ST_EVAL_DEPTH).i32_load().local_tee(K).i32_const(0).i32_gt_s().if_()
    f.local_get(K).i32_const(1).i32_sub().local_tee(K)
    f.i32_const(2).i32_shl().i32_const(EVAL_SAVE_CSP).i32_add().i32_load()
    f.local_get(CSP).i32_eq().if_()
    f.i32_const(ST_EVAL_DEPTH).local_get(K).i32_store()
    f.local_get(K).i32_const(2).i32_shl().local_set(K)
    f.i32_const(ST_STRICT_MODE)
    f.i32_const(EVAL_SAVE_STRICT).local_get(K).i32_add().i32_load()
    f.i32_store()
    f.i32_const(ST_FN_COUNT).i32_load()
    f.i32_const(EVAL_SAVE_FN).local_get(K).i32_add().i32_load().i32_eq().if_()
    f.i32_const(ST_BC_LEN)
    f.i32_const(EVAL_SAVE_BC).local_get(K).i32_add().i32_load()
    f.i32_store()
    f.i32_const(ST_CONST_COUNT)
    f.i32_const(EVAL_SAVE_CONST).local_get(K).i32_add().i32_load()
    f.i32_store()
    f.end()
    f.end()
    f.end()


def emit_vm_eval_clear_phase(f: WasmFunc, L: dict) -> None:
    """OP_THROW / exception-unwind cleanup hook for unwound `eval()` frames.

    Call right after `CSP` is restored from `EXC_CSP_BASE` (alongside
    `emit_vm_toprim_clear_phase` and `emit_vm_iter_clear_phase`).
    Pops every active eval frame with `EVAL_SAVE_CSP[d] >= CSP`, restoring
    `ST_STRICT_MODE` and reclaiming transient `ST_BC_LEN` & `ST_CONST_COUNT`
    whenever no function was declared inside the unwound eval. Clobbers ONLY `K`.
    """
    CSP, K = L["CSP"], L["K"]

    f.block().loop()
    f.i32_const(ST_EVAL_DEPTH).i32_load().local_tee(K).i32_const(0).i32_le_s().br_if(1)
    f.local_get(K).i32_const(1).i32_sub().local_tee(K)
    f.i32_const(2).i32_shl().i32_const(EVAL_SAVE_CSP).i32_add().i32_load()
    f.local_get(CSP).i32_lt_s().br_if(1)
    f.i32_const(ST_EVAL_DEPTH).local_get(K).i32_store()
    f.local_get(K).i32_const(2).i32_shl().local_set(K)
    f.i32_const(ST_STRICT_MODE)
    f.i32_const(EVAL_SAVE_STRICT).local_get(K).i32_add().i32_load()
    f.i32_store()
    f.i32_const(ST_FN_COUNT).i32_load()
    f.i32_const(EVAL_SAVE_FN).local_get(K).i32_add().i32_load().i32_eq().if_()
    f.i32_const(ST_BC_LEN)
    f.i32_const(EVAL_SAVE_BC).local_get(K).i32_add().i32_load()
    f.i32_store()
    f.i32_const(ST_CONST_COUNT)
    f.i32_const(EVAL_SAVE_CONST).local_get(K).i32_add().i32_load()
    f.i32_store()
    f.end()
    f.br(0)
    f.end().end()


def build_stdlib_eval_compile() -> WasmFunc:
    """stdlib_eval_compile(str_id: i32) -> i32.

    Compiles the JS source stored in string `str_id` by appending new bytecode
    starting at `entry_pc = ST_BC_LEN` (without clobbering currently running code).
    Saves and restores compiler state (`ST_CUR_TOK`, `ST_TOK_COUNT`, `ST_IN_FN`,
    `ST_LOC_COUNT`) while intentionally preserving `ST_STRICT_MODE` so direct
    `eval()` inherits enclosing strict mode. Terminates the compiled snippet with
    `OP_PUSH_RES` + `OP_RET`.
    Returns `entry_pc` (>= 0) on success, or `-1` on lex/parse error.
    """
    # params: 0=STR_ID
    # locals: 1=OLD_CUR, 2=OLD_CNT, 3=OLD_INFN, 4=OLD_LOC, 5=ENTRY_PC, 6=RC, 7=BC_END
    f = WasmFunc([I32], [I32], [(7, I32)])
    STR_ID, OLD_CUR, OLD_CNT, OLD_INFN, OLD_LOC, ENTRY_PC, RC, BC_END = range(8)

    def restore_state():
        f.i32_const(ST_CUR_TOK).local_get(OLD_CUR).i32_store()
        f.i32_const(ST_TOK_COUNT).local_get(OLD_CNT).i32_store()
        f.i32_const(ST_IN_FN).local_get(OLD_INFN).i32_store()
        f.i32_const(ST_LOC_COUNT).local_get(OLD_LOC).i32_store()

    # Validate str_id and bytecode headroom before writing to BC_BASE
    f.local_get(STR_ID).i32_const(512).i32_ge_u().if_().i32_const(-1).ret().end()

    # 1. Save compiler state (and ST_BC_LEN in BC_END to reclaim bytecode on error)
    f.i32_const(ST_CUR_TOK).i32_load().local_set(OLD_CUR)
    f.i32_const(ST_TOK_COUNT).i32_load().local_set(OLD_CNT)
    f.i32_const(ST_IN_FN).i32_load().local_set(OLD_INFN)
    f.i32_const(ST_LOC_COUNT).i32_load().local_set(OLD_LOC)
    f.i32_const(ST_BC_LEN).i32_load().local_tee(BC_END)
    f.i32_const(8160).i32_ge_s().if_().i32_const(-1).ret().end()

    # 2. Emit OP_HALT guard so outer program cannot fall through into eval's appended bytecode,
    #    then record entry_pc = ST_BC_LEN.
    f.i32_const(ST_BC_LEN).i32_const(BC_BASE).i32_const(OP_HALT).call(FN_LEAF_EMIT_U8).drop()
    f.i32_const(ST_BC_LEN).i32_load().local_set(ENTRY_PC)

    # 3. Lex string data: FN_LEX(STR_DATA_BASE + STR_OFF_BASE[str_id], STR_LEN_BASE[str_id])
    f.i32_const(STR_OFF_BASE).local_get(STR_ID).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(STR_DATA_BASE).i32_add()
    f.i32_const(STR_LEN_BASE).local_get(STR_ID).i32_const(2).i32_shl().i32_add().i32_load()
    f.call(FN_LEX).i32_const(0).i32_lt_s().if_()
    f.i32_const(ST_BC_LEN).local_get(BC_END).i32_store()
    restore_state()
    f.i32_const(-1).ret()
    f.end()

    # 4. Reset parser state for top-level snippet compilation & init completion value to undefined
    #    (Do NOT clear ST_STRICT_MODE: direct eval inherits enclosing strict mode!)
    f.i32_const(ST_CUR_TOK).i32_const(0).i32_store()
    f.i32_const(ST_IN_FN).i32_const(0).i32_store()
    f.i32_const(ST_LOC_COUNT).i32_const(0).i32_store()
    f.i32_const(ST_BC_LEN).i32_const(BC_BASE).i32_const(OP_PUSH_UNDEF).call(FN_LEAF_EMIT_U8).drop()
    f.i32_const(ST_BC_LEN).i32_const(BC_BASE).i32_const(OP_SET_RES).call(FN_LEAF_EMIT_U8).drop()

    # 5. Parse statements until ST_CUR_TOK >= ST_TOK_COUNT or TK_EOF
    f.block()
    f.loop()
    f.i32_const(ST_CUR_TOK).i32_load().local_tee(RC)
    f.i32_const(ST_TOK_COUNT).i32_load().i32_ge_s()
    f.i32_const(TOK_KIND_BASE).local_get(RC).i32_add().i32_load8_u().i32_const(TK_EOF).i32_eq()
    f.i32_or().br_if(1)
    f.call(FN_PARSE_STMT).if_()
    f.i32_const(ST_BC_LEN).local_get(BC_END).i32_store()
    f.i32_const(ST_LEX_TOP).i32_const(0).i32_store()
    f.i32_const(ST_LEX_DEPTH).i32_const(0).i32_store()
    restore_state()
    f.i32_const(-1).ret()
    f.end()
    f.br(0)
    f.end().end()

    # 6. Terminate snippet by pushing the completion value (RES_TAG, RES_VAL) and returning:
    f.i32_const(ST_BC_LEN).i32_const(BC_BASE).i32_const(OP_PUSH_RES).call(FN_LEAF_EMIT_U8).drop()
    f.i32_const(ST_BC_LEN).i32_const(BC_BASE).i32_const(OP_RET).call(FN_LEAF_EMIT_U8).drop()

    # 7. Restore compiler state and return entry_pc
    restore_state()
    f.local_get(ENTRY_PC)
    return f


def emit_vm_eval(f: WasmFunc, L: dict, pop_a, push_val, br_dispatch_fn):
    """VM handler for OP_EVAL (175).

    1. Triggers Mark-and-Compact GC BEFORE `pop_a()` when string/object count >= 420
       or `ST_STR_PTR >= 18000` (so the eval source string on top of stack is marked live!).
    2. Pops `(TA, VA)`:
       - If `TA != TAG_STR`: pushes `(TA, VA)` back unchanged (`eval(42) === 42`).
       - If `TA == TAG_STR`: saves `ST_BC_LEN`, `ST_FN_COUNT`, `ST_CONST_COUNT`,
         `ST_STRICT_MODE`, `ST_SYM_COUNT`, and `CSP` into `EVAL_SAVE_*[depth]`
         (depth capped at 7), compiles via `FN_STDLIB_EVAL_COMPILE(i32(VA))`:
           * If `entry_pc < 0`: immediately pops saved eval frame & restores
             `ST_BC_LEN`/`ST_FN_COUNT`/`ST_CONST_COUNT`/`ST_STRICT_MODE`/`ST_SYM_COUNT`,
             then throws catchable `SyntaxError` (running `emit_vm_eval_clear_phase` on unwind).
           * If `entry_pc >= 0`: pushes slow VM call frame (`CALL_FAST_BASE[CSP] = 0`)
             and jumps to `entry_pc`; `emit_vm_eval_ret_hook` reclaims transient bytecode
             and restores `ST_STRICT_MODE` on `OP_RET`.
    """
    PC, SP, CSP, SSP, ESP = L["PC"], L["SP"], L["CSP"], L["SSP"], L["ESP"]
    CLOS, THIST, THISV = L["CLOS"], L["THIST"], L["THISV"]
    TA, VA, IDX, K = L["TA"], L["VA"], L["IDX"], L["K"]

    # Trigger GC BEFORE pop_a() so the eval argument at stack[SP - 1] is guaranteed live!
    _emit_gc_check(f, L, cnt_thresh=420, ptr_thresh=18000)

    pop_a()
    f.local_get(TA).i32_const(TAG_STR).i32_ne().if_()
    # Non-string passthrough: eval(x) === x
    push_val(lambda: f.local_get(TA), lambda: f.local_get(VA))
    f.else_()
    # Save transient eval reclamation state into EVAL_SAVE_*[depth] (depth 0..7)
    # Do NOT clear ST_STRICT_MODE so direct eval() inherits enclosing strict mode!
    f.i32_const(ST_EVAL_DEPTH).i32_load().local_tee(K)
    f.i32_const(8).i32_lt_u().if_()
    f.i32_const(ST_EVAL_DEPTH).local_get(K).i32_const(1).i32_add().i32_store()
    f.local_get(K).i32_const(2).i32_shl().local_set(K)
    f.i32_const(EVAL_SAVE_BC).local_get(K).i32_add().i32_const(ST_BC_LEN).i32_load().i32_store()
    f.i32_const(EVAL_SAVE_FN).local_get(K).i32_add().i32_const(ST_FN_COUNT).i32_load().i32_store()
    f.i32_const(EVAL_SAVE_CONST).local_get(K).i32_add().i32_const(ST_CONST_COUNT).i32_load().i32_store()
    f.i32_const(EVAL_SAVE_STRICT).local_get(K).i32_add().i32_const(ST_STRICT_MODE).i32_load().i32_store()
    f.i32_const(EVAL_SAVE_SYM).local_get(K).i32_add().i32_const(ST_SYM_COUNT).i32_load().i32_store()
    f.i32_const(EVAL_SAVE_CSP).local_get(K).i32_add().local_get(CSP).i32_store()
    f.end()

    # Compile string to bytecode at entry_pc
    f.local_get(VA).i32_trunc_f64_s().call(FN_STDLIB_EVAL_COMPILE).local_set(IDX)
    f.local_get(IDX).i32_const(0).i32_lt_s().if_()
    # Compile error (SyntaxError): immediately pop & restore saved eval state (incl. ST_SYM_COUNT)
    f.i32_const(ST_EVAL_DEPTH).i32_load().local_tee(K).i32_const(0).i32_gt_s().if_()
    f.local_get(K).i32_const(1).i32_sub().local_tee(K)
    f.i32_const(2).i32_shl().i32_const(EVAL_SAVE_CSP).i32_add().i32_load()
    f.local_get(CSP).i32_eq().if_()
    f.i32_const(ST_EVAL_DEPTH).local_get(K).i32_store()
    f.local_get(K).i32_const(2).i32_shl().local_set(K)
    f.i32_const(ST_BC_LEN).i32_const(EVAL_SAVE_BC).local_get(K).i32_add().i32_load().i32_store()
    f.i32_const(ST_FN_COUNT).i32_const(EVAL_SAVE_FN).local_get(K).i32_add().i32_load().i32_store()
    f.i32_const(ST_CONST_COUNT).i32_const(EVAL_SAVE_CONST).local_get(K).i32_add().i32_load().i32_store()
    f.i32_const(ST_STRICT_MODE).i32_const(EVAL_SAVE_STRICT).local_get(K).i32_add().i32_load().i32_store()
    f.i32_const(ST_SYM_COUNT).i32_const(EVAL_SAVE_SYM).local_get(K).i32_add().i32_load().i32_store()
    f.end()
    f.end()

    # Construct SyntaxError object: (TA, VA) = (TAG_OBJ, f64(obj_id))
    f.i32_const(ERR_KIND_SYNTAX_ERROR).i32_const(TAG_UNDEF).f64_const(0.0)
    f.call(FN_STDLIB_NEW_ERROR).f64_convert_i32_s().local_set(VA)
    f.i32_const(TAG_OBJ).local_set(TA)

    # Run finally-hook + catch unwind inside a block so both exit cleanly to br_dispatch_fn
    f.block()
    emit_vm_throw_fin_hook(f, L, lambda: f.br(2))

    # Top-level uncaught eval syntax error -> return -2
    f.local_get(ESP).i32_eqz().if_().i32_const(-2).ret().end()

    # Unwind to top catch handler (matching OP_THROW / vm_ref_error.py)
    f.local_get(ESP).i32_const(1).i32_sub().local_tee(ESP)
    f.i32_const(2).i32_shl().local_set(K)
    f.i32_const(EXC_PC_BASE).local_get(K).i32_add().i32_load().local_set(PC)
    f.i32_const(EXC_SP_BASE).local_get(K).i32_add().i32_load().local_set(SP)
    f.i32_const(EXC_CSP_BASE).local_get(K).i32_add().i32_load().local_set(CSP)
    f.i32_const(EXC_BP_BASE).local_get(K).i32_add().i32_load().local_set(SSP)
    emit_vm_with_try_unwind(f, L)

    # Push thrown SyntaxError (TA, VA) onto restored value stack
    push_val(lambda: f.local_get(TA), lambda: f.local_get(VA))
    f.end()
    # Reclaim any enclosing eval() frames unwound by this SyntaxError
    emit_vm_eval_clear_phase(f, L)
    f.else_()
    # Push slow VM call frame (CALL_FAST_BASE[CSP] = 0) so OP_RET runs emit_vm_eval_ret_hook
    f.i32_const(CALL_RET_PC).local_get(CSP).i32_const(2).i32_shl().i32_add().local_get(PC).i32_store()
    f.i32_const(CALL_OLD_BP).local_get(CSP).i32_const(2).i32_shl().i32_add().local_get(SSP).i32_store()
    f.i32_const(CALL_OLD_SP).local_get(CSP).i32_const(2).i32_shl().i32_add().local_get(SP).i32_store()
    f.i32_const(CALL_OLD_CLOS).local_get(CSP).i32_add().local_get(CLOS).i32_store8()
    f.i32_const(CALL_IS_NEW).local_get(CSP).i32_add().i32_const(0).i32_store8()
    f.i32_const(CALL_THIS_TAG).local_get(CSP).i32_add().local_get(THIST).i32_store8()
    f.i32_const(CALL_THIS_VAL).local_get(CSP).i32_const(3).i32_shl().i32_add().local_get(THISV).f64_store()
    f.i32_const(GEN_CALL_ID).local_get(CSP).i32_add().i32_const(0xFF).i32_store8()
    f.i32_const(CALL_FAST_BASE).local_get(CSP).i32_add().i32_const(0).i32_store8()

    f.local_get(CSP).i32_const(1).i32_add().local_set(CSP)
    f.local_get(SP).local_set(SSP)
    f.local_get(IDX).local_set(PC)
    f.end()
    f.end()

    br_dispatch_fn(OP_EVAL)
