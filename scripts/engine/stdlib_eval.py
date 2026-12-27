"""Built-in eval(str) support: dynamic lex/parse/compile into bytecode & VM frame execution.

Opcode & Function index (add to layout.py):
  OP_EVAL                 = 175  # (val) -> evaluated result (or passthrough if non-string)
  FN_STDLIB_EVAL_COMPILE  = 141  # shift FN_LEX..FN_EVAL by +1 (142..146)
"""

from .wasm_emit import WasmFunc, I32, F64
from .layout import *
from .stmt_finally import emit_vm_throw_fin_hook

# Error kind constant matching build_stdlib_new_error() in stdlib_object.py:
# 0="Error", 1="TypeError", 2="RangeError", 3="ReferenceError", 4="SyntaxError", 5="URIError"
ERR_KIND_SYNTAX_ERROR = 4

# Standalone defaults so this module can be imported before layout.py is patched.
OP_EVAL                = globals().get("OP_EVAL",                175)
FN_STDLIB_EVAL_COMPILE = globals().get("FN_STDLIB_EVAL_COMPILE", 141)


def build_stdlib_eval_compile() -> WasmFunc:
    """stdlib_eval_compile(str_id: i32) -> i32.

    Compiles the JS source stored in string `str_id` by appending new bytecode
    starting at `entry_pc = ST_BC_LEN` (without clobbering currently running code).
    Saves and restores compiler state (`ST_CUR_TOK`, `ST_TOK_COUNT`, `ST_IN_FN`,
    `ST_LOC_COUNT`). Terminates the compiled snippet with `OP_RET` so the VM can
    invoke `entry_pc` as a normal call frame:
      - If the last emitted opcode is `OP_SET_RES` or `OP_POP`, overwrites it
        in-place with `OP_RET` so `eval("1 + 2")` returns `3`.
      - Otherwise emits `OP_PUSH_UNDEF` + `OP_RET`.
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

    # 1. Save compiler state (and ST_BC_LEN in BC_END to reclaim bytecode on error)
    f.i32_const(ST_CUR_TOK).i32_load().local_set(OLD_CUR)
    f.i32_const(ST_TOK_COUNT).i32_load().local_set(OLD_CNT)
    f.i32_const(ST_IN_FN).i32_load().local_set(OLD_INFN)
    f.i32_const(ST_LOC_COUNT).i32_load().local_set(OLD_LOC)
    f.i32_const(ST_BC_LEN).i32_load().local_set(BC_END)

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
    """VM handler for OP_EVAL.

    Pops (TA, VA).
      - If TA != TAG_STR: pushes (TA, VA) back unchanged (ES spec: eval(42) === 42).
      - If TA == TAG_STR: compiles string via FN_STDLIB_EVAL_COMPILE(i32(VA)).
        If entry_pc >= 0, pushes a normal VM call frame and jumps to entry_pc.
        If entry_pc < 0, throws a catchable SyntaxError (via finally-hook +
        OP_THROW catch unwind; returns -2 if uncaught with ESP == 0).
    """
    PC, SP, CSP, SSP, ESP = L["PC"], L["SP"], L["CSP"], L["SSP"], L["ESP"]
    CLOS, THIST, THISV = L["CLOS"], L["THIST"], L["THISV"]
    TA, VA, IDX, K = L["TA"], L["VA"], L["IDX"], L["K"]

    pop_a()
    f.local_get(TA).i32_const(TAG_STR).i32_ne().if_()
    # Non-string passthrough: eval(x) === x
    push_val(lambda: f.local_get(TA), lambda: f.local_get(VA))
    f.else_()
    # Compile string to bytecode at entry_pc
    f.local_get(VA).i32_trunc_f64_s().call(FN_STDLIB_EVAL_COMPILE).local_set(IDX)
    f.local_get(IDX).i32_const(0).i32_lt_s().if_()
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

    # Push thrown SyntaxError (TA, VA) onto restored value stack
    push_val(lambda: f.local_get(TA), lambda: f.local_get(VA))
    f.end()
    f.else_()
    # Push normal VM call frame so OP_RET returns directly to eval()'s caller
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
