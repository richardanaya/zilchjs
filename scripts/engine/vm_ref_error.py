"""Standalone VM helper for constructing and throwing a ReferenceError."""

from .wasm_emit import WasmFunc
from .layout import (
    TAG_UNDEF,
    TAG_OBJ,
    TAG_STACK_BASE,
    VAL_STACK_BASE,
    EXC_PC_BASE,
    EXC_SP_BASE,
    EXC_CSP_BASE,
    EXC_BP_BASE,
    FN_STDLIB_NEW_ERROR,
)
from .stmt_finally import emit_vm_throw_fin_hook

# Error kind constants matching build_stdlib_new_error() in stdlib_object.py:
# 0="Error", 1="TypeError", 2="RangeError", 3="ReferenceError", 4="SyntaxError", 5="URIError"
ERR_KIND_REFERENCE_ERROR = 3


def emit_vm_throw_ref_error(f: WasmFunc, L: dict, br_dispatch) -> None:
    """Emit VM bytecode to construct a ReferenceError and throw it via OP_THROW semantics.

    Allocates a `ReferenceError` object via `FN_STDLIB_NEW_ERROR(3, TAG_UNDEF, 0.0)`,
    places `(TAG_OBJ, f64(obj_id))` in `(TA, VA)`, runs `emit_vm_throw_fin_hook` so
    any enclosing `finally` handler intercepts the throw, and otherwise unwinds to
    the top `catch` handler (or returns `-5` on uncaught exception).

    Parameters:
      - `f`: target `WasmFunc` being emitted (the VM dispatch loop).
      - `L`: VM locals dict (`PC`, `SP`, `CSP`, `SSP`, `ESP`, `TA`, `VA`, `K`, `RESI`).
      - `br_dispatch`: zero-arg callable emitting the branch to `$dispatch` at the
        caller's current block nesting depth (or `None` to fall through).
    """
    PC = L["PC"]
    SP = L["SP"]
    CSP = L["CSP"]
    SSP = L["SSP"]
    ESP = L["ESP"]
    TA = L["TA"]
    VA = L["VA"]
    K = L["K"]

    # Construct ReferenceError object: (TA, VA) = (TAG_OBJ, f64(obj_id))
    f.i32_const(ERR_KIND_REFERENCE_ERROR).i32_const(TAG_UNDEF).f64_const(0.0)
    f.call(FN_STDLIB_NEW_ERROR).f64_convert_i32_s().local_set(VA)
    f.i32_const(TAG_OBJ).local_set(TA)

    # Wrap finally-hook + catch-unwind in a block so both paths exit at depth 0
    # and share the caller's `br_dispatch()` without extra depth adjustments.
    f.block()
    # Inside emit_vm_throw_fin_hook there are 2 nested if_() blocks, so br(2)
    # exits the enclosing block() directly to br_dispatch().
    emit_vm_throw_fin_hook(f, L, lambda: f.br(2))

    # Uncaught exception -> return -5
    f.local_get(ESP).i32_eqz().if_().i32_const(-5).ret().end()

    # Unwind to top catch handler (matching OP_THROW)
    f.local_get(ESP).i32_const(1).i32_sub().local_tee(ESP)
    f.i32_const(2).i32_shl().local_set(K)
    f.i32_const(EXC_PC_BASE).local_get(K).i32_add().i32_load().local_set(PC)
    f.i32_const(EXC_SP_BASE).local_get(K).i32_add().i32_load().local_set(SP)
    f.i32_const(EXC_CSP_BASE).local_get(K).i32_add().i32_load().local_set(CSP)
    f.i32_const(EXC_BP_BASE).local_get(K).i32_add().i32_load().local_set(SSP)

    # Push thrown ReferenceError (TA, VA) onto the restored value stack
    f.i32_const(TAG_STACK_BASE).local_get(SP).i32_add().local_get(TA).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(SP).i32_const(3).i32_shl().i32_add()
    f.local_get(VA).f64_store()
    f.local_get(SP).i32_const(1).i32_add().local_set(SP)
    f.end()

    if br_dispatch is not None:
        br_dispatch()
