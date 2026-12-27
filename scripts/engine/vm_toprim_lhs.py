"""Standalone VM helper for LHS ToPrimitive (valueOf / toString) in binary ops."""

from .wasm_emit import WasmFunc
from .layout import TAG_OBJ, TAG_FN, FN_STDLIB_FIND_PRIM_METHOD
from .vm_toprim_sym_hint import emit_vm_prim_call_with_hint
from .vm_toprim_fallback import emit_vm_toprim_mark_phase
from .vm_fn_props import emit_vm_fn_find_prim

NUM_OPS = 210

# Per-call-frame (indexed by CSP, up to 16 nested frames) scratch tables in Page 3
# right after TOPRIM_SCRATCH (0x2F700..0x2F70F) to preserve RHS across LHS ToPrimitive calls.
LHS_SAVED_FLAG_BASE = 0x2F920  # u8[16]: 1 if frame must re-push saved RHS on OP_RET
LHS_SAVED_RTAG_BASE = 0x2F930  # u8[16]: saved RHS tag (TB)
LHS_SAVED_RVAL_BASE = 0x2F940  # f64[16]: saved RHS f64 payload (VB), 0x2F940..0x2F9BF


def emit_vm_binop_lhs_toprim(
    f: WasmFunc,
    L: dict,
    op_num: int,
    prefer_str_expr=None,
    num_ops: int = NUM_OPS,
    hint: str = "number",
):
    """Emit LHS ToPrimitive check for binary opcodes (OP_ADD, OP_SUB, OP_MUL, OP_DIV, OP_MOD, OP_LT..OP_GE).

    Preconditions:
      - `SP` has been decremented by 1 and points at the RHS stack slot.
      - `RESI` holds `SP - 1` and points at the LHS stack slot.
      - `TA, VA` hold the LHS tag and raw f64 payload (before `FN_LEAF_TO_NUMBER`).
      - `TB, VB` hold the RHS tag and raw f64 payload (before `FN_LEAF_TO_NUMBER`).
      - `PC` has already advanced past the 1-byte opcode (so `ret_pc_delta=-1` re-executes it).

    Handles both `TAG_OBJ` (via `FN_STDLIB_FIND_PRIM_METHOD`) and `TAG_FN` (via
    `emit_vm_fn_find_prim`). If a callable method (`PSYM >= 0`) is found, saves
    `(TB, VB)` into the per-frame LHS scratch slot at `CSP`, marks ToPrimitive
    phase/hint, pushes a VM call frame via `emit_vm_prim_call_with_hint` so the
    return value lands in the LHS slot (`RESI`) and the binary opcode re-runs,
    then branches directly to `$dispatch` (`br(num_ops - op_num + 2)`).

    For `OP_ADD` (`op_num == 9`), `vm.py` checks RHS `TAG_OBJ` inline without
    calling `emit_vm_binop_rhs_toprim`, so this helper also handles RHS `TAG_FN`
    when `op_num == 9` (after LHS checks fall through).

    Pair with `emit_vm_binop_lhs_ret_hook(f, L, push_val)` in `OP_RET` right after pushing
    the return value so the saved RHS is restored on top of the LHS primitive before the
    binary opcode re-executes.
    """
    CSP = L["CSP"]
    RESI = L["RESI"]
    TA = L["TA"]
    VA = L["VA"]
    TB = L["TB"]
    VB = L["VB"]
    ARGC = L["ARGC"]
    PSYM = L["PSYM"]

    f.local_get(TA).i32_const(TAG_OBJ).i32_eq().if_()
    f.local_get(VA).i32_trunc_f64_s().local_tee(ARGC)
    if prefer_str_expr is None:
        f.i32_const(0)
    elif callable(prefer_str_expr):
        prefer_str_expr()
    else:
        f.i32_const(1 if prefer_str_expr else 0)
    f.call(FN_STDLIB_FIND_PRIM_METHOD).local_tee(PSYM)
    f.i32_const(0).i32_ge_s().if_()
    # Preserve RHS (TB, VB) in per-frame scratch indexed by current CSP (before call push)
    f.i32_const(LHS_SAVED_FLAG_BASE).local_get(CSP).i32_add().i32_const(1).i32_store8()
    f.i32_const(LHS_SAVED_RTAG_BASE).local_get(CSP).i32_add().local_get(TB).i32_store8()
    f.i32_const(LHS_SAVED_RVAL_BASE).local_get(CSP).i32_const(3).i32_shl().i32_add()
    f.local_get(VB).f64_store()
    # Invoke Symbol.toPrimitive/valueOf/toString with return landing in LHS slot (RESI) and PC -= 1
    emit_vm_toprim_mark_phase(f, L, ARGC, prefer_str_expr=prefer_str_expr, phase=1, hint=hint)
    emit_vm_prim_call_with_hint(f, L, RESI, PSYM, ARGC, hint=hint, ret_pc_delta=-1)
    f.br(num_ops - op_num + 2)
    f.end().end()

    # LHS TAG_FN own valueOf / toString
    f.local_get(TA).i32_const(TAG_FN).i32_eq().if_()
    f.local_get(VA).i32_trunc_f64_s().local_set(ARGC)
    emit_vm_fn_find_prim(f, L, ARGC, prefer_str_expr)
    f.local_get(PSYM).i32_const(0).i32_ge_s().if_()
    f.i32_const(LHS_SAVED_FLAG_BASE).local_get(CSP).i32_add().i32_const(1).i32_store8()
    f.i32_const(LHS_SAVED_RTAG_BASE).local_get(CSP).i32_add().local_get(TB).i32_store8()
    f.i32_const(LHS_SAVED_RVAL_BASE).local_get(CSP).i32_const(3).i32_shl().i32_add()
    f.local_get(VB).f64_store()
    emit_vm_toprim_mark_phase(f, L, ARGC, prefer_str_expr=prefer_str_expr, phase=1, hint=hint, is_fn=True)
    emit_vm_prim_call_with_hint(f, L, RESI, PSYM, ARGC, hint=hint, ret_pc_delta=-1, this_tag=TAG_FN)
    f.br(num_ops - op_num + 2)
    f.end().end()

    # OP_ADD (op 9) in vm.py handles RHS TAG_OBJ inline without calling emit_vm_binop_rhs_toprim,
    # so handle RHS TAG_FN here after LHS ToPrimitive has completed or fallen through.
    if op_num == 9:
        SP = L["SP"]
        f.local_get(TB).i32_const(TAG_FN).i32_eq().if_()
        f.local_get(VB).i32_trunc_f64_s().local_set(ARGC)
        emit_vm_fn_find_prim(f, L, ARGC, prefer_str_expr)
        f.local_get(PSYM).i32_const(0).i32_ge_s().if_()
        emit_vm_toprim_mark_phase(f, L, ARGC, prefer_str_expr=prefer_str_expr, phase=1, hint=hint, is_fn=True)
        emit_vm_prim_call_with_hint(f, L, SP, PSYM, ARGC, hint=hint, ret_pc_delta=-1, this_tag=TAG_FN)
        f.br(num_ops - op_num + 2)
        f.end().end()


def emit_vm_binop_lhs_ret_hook(f: WasmFunc, L: dict, push_val):
    """OP_RET hook: if returning from an LHS ToPrimitive call, re-push the saved RHS.

    Call in `OP_RET` immediately after `push_val(TA, VA)` (when `CSP` has already been
    decremented to the returning frame's index and the LHS primitive is at `SP - 1`).
    """
    CSP = L["CSP"]

    f.i32_const(LHS_SAVED_FLAG_BASE).local_get(CSP).i32_add().i32_load8_u().if_()
    f.i32_const(LHS_SAVED_FLAG_BASE).local_get(CSP).i32_add().i32_const(0).i32_store8()
    push_val(
        lambda: f.i32_const(LHS_SAVED_RTAG_BASE).local_get(CSP).i32_add().i32_load8_u(),
        lambda: f.i32_const(LHS_SAVED_RVAL_BASE).local_get(CSP).i32_const(3).i32_shl().i32_add().f64_load(),
    )
    f.end()
