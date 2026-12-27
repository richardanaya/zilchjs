"""Standalone VM helper for RHS ToPrimitive (valueOf / toString) in binary ops."""

from .wasm_emit import WasmFunc
from .layout import TAG_OBJ, TAG_FN, FN_STDLIB_FIND_PRIM_METHOD
from .vm_toprim_sym_hint import emit_vm_prim_call_with_hint
from .vm_toprim_fallback import emit_vm_toprim_mark_phase
from .vm_fn_props import emit_vm_fn_find_prim

NUM_OPS = 210


def emit_vm_binop_rhs_toprim(
    f: WasmFunc,
    L: dict,
    op_num: int,
    prefer_str_expr=None,
    num_ops: int = NUM_OPS,
    hint: str = "number",
):
    """Emit RHS ToPrimitive check for binary opcodes (OP_ADD, OP_SUB, OP_MUL, OP_DIV, OP_LT..OP_GE).

    Preconditions:
      - `SP` has been decremented by 1 and points at the RHS stack slot.
      - `TB` holds the RHS tag and `VB` holds the raw RHS f64 payload (before `FN_LEAF_TO_NUMBER`).
      - `PC` has already advanced past the 1-byte opcode (so `ret_pc_delta=-1` re-executes it).

    Handles both `TAG_OBJ` (via `FN_STDLIB_FIND_PRIM_METHOD`) and `TAG_FN` (via
    `emit_vm_fn_find_prim`). If a callable method (`PSYM >= 0`) is found, marks
    ToPrimitive phase/hint, pushes a VM call frame via `emit_vm_prim_call_with_hint`
    so the return value lands in the RHS slot (`SP`) and the binary opcode re-runs,
    then branches directly to `$dispatch` (`br(num_ops - op_num + 2)`).
    """
    SP = L["SP"]
    TB = L["TB"]
    VB = L["VB"]
    ARGC = L["ARGC"]
    PSYM = L["PSYM"]

    f.local_get(TB).i32_const(TAG_OBJ).i32_eq().if_()
    f.local_get(VB).i32_trunc_f64_s().local_tee(ARGC)
    if prefer_str_expr is None:
        f.i32_const(0)
    elif callable(prefer_str_expr):
        prefer_str_expr()
    else:
        f.i32_const(1 if prefer_str_expr else 0)
    f.call(FN_STDLIB_FIND_PRIM_METHOD).local_tee(PSYM)
    f.i32_const(0).i32_ge_s().if_()
    emit_vm_toprim_mark_phase(f, L, ARGC, prefer_str_expr=prefer_str_expr, phase=1, hint=hint)
    emit_vm_prim_call_with_hint(f, L, SP, PSYM, ARGC, hint=hint, ret_pc_delta=-1)
    f.br(num_ops - op_num + 2)
    f.end().end()

    # RHS TAG_FN own valueOf / toString
    f.local_get(TB).i32_const(TAG_FN).i32_eq().if_()
    f.local_get(VB).i32_trunc_f64_s().local_set(ARGC)
    emit_vm_fn_find_prim(f, L, ARGC, prefer_str_expr)
    f.local_get(PSYM).i32_const(0).i32_ge_s().if_()
    emit_vm_toprim_mark_phase(f, L, ARGC, prefer_str_expr=prefer_str_expr, phase=1, hint=hint, is_fn=True)
    emit_vm_prim_call_with_hint(f, L, SP, PSYM, ARGC, hint=hint, ret_pc_delta=-1, this_tag=TAG_FN)
    f.br(num_ops - op_num + 2)
    f.end().end()
