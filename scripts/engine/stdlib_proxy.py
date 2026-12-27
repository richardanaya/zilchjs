"""ES6 Proxy support: new Proxy(target, handler) with get, set, has, deleteProperty traps.

Memory layout (add to layout.py):
  ST_PROXY_COUNT  = 0xFEE4   # u32: number of allocated proxies (cleared in build_eval)
  PROXY_TTAG_BASE = 0x2FA00  # u8[32]:  target tag
  PROXY_HTAG_BASE = 0x2FA20  # u8[32]:  handler tag
  PROXY_TVAL_BASE = 0x2FA80  # f64[32]: target value (0x2FA80..0x2FB7F)
  PROXY_HVAL_BASE = 0x2FB80  # f64[32]: handler value (0x2FB80..0x2FC7F)
  PROXY_SCRATCH   = 0x2FC80  # u8[16]:  scratch buffer for trap name interning

Tag & Opcode & Function indices (add to layout.py):
  TAG_PROXY               = 12
  OP_NEW_PROXY            = 170  # (target, handler) -> TAG_PROXY
  FN_STDLIB_PROXY_NEW     = 123  # shift FN_LEX..FN_EVAL by +3
  FN_STDLIB_PROXY_TRAP    = 124
  FN_STDLIB_PROXY_SYM_STR = 125
"""

from .wasm_emit import WasmFunc, I32, F64
from .layout import *

# Standalone defaults so this module can be imported before layout.py is patched.
ST_PROXY_COUNT  = globals().get("ST_PROXY_COUNT",  0xFEE4)
PROXY_TTAG_BASE = globals().get("PROXY_TTAG_BASE", 0x2FA00)
PROXY_HTAG_BASE = globals().get("PROXY_HTAG_BASE", 0x2FA20)
PROXY_TVAL_BASE = globals().get("PROXY_TVAL_BASE", 0x2FA80)
PROXY_HVAL_BASE = globals().get("PROXY_HVAL_BASE", 0x2FB80)
PROXY_SCRATCH   = globals().get("PROXY_SCRATCH",   0x2FC80)

TAG_PROXY = globals().get("TAG_PROXY", 12)
OP_NEW_PROXY = globals().get("OP_NEW_PROXY", 170)

FN_STDLIB_PROXY_NEW     = globals().get("FN_STDLIB_PROXY_NEW",     123)
FN_STDLIB_PROXY_TRAP    = globals().get("FN_STDLIB_PROXY_TRAP",    124)
FN_STDLIB_PROXY_SYM_STR = globals().get("FN_STDLIB_PROXY_SYM_STR", 125)

TRAP_GET = 0
TRAP_SET = 1
TRAP_HAS = 2
TRAP_DEL = 3


def build_proxy_new() -> WasmFunc:
    """stdlib_proxy_new(target_tag: i32, target_val: f64, handler_tag: i32, handler_val: f64) -> i32.

    Allocates a Proxy slot in the DOD Proxy table (max 32 proxies, wraps safely)
    and returns the proxy_id.
    """
    # params: 0=TTAG, 1=TVAL(f64), 2=HTAG, 3=HVAL(f64); locals: 4=PID(i32)
    f = WasmFunc([I32, F64, I32, F64], [I32], [(1, I32)])
    TTAG, TVAL, HTAG, HVAL, PID = 0, 1, 2, 3, 4

    f.i32_const(ST_PROXY_COUNT).i32_load().i32_const(31).i32_and().local_set(PID)
    f.i32_const(ST_PROXY_COUNT).local_get(PID).i32_const(1).i32_add().i32_store()

    f.i32_const(PROXY_TTAG_BASE).local_get(PID).i32_add().local_get(TTAG).i32_store8()
    f.i32_const(PROXY_HTAG_BASE).local_get(PID).i32_add().local_get(HTAG).i32_store8()
    f.i32_const(PROXY_TVAL_BASE).local_get(PID).i32_const(3).i32_shl().i32_add().local_get(TVAL).f64_store()
    f.i32_const(PROXY_HVAL_BASE).local_get(PID).i32_const(3).i32_shl().i32_add().local_get(HVAL).f64_store()

    f.local_get(PID)
    return f


def build_proxy_find_trap() -> WasmFunc:
    """stdlib_proxy_find_trap(proxy_id: i32, trap_kind: i32) -> i32.

    Looks up the trap function on proxy's handler object:
      trap_kind 0 = "get"
      trap_kind 1 = "set"
      trap_kind 2 = "has"
      trap_kind 3 = "deleteProperty"
    Returns fn_id (or 128 + clos_id) if the trap exists and is TAG_FN, else -1.
    """
    # params: 0=PID, 1=KIND; locals: 2=HOBJ, 3=SYM, 4=SLOT, 5=TLEN
    f = WasmFunc([I32, I32], [I32], [(4, I32)])
    PID, KIND, HOBJ, SYM, SLOT, TLEN = 0, 1, 2, 3, 4, 5

    # Handler must be TAG_OBJ
    f.i32_const(PROXY_HTAG_BASE).local_get(PID).i32_add().i32_load8_u()
    f.i32_const(TAG_OBJ).i32_ne().if_()
    f.i32_const(-1).ret()
    f.end()

    f.i32_const(PROXY_HVAL_BASE).local_get(PID).i32_const(3).i32_shl().i32_add()
    f.f64_load().i32_trunc_f64_s().local_set(HOBJ)

    def write_trap_name(name: str):
        for idx, ch in enumerate(name.encode("ascii")):
            f.i32_const(PROXY_SCRATCH + idx).i32_const(ch).i32_store8()
        f.i32_const(len(name)).local_set(TLEN)

    f.local_get(KIND).i32_const(TRAP_GET).i32_eq().if_()
    write_trap_name("get")
    f.else_()
    f.local_get(KIND).i32_const(TRAP_SET).i32_eq().if_()
    write_trap_name("set")
    f.else_()
    f.local_get(KIND).i32_const(TRAP_HAS).i32_eq().if_()
    write_trap_name("has")
    f.else_()
    write_trap_name("deleteProperty")
    f.end().end().end()

    f.i32_const(PROXY_SCRATCH).local_get(TLEN).call(FN_INTERN_IDENT).local_set(SYM)
    f.local_get(HOBJ).local_get(SYM).call(FN_LEAF_PROTO_LOOKUP).local_set(SLOT)

    f.local_get(SLOT).i32_const(0).i32_lt_s().if_()
    f.i32_const(-1).ret()
    f.end()

    f.i32_const(OBJ_PTAG_BASE).local_get(SLOT).i32_add().i32_load8_u()
    f.i32_const(TAG_FN).i32_ne().if_()
    f.i32_const(-1).ret()
    f.end()

    f.i32_const(OBJ_PVAL_BASE).local_get(SLOT).i32_const(3).i32_shl().i32_add()
    f.f64_load().i32_trunc_f64_s()
    return f


def build_proxy_sym_to_str() -> WasmFunc:
    """stdlib_proxy_sym_to_str(sym_id: i32) -> i32.

    Allocates a JS string from the symbol table entry for sym_id so it can be
    passed as the `prop` argument to Proxy traps.
    """
    f = WasmFunc([I32], [I32], [])
    SYM = 0
    f.i32_const(SYM_OFF_BASE).local_get(SYM).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(SYM_LEN_BASE).local_get(SYM).i32_const(2).i32_shl().i32_add().i32_load()
    f.call(FN_STR_ALLOC)
    return f


# ---------------------------------------------------------------------------
# VM dispatch helpers (to be called from build_vm_exec() in vm.py)
# ---------------------------------------------------------------------------

def _emit_trap_call(f: WasmFunc, L: dict, callee_slot_local: int, trap_fn_local: int,
                    pid_local: int, n_args: int):
    """Pushes a VM call frame to invoke a Proxy trap function with `this = handler`.

    Expects VM stack layout:
      [callee_slot]           = trap_fn (TAG_FN)
      [callee_slot + 1 .. +N] = arg0 .. argN-1
    Updates SP, SSP (BP), CSP, CLOS, THIST, THISV, and PC to enter the trap.
    When the trap executes OP_RET, its return value lands at `callee_slot`.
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
    f.i32_const(CALL_FAST_BASE).local_get(CSP).i32_add().i32_const(0).i32_store8()
    f.local_get(CSP).i32_const(1).i32_add().local_set(CSP)

    # Bind `this` = handler
    f.i32_const(PROXY_HTAG_BASE).local_get(pid_local).i32_add().i32_load8_u().local_set(THIST)
    f.i32_const(PROXY_HVAL_BASE).local_get(pid_local).i32_const(3).i32_shl().i32_add().f64_load().local_set(THISV)

    # Unwrap closure if trap_fn >= 128
    f.local_get(trap_fn_local).local_set(ARGC)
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

    # Set SP = BP + max(n_args, fn_argc) and jump to trap PC
    f.local_get(SSP)
    f.i32_const(n_args).local_get(TB).i32_gt_s().if_(I32)
    f.i32_const(n_args)
    f.else_()
    f.local_get(TB)
    f.end()
    f.i32_add().local_set(SP)
    f.i32_const(FN_PC_BASE).local_get(ARGC).i32_const(1).i32_shl().i32_add().i32_load8_u()
    f.i32_const(FN_PC_BASE + 1).local_get(ARGC).i32_const(1).i32_shl().i32_add().i32_load8_u().i32_const(8).i32_shl().i32_or().local_set(PC)


def emit_vm_new_proxy(f: WasmFunc, L: dict, pop_a, push_val):
    """VM handler for OP_NEW_PROXY: pops (handler, target) -> pushes TAG_PROXY."""
    TA, VA, TB, VB, IDX = L["TA"], L["VA"], L["TB"], L["VB"], L["IDX"]
    pop_a()  # handler -> (TA, VA)
    f.local_get(TA).local_set(TB)
    f.local_get(VA).local_set(VB)
    pop_a()  # target -> (TA, VA)
    f.local_get(TA).local_get(VA).local_get(TB).local_get(VB)
    f.call(FN_STDLIB_PROXY_NEW).local_set(IDX)
    push_val(lambda: f.i32_const(TAG_PROXY), lambda: f.local_get(IDX).f64_convert_i32_s())


def emit_vm_proxy_get(f: WasmFunc, L: dict, br_dispatch_fn):
    """Insert at top of OP_GET_PROP after reading IDX=sym_id, RESI=SP-1, TA=tag, ARGC=val_i32.

    If TA == TAG_PROXY:
      - If handler has `get` trap: invokes trap(target, prop_str, receiver) and dispatches.
      - Else: unwraps target into (TA, ARGC) so normal OP_GET_PROP falls through.
    """
    TA, ARGC, IDX, RESI, PSYM, K = L["TA"], L["ARGC"], L["IDX"], L["RESI"], L["PSYM"], L["K"]
    f.local_get(TA).i32_const(TAG_PROXY).i32_eq().if_()
    f.local_get(ARGC).i32_const(TRAP_GET).call(FN_STDLIB_PROXY_TRAP).local_tee(PSYM)
    f.i32_const(0).i32_ge_s().if_()
    # Slot RESI+0 = trap_fn
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_FN).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().local_get(PSYM).f64_convert_i32_s().f64_store()
    # Slot RESI+1 = target
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_const(1).i32_add().i32_add()
    f.i32_const(PROXY_TTAG_BASE).local_get(ARGC).i32_add().i32_load8_u().i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(1).i32_add().i32_const(3).i32_shl().i32_add()
    f.i32_const(PROXY_TVAL_BASE).local_get(ARGC).i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    # Slot RESI+2 = prop_str
    f.local_get(IDX).call(FN_STDLIB_PROXY_SYM_STR).local_set(K)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_const(2).i32_add().i32_add().i32_const(TAG_STR).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(2).i32_add().i32_const(3).i32_shl().i32_add().local_get(K).f64_convert_i32_s().f64_store()
    # Slot RESI+3 = receiver (the proxy itself)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_const(3).i32_add().i32_add().i32_const(TAG_PROXY).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_add().i32_const(3).i32_shl().i32_add().local_get(ARGC).f64_convert_i32_s().f64_store()
    # Save proxy_id in IDX before _emit_trap_call clobbers ARGC
    f.local_get(ARGC).local_set(IDX)
    _emit_trap_call(f, L, RESI, PSYM, IDX, n_args=3)
    br_dispatch_fn(36)
    f.else_()
    # Fallback: unwrap target into (TA, ARGC)
    f.i32_const(PROXY_TTAG_BASE).local_get(ARGC).i32_add().i32_load8_u().local_set(TA)
    f.i32_const(PROXY_TVAL_BASE).local_get(ARGC).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ARGC)
    f.end().end()


def emit_vm_proxy_set(f: WasmFunc, L: dict, br_dispatch_fn):
    """Insert at top of OP_SET_PROP (when keep_obj=False) after pop_a() -> (TA, VA) and RESI=SP-1, ARGC=obj_i32.

    If TAG_STACK[RESI] == TAG_PROXY:
      - If handler has `set` trap: invokes trap(target, prop_str, value, receiver) and dispatches.
      - Else: unwraps target_val into ARGC so normal OP_SET_PROP mutates target.
    """
    TA, VA, ARGC, IDX, RESI, PSYM, K = L["TA"], L["VA"], L["ARGC"], L["IDX"], L["RESI"], L["PSYM"], L["K"]
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_load8_u().i32_const(TAG_PROXY).i32_eq().if_()
    f.local_get(ARGC).i32_const(TRAP_SET).call(FN_STDLIB_PROXY_TRAP).local_tee(PSYM)
    f.i32_const(0).i32_ge_s().if_()
    # Slot RESI+0 = trap_fn
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_FN).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().local_get(PSYM).f64_convert_i32_s().f64_store()
    # Slot RESI+1 = target
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_const(1).i32_add().i32_add()
    f.i32_const(PROXY_TTAG_BASE).local_get(ARGC).i32_add().i32_load8_u().i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(1).i32_add().i32_const(3).i32_shl().i32_add()
    f.i32_const(PROXY_TVAL_BASE).local_get(ARGC).i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    # Slot RESI+2 = prop_str
    f.local_get(IDX).call(FN_STDLIB_PROXY_SYM_STR).local_set(K)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_const(2).i32_add().i32_add().i32_const(TAG_STR).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(2).i32_add().i32_const(3).i32_shl().i32_add().local_get(K).f64_convert_i32_s().f64_store()
    # Slot RESI+3 = value (TA, VA)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_const(3).i32_add().i32_add().local_get(TA).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_add().i32_const(3).i32_shl().i32_add().local_get(VA).f64_store()
    # Slot RESI+4 = receiver (the proxy itself)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_const(4).i32_add().i32_add().i32_const(TAG_PROXY).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(4).i32_add().i32_const(3).i32_shl().i32_add().local_get(ARGC).f64_convert_i32_s().f64_store()
    f.local_get(ARGC).local_set(IDX)
    _emit_trap_call(f, L, RESI, PSYM, IDX, n_args=4)
    br_dispatch_fn(37)
    f.else_()
    f.i32_const(PROXY_TVAL_BASE).local_get(ARGC).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ARGC)
    f.end().end()


def emit_vm_proxy_has(f: WasmFunc, L: dict, br_dispatch_fn):
    """Insert at top of OP_IN after pop_a() -> (TA, VA), ARGC=i32(VA), RESI=SP-1, IDX=key_str_id.

    If TA == TAG_PROXY:
      - If handler has `has` trap: invokes trap(target, prop_str) and dispatches.
      - Else: unwraps target_val into ARGC so normal OP_IN checks `prop in target`.
    """
    TA, ARGC, IDX, RESI, PSYM = L["TA"], L["ARGC"], L["IDX"], L["RESI"], L["PSYM"]
    f.local_get(TA).i32_const(TAG_PROXY).i32_eq().if_()
    f.local_get(ARGC).i32_const(TRAP_HAS).call(FN_STDLIB_PROXY_TRAP).local_tee(PSYM)
    f.i32_const(0).i32_ge_s().if_()
    # Slot RESI+0 = trap_fn
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_FN).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().local_get(PSYM).f64_convert_i32_s().f64_store()
    # Slot RESI+1 = target
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_const(1).i32_add().i32_add()
    f.i32_const(PROXY_TTAG_BASE).local_get(ARGC).i32_add().i32_load8_u().i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(1).i32_add().i32_const(3).i32_shl().i32_add()
    f.i32_const(PROXY_TVAL_BASE).local_get(ARGC).i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    # Slot RESI+2 = prop_str (IDX)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_const(2).i32_add().i32_add().i32_const(TAG_STR).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(2).i32_add().i32_const(3).i32_shl().i32_add().local_get(IDX).f64_convert_i32_s().f64_store()
    f.local_get(ARGC).local_set(IDX)
    _emit_trap_call(f, L, RESI, PSYM, IDX, n_args=2)
    br_dispatch_fn(93)
    f.else_()
    f.i32_const(PROXY_TVAL_BASE).local_get(ARGC).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ARGC)
    f.end().end()


def emit_vm_proxy_delete(f: WasmFunc, L: dict, br_dispatch_fn):
    """Insert at top of OP_DEL_PROP after read_u8() -> IDX=sym_id, RESI=SP-1, ARGC=obj_i32.

    If TAG_STACK[RESI] == TAG_PROXY:
      - If handler has `deleteProperty` trap: invokes trap(target, prop_str) and dispatches.
      - Else: unwraps target_val into ARGC so normal OP_DEL_PROP deletes from target.
    """
    ARGC, IDX, RESI, PSYM, K = L["ARGC"], L["IDX"], L["RESI"], L["PSYM"], L["K"]
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_load8_u().i32_const(TAG_PROXY).i32_eq().if_()
    f.local_get(ARGC).i32_const(TRAP_DEL).call(FN_STDLIB_PROXY_TRAP).local_tee(PSYM)
    f.i32_const(0).i32_ge_s().if_()
    # Slot RESI+0 = trap_fn
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_FN).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().local_get(PSYM).f64_convert_i32_s().f64_store()
    # Slot RESI+1 = target
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_const(1).i32_add().i32_add()
    f.i32_const(PROXY_TTAG_BASE).local_get(ARGC).i32_add().i32_load8_u().i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(1).i32_add().i32_const(3).i32_shl().i32_add()
    f.i32_const(PROXY_TVAL_BASE).local_get(ARGC).i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    # Slot RESI+2 = prop_str
    f.local_get(IDX).call(FN_STDLIB_PROXY_SYM_STR).local_set(K)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_const(2).i32_add().i32_add().i32_const(TAG_STR).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(2).i32_add().i32_const(3).i32_shl().i32_add().local_get(K).f64_convert_i32_s().f64_store()
    f.local_get(ARGC).local_set(IDX)
    _emit_trap_call(f, L, RESI, PSYM, IDX, n_args=2)
    br_dispatch_fn(116)
    f.else_()
    f.i32_const(PROXY_TVAL_BASE).local_get(ARGC).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ARGC)
    f.end().end()
