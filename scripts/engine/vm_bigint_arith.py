"""Standalone VM helper for BigInt binary arithmetic (OP_ADD, OP_SUB, OP_MUL, OP_DIV, OP_MOD)."""

from .wasm_emit import WasmFunc
from .layout import (
    TAG_UNDEF,
    TAG_OBJ,
    TAG_BIGINT,
    TAG_STACK_BASE,
    VAL_STACK_BASE,
    EXC_PC_BASE,
    EXC_SP_BASE,
    EXC_CSP_BASE,
    EXC_BP_BASE,
    FN_STDLIB_NEW_ERROR,
    OP_ADD,
    OP_SUB,
    OP_MUL,
    OP_DIV,
    OP_MOD,
)
from .stmt_finally import emit_vm_throw_fin_hook

# Error kind constants matching build_stdlib_new_error() in stdlib_object.py:
# 0="Error", 1="TypeError", 2="RangeError", 3="ReferenceError", 4="SyntaxError", 5="URIError"
ERR_KIND_RANGE_ERROR = 2


def _emit_throw_range_error(f: WasmFunc, L: dict) -> None:
    """Emit VM bytecode to construct and throw a RangeError (leaving caller to br_dispatch)."""
    PC = L["PC"]
    SP = L["SP"]
    CSP = L["CSP"]
    SSP = L["SSP"]
    ESP = L["ESP"]
    TA = L["TA"]
    VA = L["VA"]
    K = L["K"]

    # Construct RangeError object: (TA, VA) = (TAG_OBJ, f64(obj_id))
    f.i32_const(ERR_KIND_RANGE_ERROR).i32_const(TAG_UNDEF).f64_const(0.0)
    f.call(FN_STDLIB_NEW_ERROR).f64_convert_i32_s().local_set(VA)
    f.i32_const(TAG_OBJ).local_set(TA)

    # Wrap finally-hook + catch-unwind in a block so both paths exit at depth 0
    f.block()
    # Inside emit_vm_throw_fin_hook there are 2 nested if_() blocks, so br(2)
    # exits the enclosing block() directly.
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

    # Push thrown RangeError (TA, VA) onto the restored value stack
    f.i32_const(TAG_STACK_BASE).local_get(SP).i32_add().local_get(TA).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(SP).i32_const(3).i32_shl().i32_add()
    f.local_get(VA).f64_store()
    f.local_get(SP).i32_const(1).i32_add().local_set(SP)
    f.end()


def emit_vm_bigint_binop(f: WasmFunc, L: dict, op_code: int, br_dispatch) -> None:
    """Emit BigInt fast-path for binary arithmetic opcodes (OP_ADD..OP_MOD).

    Handles `TA == TAG_BIGINT && TB == TAG_BIGINT`:
      - Stores the result with tag `TAG_BIGINT` at stack slot `RESI`.
      - For `OP_DIV`, truncates the quotient toward zero (`f64.trunc`) and
        throws `RangeError` (`ERR_KIND = 2`) if `VB == 0.0`.
      - For `OP_MOD`, computes `VA - trunc(VA / VB) * VB` and throws
        `RangeError` (`ERR_KIND = 2`) if `VB == 0.0`.
      - Invokes `br_dispatch()` (when not `None`) at nesting depth +1 (inside
        the `if (TA == TAG_BIGINT && TB == TAG_BIGINT)` block).

    Parameters:
      - `f`: target `WasmFunc` being emitted (the VM dispatch loop).
      - `L`: VM locals dict (`PC`, `SP`, `CSP`, `SSP`, `ESP`, `TA`, `TB`, `VA`, `VB`, `K`, `RESI`).
      - `op_code`: one of `OP_ADD`, `OP_SUB`, `OP_MUL`, `OP_DIV`, `OP_MOD`.
      - `br_dispatch`: zero-arg callable emitting the branch to `$dispatch` from
        inside the BigInt `if_()` block (depth +1 from caller), or `None`.
    """
    if op_code not in (OP_ADD, OP_SUB, OP_MUL, OP_DIV, OP_MOD):
        raise ValueError(f"Unsupported BigInt binary opcode: {op_code}")

    TA = L["TA"]
    TB = L["TB"]
    VA = L["VA"]
    VB = L["VB"]
    RESI = L["RESI"]

    f.local_get(TA).i32_const(TAG_BIGINT).i32_eq()
    f.local_get(TB).i32_const(TAG_BIGINT).i32_eq()
    f.i32_and().if_()

    if op_code in (OP_DIV, OP_MOD):
        f.local_get(VB).f64_const(0.0).f64_eq().if_()
        _emit_throw_range_error(f, L)
        f.else_()
        f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_BIGINT).i32_store8()
        f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add()
        if op_code == OP_DIV:
            # Truncate toward zero and normalize -0.0 to +0.0
            f.local_get(VA).local_get(VB).f64_div().f64_trunc().f64_const(0.0).f64_add()
        else:
            # Remainder: VA - trunc(VA / VB) * VB, normalized for -0.0
            f.local_get(VA)
            f.local_get(VA).local_get(VB).f64_div().f64_trunc()
            f.local_get(VB).f64_mul().f64_sub().f64_const(0.0).f64_add()
        f.f64_store()
        f.end()
    else:
        f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_BIGINT).i32_store8()
        f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add()
        if op_code == OP_ADD:
            f.local_get(VA).local_get(VB).f64_add()
        elif op_code == OP_SUB:
            f.local_get(VA).local_get(VB).f64_sub()
        elif op_code == OP_MUL:
            f.local_get(VA).local_get(VB).f64_mul()
        f.f64_store()

    if br_dispatch is not None:
        br_dispatch()
    f.end()
