"""Standalone VM helper for ES5/ES6 ToPrimitive valueOf -> toString fallback and TypeError.

Fixes `S11.6.1_A2.2_T1.js` (#6 and #8) and prevents infinite recursion when
`valueOf()` (or `toString()`) returns a non-primitive object (`TAG_OBJ`,
`TAG_ARR`, `TAG_FN`):
  - Phase 1: First method (`valueOf` for number/default hint, `toString` for
    string hint) returns a non-primitive -> invokes the second method on the
    *original* object (`TOPRIM_OBJ_BASE[csp]`) with `phase = 2`.
  - Phase 2: Second method (or `[Symbol.toPrimitive]`) returns a non-primitive
    (or no second method exists) -> throws `TypeError` (`ERR_KIND_TYPE_ERROR = 1`).

Scratch memory in free Page 3 space (`0x2F9C0..0x2F9EF`, right after
`LHS_SAVED_RVAL_BASE` `0x2F940..0x2F9BF` and before `PROXY_TTAG_BASE` `0x2FA00`):
  - `TOPRIM_PHASE_BASE = 0x2F9C0`  # u8[16]: 0=idle, 1=1st method active, 2=2nd/sym active
  - `TOPRIM_PREF_BASE  = 0x2F9D0`  # u8[16]: prefer_str (0=valueOf first, 1=toString first)
  - `TOPRIM_OBJ_BASE   = 0x2F9E0`  # u8[16]: original obj_id (0..63)

Wiring instructions for `scripts/engine/vm.py`:
  1. Import from `.vm_toprim_fallback`:
       from .vm_toprim_fallback import (
           emit_vm_toprim_mark_phase,
           emit_vm_toprim_ret_hook,
           emit_vm_toprim_clear_phase,
       )
  2. Right before `emit_vm_prim_call(...)` in `vm_toprim_lhs.py`,
     `vm_toprim_binop.py`, and `OP_ADD` in `vm.py`, call:
       emit_vm_toprim_mark_phase(f, L, ARGC, prefer_str_expr)
  3. In `OP_RET` in `vm.py`, right after restoring `PC`, `SSP`, `SP` from
     `CALL_RET_PC` / `CALL_OLD_BP` / `CALL_OLD_SP` and BEFORE `push_val(...)`
     and `emit_vm_binop_lhs_ret_hook(...)`, call:
       emit_vm_toprim_ret_hook(f, L, lambda: f.br(NUM_OPS - 29 + 2))
  4. In `OP_THROW` in `vm.py`, after restoring `CSP` from `EXC_CSP_BASE`, call:
       emit_vm_toprim_clear_phase(f, L)
"""

from .wasm_emit import WasmFunc
from .layout import (
    TAG_UNDEF,
    TAG_OBJ,
    TAG_ARR,
    TAG_FN,
    TAG_STACK_BASE,
    VAL_STACK_BASE,
    OBJ_PTAG_BASE,
    OBJ_PVAL_BASE,
    EXC_PC_BASE,
    EXC_SP_BASE,
    EXC_CSP_BASE,
    EXC_BP_BASE,
    FN_INTERN_IDENT,
    FN_LEAF_PROTO_LOOKUP,
    FN_STDLIB_NEW_ERROR,
)
from .stdlib_object import emit_vm_prim_call
from .stmt_finally import emit_vm_throw_fin_hook
LHS_SAVED_FLAG_BASE = 0x2F920

# Scratch memory (Page 3, 0x2F9C0..0x2F9EF — zero overlap with LHS_SAVED_* or PROXY_*)
TOPRIM_PHASE_BASE = 0x2F9C0  # u8[16]: 0=none, 1=1st method, 2=2nd method / Symbol.toPrimitive
TOPRIM_PREF_BASE  = 0x2F9D0  # u8[16]: 0=number/default (valueOf->toString), 1=string (toString->valueOf)
TOPRIM_OBJ_BASE   = 0x2F9E0  # u8[16]: original obj_id (0..63)

# Interning scratch (shared with stdlib_object.py / stdlib_toprim_sym.py)
TOPRIM_SCRATCH = 0x2F700
ERR_KIND_TYPE_ERROR = 1


def _emit_lookup_named_method(
    f: WasmFunc,
    name: str,
    obj_local: int,
    sym_local: int,
    slot_local: int,
    out_fn_local: int,
) -> None:
    """Look up a `TAG_FN` method `name` on `obj_local` via prototype chain.

    Writes `fn_id` (or `128 + clos_id`) into `out_fn_local` if found, else `-1`.
    """
    f.i32_const(-1).local_set(out_fn_local)
    for idx, ch in enumerate(name.encode("ascii")):
        f.i32_const(TOPRIM_SCRATCH + idx).i32_const(ch).i32_store8()
    f.i32_const(TOPRIM_SCRATCH).i32_const(len(name)).call(FN_INTERN_IDENT).local_set(sym_local)
    f.local_get(obj_local).local_get(sym_local).call(FN_LEAF_PROTO_LOOKUP).local_tee(slot_local)
    f.i32_const(0).i32_ge_s().if_()
    f.i32_const(OBJ_PTAG_BASE).local_get(slot_local).i32_add().i32_load8_u()
    f.i32_const(TAG_FN).i32_eq().if_()
    f.i32_const(OBJ_PVAL_BASE).local_get(slot_local).i32_const(3).i32_shl().i32_add()
    f.f64_load().i32_trunc_f64_s().local_set(out_fn_local)
    f.end().end()


def emit_vm_toprim_mark_phase(
    f: WasmFunc,
    L: dict,
    obj_local: int,
    prefer_str_expr=None,
    phase: int = 1,
) -> None:
    """Record ToPrimitive state for the current `CSP` frame right before `emit_vm_prim_call`.

    Stores:
      - `TOPRIM_PHASE_BASE[CSP] = phase` (1 for first method, 2 for second / Symbol.toPrimitive)
      - `TOPRIM_PREF_BASE[CSP]  = prefer_str` (0 or 1)
      - `TOPRIM_OBJ_BASE[CSP]   = obj_local` (original object id)
    """
    CSP = L["CSP"]

    f.i32_const(TOPRIM_PHASE_BASE).local_get(CSP).i32_add().i32_const(phase).i32_store8()
    f.i32_const(TOPRIM_PREF_BASE).local_get(CSP).i32_add()
    if prefer_str_expr is None:
        f.i32_const(0)
    elif callable(prefer_str_expr):
        prefer_str_expr()
    else:
        f.i32_const(1 if prefer_str_expr else 0)
    f.i32_store8()
    f.i32_const(TOPRIM_OBJ_BASE).local_get(CSP).i32_add().local_get(obj_local).i32_store8()


def emit_vm_toprim_clear_phase(f: WasmFunc, L: dict) -> None:
    """Clear active ToPrimitive phase and LHS-saved flag for `CSP..15` (all unwound frames).

    Call in `OP_THROW` after unwinding `CSP` from `EXC_CSP_BASE` so an exception
    thrown inside `valueOf()` / `toString()` never leaves stale ToPrimitive state
    in any unwound frame above `CSP`.
    """
    CSP, K = L["CSP"], L["K"]
    f.local_get(CSP).local_set(K)
    f.block().loop()
    f.local_get(K).i32_const(16).i32_ge_s().br_if(1)
    f.i32_const(TOPRIM_PHASE_BASE).local_get(K).i32_add().i32_const(0).i32_store8()
    f.i32_const(LHS_SAVED_FLAG_BASE).local_get(K).i32_add().i32_const(0).i32_store8()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()


def emit_vm_toprim_ret_hook(f: WasmFunc, L: dict, br_dispatch) -> None:
    """OP_RET hook: handle non-primitive return values from `valueOf()` / `toString()`.

    Call in `OP_RET` immediately after restoring `PC`, `SSP`, `SP` from
    `CALL_RET_PC` / `CALL_OLD_BP` / `CALL_OLD_SP`, and BEFORE `push_val(TA, VA)`
    and `emit_vm_binop_lhs_ret_hook(f, L, push_val)`.

    Behavior when `TOPRIM_PHASE_BASE[CSP] != 0`:
      1. Clears `TOPRIM_PHASE_BASE[CSP] = 0`.
      2. If `TA` is a primitive (not `TAG_OBJ`, `TAG_ARR`, `TAG_FN`), falls through
         to normal `OP_RET` (`push_val` + `emit_vm_binop_lhs_ret_hook` + re-run op).
      3. If `TA` is a non-primitive:
         - If `phase == 1`: looks up the fallback method (`toString` if `pref == 0`,
           else `valueOf`) on `TOPRIM_OBJ_BASE[CSP]`. If found, sets `phase = 2`,
           invokes it via `emit_vm_prim_call(f, L, SP, PSYM, ARGC, ret_pc_delta=0)`
           (reusing `SP` and `PC` already restored to the binary opcode), and
           branches to `$dispatch` via `br_dispatch()`.
         - Otherwise (`phase == 2` or no fallback method): clears
           `LHS_SAVED_FLAG_BASE[CSP]`, constructs `TypeError`, runs
           `emit_vm_throw_fin_hook`, unwinds to the top `catch` handler (or returns
           `-5` on uncaught exception), and branches to `$dispatch`.
    """
    PC = L["PC"]
    SP = L["SP"]
    CSP = L["CSP"]
    SSP = L["SSP"]
    ESP = L["ESP"]
    TA = L["TA"]
    VA = L["VA"]
    K = L["K"]
    IDX = L["IDX"]
    ARGC = L["ARGC"]
    PSYM = L["PSYM"]

    # IDX = TOPRIM_PHASE_BASE[CSP]
    f.i32_const(TOPRIM_PHASE_BASE).local_get(CSP).i32_add().i32_load8_u().local_tee(IDX)
    f.if_()
    # Always clear phase first so we can never loop infinitely
    f.i32_const(TOPRIM_PHASE_BASE).local_get(CSP).i32_add().i32_const(0).i32_store8()

    # Check if return value TA is non-primitive (TAG_OBJ | TAG_ARR | TAG_FN)
    f.local_get(TA).i32_const(TAG_OBJ).i32_eq()
    f.local_get(TA).i32_const(TAG_ARR).i32_eq().i32_or()
    f.local_get(TA).i32_const(TAG_FN).i32_eq().i32_or()
    f.if_()

    # Single outer block so both fallback-call and TypeError paths share one
    # br_dispatch() at exact nesting depth +2 (inside the two enclosing if_ blocks).
    f.block()

    # If phase == 1, try fallback method on original object
    f.local_get(IDX).i32_const(1).i32_eq().if_()
    f.i32_const(TOPRIM_OBJ_BASE).local_get(CSP).i32_add().i32_load8_u().local_set(ARGC)
    f.i32_const(TOPRIM_PREF_BASE).local_get(CSP).i32_add().i32_load8_u().if_()
    # pref == 1 (toString was tried first) -> fallback to valueOf
    _emit_lookup_named_method(f, "valueOf", ARGC, K, IDX, PSYM)
    f.else_()
    # pref == 0 (valueOf was tried first) -> fallback to toString
    _emit_lookup_named_method(f, "toString", ARGC, K, IDX, PSYM)
    f.end()

    f.local_get(PSYM).i32_const(0).i32_ge_s().if_()
    f.i32_const(TOPRIM_PHASE_BASE).local_get(CSP).i32_add().i32_const(2).i32_store8()
    emit_vm_prim_call(f, L, SP, PSYM, ARGC, ret_pc_delta=0)
    f.br(2)  # exit if_(PSYM>=0), if_(phase==1), and outer block -> br_dispatch()
    f.end()
    f.end()

    # Phase 2 returned non-primitive, or no fallback method exists -> throw TypeError
    f.i32_const(LHS_SAVED_FLAG_BASE).local_get(CSP).i32_add().i32_const(0).i32_store8()
    f.i32_const(ERR_KIND_TYPE_ERROR).i32_const(TAG_UNDEF).f64_const(0.0)
    f.call(FN_STDLIB_NEW_ERROR).f64_convert_i32_s().local_set(VA)
    f.i32_const(TAG_OBJ).local_set(TA)

    f.block()
    emit_vm_throw_fin_hook(f, L, lambda: f.br(2))
    f.local_get(ESP).i32_eqz().if_().i32_const(-5).ret().end()
    f.local_get(ESP).i32_const(1).i32_sub().local_tee(ESP)
    f.i32_const(2).i32_shl().local_set(K)
    f.i32_const(EXC_PC_BASE).local_get(K).i32_add().i32_load().local_set(PC)
    f.i32_const(EXC_SP_BASE).local_get(K).i32_add().i32_load().local_set(SP)
    f.i32_const(EXC_CSP_BASE).local_get(K).i32_add().i32_load().local_set(CSP)
    f.i32_const(EXC_BP_BASE).local_get(K).i32_add().i32_load().local_set(SSP)
    f.i32_const(TAG_STACK_BASE).local_get(SP).i32_add().local_get(TA).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(SP).i32_const(3).i32_shl().i32_add()
    f.local_get(VA).f64_store()
    f.local_get(SP).i32_const(1).i32_add().local_set(SP)
    f.end()

    f.end()  # end outer block
    br_dispatch()

    f.end()
    f.end()
