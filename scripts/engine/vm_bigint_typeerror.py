"""Standalone VM helper for throwing TypeError on mixed BigInt/non-BigInt binary arithmetic."""

from .wasm_emit import WasmFunc
from .layout import (
    TAG_UNDEF,
    TAG_STR,
    TAG_OBJ,
    TAG_BIGINT,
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
ERR_KIND_TYPE_ERROR = 1


def emit_vm_throw_type_error(f: WasmFunc, L: dict, br_dispatch=None) -> None:
    """Emit VM bytecode to construct a TypeError and throw it via OP_THROW semantics.

    Allocates a `TypeError` object via `FN_STDLIB_NEW_ERROR(1, TAG_UNDEF, 0.0)`,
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

    # Construct TypeError object: (TA, VA) = (TAG_OBJ, f64(obj_id))
    f.i32_const(ERR_KIND_TYPE_ERROR).i32_const(TAG_UNDEF).f64_const(0.0)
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

    # Push thrown TypeError (TA, VA) onto the restored value stack
    f.i32_const(TAG_STACK_BASE).local_get(SP).i32_add().local_get(TA).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(SP).i32_const(3).i32_shl().i32_add()
    f.local_get(VA).f64_store()
    f.local_get(SP).i32_const(1).i32_add().local_set(SP)
    f.end()

    if br_dispatch is not None:
        br_dispatch()


def emit_vm_check_bigint_mix(
    f: WasmFunc,
    L: dict,
    allow_str: bool = False,
    br_dispatch=None,
) -> None:
    """Guard binary arithmetic ops (`OP_ADD`, `OP_SUB`, `OP_MUL`, `OP_DIV`, `OP_MOD`)
    against mixing `TAG_BIGINT` with non-`TAG_BIGINT` operands.

    When `(TA == TAG_BIGINT) != (TB == TAG_BIGINT)` — except when `allow_str=True`
    (for `OP_ADD`) and the other operand is `TAG_STR` — throws a `TypeError`
    (`FN_STDLIB_NEW_ERROR(1, TAG_UNDEF, 0.0)`) via `emit_vm_throw_type_error`.

    Parameters:
      - `f`: target `WasmFunc` being emitted (the VM dispatch loop).
      - `L`: VM locals dict (`TA`, `TB`, `PC`, `SP`, `CSP`, `SSP`, `ESP`, `VA`, `K`, `RESI`).
      - `allow_str`: set `True` for `OP_ADD` so `BigInt + string` / `string + BigInt`
        falls through to string concatenation instead of throwing.
      - `br_dispatch`: zero-arg callable emitting the branch to `$dispatch` from
        inside the guard's `if_()` block (1 level deeper than the caller), or `None`.
    """
    TA = L["TA"]
    TB = L["TB"]

    # Check (TA == TAG_BIGINT) != (TB == TAG_BIGINT)
    f.local_get(TA).i32_const(TAG_BIGINT).i32_eq()
    f.local_get(TB).i32_const(TAG_BIGINT).i32_eq()
    f.i32_ne()
    if allow_str:
        # Exclude OP_ADD when the non-BigInt operand is TAG_STR
        f.local_get(TA).i32_const(TAG_STR).i32_ne().i32_and()
        f.local_get(TB).i32_const(TAG_STR).i32_ne().i32_and()

    f.if_()
    emit_vm_throw_type_error(f, L, br_dispatch)
    f.end()
