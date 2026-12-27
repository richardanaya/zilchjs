"""Accessor Properties (get / set) for Object.defineProperty(o, k, { get, set }).

Memory layout (add to layout.py):
  TAG_ACCESSOR  = 13
  ST_ACC_COUNT  = 0xFEEC   # u32: number of allocated accessors (cleared in build_eval)
  ACC_GET_BASE  = 0x2F600  # i32[32]: getter fn_id (or -1 if none), 0x2F600..0x2F67F
  ACC_SET_BASE  = 0x2F680  # i32[32]: setter fn_id (or -1 if none), 0x2F680..0x2F6FF

Function index (add to layout.py):
  FN_STDLIB_ACC_NEW = 130  # shift FN_LEX..FN_EVAL by +1
"""

from .wasm_emit import WasmFunc, I32, F64
from .layout import *

# Standalone defaults so this module can be imported before layout.py is patched.
TAG_ACCESSOR = globals().get("TAG_ACCESSOR", 13)
ST_ACC_COUNT = globals().get("ST_ACC_COUNT", 0xFEEC)
ACC_GET_BASE = globals().get("ACC_GET_BASE", 0x2F600)
ACC_SET_BASE = globals().get("ACC_SET_BASE", 0x2F680)


def build_stdlib_acc_new() -> WasmFunc:
    """stdlib_acc_new(get_fn: i32, set_fn: i32) -> i32.

    Allocates an accessor slot in the DOD Accessor table (max 32 accessors,
    wraps safely) and stores (get_fn, set_fn) where -1 means absent.
    Returns acc_id (0..31).
    """
    # params: 0=GET_FN, 1=SET_FN; locals: 2=AID
    f = WasmFunc([I32, I32], [I32], [(1, I32)])
    GET_FN, SET_FN, AID = 0, 1, 2

    f.i32_const(ST_ACC_COUNT).i32_load().i32_const(31).i32_and().local_set(AID)
    f.i32_const(ST_ACC_COUNT).local_get(AID).i32_const(1).i32_add().i32_store()

    f.i32_const(ACC_GET_BASE).local_get(AID).i32_const(2).i32_shl().i32_add().local_get(GET_FN).i32_store()
    f.i32_const(ACC_SET_BASE).local_get(AID).i32_const(2).i32_shl().i32_add().local_get(SET_FN).i32_store()

    f.local_get(AID)
    return f


# ---------------------------------------------------------------------------
# VM dispatch helpers (to be called from build_vm_exec() in vm.py)
# ---------------------------------------------------------------------------

def _emit_acc_call(f: WasmFunc, L: dict, callee_slot_local: int, fn_local: int,
                   obj_id_local: int, n_args: int):
    """Pushes a VM call frame to invoke a getter or setter with `this = obj`.

    Expects VM stack layout:
      [callee_slot]           = accessor fn (TAG_FN)
      [callee_slot + 1 .. +N] = arg0 .. argN-1
    Updates SP, SSP (BP), CSP, CLOS, THIST, THISV, and PC to enter the accessor.
    When the accessor executes OP_RET, its return value lands at `callee_slot`.
    """
    PC, SP, CSP, SSP = L["PC"], L["SP"], L["CSP"], L["SSP"]
    CLOS, THIST, THISV = L["CLOS"], L["THIST"], L["THISV"]
    K, TB, ARGC = L["K"], L["TB"], L["ARGC"]

    # Save current frame
    f.i32_const(CALL_RET_PC).local_get(CSP).i32_const(2).i32_shl().i32_add().local_get(PC).i32_store()
    f.i32_const(CALL_OLD_BP).local_get(CSP).i32_const(2).i32_shl().i32_add().local_get(SSP).i32_store()
    f.i32_const(CALL_OLD_SP).local_get(CSP).i32_const(2).i32_shl().i32_add().local_get(callee_slot_local).i32_store()
    f.i32_const(CALL_OLD_CLOS).local_get(CSP).i32_add().local_get(CLOS).i32_store8()
    f.i32_const(CALL_IS_NEW).local_get(CSP).i32_add().i32_const(0).i32_store8()
    f.i32_const(CALL_THIS_TAG).local_get(CSP).i32_add().local_get(THIST).i32_store8()
    f.i32_const(CALL_THIS_VAL).local_get(CSP).i32_const(3).i32_shl().i32_add().local_get(THISV).f64_store()
    f.i32_const(0x2FE00).local_get(CSP).i32_add().i32_const(n_args).i32_store8()
    f.local_get(CSP).i32_const(1).i32_add().local_set(CSP)

    # Bind `this` = obj (must happen before ARGC is overwritten below)
    f.i32_const(TAG_OBJ).local_set(THIST)
    f.local_get(obj_id_local).f64_convert_i32_s().local_set(THISV)

    # Unwrap closure if fn_local >= 128
    f.local_get(fn_local).local_set(ARGC)
    f.local_get(ARGC).i32_const(128).i32_ge_s().if_()
    f.local_get(ARGC).i32_const(128).i32_sub().local_tee(CLOS)
    f.i32_const(CLOS_FN_BASE).i32_add().i32_load8_u().local_set(ARGC)
    f.end()

    # Set BP = callee_slot + 1, initialize omitted params to TAG_UNDEF
    f.local_get(callee_slot_local).i32_const(1).i32_add().local_set(SSP)
    f.i32_const(FN_ARGC_BASE).local_get(ARGC).i32_add().i32_load8_u().local_set(TB)
    f.i32_const(n_args).local_set(K)
    f.block().loop()
    f.local_get(K).local_get(TB).i32_ge_s().br_if(1)
    f.i32_const(TAG_STACK_BASE).local_get(SSP).local_get(K).i32_add().i32_add().i32_const(TAG_UNDEF).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(SSP).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_const(0.0).f64_store()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()

    # Set SP = BP + max(n_args, fn_argc) and jump to accessor PC
    f.local_get(SSP)
    f.i32_const(n_args).local_get(TB).i32_gt_s().if_(I32)
    f.i32_const(n_args)
    f.else_()
    f.local_get(TB)
    f.end()
    f.i32_add().local_set(SP)
    f.i32_const(FN_PC_BASE).local_get(ARGC).i32_const(1).i32_shl().i32_add().i32_load8_u()
    f.i32_const(FN_PC_BASE + 1).local_get(ARGC).i32_const(1).i32_shl().i32_add().i32_load8_u().i32_const(8).i32_shl().i32_or().local_set(PC)


def emit_vm_acc_get(f: WasmFunc, L: dict, br_dispatch_fn):
    """Insert in OP_GET_PROP (36) inside `if_(TAG_OBJ)` -> `if_(PSYM >= 0)`, before loading OBJ_PTAG_BASE[PSYM].

    Expects:
      RESI = SP - 1 (receiver stack slot)
      ARGC = obj_id
      PSYM = property slot (>= 0, from FN_LEAF_PROTO_LOOKUP)

    If OBJ_PTAG_BASE[PSYM] == TAG_ACCESSOR:
      - Loads acc_id = i32(OBJ_PVAL_BASE[PSYM]), get_fn = ACC_GET_BASE[acc_id].
      - If get_fn >= 0: invokes get_fn with `this = obj` (0 args) and dispatches.
      - Else: stores (TAG_UNDEF, 0.0) at RESI and dispatches.

    Note: `br_dispatch_fn(36)` is called at nesting depth +2 inside this helper
    (so in vm.py inside `if_(TAG_OBJ)` + `if_(PSYM >= 0)`, pass `lambda op: f.br(NUM_OPS - op + 4)`).
    """
    ARGC, IDX, RESI, PSYM, K = L["ARGC"], L["IDX"], L["RESI"], L["PSYM"], L["K"]

    f.i32_const(OBJ_PTAG_BASE).local_get(PSYM).i32_add().i32_load8_u()
    f.i32_const(TAG_ACCESSOR).i32_eq().if_()
    # K = acc_id
    f.i32_const(OBJ_PVAL_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add()
    f.f64_load().i32_trunc_f64_s().local_set(K)
    # IDX = ACC_GET_BASE[acc_id]
    f.i32_const(ACC_GET_BASE).local_get(K).i32_const(2).i32_shl().i32_add().i32_load().local_tee(IDX)
    f.i32_const(0).i32_ge_s().if_()
    # Slot RESI+0 = get_fn
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_FN).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().local_get(IDX).f64_convert_i32_s().f64_store()
    _emit_acc_call(f, L, RESI, IDX, ARGC, n_args=0)
    br_dispatch_fn(36)
    f.else_()
    # No getter defined -> undefined
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_UNDEF).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_const(0.0).f64_store()
    br_dispatch_fn(36)
    f.end().end()


def emit_vm_acc_set(f: WasmFunc, L: dict, br_dispatch_fn):
    """Insert in OP_SET_PROP (37, keep_obj=False) inside the property-found `if_` branch,
    before overwriting OBJ_PTAG_BASE[PSYM + K].

    Expects:
      RESI     = SP - 1 (receiver stack slot)
      ARGC     = obj_id
      PSYM + K = property slot (PSYM = obj_id << 4, K = prop index)
      (TA, VA) = RHS value to assign

    If OBJ_PTAG_BASE[PSYM + K] == TAG_ACCESSOR:
      - Loads acc_id = i32(OBJ_PVAL_BASE[PSYM + K]), set_fn = ACC_SET_BASE[acc_id].
      - If set_fn >= 0: invokes set_fn with `this = obj` and 1 arg (TA, VA), then dispatches.
      - Else: leaves (TA, VA) at RESI (read-only accessor) and dispatches.

    Note: `br_dispatch_fn(37)` is called at nesting depth +2 inside this helper
    (so in vm.py inside `block`/`block`/`loop`/`if_(key == IDX)`, pass `lambda op: f.br(NUM_OPS - op + 6)`).
    """
    TA, VA, ARGC, IDX, RESI, PSYM, K = L["TA"], L["VA"], L["ARGC"], L["IDX"], L["RESI"], L["PSYM"], L["K"]

    f.i32_const(OBJ_PTAG_BASE).local_get(PSYM).local_get(K).i32_add().i32_add().i32_load8_u()
    f.i32_const(TAG_ACCESSOR).i32_eq().if_()
    # IDX = acc_id
    f.i32_const(OBJ_PVAL_BASE).local_get(PSYM).local_get(K).i32_add().i32_const(3).i32_shl().i32_add()
    f.f64_load().i32_trunc_f64_s().local_set(IDX)
    # IDX = ACC_SET_BASE[acc_id]
    f.i32_const(ACC_SET_BASE).local_get(IDX).i32_const(2).i32_shl().i32_add().i32_load().local_tee(IDX)
    f.i32_const(0).i32_ge_s().if_()
    # Slot RESI+0 = set_fn
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_FN).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().local_get(IDX).f64_convert_i32_s().f64_store()
    # Slot RESI+1 = arg0 (TA, VA)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_const(1).i32_add().i32_add().local_get(TA).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(1).i32_add().i32_const(3).i32_shl().i32_add().local_get(VA).f64_store()
    _emit_acc_call(f, L, RESI, IDX, ARGC, n_args=1)
    br_dispatch_fn(37)
    f.else_()
    # No setter defined -> no-op, leave assigned value (TA, VA) on stack
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().local_get(TA).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().local_get(VA).f64_store()
    br_dispatch_fn(37)
    f.end().end()
