"""ES5/ES6 ToPrimitive (`valueOf` / `toString`) support for `TAG_OBJ` in binary operators.

Memory layout (add to layout.py):
  TOPRIM_SCRATCH = 0x2FC90  # u8[16]: scratch buffer for "valueOf"/"toString" interning
                             # (zero collision with PROXY_SCRATCH = 0x2FC80..0x2FC8F)

Function index (add to layout.py, shifting FN_LEX..FN_EVAL by +1):
  FN_STDLIB_FIND_PRIM_METHOD = 136
"""

from .wasm_emit import WasmFunc, I32, F64
from .layout import *

# Standalone defaults so this module can be imported before layout.py is patched.
TOPRIM_SCRATCH = globals().get("TOPRIM_SCRATCH", 0x2FC90)
FN_STDLIB_FIND_PRIM_METHOD = globals().get("FN_STDLIB_FIND_PRIM_METHOD", 136)


def build_stdlib_find_prim_method() -> WasmFunc:
    """stdlib_find_prim_method(obj_id: i32, prefer_str: i32) -> i32.

    Looks up the ToPrimitive conversion method on `obj_id` via `FN_LEAF_PROTO_LOOKUP`:
      - prefer_str == 0: tries "valueOf", falls back to "toString"
      - prefer_str != 0: tries "toString", falls back to "valueOf"

    Returns fn_id (or 128 + clos_id for closures) if a `TAG_FN` method is found,
    else -1.
    """
    # params: 0=OBJ, 1=PREFER_STR; locals: 2=SYM, 3=SLOT
    f = WasmFunc([I32, I32], [I32], [(2, I32)])
    OBJ, PREFER_STR, SYM, SLOT = 0, 1, 2, 3

    def emit_try_method(name: str):
        for idx, ch in enumerate(name.encode("ascii")):
            f.i32_const(TOPRIM_SCRATCH + idx).i32_const(ch).i32_store8()
        f.i32_const(TOPRIM_SCRATCH).i32_const(len(name)).call(FN_INTERN_IDENT).local_set(SYM)
        f.local_get(OBJ).local_get(SYM).call(FN_LEAF_PROTO_LOOKUP).local_tee(SLOT)
        f.i32_const(0).i32_ge_s().if_()
        f.i32_const(OBJ_PTAG_BASE).local_get(SLOT).i32_add().i32_load8_u()
        f.i32_const(TAG_FN).i32_eq().if_()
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


# ---------------------------------------------------------------------------
# VM dispatch helper (to be called from build_vm_exec() in vm.py)
# ---------------------------------------------------------------------------

def emit_vm_prim_call(f: WasmFunc, L: dict, callee_slot_local: int,
                      fn_id_local: int, obj_id_local: int, ret_pc_delta: int = -1):
    """Pushes a 0-arg VM call frame to invoke `valueOf` or `toString` with `this = obj_id`.

    Expects `callee_slot_local` to be the stack slot where the return value should land
    (e.g., `SP - 1` for the RHS operand of a binary operator).
    Sets `CALL_RET_PC = PC + ret_pc_delta` (default `-1`, so the VM re-executes the
    1-byte binary opcode once the conversion method returns).
    """
    PC, SP, CSP, SSP = L["PC"], L["SP"], L["CSP"], L["SSP"]
    CLOS, THIST, THISV = L["CLOS"], L["THIST"], L["THISV"]
    K, TB, ARGC = L["K"], L["TB"], L["ARGC"]

    # Write callee into callee_slot_local
    f.i32_const(TAG_STACK_BASE).local_get(callee_slot_local).i32_add().i32_const(TAG_FN).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(callee_slot_local).i32_const(3).i32_shl().i32_add()
    f.local_get(fn_id_local).f64_convert_i32_s().f64_store()

    # Save current frame (ret_pc = PC + ret_pc_delta so binary op re-runs on return)
    f.i32_const(CALL_RET_PC).local_get(CSP).i32_const(2).i32_shl().i32_add()
    f.local_get(PC).i32_const(ret_pc_delta).i32_add().i32_store()
    f.i32_const(CALL_OLD_BP).local_get(CSP).i32_const(2).i32_shl().i32_add().local_get(SSP).i32_store()
    f.i32_const(CALL_OLD_SP).local_get(CSP).i32_const(2).i32_shl().i32_add().local_get(callee_slot_local).i32_store()
    f.i32_const(CALL_OLD_CLOS).local_get(CSP).i32_add().local_get(CLOS).i32_store8()
    f.i32_const(CALL_IS_NEW).local_get(CSP).i32_add().i32_const(0).i32_store8()
    f.i32_const(CALL_THIS_TAG).local_get(CSP).i32_add().local_get(THIST).i32_store8()
    f.i32_const(CALL_THIS_VAL).local_get(CSP).i32_const(3).i32_shl().i32_add().local_get(THISV).f64_store()
    f.i32_const(0x2FE00).local_get(CSP).i32_add().i32_const(0).i32_store8()
    f.local_get(CSP).i32_const(1).i32_add().local_set(CSP)

    # Bind `this` = (TAG_OBJ, obj_id)
    f.i32_const(TAG_OBJ).local_set(THIST)
    f.local_get(obj_id_local).f64_convert_i32_s().local_set(THISV)

    # Unwrap closure if fn_id >= 128
    f.local_get(fn_id_local).local_set(ARGC)
    f.local_get(ARGC).i32_const(128).i32_ge_s().if_()
    f.local_get(ARGC).i32_const(128).i32_sub().local_tee(CLOS)
    f.i32_const(CLOS_FN_BASE).i32_add().i32_load8_u().local_set(ARGC)
    f.end()

    # Set BP = callee_slot + 1, initialize declared params to TAG_UNDEF
    f.local_get(callee_slot_local).i32_const(1).i32_add().local_set(SSP)
    f.i32_const(FN_ARGC_BASE).local_get(ARGC).i32_add().i32_load8_u().local_set(TB)
    f.i32_const(0).local_set(K)
    f.block().loop()
    f.local_get(K).local_get(TB).i32_ge_s().br_if(1)
    f.i32_const(TAG_STACK_BASE).local_get(SSP).local_get(K).i32_add().i32_add().i32_const(TAG_UNDEF).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(SSP).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_const(0.0).f64_store()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()

    # Set SP = BP + fn_argc and jump to method PC
    f.local_get(SSP).local_get(TB).i32_add().local_set(SP)
    f.i32_const(FN_PC_BASE).local_get(ARGC).i32_const(1).i32_shl().i32_add().i32_load8_u()
    f.i32_const(FN_PC_BASE + 1).local_get(ARGC).i32_const(1).i32_shl().i32_add().i32_load8_u().i32_const(8).i32_shl().i32_or().local_set(PC)
