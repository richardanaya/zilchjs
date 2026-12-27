"""Standalone VM helper for `[Symbol.toPrimitive]` hint arguments and `TAG_ACCESSOR` getters.

Does NOT modify any existing engine files.

Addresses two gaps in `FN_STDLIB_FIND_PRIM_METHOD` + `emit_vm_prim_call` for:
  - `test262/test/language/expressions/addition/coerce-symbol-to-prim-invocation.js`
  - `test262/test/language/expressions/addition/coerce-symbol-to-prim-return-prim.js`
  - `test262/test/language/expressions/addition/coerce-symbol-to-prim-err.js`
  - `test262/test/language/expressions/addition/get-symbol-to-prim-err.js`

1. `TAG_ACCESSOR` support:
   `build_stdlib_find_prim_v3` checks both `TAG_FN` and `TAG_ACCESSOR` on
   `[Symbol.toPrimitive]` (key `1` and interned `"toPrimitive"`), recording the
   discovery kind in `TOPRIM_CALL_KIND_ADDR`:
     - `0`: ordinary `valueOf` / `toString` method (invoke with 0 args)
     - `1`: `[Symbol.toPrimitive]` `TAG_FN` (invoke with 1 arg: hint string)
     - `2`: `[Symbol.toPrimitive]` `TAG_ACCESSOR` getter (invoke getter with 0 args;
            if it throws, the exception propagates immediately; if it returns a
            `TAG_FN`, invoke that returned function with 1 arg: hint string)

2. Hint string argument passing:
   `emit_vm_prim_call_with_hint` passes 1 argument (`"default"` for `+`,
   `"number"` for `-`, `*`, `/`, `%`, `<`, `<=`, `>`, `>=`, or `"string"`) when
   `TOPRIM_CALL_KIND_ADDR == 1`, and 0 arguments otherwise.

Wiring instructions (when integrating into `stdlib_object.py`, `vm_toprim_binop.py`,
`vm_toprim_lhs.py`, and `vm.py`):
  1. Register `build_stdlib_find_prim_v3()` for `FN_STDLIB_FIND_PRIM_METHOD`.
  2. Replace `emit_vm_prim_call(f, L, slot, PSYM, ARGC, ret_pc_delta=-1)` with:
       - `emit_vm_prim_call_with_hint(f, L, slot, PSYM, ARGC, hint="default", ret_pc_delta=-1)`
         in `OP_ADD` (`+`).
       - `emit_vm_prim_call_with_hint(f, L, slot, PSYM, ARGC, hint="number", ret_pc_delta=-1)`
         in `OP_SUB`, `OP_MUL`, `OP_DIV`, `OP_MOD`, and relational ops.
  3. For `TAG_ACCESSOR` getters (`kind == 2`) that return a callable `TAG_FN`
     instead of throwing, add an `OP_RET` check: if the returning frame had
     `kind == 2` and the returned value `(TA, VA)` has `TA == TAG_FN`, set
     `TOPRIM_CALL_KIND_ADDR = 1` and invoke `VA` with `this = saved_obj` and
     the saved hint string via `emit_vm_prim_call_with_hint(..., ret_pc_delta=0)`.
"""

from .wasm_emit import WasmFunc, I32
from .layout import (
    TAG_UNDEF,
    TAG_STR,
    TAG_OBJ,
    TAG_FN,
    TAG_ACCESSOR,
    ACC_GET_BASE,
    OBJ_PTAG_BASE,
    OBJ_PVAL_BASE,
    TAG_STACK_BASE,
    VAL_STACK_BASE,
    CALL_RET_PC,
    CALL_OLD_BP,
    CALL_OLD_SP,
    CALL_OLD_CLOS,
    CALL_IS_NEW,
    CALL_THIS_TAG,
    CALL_THIS_VAL,
    CALL_FAST_BASE,
    CLOS_FN_BASE,
    FN_ARGC_BASE,
    FN_PC_BASE,
    FN_INTERN_IDENT,
    FN_LEAF_PROTO_LOOKUP,
    FN_STR_ALLOC,
)

# Scratch addresses in Page 3 (adjacent to TOPRIM_SCRATCH = 0x2F700..0x2F70F)
TOPRIM_SCRATCH = 0x2F700
TOPRIM_HINT_SCRATCH = 0x2F710     # 8 bytes for ASCII hint ("default" / "number" / "string")
TOPRIM_CALL_KIND_ADDR = 0x2F718   # u8: 0 = valueOf/toString, 1 = @@toPrimitive fn, 2 = @@toPrimitive getter

TOPRIM_KIND_ORDINARY = 0
TOPRIM_KIND_SYM_FN = 1
TOPRIM_KIND_SYM_GETTER = 2

WELLKNOWN_SYM_TO_PRIMITIVE = 1


def emit_alloc_hint_str(f: WasmFunc, hint: str, out_local: int) -> None:
    """Allocate a JS string for `hint` ("default", "number", or "string") into `out_local`."""
    raw = hint.encode("ascii")
    for idx, ch in enumerate(raw):
        f.i32_const(TOPRIM_HINT_SCRATCH + idx).i32_const(ch).i32_store8()
    f.i32_const(TOPRIM_HINT_SCRATCH).i32_const(len(raw)).call(FN_STR_ALLOC).local_set(out_local)


def emit_find_symbol_toprimitive_v2(
    f: WasmFunc,
    obj_local: int,
    slot_local: int,
    acc_local: int,
    sym_key: int = WELLKNOWN_SYM_TO_PRIMITIVE,
    sym_local: int | None = None,
) -> None:
    """Look up `[Symbol.toPrimitive]` on `obj_local`, handling both `TAG_FN` and `TAG_ACCESSOR`.

    - If `TAG_FN`: stores `TOPRIM_KIND_SYM_FN` (1) at `TOPRIM_CALL_KIND_ADDR` and returns `fn_id`.
    - If `TAG_ACCESSOR`: loads `get_fn = ACC_GET_BASE[acc_id]`; if `get_fn >= 0`, stores
      `TOPRIM_KIND_SYM_GETTER` (2) at `TOPRIM_CALL_KIND_ADDR` and returns `get_fn`.
    """
    f.local_get(obj_local)
    if sym_local is not None:
        f.local_get(sym_local)
    else:
        f.i32_const(sym_key)
    f.call(FN_LEAF_PROTO_LOOKUP).local_tee(slot_local)
    f.i32_const(0).i32_ge_s().if_()

    # Case 1: TAG_FN
    f.i32_const(OBJ_PTAG_BASE).local_get(slot_local).i32_add().i32_load8_u()
    f.i32_const(TAG_FN).i32_eq().if_()
    f.i32_const(TOPRIM_CALL_KIND_ADDR).i32_const(TOPRIM_KIND_SYM_FN).i32_store8()
    f.i32_const(OBJ_PVAL_BASE).local_get(slot_local).i32_const(3).i32_shl().i32_add()
    f.f64_load().i32_trunc_f64_s().ret()
    f.end()

    # Case 2: TAG_ACCESSOR (getter)
    f.i32_const(OBJ_PTAG_BASE).local_get(slot_local).i32_add().i32_load8_u()
    f.i32_const(TAG_ACCESSOR).i32_eq().if_()
    f.i32_const(OBJ_PVAL_BASE).local_get(slot_local).i32_const(3).i32_shl().i32_add()
    f.f64_load().i32_trunc_f64_s().local_set(acc_local)
    f.i32_const(ACC_GET_BASE).local_get(acc_local).i32_const(2).i32_shl().i32_add().i32_load().local_tee(acc_local)
    f.i32_const(0).i32_ge_s().if_()
    f.i32_const(TOPRIM_CALL_KIND_ADDR).i32_const(TOPRIM_KIND_SYM_GETTER).i32_store8()
    f.local_get(acc_local).ret()
    f.end()
    f.end()

    f.end()


def build_stdlib_find_prim_v3(
    sym_key: int = WELLKNOWN_SYM_TO_PRIMITIVE,
) -> WasmFunc:
    """stdlib_find_prim_v3(obj_id: i32, prefer_str: i32) -> i32.

    Drop-in replacement for `FN_STDLIB_FIND_PRIM_METHOD`:
      1. Checks `[Symbol.toPrimitive]` (well-known symbol `sym_key` and interned
         `"toPrimitive"`) for both `TAG_FN` and `TAG_ACCESSOR` getters.
      2. Falls back to `valueOf` / `toString` based on `prefer_str`, setting
         `TOPRIM_CALL_KIND_ADDR = TOPRIM_KIND_ORDINARY` (0).
    """
    # params: 0=OBJ, 1=PREFER_STR; locals: 2=SYM, 3=SLOT, 4=ACC
    f = WasmFunc([I32, I32], [I32], [(3, I32)])
    OBJ, PREFER_STR, SYM, SLOT, ACC = 0, 1, 2, 3, 4

    # Default kind = ordinary (0)
    f.i32_const(TOPRIM_CALL_KIND_ADDR).i32_const(TOPRIM_KIND_ORDINARY).i32_store8()

    # 1. Check interned "toPrimitive" key (stored by OP_SET_ELEM / OP_INIT_PROP_DYN / OP_DEF_PROP).
    # Note: Do NOT probe raw sym_id == 1, which collides with whichever user identifier
    # happened to be interned second in the program (e.g. `valueOf` or `foo`)!
    for idx, ch in enumerate(b"toPrimitive"):
        f.i32_const(TOPRIM_SCRATCH + idx).i32_const(ch).i32_store8()
    f.i32_const(TOPRIM_SCRATCH).i32_const(11).call(FN_INTERN_IDENT).local_set(SYM)
    emit_find_symbol_toprimitive_v2(f, OBJ, SLOT, ACC, sym_local=SYM)

    # 2. Fallback to ordinary valueOf / toString
    def emit_try_method(name: str):
        for idx, ch in enumerate(name.encode("ascii")):
            f.i32_const(TOPRIM_SCRATCH + idx).i32_const(ch).i32_store8()
        f.i32_const(TOPRIM_SCRATCH).i32_const(len(name)).call(FN_INTERN_IDENT).local_set(SYM)
        f.local_get(OBJ).local_get(SYM).call(FN_LEAF_PROTO_LOOKUP).local_tee(SLOT)
        f.i32_const(0).i32_ge_s().if_()
        f.i32_const(OBJ_PTAG_BASE).local_get(SLOT).i32_add().i32_load8_u()
        f.i32_const(TAG_FN).i32_eq().if_()
        f.i32_const(TOPRIM_CALL_KIND_ADDR).i32_const(TOPRIM_KIND_ORDINARY).i32_store8()
        f.i32_const(OBJ_PVAL_BASE).local_get(SLOT).i32_const(3).i32_shl().i32_add()
        f.f64_load().i32_trunc_f64_s().ret()
        f.end().end()

    f.local_get(PREFER_STR).if_()
    emit_try_method("toString")
    emit_try_method("valueOf")
    f.else_()
    emit_try_method("valueOf")
    emit_try_method("toString")
    f.end()

    f.i32_const(-1)
    return f


def emit_vm_prim_call_with_hint(
    f: WasmFunc,
    L: dict,
    callee_slot_local: int,
    fn_id_local: int,
    obj_id_local: int,
    hint: str = "default",
    ret_pc_delta: int = -1,
    this_tag: int = TAG_OBJ,
) -> None:
    """Push a VM call frame for ToPrimitive, passing `hint` as arg0 when `TOPRIM_CALL_KIND_ADDR == 1`.

    Args:
        f: Target `WasmFunc` (VM dispatch loop).
        L: VM local index dict (`PC`, `SP`, `CSP`, `SSP`, `CLOS`, `THIST`, `THISV`, `K`, `TB`, `ARGC`, `IDX`).
        callee_slot_local: Stack slot where the return value should land.
        fn_id_local: Local holding `fn_id` (or `128 + clos_id` for closures).
        obj_id_local: Local holding `obj_id` (or `fn_val` when `this_tag == TAG_FN`, bound as `this`).
        hint: Hint string to pass when invoking `[Symbol.toPrimitive]` (`"default"`, `"number"`, or `"string"`).
        ret_pc_delta: PC delta stored in `CALL_RET_PC` (default `-1` to re-execute the 1-byte opcode).
        this_tag: Receiver tag to bind to `this` (default `TAG_OBJ`; pass `TAG_FN` for function ToPrimitive).
    """
    PC, SP, CSP, SSP = L["PC"], L["SP"], L["CSP"], L["SSP"]
    CLOS, THIST, THISV = L["CLOS"], L["THIST"], L["THISV"]
    K, TB, ARGC, IDX = L["K"], L["TB"], L["ARGC"], L["IDX"]

    # Write callee into callee_slot_local
    f.i32_const(TAG_STACK_BASE).local_get(callee_slot_local).i32_add().i32_const(TAG_FN).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(callee_slot_local).i32_const(3).i32_shl().i32_add()
    f.local_get(fn_id_local).f64_convert_i32_s().f64_store()

    # Save current frame
    f.i32_const(CALL_RET_PC).local_get(CSP).i32_const(2).i32_shl().i32_add()
    f.local_get(PC).i32_const(ret_pc_delta).i32_add().i32_store()
    f.i32_const(CALL_OLD_BP).local_get(CSP).i32_const(2).i32_shl().i32_add().local_get(SSP).i32_store()
    f.i32_const(CALL_OLD_SP).local_get(CSP).i32_const(2).i32_shl().i32_add().local_get(callee_slot_local).i32_store()
    f.i32_const(CALL_OLD_CLOS).local_get(CSP).i32_add().local_get(CLOS).i32_store8()
    f.i32_const(CALL_IS_NEW).local_get(CSP).i32_add().i32_const(0).i32_store8()
    f.i32_const(CALL_THIS_TAG).local_get(CSP).i32_add().local_get(THIST).i32_store8()
    f.i32_const(CALL_THIS_VAL).local_get(CSP).i32_const(3).i32_shl().i32_add().local_get(THISV).f64_store()
    f.i32_const(0x2FE00).local_get(CSP).i32_add().i32_const(0).i32_store8()
    f.i32_const(CALL_FAST_BASE).local_get(CSP).i32_add().i32_const(0).i32_store8()
    f.local_get(CSP).i32_const(1).i32_add().local_set(CSP)

    # Bind `this` = (this_tag, obj_id)
    f.i32_const(this_tag).local_set(THIST)
    f.local_get(obj_id_local).f64_convert_i32_s().local_set(THISV)

    # Unwrap closure if fn_id >= 128
    f.local_get(fn_id_local).local_set(ARGC)
    f.local_get(ARGC).i32_const(128).i32_ge_s().if_()
    f.local_get(ARGC).i32_const(128).i32_sub().local_tee(CLOS)
    f.i32_const(CLOS_FN_BASE).i32_add().i32_load8_u().local_set(ARGC)
    f.end()

    # Set BP = callee_slot + 1
    f.local_get(callee_slot_local).i32_const(1).i32_add().local_set(SSP)
    f.i32_const(FN_ARGC_BASE).local_get(ARGC).i32_add().i32_load8_u().local_set(TB)

    # If TOPRIM_CALL_KIND_ADDR == TOPRIM_KIND_SYM_FN (1), pass 1 arg (hint string) at SSP + 0
    f.i32_const(0).local_set(K)
    f.i32_const(TOPRIM_CALL_KIND_ADDR).i32_load8_u().i32_const(TOPRIM_KIND_SYM_FN).i32_eq().if_()
    emit_alloc_hint_str(f, hint, IDX)
    f.i32_const(TAG_STACK_BASE).local_get(SSP).i32_add().i32_const(TAG_STR).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(SSP).i32_const(3).i32_shl().i32_add()
    f.local_get(IDX).f64_convert_i32_s().f64_store()
    # Update arguments capture table so OP_LOAD_ARGS sees arguments.length === 1 and arguments[0] === hint
    f.i32_const(0x2FE00).local_get(CSP).i32_const(1).i32_sub().i32_add().i32_const(1).i32_store8()
    f.i32_const(0x2FE40).i32_const(TAG_STR).i32_store8()
    f.i32_const(0x2FE50).local_get(IDX).f64_convert_i32_s().f64_store()
    f.i32_const(1).local_set(K)
    f.end()

    # Initialize remaining declared params (K .. fn_argc - 1) to TAG_UNDEF
    f.block().loop()
    f.local_get(K).local_get(TB).i32_ge_s().br_if(1)
    f.i32_const(TAG_STACK_BASE).local_get(SSP).local_get(K).i32_add().i32_add().i32_const(TAG_UNDEF).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(SSP).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_const(0.0).f64_store()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()

    # Set SP = BP + max(fn_argc, K) and jump to method PC
    f.local_get(TB).local_get(K).i32_gt_s().if_()
    f.local_get(SSP).local_get(TB).i32_add().local_set(SP)
    f.else_()
    f.local_get(SSP).local_get(K).i32_add().local_set(SP)
    f.end()
    f.i32_const(FN_PC_BASE).local_get(ARGC).i32_const(1).i32_shl().i32_add().i32_load8_u()
    f.i32_const(FN_PC_BASE + 1).local_get(ARGC).i32_const(1).i32_shl().i32_add().i32_load8_u().i32_const(8).i32_shl().i32_or().local_set(PC)
