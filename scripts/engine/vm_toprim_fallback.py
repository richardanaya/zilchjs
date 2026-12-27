"""Standalone VM helper for ES5/ES6 ToPrimitive valueOf -> toString fallback,
`[Symbol.toPrimitive]` getter/method chaining, and TypeError.

Fixes `S11.6.1_A2.2_T1.js` (#6 and #8), `coerce-symbol-to-prim-err.js`,
`coerce-symbol-to-prim-return-obj.js`, and `get-symbol-to-prim-err.js`, and
prevents infinite recursion when `valueOf()` (or `toString()`) returns a
non-primitive object (`TAG_OBJ`, `TAG_ARR`, `TAG_FN`, `TAG_PROXY`):
  - Phase 1: First ordinary method (`valueOf` for number/default hint, `toString`
    for string hint) returns a non-primitive -> invokes the second method on the
    *original* object/function (`TOPRIM_OBJ_BASE[csp]`) with `phase = 2`.
  - Phase 2: Second ordinary method (or `[Symbol.toPrimitive]` method) returns a
    non-primitive (or no second method exists) -> throws `TypeError`
    (`ERR_KIND_TYPE_ERROR = 1`).
  - Phase 3: `[Symbol.toPrimitive]` `TAG_ACCESSOR` getter returns:
      * `TAG_FN`: invokes returned `exoticToPrim` with `this = saved_obj`,
        `arg0 = saved_hint`, and `phase = 2` (preserving `LHS_SAVED_FLAG_BASE`).
      * `TAG_UNDEF` / `TAG_NULL`: per ES6 `GetMethod`, falls back to
        `OrdinaryToPrimitive` (`valueOf`/`toString`, or default `"[object Object]"`).
      * Any other non-callable value: throws `TypeError`.

Scratch memory in free Page 3 space (`0x2F9C0..0x2F9FF`, right after
`LHS_SAVED_RVAL_BASE` `0x2F940..0x2F9BF` and before `PROXY_TTAG_BASE` `0x2FA00`):
  - `TOPRIM_PHASE_BASE = 0x2F9C0`  # u8[16]: 0=idle, 1=1st method, 2=2nd/@@toPrim fn, 3=@@toPrim getter
  - `TOPRIM_PREF_BASE  = 0x2F9D0`  # u8[16]: bit 0=prefer_str (0=valueOf, 1=toString), bit 1=is_fn
  - `TOPRIM_OBJ_BASE   = 0x2F9E0`  # u8[16]: original obj_id / fn_val
  - `TOPRIM_HINT_BASE  = 0x2F9F0`  # u8[16]: hint code (0="default", 1="number", 2="string")
"""

from .wasm_emit import WasmFunc, I32
from .layout import (
    TAG_UNDEF,
    TAG_NULL,
    TAG_STR,
    TAG_OBJ,
    TAG_ARR,
    TAG_FN,
    TAG_PROXY,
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
    FN_LEAF_TO_STRING,
    FN_STDLIB_NEW_ERROR,
)
from .vm_toprim_sym_hint import (
    TOPRIM_CALL_KIND_ADDR,
    TOPRIM_KIND_ORDINARY,
    TOPRIM_KIND_SYM_FN,
    TOPRIM_KIND_SYM_GETTER,
    emit_vm_prim_call_with_hint,
)
from .vm_fn_props import emit_vm_fn_find_named
from .stmt_finally import emit_vm_throw_fin_hook

LHS_SAVED_FLAG_BASE = 0x2F920

# Scratch memory (Page 3, 0x2F9C0..0x2F9FF — zero overlap with LHS_SAVED_* or PROXY_* at 0x2FA00)
TOPRIM_PHASE_BASE = 0x2F9C0  # u8[16]: 0=none, 1=1st method, 2=2nd/@@toPrim fn, 3=@@toPrim getter
TOPRIM_PREF_BASE  = 0x2F9D0  # u8[16]: bit 0=prefer_str (0=valueOf->toString, 1=toString->valueOf), bit 1=is_fn
TOPRIM_OBJ_BASE   = 0x2F9E0  # u8[16]: original obj_id / fn_val
TOPRIM_HINT_BASE  = 0x2F9F0  # u8[16]: 0="default", 1="number", 2="string"

# Interning scratch (shared with stdlib_object.py / vm_toprim_sym_hint.py)
TOPRIM_SCRATCH = 0x2F700
ERR_KIND_TYPE_ERROR = 1

_HINT_CODES = {"default": 0, "number": 1, "string": 2}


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
    hint: str = "default",
    is_fn: bool = False,
) -> None:
    """Record ToPrimitive state for the current `CSP` frame right before `emit_vm_prim_call_with_hint`.

    Called BEFORE `emit_vm_prim_call_with_hint` increments `CSP`, so indexing at
    `CSP` matches `OP_RET` after `CSP -= 1`.

    Stores:
      - `TOPRIM_PHASE_BASE[CSP]`:
          * `3` if `TOPRIM_CALL_KIND_ADDR == TOPRIM_KIND_SYM_GETTER` (2)
          * `2` if `TOPRIM_CALL_KIND_ADDR == TOPRIM_KIND_SYM_FN` (1)
          * `phase` (default `1`) otherwise (or when `is_fn=True`)
      - `TOPRIM_PREF_BASE[CSP]`: `prefer_str | (2 if is_fn else 0)`
      - `TOPRIM_OBJ_BASE[CSP]`: `obj_local` (original obj_id or fn_val)
      - `TOPRIM_HINT_BASE[CSP]`: hint code (`0="default"`, `1="number"`, `2="string"`)
    """
    CSP = L["CSP"]

    f.i32_const(TOPRIM_PHASE_BASE).local_get(CSP).i32_add()
    if is_fn:
        f.i32_const(phase)
    else:
        f.i32_const(TOPRIM_CALL_KIND_ADDR).i32_load8_u().i32_const(TOPRIM_KIND_SYM_GETTER).i32_eq().if_(I32)
        f.i32_const(3)
        f.else_()
        f.i32_const(TOPRIM_CALL_KIND_ADDR).i32_load8_u().i32_const(TOPRIM_KIND_SYM_FN).i32_eq().if_(I32)
        f.i32_const(2)
        f.else_()
        f.i32_const(phase)
        f.end()
        f.end()
    f.i32_store8()

    f.i32_const(TOPRIM_PREF_BASE).local_get(CSP).i32_add()
    if prefer_str_expr is None:
        f.i32_const(2 if is_fn else 0)
    elif callable(prefer_str_expr):
        prefer_str_expr()
        if is_fn:
            f.i32_const(2).i32_or()
    else:
        f.i32_const((1 if prefer_str_expr else 0) | (2 if is_fn else 0))
    f.i32_store8()

    f.i32_const(TOPRIM_OBJ_BASE).local_get(CSP).i32_add().local_get(obj_local).i32_store8()

    hint_code = _HINT_CODES.get(hint, 0)
    f.i32_const(TOPRIM_HINT_BASE).local_get(CSP).i32_add().i32_const(hint_code).i32_store8()


def emit_vm_toprim_clear_phase(f: WasmFunc, L: dict) -> None:
    """Clear active ToPrimitive phase and LHS-saved flag for `CSP..15` (all unwound frames).

    Call in `OP_THROW` after unwinding `CSP` from `EXC_CSP_BASE` so an exception
    thrown inside `valueOf()` / `toString()` / `[Symbol.toPrimitive]` never
    leaves stale ToPrimitive state in any unwound frame above `CSP`.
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
    """OP_RET hook: handle `[Symbol.toPrimitive]` getters and non-primitive returns.

    Call in `OP_RET` immediately after restoring `PC`, `SSP`, `SP` from
    `CALL_RET_PC` / `CALL_OLD_BP` / `CALL_OLD_SP`, and BEFORE `push_val(TA, VA)`
    and `emit_vm_binop_lhs_ret_hook(f, L, push_val)`.
    Calls `br_dispatch()` at exact nesting depth +2.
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
    f.if_()       # D1: $phase_active
    # Always clear phase first so we can never loop infinitely
    f.i32_const(TOPRIM_PHASE_BASE).local_get(CSP).i32_add().i32_const(0).i32_store8()

    f.block()     # D2: $fallthrough  (exits past br_dispatch -> normal push_val + lhs_ret_hook)
    f.block()     # D3: $dispatch_now (exits to br_dispatch at exact nesting depth +2)
    f.block()     # D4: $throw_te     (exits to TypeError throw handler -> $dispatch_now)

    # --- Phase 3: returning from [Symbol.toPrimitive] getter ---
    f.local_get(IDX).i32_const(3).i32_eq().if_()  # D5

    # 3a. Getter returned TAG_FN -> call exoticToPrim(saved_hint) with this=saved_obj, phase=2
    f.local_get(TA).i32_const(TAG_FN).i32_eq().if_()  # D6
    f.i32_const(TOPRIM_PHASE_BASE).local_get(CSP).i32_add().i32_const(2).i32_store8()
    f.i32_const(TOPRIM_CALL_KIND_ADDR).i32_const(TOPRIM_KIND_SYM_FN).i32_store8()
    f.local_get(VA).i32_trunc_f64_s().local_set(PSYM)
    f.i32_const(TOPRIM_OBJ_BASE).local_get(CSP).i32_add().i32_load8_u().local_set(ARGC)
    f.i32_const(TOPRIM_HINT_BASE).local_get(CSP).i32_add().i32_load8_u().local_set(K)
    f.local_get(K).i32_const(1).i32_eq().if_()  # D7
    emit_vm_prim_call_with_hint(f, L, SP, PSYM, ARGC, hint="number", ret_pc_delta=0)
    f.else_()
    f.local_get(K).i32_const(2).i32_eq().if_()  # D8
    emit_vm_prim_call_with_hint(f, L, SP, PSYM, ARGC, hint="string", ret_pc_delta=0)
    f.else_()
    emit_vm_prim_call_with_hint(f, L, SP, PSYM, ARGC, hint="default", ret_pc_delta=0)
    f.end()
    f.end()
    f.br(3)  # -> $dispatch_now (br_dispatch)
    f.end()  # end D6

    # 3b. Getter returned undefined or null -> per ES6 GetMethod, fall back to OrdinaryToPrimitive
    f.local_get(TA).i32_const(TAG_UNDEF).i32_eq()
    f.local_get(TA).i32_const(TAG_NULL).i32_eq().i32_or().if_()  # D6
    f.i32_const(TOPRIM_OBJ_BASE).local_get(CSP).i32_add().i32_load8_u().local_set(ARGC)
    f.i32_const(TOPRIM_PREF_BASE).local_get(CSP).i32_add().i32_load8_u().i32_const(1).i32_and().if_()  # D7
    # pref == 1: toString then valueOf
    _emit_lookup_named_method(f, "toString", ARGC, K, IDX, PSYM)
    f.local_get(PSYM).i32_const(0).i32_ge_s().if_()  # D8
    f.i32_const(TOPRIM_PHASE_BASE).local_get(CSP).i32_add().i32_const(1).i32_store8()
    f.i32_const(TOPRIM_CALL_KIND_ADDR).i32_const(TOPRIM_KIND_ORDINARY).i32_store8()
    emit_vm_prim_call_with_hint(f, L, SP, PSYM, ARGC, ret_pc_delta=0)
    f.br(5)  # -> $dispatch_now
    f.end()
    _emit_lookup_named_method(f, "valueOf", ARGC, K, IDX, PSYM)
    f.local_get(PSYM).i32_const(0).i32_ge_s().if_()  # D8
    f.i32_const(TOPRIM_PHASE_BASE).local_get(CSP).i32_add().i32_const(2).i32_store8()
    f.i32_const(TOPRIM_CALL_KIND_ADDR).i32_const(TOPRIM_KIND_ORDINARY).i32_store8()
    emit_vm_prim_call_with_hint(f, L, SP, PSYM, ARGC, ret_pc_delta=0)
    f.br(5)  # -> $dispatch_now
    f.end()
    f.else_()
    # pref == 0: valueOf then toString
    _emit_lookup_named_method(f, "valueOf", ARGC, K, IDX, PSYM)
    f.local_get(PSYM).i32_const(0).i32_ge_s().if_()  # D8
    f.i32_const(TOPRIM_PHASE_BASE).local_get(CSP).i32_add().i32_const(1).i32_store8()
    f.i32_const(TOPRIM_CALL_KIND_ADDR).i32_const(TOPRIM_KIND_ORDINARY).i32_store8()
    emit_vm_prim_call_with_hint(f, L, SP, PSYM, ARGC, ret_pc_delta=0)
    f.br(5)  # -> $dispatch_now
    f.end()
    _emit_lookup_named_method(f, "toString", ARGC, K, IDX, PSYM)
    f.local_get(PSYM).i32_const(0).i32_ge_s().if_()  # D8
    f.i32_const(TOPRIM_PHASE_BASE).local_get(CSP).i32_add().i32_const(2).i32_store8()
    f.i32_const(TOPRIM_CALL_KIND_ADDR).i32_const(TOPRIM_KIND_ORDINARY).i32_store8()
    emit_vm_prim_call_with_hint(f, L, SP, PSYM, ARGC, ret_pc_delta=0)
    f.br(5)  # -> $dispatch_now
    f.end()
    f.end()  # end D7
    # No valueOf/toString found -> default Object.prototype.toString ("[object Object]")
    f.i32_const(TAG_OBJ).local_get(ARGC).f64_convert_i32_s().call(FN_LEAF_TO_STRING)
    f.f64_convert_i32_s().local_set(VA)
    f.i32_const(TAG_STR).local_set(TA)
    f.br(4)  # -> $fallthrough (push_val(TA, VA))
    f.end()  # end D6

    # 3c. Getter returned non-callable non-nullish value -> throw TypeError
    f.br(1)  # -> $throw_te
    f.end()  # end D5

    # --- Phase 1 or Phase 2: check if return value TA is primitive ---
    f.local_get(TA).i32_const(TAG_OBJ).i32_ne()
    f.local_get(TA).i32_const(TAG_ARR).i32_ne().i32_and()
    f.local_get(TA).i32_const(TAG_FN).i32_ne().i32_and()
    f.local_get(TA).i32_const(TAG_PROXY).i32_ne().i32_and()
    f.br_if(2)  # primitive -> $fallthrough (push_val + lhs_ret_hook)

    # Non-primitive return: if phase == 1, try fallback method on original obj/fn
    f.local_get(IDX).i32_const(1).i32_eq().if_()  # D5
    f.i32_const(TOPRIM_OBJ_BASE).local_get(CSP).i32_add().i32_load8_u().local_set(ARGC)
    f.i32_const(TOPRIM_PREF_BASE).local_get(CSP).i32_add().i32_load8_u().i32_const(2).i32_and().if_()  # D6 (is_fn)
    f.i32_const(TOPRIM_PREF_BASE).local_get(CSP).i32_add().i32_load8_u().i32_const(1).i32_and().if_()  # D7
    emit_vm_fn_find_named(f, L, ARGC, "valueOf")
    f.else_()
    emit_vm_fn_find_named(f, L, ARGC, "toString")
    f.end()
    f.local_get(PSYM).i32_const(0).i32_ge_s().if_()  # D7
    f.i32_const(TOPRIM_PHASE_BASE).local_get(CSP).i32_add().i32_const(2).i32_store8()
    f.i32_const(TOPRIM_CALL_KIND_ADDR).i32_const(TOPRIM_KIND_ORDINARY).i32_store8()
    emit_vm_prim_call_with_hint(f, L, SP, PSYM, ARGC, ret_pc_delta=0, this_tag=TAG_FN)
    f.br(4)  # -> $dispatch_now
    f.end()
    # No own fallback on TAG_FN: if falling back to toString (pref==0), Function.prototype.toString -> "function() {}"
    f.i32_const(TOPRIM_PREF_BASE).local_get(CSP).i32_add().i32_load8_u().i32_const(1).i32_and().i32_eqz().if_()  # D7
    f.i32_const(TAG_FN).local_get(ARGC).f64_convert_i32_s().call(FN_LEAF_TO_STRING)
    f.f64_convert_i32_s().local_set(VA)
    f.i32_const(TAG_STR).local_set(TA)
    f.br(5)  # -> $fallthrough
    f.end()
    f.else_()  # D6 (TAG_OBJ)
    f.i32_const(TOPRIM_PREF_BASE).local_get(CSP).i32_add().i32_load8_u().i32_const(1).i32_and().if_()  # D7
    # pref == 1 (toString was tried first) -> fallback to valueOf
    _emit_lookup_named_method(f, "valueOf", ARGC, K, IDX, PSYM)
    f.else_()
    # pref == 0 (valueOf was tried first) -> fallback to toString
    _emit_lookup_named_method(f, "toString", ARGC, K, IDX, PSYM)
    f.end()
    f.local_get(PSYM).i32_const(0).i32_ge_s().if_()  # D7
    f.i32_const(TOPRIM_PHASE_BASE).local_get(CSP).i32_add().i32_const(2).i32_store8()
    f.i32_const(TOPRIM_CALL_KIND_ADDR).i32_const(TOPRIM_KIND_ORDINARY).i32_store8()
    emit_vm_prim_call_with_hint(f, L, SP, PSYM, ARGC, ret_pc_delta=0)
    f.br(4)  # -> $dispatch_now
    f.end()
    f.end()  # end D6
    f.end()  # end D5

    # Phase 2 returned non-primitive, or no fallback method exists -> throw TypeError
    f.end()  # end D4 ($throw_te) -> now at D3

    f.i32_const(LHS_SAVED_FLAG_BASE).local_get(CSP).i32_add().i32_const(0).i32_store8()
    f.i32_const(ERR_KIND_TYPE_ERROR).i32_const(TAG_UNDEF).f64_const(0.0)
    f.call(FN_STDLIB_NEW_ERROR).f64_convert_i32_s().local_set(VA)
    f.i32_const(TAG_OBJ).local_set(TA)

    f.block()  # D4 ($throw_done)
    emit_vm_throw_fin_hook(f, L, lambda: f.br(2))
    f.local_get(ESP).i32_eqz().if_().i32_const(-5).ret().end()
    f.local_get(ESP).i32_const(1).i32_sub().local_tee(ESP)
    f.i32_const(2).i32_shl().local_set(K)
    f.i32_const(EXC_PC_BASE).local_get(K).i32_add().i32_load().local_set(PC)
    f.i32_const(EXC_SP_BASE).local_get(K).i32_add().i32_load().local_set(SP)
    f.i32_const(EXC_CSP_BASE).local_get(K).i32_add().i32_load().local_set(CSP)
    f.i32_const(EXC_BP_BASE).local_get(K).i32_add().i32_load().local_set(SSP)
    emit_vm_toprim_clear_phase(f, L)
    f.i32_const(TAG_STACK_BASE).local_get(SP).i32_add().local_get(TA).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(SP).i32_const(3).i32_shl().i32_add()
    f.local_get(VA).f64_store()
    f.local_get(SP).i32_const(1).i32_add().local_set(SP)
    f.end()  # end D4 ($throw_done)

    f.end()  # end D3 ($dispatch_now) -> now at D2 (exact nesting depth +2)
    br_dispatch()

    f.end()  # end D2 ($fallthrough)
    f.end()  # end D1 ($phase_active)
