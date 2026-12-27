"""DOD Destructuring Iterator Protocol VM handlers & `OP_SET_FN_NAME` (`228..232`).

Implements ES6 iterator protocol for array destructuring (`[a, , b, ...rest] = rhs`)
and `SetFunctionName` (`OP_SET_FN_NAME`) for anonymous default initializers, with
zero overhead on non-iterator `OP_RET` frames (1-byte `ITER_CSP_PHASE[CSP]` check).

Exports:
  - `emit_vm_iter_init(f: WasmFunc) -> None`
      Zeroes `ST_ITER_SP`, `ITER_PHASE_BASE[0..15]`, and `ITER_CSP_PHASE[0..63]`.
  - `emit_vm_iter_ops(f: WasmFunc, L: dict, read_u8, push_val, pop_a, num_ops: int) -> None`
      Emits VM opcode handlers `228..232`:
        * `228 OP_SET_FN_NAME <u8 sym_id>`
        * `229 OP_ITER_INIT`
        * `230 OP_ITER_STEP`
        * `231 OP_ITER_REST`
        * `232 OP_ITER_CLOSE`
  - `emit_vm_iter_ret_hook(f: WasmFunc, L: dict, push_val, br_dispatch) -> None`
      `OP_RET` continuation hook (called right after `emit_vm_toprim_ret_hook`,
      BEFORE `push_val(TA, VA)`). Invokes `br_dispatch()` at exact nesting depth +2.
  - `emit_vm_iter_clear_phase(f: WasmFunc, L: dict) -> None`
      Clears `ITER_CSP_PHASE[CSP..63]` (and closes any unwound generator frames in
      `GEN_CALL_ID[CSP..63]`) on exception unwind inside `OP_THROW`.
"""

from .wasm_emit import WasmFunc, I32
from .layout import (
    ACC_GET_BASE,
    ARR_ETAG_BASE,
    ARR_EVAL_BASE,
    ARR_LEN_BASE,
    ARR_OFF_BASE,
    BIND_FN_BASE,
    BIND_TTAG_BASE,
    BIND_TVAL_BASE,
    CALL_IS_NEW,
    CALL_OLD_BP,
    CALL_OLD_CLOS,
    CALL_OLD_SP,
    CALL_RET_PC,
    CALL_THIS_TAG,
    CALL_THIS_VAL,
    CLOS_FN_BASE,
    EXC_BP_BASE,
    EXC_CSP_BASE,
    EXC_PC_BASE,
    EXC_SP_BASE,
    FN_ARGC_BASE,
    FN_INTERN_IDENT,
    FN_IS_GEN_BASE,
    FN_LEAF_PROTO_LOOKUP,
    FN_NAME_STR_BASE,
    FN_PC_BASE,
    FN_REST_BASE,
    FN_RT_IS_TRUTHY,
    FN_STDLIB_ARR_TOSPLICE,
    FN_STDLIB_FN_BIND_PREP,
    FN_STDLIB_GEN_NEW,
    FN_STDLIB_GEN_RESTORE,
    FN_STDLIB_NEW_ERROR,
    FN_STR_ALLOC,
    GEN_CALL_ID,
    GEN_CLOS_BASE,
    GEN_PC_BASE,
    GEN_STATE_BASE,
    GEN_TTAG_BASE,
    GEN_TVAL_BASE,
    ITER_CSP_PHASE,
    ITER_CSP_SLOT,
    ITER_DONE_BASE,
    ITER_IDX_BASE,
    ITER_PHASE_BASE,
    ITER_RES_BASE,
    ITER_TAG_BASE,
    ITER_VAL_BASE,
    OBJ_PTAG_BASE,
    OBJ_PVAL_BASE,
    OP_ITER_CLOSE,
    OP_ITER_INIT,
    OP_ITER_REST,
    OP_ITER_STEP,
    OP_SET_FN_NAME,
    RES_TAG,
    RES_VAL,
    ST_ARR_COUNT,
    ST_ARR_ELEM_N,
    ST_ARR_PROTO_OBJ,
    ST_ITER_SP,
    STR_DATA_BASE,
    STR_LEN_BASE,
    STR_OFF_BASE,
    SYM_LEN_BASE,
    SYM_OFF_BASE,
    TAG_ACCESSOR,
    TAG_ARR,
    TAG_BOOL,
    TAG_FN,
    TAG_GEN,
    TAG_NULL,
    TAG_NUM,
    TAG_OBJ,
    TAG_STACK_BASE,
    TAG_STR,
    TAG_UNDEF,
    TOPRIM_SCRATCH,
    VAL_STACK_BASE,
)
from .stmt_finally import emit_vm_throw_fin_hook
from .vm_fast_call import emit_vm_mark_slow_call
from .vm_toprim_fallback import emit_vm_toprim_clear_phase

ERR_KIND_TYPE_ERROR = 1

GEN_SUSPENDED_YIELD = 1
GEN_COMPLETED = 3
GEN_NO_FRAME = 0xFF

# Continuation phases recorded in ITER_CSP_PHASE[CSP]
_PH_GET_ITER = 1       # [Symbol.iterator]() returned iterator obj/gen
_PH_STEP_NEXT = 2      # OP_ITER_STEP iter.next() returned {value, done}
_PH_REST_NEXT = 3      # OP_ITER_REST iter.next() returned {value, done}
_PH_CLOSE_RET = 4      # OP_ITER_CLOSE iter.return() returned
_PH_STEP_VAL_GET = 5   # OP_ITER_STEP res.value getter returned value
_PH_REST_VAL_GET = 6   # OP_ITER_REST res.value getter returned value
_PH_ITER_GETTER = 7    # OP_ITER_INIT [Symbol.iterator] getter returned fn
_PH_CLOSE_GETTER = 8   # OP_ITER_CLOSE iter.return getter returned fn
_PH_STEP_NEXT_GET = 9  # OP_ITER_STEP iter.next getter returned fn
_PH_REST_NEXT_GET = 10 # OP_ITER_REST iter.next getter returned fn


def emit_vm_iter_init(f: WasmFunc) -> None:
    """Zero `ST_ITER_SP`, `ITER_PHASE_BASE[0..15]`, and `ITER_CSP_PHASE[0..63]`.

    Uses zero locals so it can be called safely from either `build_vm_exec` or
    `build_eval`.
    """
    f.i32_const(ST_ITER_SP).i32_const(0).i32_store()
    for off in range(0, 16, 8):
        f.i32_const(ITER_PHASE_BASE + off).i64_const(0).i64_store()
    for off in range(0, 64, 8):
        f.i32_const(ITER_CSP_PHASE + off).i64_const(0).i64_store()


def emit_vm_iter_clear_phase(f: WasmFunc, L: dict) -> None:
    """Clear `ITER_CSP_PHASE[CSP..63]` and close unwound generator frames on `OP_THROW`.

    Call inside `OP_THROW` right after `CSP` is restored from `EXC_CSP_BASE`
    (alongside `emit_vm_toprim_clear_phase`). Clobbers only `K` and `IDX`.
    """
    CSP, K, IDX = L["CSP"], L["K"], L["IDX"]

    f.local_get(CSP).local_set(K)
    f.block().loop()
    f.local_get(K).i32_const(64).i32_ge_s().br_if(1)
    # Clear active iterator continuation phase (and its slot's gen-resume flag)
    f.i32_const(ITER_CSP_PHASE).local_get(K).i32_add().i32_load8_u().if_()
    f.i32_const(ITER_CSP_PHASE).local_get(K).i32_add().i32_const(0).i32_store8()
    f.i32_const(ITER_CSP_SLOT).local_get(K).i32_add().i32_load8_u().local_set(IDX)
    f.i32_const(ITER_PHASE_BASE).local_get(IDX).i32_add().i32_const(0).i32_store8()
    f.end()
    # Close any generator frame unwound by this exception
    f.i32_const(GEN_CALL_ID).local_get(K).i32_add().i32_load8_u().local_tee(IDX)
    f.i32_const(GEN_NO_FRAME).i32_ne().if_()
    f.i32_const(GEN_STATE_BASE).local_get(IDX).i32_add().i32_const(GEN_COMPLETED).i32_store8()
    f.i32_const(GEN_CALL_ID).local_get(K).i32_add().i32_const(GEN_NO_FRAME).i32_store8()
    f.end()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()


def _emit_intern_ascii(f: WasmFunc, name: str, out_local: int) -> None:
    """Intern a short ASCII property name via `TOPRIM_SCRATCH` -> `out_local`."""
    raw = name.encode("ascii")
    for idx, ch in enumerate(raw):
        f.i32_const(TOPRIM_SCRATCH + idx).i32_const(ch).i32_store8()
    f.i32_const(TOPRIM_SCRATCH).i32_const(len(raw)).call(FN_INTERN_IDENT).local_set(out_local)


def _emit_iter_throw_te(f: WasmFunc, L: dict) -> None:
    """Construct and throw a `TypeError` (falls through after catch/finally unwind)."""
    PC, SP, CSP, SSP, ESP = L["PC"], L["SP"], L["CSP"], L["SSP"], L["ESP"]
    TA, VA, K = L["TA"], L["VA"], L["K"]

    f.i32_const(ERR_KIND_TYPE_ERROR).i32_const(TAG_UNDEF).f64_const(0.0)
    f.call(FN_STDLIB_NEW_ERROR).f64_convert_i32_s().local_set(VA)
    f.i32_const(TAG_OBJ).local_set(TA)

    f.block()
    emit_vm_throw_fin_hook(f, L, lambda: f.br(2))
    f.local_get(ESP).i32_eqz().if_()
    f.i32_const(RES_TAG).local_get(TA).i32_store()
    f.i32_const(RES_VAL).local_get(VA).f64_store()
    f.i32_const(-5).ret()
    f.end()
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
    f.end()
    emit_vm_iter_clear_phase(f, L)


def _emit_alloc_empty_arr(f: WasmFunc, out_local: int, tmp_off_local: int, reserve_elems: int = 16) -> None:
    """Allocate an empty DOD array (`len=0`), reserving `reserve_elems` element slots."""
    f.i32_const(ST_ARR_COUNT).i32_load().local_set(out_local)
    f.i32_const(ST_ARR_ELEM_N).i32_load().local_set(tmp_off_local)
    f.i32_const(ARR_LEN_BASE).local_get(out_local).i32_const(2).i32_shl().i32_add().i32_const(0).i32_store()
    f.i32_const(ARR_OFF_BASE).local_get(out_local).i32_const(2).i32_shl().i32_add().local_get(tmp_off_local).i32_store()
    f.i32_const(ST_ARR_COUNT).local_get(out_local).i32_const(1).i32_add().i32_store()
    f.i32_const(ST_ARR_ELEM_N).local_get(tmp_off_local).i32_const(reserve_elems).i32_add().i32_store()


def _emit_append_rest_arr(f: WasmFunc, L: dict, arr_local: int, tag_local: int, val_f64_local: int) -> None:
    """Append `(tag_local, val_f64_local)` to DOD array `arr_local` (clobbers K, PSYM, TB)."""
    K, PSYM, TB = L["K"], L["PSYM"], L["TB"]

    f.i32_const(ARR_LEN_BASE).local_get(arr_local).i32_const(2).i32_shl().i32_add().i32_load().local_set(K)
    f.i32_const(ARR_OFF_BASE).local_get(arr_local).i32_const(2).i32_shl().i32_add().i32_load()
    f.local_get(K).i32_add().local_set(PSYM)
    f.local_get(PSYM).i32_const(8192).i32_lt_s().if_()
    f.i32_const(ARR_ETAG_BASE).local_get(PSYM).i32_add().local_get(tag_local).i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add().local_get(val_f64_local).f64_store()
    f.i32_const(ARR_LEN_BASE).local_get(arr_local).i32_const(2).i32_shl().i32_add()
    f.local_get(K).i32_const(1).i32_add().i32_store()
    f.local_get(PSYM).i32_const(1).i32_add().local_tee(TB)
    f.i32_const(ST_ARR_ELEM_N).i32_load().i32_gt_s().if_()
    f.i32_const(ST_ARR_ELEM_N).local_get(TB).i32_store()
    f.end()
    f.end()


def _emit_resume_gen(
    f: WasmFunc,
    L: dict,
    gid_local: int,
    state_local: int,
    slot_local: int,
    phase_tag: int,
) -> None:
    """Resume generator `gid_local` (`state != GEN_COMPLETED`), returning to `PC - 1`.

    Leaves `ITER_CSP_PHASE[CSP] = 0` so BOTH `OP_YIELD` and `OP_RET` push the
    `{value, done}` result object above `slot` and jump back to `PC - 1`
    (re-entering `OP_ITER_STEP` or `OP_ITER_REST`).
    """
    PC, SP, CSP, SSP = L["PC"], L["SP"], L["CSP"], L["SSP"]
    CLOS, THIST, THISV = L["CLOS"], L["THIST"], L["THISV"]
    ARGC, TB, RESI, IDX = L["ARGC"], L["TB"], L["RESI"], L["IDX"]
    FUEL = L.get("FUEL", 15)

    # Shuffle arguments via Wasm stack to prevent local aliasing
    f.local_get(gid_local).local_get(state_local).local_get(slot_local)
    f.local_set(RESI).local_set(TB).local_set(ARGC)

    f.local_get(FUEL).i32_const(1).i32_sub().local_tee(FUEL).i32_eqz().if_().i32_const(-6).ret().end()

    f.i32_const(ITER_PHASE_BASE).local_get(RESI).i32_add().i32_const(phase_tag).i32_store8()
    f.i32_const(ITER_CSP_PHASE).local_get(CSP).i32_add().i32_const(0).i32_store8()

    # Save caller frame with CALL_RET_PC = PC - 1 and CALL_OLD_SP = SP (above slot)
    f.local_get(CSP).i32_const(2).i32_shl().local_set(IDX)
    f.i32_const(CALL_RET_PC).local_get(IDX).i32_add().local_get(PC).i32_const(1).i32_sub().i32_store()
    f.i32_const(CALL_OLD_BP).local_get(IDX).i32_add().local_get(SSP).i32_store()
    f.i32_const(CALL_OLD_SP).local_get(IDX).i32_add().local_get(SP).i32_store()
    f.i32_const(CALL_OLD_CLOS).local_get(CSP).i32_add().local_get(CLOS).i32_store8()
    f.i32_const(CALL_IS_NEW).local_get(CSP).i32_add().i32_const(0).i32_store8()
    f.i32_const(CALL_THIS_TAG).local_get(CSP).i32_add().local_get(THIST).i32_store8()
    f.i32_const(CALL_THIS_VAL).local_get(CSP).i32_const(3).i32_shl().i32_add().local_get(THISV).f64_store()
    f.i32_const(GEN_CALL_ID).local_get(CSP).i32_add().local_get(ARGC).i32_store8()
    emit_vm_mark_slow_call(f, L)
    f.local_get(CSP).i32_const(1).i32_add().local_set(CSP)

    # Restore generator frame at BP = SP
    f.local_get(SP).local_set(SSP)
    f.local_get(ARGC).local_get(SSP).call(FN_STDLIB_GEN_RESTORE).local_set(SP)

    # If resuming from OP_YIELD, push undefined as the yield expression result
    f.local_get(TB).i32_const(GEN_SUSPENDED_YIELD).i32_eq().if_()
    f.i32_const(TAG_STACK_BASE).local_get(SP).i32_add().i32_const(TAG_UNDEF).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(SP).i32_const(3).i32_shl().i32_add().f64_const(0.0).f64_store()
    f.local_get(SP).i32_const(1).i32_add().local_set(SP)
    f.end()

    # Restore generator closure, `this`, and PC
    f.i32_const(GEN_CLOS_BASE).local_get(ARGC).i32_add().i32_load8_u().local_set(CLOS)
    f.i32_const(GEN_TTAG_BASE).local_get(ARGC).i32_add().i32_load8_u().local_set(THIST)
    f.i32_const(GEN_TVAL_BASE).local_get(ARGC).i32_const(3).i32_shl().i32_add().f64_load().local_set(THISV)
    f.i32_const(GEN_PC_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().local_set(PC)


def _emit_iter_call_fn(
    f: WasmFunc,
    L: dict,
    fn_val_local: int,
    this_obj_local: int,
    slot_local: int,
    phase_val: int,
    this_tag: int = TAG_OBJ,
) -> None:
    """Invoke 0-arg JS function `fn_val_local` with `this = (TAG_OBJ, this_obj_local)`.

    Records `ITER_CSP_SLOT[CSP] = slot_local`, `ITER_CSP_PHASE[CSP] = phase_val`,
    `CALL_RET_PC[CSP] = PC`, `CALL_OLD_SP[CSP] = SP`, and marks the frame slow.
    Handles plain functions, closures (`>= 128`), bound functions (`>= 256`),
    rest parameters, and generator functions (`FN_IS_GEN_BASE[fn] != 0`, e.g.
    `obj[Symbol.iterator] = function* () { ... }`).
    """
    PC, SP, CSP, SSP = L["PC"], L["SP"], L["CSP"], L["SSP"]
    CLOS, THIST, THISV = L["CLOS"], L["THIST"], L["THISV"]
    TA, TB, IDX, K, PSYM, ARGC = L["TA"], L["TB"], L["IDX"], L["K"], L["PSYM"], L["ARGC"]
    FUEL = L.get("FUEL", 15)

    # Shuffle inputs via Wasm stack -> TA = fn_val, TB = this_obj, PSYM = slot
    f.local_get(fn_val_local).local_get(this_obj_local).local_get(slot_local)
    f.local_set(PSYM).local_set(TB).local_set(TA)

    f.local_get(FUEL).i32_const(1).i32_sub().local_tee(FUEL).i32_eqz().if_().i32_const(-6).ret().end()

    # Save caller frame at CSP
    f.local_get(CSP).i32_const(2).i32_shl().local_set(IDX)
    f.i32_const(CALL_RET_PC).local_get(IDX).i32_add().local_get(PC).i32_store()
    f.i32_const(CALL_OLD_BP).local_get(IDX).i32_add().local_get(SSP).i32_store()
    f.i32_const(CALL_OLD_SP).local_get(IDX).i32_add().local_get(SP).i32_store()
    f.i32_const(CALL_OLD_CLOS).local_get(CSP).i32_add().local_get(CLOS).i32_store8()
    f.i32_const(CALL_IS_NEW).local_get(CSP).i32_add().i32_const(0).i32_store8()
    f.i32_const(CALL_THIS_TAG).local_get(CSP).i32_add().local_get(THIST).i32_store8()
    f.i32_const(CALL_THIS_VAL).local_get(CSP).i32_const(3).i32_shl().i32_add().local_get(THISV).f64_store()
    f.i32_const(GEN_CALL_ID).local_get(CSP).i32_add().i32_const(GEN_NO_FRAME).i32_store8()
    emit_vm_mark_slow_call(f, L)
    f.i32_const(0x2FE00).local_get(CSP).i32_add().i32_const(0).i32_store8()
    f.i32_const(ITER_CSP_SLOT).local_get(CSP).i32_add().local_get(PSYM).i32_store8()
    f.i32_const(ITER_CSP_PHASE).local_get(CSP).i32_add().i32_const(phase_val).i32_store8()
    f.local_get(CSP).i32_const(1).i32_add().local_set(CSP)

    # Bind `this` = (this_tag, TB), new BP = SP, initial call_argc = 0
    f.i32_const(this_tag).local_set(THIST)
    f.local_get(TB).f64_convert_i32_s().local_set(THISV)
    f.local_get(SP).local_set(SSP)
    f.i32_const(0).local_set(IDX)

    # Unwrap bound functions (TA >= 256)
    f.block().loop()
    f.local_get(TA).i32_const(256).i32_lt_s().br_if(1)
    f.local_get(TA).i32_const(256).i32_sub().local_set(K)
    f.i32_const(BIND_TTAG_BASE).local_get(K).i32_add().i32_load8_u().local_set(THIST)
    f.i32_const(BIND_TVAL_BASE).local_get(K).i32_const(3).i32_shl().i32_add().f64_load().local_set(THISV)
    f.local_get(K).local_get(SSP).local_get(IDX).call(FN_STDLIB_FN_BIND_PREP).local_set(IDX)
    f.i32_const(BIND_FN_BASE).local_get(K).i32_const(2).i32_shl().i32_add().i32_load().local_set(TA)
    f.br(0)
    f.end().end()

    # Unwrap closure (TA >= 128)
    f.local_get(TA).i32_const(128).i32_ge_s().if_()
    f.local_get(TA).i32_const(128).i32_sub().local_tee(CLOS)
    f.i32_const(CLOS_FN_BASE).i32_add().i32_load8_u().local_set(TA)
    f.end()

    # Generator function intercept (e.g., obj[Symbol.iterator] = function* () { ... })
    f.i32_const(FN_IS_GEN_BASE).local_get(TA).i32_add().i32_load8_u().if_()
    f.local_get(TA).local_get(CLOS).local_get(THIST).local_get(THISV)
    f.local_get(SSP).local_get(IDX).call(FN_STDLIB_GEN_NEW).local_set(K)
    # Restore caller frame immediately (PC already points to next instruction)
    f.local_get(CSP).i32_const(1).i32_sub().local_set(CSP)
    f.i32_const(ITER_CSP_PHASE).local_get(CSP).i32_add().i32_const(0).i32_store8()
    f.i32_const(CALL_OLD_CLOS).local_get(CSP).i32_add().i32_load8_u().local_set(CLOS)
    f.i32_const(CALL_THIS_TAG).local_get(CSP).i32_add().i32_load8_u().local_set(THIST)
    f.i32_const(CALL_THIS_VAL).local_get(CSP).i32_const(3).i32_shl().i32_add().f64_load().local_set(THISV)
    f.local_get(CSP).i32_const(2).i32_shl().local_set(IDX)
    f.i32_const(CALL_OLD_BP).local_get(IDX).i32_add().i32_load().local_set(SSP)
    f.i32_const(CALL_OLD_SP).local_get(IDX).i32_add().i32_load().local_set(SP)
    if phase_val == _PH_GET_ITER:
        f.i32_const(ITER_TAG_BASE).local_get(PSYM).i32_add().i32_const(TAG_GEN).i32_store8()
        f.i32_const(ITER_VAL_BASE).local_get(PSYM).i32_const(2).i32_shl().i32_add().local_get(K).i32_store()
    elif phase_val == _PH_CLOSE_RET:
        f.i32_const(ST_ITER_SP).local_get(PSYM).i32_store()
    f.else_()
    # Optional rest parameter packing
    f.i32_const(FN_REST_BASE).local_get(TA).i32_add().i32_load8_u().local_tee(TB).if_()
    f.local_get(TB).i32_const(1).i32_sub().local_set(TB)  # rest_slot
    f.i32_const(ST_ARR_COUNT).i32_load().local_set(ARGC)
    f.i32_const(ST_ARR_ELEM_N).i32_load().local_set(PSYM)
    f.local_get(IDX).local_get(TB).i32_gt_s().if_(I32)
    f.local_get(IDX).local_get(TB).i32_sub()
    f.else_()
    f.i32_const(0)
    f.end().local_set(K)
    f.i32_const(ARR_LEN_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().local_get(K).i32_store()
    f.i32_const(ARR_OFF_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().local_get(PSYM).i32_store()
    f.i32_const(ST_ARR_COUNT).local_get(ARGC).i32_const(1).i32_add().i32_store()
    f.i32_const(ST_ARR_ELEM_N).local_get(PSYM).local_get(K).i32_add().i32_store()
    f.local_get(TB).local_set(K)
    f.block().loop()
    f.local_get(K).local_get(IDX).i32_ge_s().br_if(1)
    f.i32_const(ARR_ETAG_BASE).local_get(PSYM).local_get(K).local_get(TB).i32_sub().i32_add().i32_add()
    f.i32_const(TAG_STACK_BASE).local_get(SSP).local_get(K).i32_add().i32_add().i32_load8_u().i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(PSYM).local_get(K).local_get(TB).i32_sub().i32_add().i32_const(3).i32_shl().i32_add()
    f.i32_const(VAL_STACK_BASE).local_get(SSP).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()
    f.i32_const(TAG_STACK_BASE).local_get(SSP).local_get(TB).i32_add().i32_add().i32_const(TAG_ARR).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(SSP).local_get(TB).i32_add().i32_const(3).i32_shl().i32_add()
    f.local_get(ARGC).f64_convert_i32_s().f64_store()
    f.local_get(TB).i32_const(1).i32_add().local_set(IDX)
    f.end()

    # Zero-fill omitted params [IDX .. fn_argc - 1] with TAG_UNDEF
    f.i32_const(FN_ARGC_BASE).local_get(TA).i32_add().i32_load8_u().local_set(TB)
    f.local_get(IDX).local_set(K)
    f.block().loop()
    f.local_get(K).local_get(TB).i32_ge_s().br_if(1)
    f.i32_const(TAG_STACK_BASE).local_get(SSP).local_get(K).i32_add().i32_add().i32_const(TAG_UNDEF).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(SSP).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_const(0.0).f64_store()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()

    # SP = SSP + max(TB, IDX)
    f.local_get(TB).local_get(IDX).i32_gt_s().if_()
    f.local_get(SSP).local_get(TB).i32_add().local_set(SP)
    f.else_()
    f.local_get(SSP).local_get(IDX).i32_add().local_set(SP)
    f.end()

    # Jump to callee PC
    f.i32_const(FN_PC_BASE).local_get(TA).i32_const(1).i32_shl().i32_add().i32_load8_u()
    f.i32_const(FN_PC_BASE + 1).local_get(TA).i32_const(1).i32_shl().i32_add().i32_load8_u()
    f.i32_const(8).i32_shl().i32_or().local_set(PC)
    f.end()


def emit_vm_iter_ops(f: WasmFunc, L: dict, read_u8, push_val, pop_a, num_ops: int) -> None:
    """Emit VM dispatch handlers for opcodes `228..232`.

    Each opcode starts with `f.end()` (closing its dispatch block) and finishes
    with `f.br(num_ops - op)` back to `$dispatch`.
    """
    SP = L["SP"]
    TA, TB, VA = L["TA"], L["TB"], L["VA"]
    IDX, RESI, ARGC, PSYM, K = L["IDX"], L["RESI"], L["ARGC"], L["PSYM"], L["K"]

    # ==================================================================
    # 228: OP_SET_FN_NAME <u8 sym_id>
    #   Peeks top; if anonymous TAG_FN (FN_NAME_STR_BASE[fn_slot] < 0),
    #   sets FN_NAME_STR_BASE[fn_slot] = str(sym_id).
    # ==================================================================
    f.end()
    read_u8()  # IDX = sym_id
    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_load8_u().i32_const(TAG_FN).i32_eq().if_()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ARGC)
    # Ignore bound functions (>= 256); unwrap closures (128..255)
    f.local_get(ARGC).i32_const(256).i32_lt_s().if_()
    f.local_get(ARGC).i32_const(128).i32_ge_s().if_()
    f.i32_const(CLOS_FN_BASE).local_get(ARGC).i32_const(128).i32_sub().i32_add().i32_load8_u().local_set(ARGC)
    f.end()
    f.i32_const(FN_NAME_STR_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().i32_const(0).i32_lt_s().if_()
    f.i32_const(FN_NAME_STR_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add()
    f.i32_const(SYM_OFF_BASE).local_get(IDX).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(SYM_LEN_BASE).local_get(IDX).i32_const(2).i32_shl().i32_add().i32_load()
    f.call(FN_STR_ALLOC).i32_store()
    f.end()
    f.end()
    f.end()
    f.br(num_ops - OP_SET_FN_NAME)

    # ==================================================================
    # 229: OP_ITER_INIT
    #   Pops rhs -> acquires iterator slot, pushes (TAG_NUM, slot).
    # ==================================================================
    f.end()
    f.block()  # $done_229
    f.block()  # $throw_te_229
    pop_a()  # (TA, VA) = rhs

    # Allocate slot = ST_ITER_SP & 15; ST_ITER_SP = (slot + 1) & 15
    f.i32_const(ST_ITER_SP).i32_load().i32_const(15).i32_and().local_set(RESI)
    f.i32_const(ST_ITER_SP).local_get(RESI).i32_const(1).i32_add().i32_const(15).i32_and().i32_store()
    f.i32_const(ITER_DONE_BASE).local_get(RESI).i32_add().i32_const(0).i32_store8()
    f.i32_const(ITER_PHASE_BASE).local_get(RESI).i32_add().i32_const(0).i32_store8()
    f.i32_const(ITER_IDX_BASE).local_get(RESI).i32_const(2).i32_shl().i32_add().i32_const(0).i32_store()

    # Case 1a: TAG_ARR — respect Array.prototype[Symbol.iterator] if modified/deleted
    f.local_get(TA).i32_const(TAG_ARR).i32_eq().if_()  # d=1
    f.i32_const(ST_ARR_PROTO_OBJ).i32_load().local_tee(TB).i32_const(0).i32_ge_s().if_()  # d=2
    f.local_get(VA).i32_trunc_f64_s().local_set(ARGC)  # arr_id
    _emit_intern_ascii(f, "iterator", IDX)
    f.local_get(TB).local_get(IDX).call(FN_LEAF_PROTO_LOOKUP).local_tee(PSYM)
    f.i32_const(0).i32_lt_s().if_()  # d=3: deleted Array.prototype[Symbol.iterator] -> TypeError
    f.br(3)  # -> $throw_te_229
    f.end()
    f.i32_const(OBJ_PTAG_BASE).local_get(PSYM).i32_add().i32_load8_u().local_set(TB)
    f.local_get(TB).i32_const(TAG_FN).i32_eq().if_()  # d=3: overridden custom iterator
    f.i32_const(OBJ_PVAL_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add()
    f.f64_load().i32_trunc_f64_s().local_set(K)
    push_val(lambda: f.i32_const(TAG_NUM), lambda: f.local_get(RESI).f64_convert_i32_s())
    _emit_iter_call_fn(f, L, K, ARGC, RESI, _PH_GET_ITER, this_tag=TAG_ARR)
    f.br(4)  # -> $done_229
    f.end()
    f.local_get(TB).i32_const(TAG_BOOL).i32_ne().if_()  # d=3: non-callable non-sentinel -> TypeError
    f.br(3)  # -> $throw_te_229
    f.end()
    f.end()
    # Default native TAG_ARR fast path
    f.i32_const(ITER_TAG_BASE).local_get(RESI).i32_add().i32_const(TAG_ARR).i32_store8()
    f.i32_const(ITER_VAL_BASE).local_get(RESI).i32_const(2).i32_shl().i32_add()
    f.local_get(VA).i32_trunc_f64_s().i32_store()
    push_val(lambda: f.i32_const(TAG_NUM), lambda: f.local_get(RESI).f64_convert_i32_s())
    f.br(2)  # -> $done_229
    f.end()

    # Case 1b: TAG_GEN / TAG_STR -> direct fast path
    f.local_get(TA).i32_const(TAG_GEN).i32_eq()
    f.local_get(TA).i32_const(TAG_STR).i32_eq().i32_or().if_()  # d=1
    f.i32_const(ITER_TAG_BASE).local_get(RESI).i32_add().local_get(TA).i32_store8()
    f.i32_const(ITER_VAL_BASE).local_get(RESI).i32_const(2).i32_shl().i32_add()
    f.local_get(VA).i32_trunc_f64_s().i32_store()
    push_val(lambda: f.i32_const(TAG_NUM), lambda: f.local_get(RESI).f64_convert_i32_s())
    f.br(2)  # -> $done_229
    f.end()

    # Case 2: TAG_OBJ -> look up [Symbol.iterator] (interned "iterator")
    f.local_get(TA).i32_const(TAG_OBJ).i32_eq().if_()  # d=1
    f.local_get(VA).i32_trunc_f64_s().local_set(ARGC)  # obj_id
    # Save obj_id in ITER_VAL_BASE[RESI] (needed if getter runs in phase 7)
    f.i32_const(ITER_VAL_BASE).local_get(RESI).i32_const(2).i32_shl().i32_add().local_get(ARGC).i32_store()
    _emit_intern_ascii(f, "iterator", IDX)
    f.local_get(ARGC).local_get(IDX).call(FN_LEAF_PROTO_LOOKUP).local_tee(PSYM)
    f.i32_const(0).i32_ge_s().if_()  # d=2
    f.i32_const(OBJ_PTAG_BASE).local_get(PSYM).i32_add().i32_load8_u().local_set(TB)
    # 2a: TAG_FN -> push slot, invoke obj[Symbol.iterator]() with phase 1
    f.local_get(TB).i32_const(TAG_FN).i32_eq().if_()  # d=3
    f.i32_const(OBJ_PVAL_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add()
    f.f64_load().i32_trunc_f64_s().local_set(K)
    push_val(lambda: f.i32_const(TAG_NUM), lambda: f.local_get(RESI).f64_convert_i32_s())
    _emit_iter_call_fn(f, L, K, ARGC, RESI, _PH_GET_ITER)
    f.br(4)  # -> $done_229
    f.end()
    # 2b: TAG_ACCESSOR -> push slot, invoke getter with phase 7
    f.local_get(TB).i32_const(TAG_ACCESSOR).i32_eq().if_()  # d=3
    f.i32_const(OBJ_PVAL_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add()
    f.f64_load().i32_trunc_f64_s().local_set(K)
    f.i32_const(ACC_GET_BASE).local_get(K).i32_const(2).i32_shl().i32_add().i32_load().local_tee(K)
    f.i32_const(0).i32_ge_s().if_()  # d=4
    push_val(lambda: f.i32_const(TAG_NUM), lambda: f.local_get(RESI).f64_convert_i32_s())
    _emit_iter_call_fn(f, L, K, ARGC, RESI, _PH_ITER_GETTER)
    f.br(5)  # -> $done_229
    f.end()
    f.end()
    f.end()
    f.end()

    # Non-iterable / missing or non-callable [Symbol.iterator] -> release slot & throw TypeError
    f.end()  # end $throw_te_229
    f.i32_const(ST_ITER_SP).local_get(RESI).i32_store()
    _emit_iter_throw_te(f, L)
    f.end()  # end $done_229
    f.br(num_ops - OP_ITER_INIT)

    # ==================================================================
    # 230: OP_ITER_STEP
    #   Peeks iter slot -> advances 1 element, pushes value above slot.
    # ==================================================================
    f.end()
    f.block()  # $done_230
    f.block()  # $throw_te_230

    # Re-entry from TAG_GEN yield/return: top of stack is {value, done} (TAG_OBJ) above slot (TAG_NUM)
    f.i32_const(TAG_STACK_BASE).local_get(SP).i32_const(1).i32_sub().i32_add().i32_load8_u()
    f.i32_const(TAG_OBJ).i32_eq().if_()  # d=1
    f.local_get(SP).i32_const(1).i32_sub().local_set(SP)
    f.i32_const(VAL_STACK_BASE).local_get(SP).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ARGC)
    f.i32_const(VAL_STACK_BASE).local_get(SP).i32_const(1).i32_sub().i32_const(3).i32_shl().i32_add()
    f.f64_load().i32_trunc_f64_s().local_set(RESI)
    f.i32_const(ITER_PHASE_BASE).local_get(RESI).i32_add().i32_const(0).i32_store8()
    f.local_get(ARGC).i32_const(4).i32_shl().local_set(PSYM)  # prop 0=value, prop 1=done
    f.i32_const(OBJ_PVAL_BASE).local_get(PSYM).i32_const(1).i32_add().i32_const(3).i32_shl().i32_add()
    f.f64_load().f64_const(0.0).f64_ne().if_()  # d=2
    f.i32_const(ITER_DONE_BASE).local_get(RESI).i32_add().i32_const(1).i32_store8()
    push_val(lambda: f.i32_const(TAG_UNDEF), lambda: f.f64_const(0.0))
    f.else_()
    push_val(
        lambda: f.i32_const(OBJ_PTAG_BASE).local_get(PSYM).i32_add().i32_load8_u(),
        lambda: f.i32_const(OBJ_PVAL_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add().f64_load(),
    )
    f.end()
    f.br(2)  # -> $done_230
    f.end()

    # Normal entry: peek slot at SP - 1
    f.i32_const(VAL_STACK_BASE).local_get(SP).i32_const(1).i32_sub().i32_const(3).i32_shl().i32_add()
    f.f64_load().i32_trunc_f64_s().local_set(RESI)

    # Already done -> push undefined immediately
    f.i32_const(ITER_DONE_BASE).local_get(RESI).i32_add().i32_load8_u().if_()  # d=1
    push_val(lambda: f.i32_const(TAG_UNDEF), lambda: f.f64_const(0.0))
    f.br(2)  # -> $done_230
    f.end()

    f.i32_const(ITER_TAG_BASE).local_get(RESI).i32_add().i32_load8_u().local_set(TA)
    f.i32_const(ITER_VAL_BASE).local_get(RESI).i32_const(2).i32_shl().i32_add().i32_load().local_set(ARGC)

    # Fast path: TAG_ARR
    f.local_get(TA).i32_const(TAG_ARR).i32_eq().if_()  # d=1
    f.i32_const(ITER_IDX_BASE).local_get(RESI).i32_const(2).i32_shl().i32_add().i32_load().local_set(IDX)
    f.i32_const(ARR_LEN_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().local_set(TB)
    f.local_get(IDX).local_get(TB).i32_lt_s().if_()  # d=2
    f.i32_const(ITER_IDX_BASE).local_get(RESI).i32_const(2).i32_shl().i32_add()
    f.local_get(IDX).i32_const(1).i32_add().i32_store()
    f.i32_const(ARR_OFF_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load()
    f.local_get(IDX).i32_add().local_set(PSYM)
    push_val(
        lambda: f.i32_const(ARR_ETAG_BASE).local_get(PSYM).i32_add().i32_load8_u(),
        lambda: f.i32_const(ARR_EVAL_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add().f64_load(),
    )
    f.else_()
    f.i32_const(ITER_DONE_BASE).local_get(RESI).i32_add().i32_const(1).i32_store8()
    push_val(lambda: f.i32_const(TAG_UNDEF), lambda: f.f64_const(0.0))
    f.end()
    f.br(2)  # -> $done_230
    f.end()

    # Fast path: TAG_STR
    f.local_get(TA).i32_const(TAG_STR).i32_eq().if_()  # d=1
    f.i32_const(ITER_IDX_BASE).local_get(RESI).i32_const(2).i32_shl().i32_add().i32_load().local_set(IDX)
    f.i32_const(STR_LEN_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().local_set(TB)
    f.local_get(IDX).local_get(TB).i32_lt_s().if_()  # d=2
    f.i32_const(ITER_IDX_BASE).local_get(RESI).i32_const(2).i32_shl().i32_add()
    f.local_get(IDX).i32_const(1).i32_add().i32_store()
    f.i32_const(STR_OFF_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load()
    f.local_get(IDX).i32_add().i32_const(STR_DATA_BASE).i32_add()
    f.i32_const(1).call(FN_STR_ALLOC).local_set(PSYM)
    push_val(lambda: f.i32_const(TAG_STR), lambda: f.local_get(PSYM).f64_convert_i32_s())
    f.else_()
    f.i32_const(ITER_DONE_BASE).local_get(RESI).i32_add().i32_const(1).i32_store8()
    push_val(lambda: f.i32_const(TAG_UNDEF), lambda: f.f64_const(0.0))
    f.end()
    f.br(2)  # -> $done_230
    f.end()

    # TAG_GEN: resume generator (returns to PC - 1 via OP_YIELD or OP_RET)
    f.local_get(TA).i32_const(TAG_GEN).i32_eq().if_()  # d=1
    f.i32_const(GEN_STATE_BASE).local_get(ARGC).i32_add().i32_load8_u().local_tee(TB)
    f.i32_const(GEN_COMPLETED).i32_eq().if_()  # d=2
    f.i32_const(ITER_DONE_BASE).local_get(RESI).i32_add().i32_const(1).i32_store8()
    push_val(lambda: f.i32_const(TAG_UNDEF), lambda: f.f64_const(0.0))
    f.else_()
    _emit_resume_gen(f, L, ARGC, TB, RESI, phase_tag=1)
    f.end()
    f.br(2)  # -> $done_230
    f.end()

    # TAG_OBJ: look up "next" and call iter.next() with phase 2
    f.local_get(TA).i32_const(TAG_OBJ).i32_eq().if_()  # d=1
    _emit_intern_ascii(f, "next", IDX)
    f.local_get(ARGC).local_get(IDX).call(FN_LEAF_PROTO_LOOKUP).local_tee(PSYM)
    f.i32_const(0).i32_ge_s().if_()  # d=2
    f.i32_const(OBJ_PTAG_BASE).local_get(PSYM).i32_add().i32_load8_u().local_set(TB)
    f.local_get(TB).i32_const(TAG_FN).i32_eq().if_()  # d=3
    f.i32_const(OBJ_PVAL_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add()
    f.f64_load().i32_trunc_f64_s().local_set(K)
    _emit_iter_call_fn(f, L, K, ARGC, RESI, _PH_STEP_NEXT)
    f.br(4)  # -> $done_230
    f.end()
    f.local_get(TB).i32_const(TAG_ACCESSOR).i32_eq().if_()  # d=3
    f.i32_const(OBJ_PVAL_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add()
    f.f64_load().i32_trunc_f64_s().local_set(K)
    f.i32_const(ACC_GET_BASE).local_get(K).i32_const(2).i32_shl().i32_add().i32_load().local_tee(K)
    f.i32_const(0).i32_ge_s().if_()  # d=4
    _emit_iter_call_fn(f, L, K, ARGC, RESI, _PH_STEP_NEXT_GET)
    f.br(5)  # -> $done_230
    f.end()
    f.end()
    f.end()
    f.end()

    f.end()  # end $throw_te_230
    f.i32_const(ITER_DONE_BASE).local_get(RESI).i32_add().i32_const(1).i32_store8()
    _emit_iter_throw_te(f, L)
    f.end()  # end $done_230
    f.br(num_ops - OP_ITER_STEP)

    # ==================================================================
    # 231: OP_ITER_REST
    #   Peeks iter slot -> drains remaining elements into fresh TAG_ARR,
    #   pushes above slot.
    # ==================================================================
    f.end()
    f.block()  # $done_231
    f.block()  # $throw_te_231

    # Re-entry from TAG_GEN yield/return: top of stack is {value, done} (TAG_OBJ) above slot
    f.i32_const(TAG_STACK_BASE).local_get(SP).i32_const(1).i32_sub().i32_add().i32_load8_u()
    f.i32_const(TAG_OBJ).i32_eq().if_()  # d=1
    f.local_get(SP).i32_const(1).i32_sub().local_set(SP)
    f.i32_const(VAL_STACK_BASE).local_get(SP).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ARGC)
    f.i32_const(VAL_STACK_BASE).local_get(SP).i32_const(1).i32_sub().i32_const(3).i32_shl().i32_add()
    f.f64_load().i32_trunc_f64_s().local_set(RESI)
    f.local_get(ARGC).i32_const(4).i32_shl().local_set(PSYM)
    f.i32_const(OBJ_PVAL_BASE).local_get(PSYM).i32_const(1).i32_add().i32_const(3).i32_shl().i32_add()
    f.f64_load().f64_const(0.0).f64_ne().if_()  # d=2 (done === true)
    f.i32_const(ITER_PHASE_BASE).local_get(RESI).i32_add().i32_const(0).i32_store8()
    f.i32_const(ITER_DONE_BASE).local_get(RESI).i32_add().i32_const(1).i32_store8()
    f.i32_const(ITER_RES_BASE).local_get(RESI).i32_const(2).i32_shl().i32_add().i32_load().local_set(IDX)
    push_val(lambda: f.i32_const(TAG_ARR), lambda: f.local_get(IDX).f64_convert_i32_s())
    f.else_()
    # Append prop 0 (`value`) to rest_arr = ITER_RES_BASE[RESI]
    f.i32_const(OBJ_PTAG_BASE).local_get(PSYM).i32_add().i32_load8_u().local_set(TA)
    f.i32_const(OBJ_PVAL_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add().f64_load().local_set(VA)
    f.i32_const(ITER_RES_BASE).local_get(RESI).i32_const(2).i32_shl().i32_add().i32_load().local_set(IDX)
    _emit_append_rest_arr(f, L, IDX, TA, VA)
    # Resume generator again (or finalize if completed)
    f.i32_const(ITER_VAL_BASE).local_get(RESI).i32_const(2).i32_shl().i32_add().i32_load().local_set(ARGC)
    f.i32_const(GEN_STATE_BASE).local_get(ARGC).i32_add().i32_load8_u().local_tee(TB)
    f.i32_const(GEN_COMPLETED).i32_eq().if_()  # d=3
    f.i32_const(ITER_PHASE_BASE).local_get(RESI).i32_add().i32_const(0).i32_store8()
    f.i32_const(ITER_DONE_BASE).local_get(RESI).i32_add().i32_const(1).i32_store8()
    push_val(lambda: f.i32_const(TAG_ARR), lambda: f.local_get(IDX).f64_convert_i32_s())
    f.else_()
    _emit_resume_gen(f, L, ARGC, TB, RESI, phase_tag=2)
    f.end()
    f.end()
    f.br(2)  # -> $done_231
    f.end()

    # Normal entry: peek slot at SP - 1
    f.i32_const(VAL_STACK_BASE).local_get(SP).i32_const(1).i32_sub().i32_const(3).i32_shl().i32_add()
    f.f64_load().i32_trunc_f64_s().local_set(RESI)

    # Already done -> push fresh empty array
    f.i32_const(ITER_DONE_BASE).local_get(RESI).i32_add().i32_load8_u().if_()  # d=1
    _emit_alloc_empty_arr(f, IDX, K, reserve_elems=16)
    push_val(lambda: f.i32_const(TAG_ARR), lambda: f.local_get(IDX).f64_convert_i32_s())
    f.br(2)  # -> $done_231
    f.end()

    f.i32_const(ITER_TAG_BASE).local_get(RESI).i32_add().i32_load8_u().local_set(TA)
    f.i32_const(ITER_VAL_BASE).local_get(RESI).i32_const(2).i32_shl().i32_add().i32_load().local_set(ARGC)

    # Fast path: TAG_ARR -> FN_STDLIB_ARR_TOSPLICE(arr_id, 0, idx)
    f.local_get(TA).i32_const(TAG_ARR).i32_eq().if_()  # d=1
    f.i32_const(ITER_IDX_BASE).local_get(RESI).i32_const(2).i32_shl().i32_add().i32_load().local_set(IDX)
    f.i32_const(ITER_DONE_BASE).local_get(RESI).i32_add().i32_const(1).i32_store8()
    f.local_get(ARGC).i32_const(0).local_get(IDX).call(FN_STDLIB_ARR_TOSPLICE).local_set(K)
    push_val(lambda: f.i32_const(TAG_ARR), lambda: f.local_get(K).f64_convert_i32_s())
    f.br(2)  # -> $done_231
    f.end()

    # Fast path: TAG_STR -> remaining 1-char strings
    f.local_get(TA).i32_const(TAG_STR).i32_eq().if_()  # d=1
    f.i32_const(ITER_IDX_BASE).local_get(RESI).i32_const(2).i32_shl().i32_add().i32_load().local_set(IDX)
    f.i32_const(ITER_DONE_BASE).local_get(RESI).i32_add().i32_const(1).i32_store8()
    f.i32_const(STR_LEN_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load()
    f.local_get(IDX).i32_sub().local_tee(TB)
    f.i32_const(0).i32_lt_s().if_().i32_const(0).local_set(TB).end()
    # Allocate destination array (TA = arr_id, PSYM = elem_off)
    f.i32_const(ST_ARR_COUNT).i32_load().local_set(TA)
    f.i32_const(ST_ARR_ELEM_N).i32_load().local_set(PSYM)
    f.i32_const(ARR_LEN_BASE).local_get(TA).i32_const(2).i32_shl().i32_add().local_get(TB).i32_store()
    f.i32_const(ARR_OFF_BASE).local_get(TA).i32_const(2).i32_shl().i32_add().local_get(PSYM).i32_store()
    f.i32_const(ST_ARR_COUNT).local_get(TA).i32_const(1).i32_add().i32_store()
    f.i32_const(ST_ARR_ELEM_N).local_get(PSYM)
    f.local_get(TB).i32_const(16).i32_lt_s().if_(I32).i32_const(16).else_().local_get(TB).end()
    f.i32_add().i32_store()
    # Fill 1-char strings: K = 0 .. TB - 1
    f.i32_const(0).local_set(K)
    f.block().loop()
    f.local_get(K).local_get(TB).i32_ge_s().br_if(1)
    f.i32_const(STR_OFF_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load()
    f.local_get(IDX).i32_add().local_get(K).i32_add().i32_const(STR_DATA_BASE).i32_add()
    f.i32_const(1).call(FN_STR_ALLOC).local_set(RESI)
    f.i32_const(ARR_ETAG_BASE).local_get(PSYM).local_get(K).i32_add().i32_add().i32_const(TAG_STR).i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(PSYM).local_get(K).i32_add().i32_const(3).i32_shl().i32_add()
    f.local_get(RESI).f64_convert_i32_s().f64_store()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()
    push_val(lambda: f.i32_const(TAG_ARR), lambda: f.local_get(TA).f64_convert_i32_s())
    f.br(2)  # -> $done_231
    f.end()

    # TAG_GEN: allocate rest_arr and start generator drain loop
    f.local_get(TA).i32_const(TAG_GEN).i32_eq().if_()  # d=1
    f.i32_const(GEN_STATE_BASE).local_get(ARGC).i32_add().i32_load8_u().local_tee(TB)
    f.i32_const(GEN_COMPLETED).i32_eq().if_()  # d=2
    f.i32_const(ITER_DONE_BASE).local_get(RESI).i32_add().i32_const(1).i32_store8()
    _emit_alloc_empty_arr(f, IDX, K, reserve_elems=16)
    push_val(lambda: f.i32_const(TAG_ARR), lambda: f.local_get(IDX).f64_convert_i32_s())
    f.else_()
    _emit_alloc_empty_arr(f, IDX, K, reserve_elems=64)
    f.i32_const(ITER_RES_BASE).local_get(RESI).i32_const(2).i32_shl().i32_add().local_get(IDX).i32_store()
    _emit_resume_gen(f, L, ARGC, TB, RESI, phase_tag=2)
    f.end()
    f.br(2)  # -> $done_231
    f.end()

    # TAG_OBJ: allocate rest_arr and kick off phase-3 next() drain loop
    f.local_get(TA).i32_const(TAG_OBJ).i32_eq().if_()  # d=1
    _emit_alloc_empty_arr(f, IDX, K, reserve_elems=64)
    f.i32_const(ITER_RES_BASE).local_get(RESI).i32_const(2).i32_shl().i32_add().local_get(IDX).i32_store()
    _emit_intern_ascii(f, "next", IDX)
    f.local_get(ARGC).local_get(IDX).call(FN_LEAF_PROTO_LOOKUP).local_tee(PSYM)
    f.i32_const(0).i32_ge_s().if_()  # d=2
    f.i32_const(OBJ_PTAG_BASE).local_get(PSYM).i32_add().i32_load8_u().local_set(TB)
    f.local_get(TB).i32_const(TAG_FN).i32_eq().if_()  # d=3
    f.i32_const(OBJ_PVAL_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add()
    f.f64_load().i32_trunc_f64_s().local_set(K)
    _emit_iter_call_fn(f, L, K, ARGC, RESI, _PH_REST_NEXT)
    f.br(4)  # -> $done_231
    f.end()
    f.local_get(TB).i32_const(TAG_ACCESSOR).i32_eq().if_()  # d=3
    f.i32_const(OBJ_PVAL_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add()
    f.f64_load().i32_trunc_f64_s().local_set(K)
    f.i32_const(ACC_GET_BASE).local_get(K).i32_const(2).i32_shl().i32_add().i32_load().local_tee(K)
    f.i32_const(0).i32_ge_s().if_()  # d=4
    _emit_iter_call_fn(f, L, K, ARGC, RESI, _PH_REST_NEXT_GET)
    f.br(5)  # -> $done_231
    f.end()
    f.end()
    f.end()
    f.end()

    f.end()  # end $throw_te_231
    f.i32_const(ITER_DONE_BASE).local_get(RESI).i32_add().i32_const(1).i32_store8()
    _emit_iter_throw_te(f, L)
    f.end()  # end $done_231
    f.br(num_ops - OP_ITER_REST)

    # ==================================================================
    # 232: OP_ITER_CLOSE
    #   Pops iter slot -> calls iter.return() (or closes generator) if !done.
    # ==================================================================
    f.end()
    f.block()  # $done_232
    f.block()  # $throw_te_232

    f.local_get(SP).i32_const(1).i32_sub().local_tee(SP)
    f.i32_const(3).i32_shl().i32_const(VAL_STACK_BASE).i32_add().f64_load().i32_trunc_f64_s().local_set(RESI)

    f.i32_const(ITER_DONE_BASE).local_get(RESI).i32_add().i32_load8_u().i32_eqz().if_()  # d=1
    f.i32_const(ITER_DONE_BASE).local_get(RESI).i32_add().i32_const(1).i32_store8()
    f.i32_const(ITER_TAG_BASE).local_get(RESI).i32_add().i32_load8_u().local_set(TA)
    f.i32_const(ITER_VAL_BASE).local_get(RESI).i32_const(2).i32_shl().i32_add().i32_load().local_set(ARGC)

    f.local_get(TA).i32_const(TAG_GEN).i32_eq().if_()  # d=2
    f.i32_const(GEN_STATE_BASE).local_get(ARGC).i32_add().i32_const(GEN_COMPLETED).i32_store8()
    f.else_()
    f.local_get(TA).i32_const(TAG_OBJ).i32_eq().if_()  # d=3
    _emit_intern_ascii(f, "return", IDX)
    f.local_get(ARGC).local_get(IDX).call(FN_LEAF_PROTO_LOOKUP).local_tee(PSYM)
    f.i32_const(0).i32_ge_s().if_()  # d=4
    f.i32_const(OBJ_PTAG_BASE).local_get(PSYM).i32_add().i32_load8_u().local_set(TB)
    f.local_get(TB).i32_const(TAG_FN).i32_eq().if_()  # d=5
    f.i32_const(OBJ_PVAL_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add()
    f.f64_load().i32_trunc_f64_s().local_set(K)
    _emit_iter_call_fn(f, L, K, ARGC, RESI, _PH_CLOSE_RET)
    f.br(6)  # -> $done_232 (phase 4 releases ST_ITER_SP = RESI)
    f.else_()
    f.local_get(TB).i32_const(TAG_ACCESSOR).i32_eq().if_()  # d=6
    f.i32_const(OBJ_PVAL_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add()
    f.f64_load().i32_trunc_f64_s().local_set(K)
    f.i32_const(ACC_GET_BASE).local_get(K).i32_const(2).i32_shl().i32_add().i32_load().local_tee(K)
    f.i32_const(0).i32_ge_s().if_()  # d=7
    _emit_iter_call_fn(f, L, K, ARGC, RESI, _PH_CLOSE_GETTER)
    f.br(8)  # -> $done_232 (phase 8 / 4 releases ST_ITER_SP = RESI)
    f.end()
    f.else_()
    # Non-callable, non-nullish `return` property -> TypeError per GetMethod
    f.local_get(TB).i32_const(TAG_UNDEF).i32_ne()
    f.local_get(TB).i32_const(TAG_NULL).i32_ne().i32_and().if_()  # d=7
    f.i32_const(ST_ITER_SP).local_get(RESI).i32_store()
    f.br(7)  # -> $throw_te_232
    f.end()
    f.end().end()
    f.end()
    f.end().end()
    f.end()

    # Release iterator slot and dispatch
    f.i32_const(ST_ITER_SP).local_get(RESI).i32_store()
    f.br(1)  # -> $done_232

    f.end()  # end $throw_te_232
    _emit_iter_throw_te(f, L)
    f.end()  # end $done_232
    f.br(num_ops - OP_ITER_CLOSE)


def emit_vm_iter_ret_hook(f: WasmFunc, L: dict, push_val, br_dispatch) -> None:
    """`OP_RET` continuation hook for destructuring iterator protocol calls.

    Call in `OP_RET` immediately after `emit_vm_toprim_ret_hook(...)` and BEFORE
    `push_val(TA, VA)`. Fast path is a single byte load (`ITER_CSP_PHASE[CSP] == 0`).
    Calls `br_dispatch()` at exact nesting depth +2 (pass `lambda: f.br(NUM_OPS - 29 + 2)`).
    """
    CSP = L["CSP"]
    TA, VA, TB = L["TA"], L["VA"], L["TB"]
    IDX, RESI, ARGC, PSYM, K = L["IDX"], L["RESI"], L["ARGC"], L["PSYM"], L["K"]

    def emit_step_rest_next(depth_to_throw: int, depth_to_dispatch: int) -> None:
        """Invoke `iter.next()` for `ITER_VAL_BASE[RESI]` with phase `_PH_REST_NEXT`."""
        f.i32_const(ITER_VAL_BASE).local_get(RESI).i32_const(2).i32_shl().i32_add().i32_load().local_set(ARGC)
        _emit_intern_ascii(f, "next", IDX)
        f.local_get(ARGC).local_get(IDX).call(FN_LEAF_PROTO_LOOKUP).local_tee(PSYM)
        f.i32_const(0).i32_ge_s().if_()  # +1
        f.i32_const(OBJ_PTAG_BASE).local_get(PSYM).i32_add().i32_load8_u().local_set(TB)
        f.local_get(TB).i32_const(TAG_FN).i32_eq().if_()  # +2
        f.i32_const(OBJ_PVAL_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add()
        f.f64_load().i32_trunc_f64_s().local_set(K)
        _emit_iter_call_fn(f, L, K, ARGC, RESI, _PH_REST_NEXT)
        f.br(depth_to_dispatch + 2)
        f.end()
        f.local_get(TB).i32_const(TAG_ACCESSOR).i32_eq().if_()  # +2
        f.i32_const(OBJ_PVAL_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add()
        f.f64_load().i32_trunc_f64_s().local_set(K)
        f.i32_const(ACC_GET_BASE).local_get(K).i32_const(2).i32_shl().i32_add().i32_load().local_tee(K)
        f.i32_const(0).i32_ge_s().if_()  # +3
        _emit_iter_call_fn(f, L, K, ARGC, RESI, _PH_REST_NEXT_GET)
        f.br(depth_to_dispatch + 3)
        f.end()
        f.end()
        f.end()
        f.i32_const(ITER_DONE_BASE).local_get(RESI).i32_add().i32_const(1).i32_store8()
        f.br(depth_to_throw)

    # Fast path: single byte check on ITER_CSP_PHASE[CSP]
    f.i32_const(ITER_CSP_PHASE).local_get(CSP).i32_add().i32_load8_u().local_tee(IDX)
    f.if_()       # D1: $iter_active
    f.i32_const(ITER_CSP_PHASE).local_get(CSP).i32_add().i32_const(0).i32_store8()
    f.i32_const(ITER_CSP_SLOT).local_get(CSP).i32_add().i32_load8_u().local_set(RESI)

    f.block()     # D2: $fallthrough  (normal OP_RET push_val(TA, VA))
    f.block()     # D3: $dispatch_now (exits to br_dispatch at exact depth +2)
    f.block()     # D4: $throw_te     (exits to TypeError throw -> $dispatch_now)
    # From inside D4:
    #   br(0) -> $throw_te
    #   br(1) -> $dispatch_now
    #   br(2) -> $fallthrough

    # --- Phase 1: [Symbol.iterator]() returned iterator object/generator ---
    f.local_get(IDX).i32_const(_PH_GET_ITER).i32_eq().if_()  # D5 (throw=1, disp=2, fall=3)
    f.local_get(TA).i32_const(TAG_GEN).i32_eq()
    f.local_get(TA).i32_const(TAG_OBJ).i32_eq().i32_or().if_()  # D6
    f.i32_const(ITER_TAG_BASE).local_get(RESI).i32_add().local_get(TA).i32_store8()
    f.i32_const(ITER_VAL_BASE).local_get(RESI).i32_const(2).i32_shl().i32_add()
    f.local_get(VA).i32_trunc_f64_s().i32_store()
    f.br(3)  # -> $dispatch_now (slot is already on stack)
    f.end()
    f.i32_const(ST_ITER_SP).local_get(RESI).i32_store()
    f.br(1)  # non-object iterator -> $throw_te
    f.end()

    # --- Phase 2: OP_ITER_STEP iter.next() returned {value, done} ---
    f.local_get(IDX).i32_const(_PH_STEP_NEXT).i32_eq().if_()  # D5 (throw=1, disp=2, fall=3)
    f.local_get(TA).i32_const(TAG_OBJ).i32_ne().if_()  # D6
    f.i32_const(ITER_DONE_BASE).local_get(RESI).i32_add().i32_const(1).i32_store8()
    f.br(2)  # -> $throw_te
    f.end()
    f.local_get(VA).i32_trunc_f64_s().local_set(ARGC)  # res_obj
    # Check "done"
    _emit_intern_ascii(f, "done", K)
    f.local_get(ARGC).local_get(K).call(FN_LEAF_PROTO_LOOKUP).local_tee(PSYM)
    f.i32_const(0).i32_ge_s().if_()  # D6
    f.i32_const(OBJ_PTAG_BASE).local_get(PSYM).i32_add().i32_load8_u()
    f.i32_const(OBJ_PVAL_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add().f64_load()
    f.call(FN_RT_IS_TRUTHY).if_()  # D7
    f.i32_const(ITER_DONE_BASE).local_get(RESI).i32_add().i32_const(1).i32_store8()
    push_val(lambda: f.i32_const(TAG_UNDEF), lambda: f.f64_const(0.0))
    f.br(4)  # -> $dispatch_now
    f.end()
    f.end()
    # Look up "value"
    _emit_intern_ascii(f, "value", K)
    f.local_get(ARGC).local_get(K).call(FN_LEAF_PROTO_LOOKUP).local_tee(PSYM)
    f.i32_const(0).i32_ge_s().if_()  # D6
    f.i32_const(OBJ_PTAG_BASE).local_get(PSYM).i32_add().i32_load8_u().local_tee(TB)
    f.i32_const(TAG_ACCESSOR).i32_eq().if_()  # D7
    f.i32_const(OBJ_PVAL_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add()
    f.f64_load().i32_trunc_f64_s().local_set(K)
    f.i32_const(ACC_GET_BASE).local_get(K).i32_const(2).i32_shl().i32_add().i32_load().local_tee(K)
    f.i32_const(0).i32_ge_s().if_()  # D8
    _emit_iter_call_fn(f, L, K, ARGC, RESI, _PH_STEP_VAL_GET)
    f.br(5)  # -> $dispatch_now
    f.end()
    push_val(lambda: f.i32_const(TAG_UNDEF), lambda: f.f64_const(0.0))
    f.br(4)  # -> $dispatch_now
    f.end()
    push_val(
        lambda: f.local_get(TB),
        lambda: f.i32_const(OBJ_PVAL_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add().f64_load(),
    )
    f.br(3)  # -> $dispatch_now
    f.end()
    push_val(lambda: f.i32_const(TAG_UNDEF), lambda: f.f64_const(0.0))
    f.br(2)  # -> $dispatch_now
    f.end()

    # --- Phase 3: OP_ITER_REST iter.next() returned {value, done} ---
    f.local_get(IDX).i32_const(_PH_REST_NEXT).i32_eq().if_()  # D5 (throw=1, disp=2, fall=3)
    f.local_get(TA).i32_const(TAG_OBJ).i32_ne().if_()  # D6
    f.i32_const(ITER_DONE_BASE).local_get(RESI).i32_add().i32_const(1).i32_store8()
    f.br(2)  # -> $throw_te
    f.end()
    f.local_get(VA).i32_trunc_f64_s().local_set(ARGC)  # res_obj
    # Check "done"
    _emit_intern_ascii(f, "done", K)
    f.local_get(ARGC).local_get(K).call(FN_LEAF_PROTO_LOOKUP).local_tee(PSYM)
    f.i32_const(0).i32_ge_s().if_()  # D6
    f.i32_const(OBJ_PTAG_BASE).local_get(PSYM).i32_add().i32_load8_u()
    f.i32_const(OBJ_PVAL_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add().f64_load()
    f.call(FN_RT_IS_TRUTHY).if_()  # D7
    f.i32_const(ITER_DONE_BASE).local_get(RESI).i32_add().i32_const(1).i32_store8()
    f.i32_const(ITER_RES_BASE).local_get(RESI).i32_const(2).i32_shl().i32_add().i32_load().local_set(IDX)
    push_val(lambda: f.i32_const(TAG_ARR), lambda: f.local_get(IDX).f64_convert_i32_s())
    f.br(4)  # -> $dispatch_now
    f.end()
    f.end()
    # Look up "value" -> (TA, VA) or invoke getter with phase 6
    f.i32_const(TAG_UNDEF).local_set(TA)
    f.f64_const(0.0).local_set(VA)
    _emit_intern_ascii(f, "value", K)
    f.local_get(ARGC).local_get(K).call(FN_LEAF_PROTO_LOOKUP).local_tee(PSYM)
    f.i32_const(0).i32_ge_s().if_()  # D6
    f.i32_const(OBJ_PTAG_BASE).local_get(PSYM).i32_add().i32_load8_u().local_tee(TB)
    f.i32_const(TAG_ACCESSOR).i32_eq().if_()  # D7
    f.i32_const(OBJ_PVAL_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add()
    f.f64_load().i32_trunc_f64_s().local_set(K)
    f.i32_const(ACC_GET_BASE).local_get(K).i32_const(2).i32_shl().i32_add().i32_load().local_tee(K)
    f.i32_const(0).i32_ge_s().if_()  # D8
    _emit_iter_call_fn(f, L, K, ARGC, RESI, _PH_REST_VAL_GET)
    f.br(5)  # -> $dispatch_now
    f.end()
    f.else_()
    f.local_get(TB).local_set(TA)
    f.i32_const(OBJ_PVAL_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add().f64_load().local_set(VA)
    f.end()
    f.end()
    # Append (TA, VA) to rest_arr and invoke iter.next() again with phase 3
    f.i32_const(ITER_RES_BASE).local_get(RESI).i32_const(2).i32_shl().i32_add().i32_load().local_set(IDX)
    _emit_append_rest_arr(f, L, IDX, TA, VA)
    emit_step_rest_next(depth_to_throw=1, depth_to_dispatch=2)
    f.end()

    # --- Phase 4: OP_ITER_CLOSE iter.return() returned -> release slot & discard ---
    f.local_get(IDX).i32_const(_PH_CLOSE_RET).i32_eq().if_()  # D5
    f.i32_const(ST_ITER_SP).local_get(RESI).i32_store()
    f.br(2)  # -> $dispatch_now
    f.end()

    # --- Phase 5: OP_ITER_STEP res.value getter returned (TA, VA) -> push normally ---
    f.local_get(IDX).i32_const(_PH_STEP_VAL_GET).i32_eq().if_()  # D5
    f.br(3)  # -> $fallthrough (OP_RET runs push_val(TA, VA))
    f.end()

    # --- Phase 6: OP_ITER_REST res.value getter returned (TA, VA) -> append & loop ---
    f.local_get(IDX).i32_const(_PH_REST_VAL_GET).i32_eq().if_()  # D5
    f.i32_const(ITER_RES_BASE).local_get(RESI).i32_const(2).i32_shl().i32_add().i32_load().local_set(IDX)
    _emit_append_rest_arr(f, L, IDX, TA, VA)
    emit_step_rest_next(depth_to_throw=1, depth_to_dispatch=2)
    f.end()

    # --- Phase 7: OP_ITER_INIT [Symbol.iterator] getter returned fn -> call with phase 1 ---
    f.local_get(IDX).i32_const(_PH_ITER_GETTER).i32_eq().if_()  # D5
    f.local_get(TA).i32_const(TAG_FN).i32_eq().if_()  # D6
    f.local_get(VA).i32_trunc_f64_s().local_set(K)
    f.i32_const(ITER_VAL_BASE).local_get(RESI).i32_const(2).i32_shl().i32_add().i32_load().local_set(ARGC)
    _emit_iter_call_fn(f, L, K, ARGC, RESI, _PH_GET_ITER)
    f.br(3)  # -> $dispatch_now
    f.end()
    f.i32_const(ST_ITER_SP).local_get(RESI).i32_store()
    f.br(1)  # -> $throw_te
    f.end()

    # --- Phase 8: OP_ITER_CLOSE iter.return getter returned fn -> call with phase 4 ---
    f.local_get(IDX).i32_const(_PH_CLOSE_GETTER).i32_eq().if_()  # D5
    f.local_get(TA).i32_const(TAG_FN).i32_eq().if_()  # D6
    f.local_get(VA).i32_trunc_f64_s().local_set(K)
    f.i32_const(ITER_VAL_BASE).local_get(RESI).i32_const(2).i32_shl().i32_add().i32_load().local_set(ARGC)
    _emit_iter_call_fn(f, L, K, ARGC, RESI, _PH_CLOSE_RET)
    f.br(3)  # -> $dispatch_now
    f.end()
    f.i32_const(ST_ITER_SP).local_get(RESI).i32_store()
    f.local_get(TA).i32_const(TAG_UNDEF).i32_eq()
    f.local_get(TA).i32_const(TAG_NULL).i32_eq().i32_or().if_()  # D6
    f.br(3)  # -> $dispatch_now (discard)
    f.end()
    f.br(1)  # non-callable non-nullish return -> $throw_te
    f.end()

    # --- Phase 9: OP_ITER_STEP iter.next getter returned fn -> call with phase 2 ---
    f.local_get(IDX).i32_const(_PH_STEP_NEXT_GET).i32_eq().if_()  # D5
    f.local_get(TA).i32_const(TAG_FN).i32_eq().if_()  # D6
    f.local_get(VA).i32_trunc_f64_s().local_set(K)
    f.i32_const(ITER_VAL_BASE).local_get(RESI).i32_const(2).i32_shl().i32_add().i32_load().local_set(ARGC)
    _emit_iter_call_fn(f, L, K, ARGC, RESI, _PH_STEP_NEXT)
    f.br(3)  # -> $dispatch_now
    f.end()
    f.i32_const(ITER_DONE_BASE).local_get(RESI).i32_add().i32_const(1).i32_store8()
    f.br(1)  # -> $throw_te
    f.end()

    # --- Phase 10: OP_ITER_REST iter.next getter returned fn -> call with phase 3 ---
    f.local_get(IDX).i32_const(_PH_REST_NEXT_GET).i32_eq().if_()  # D5
    f.local_get(TA).i32_const(TAG_FN).i32_eq().if_()  # D6
    f.local_get(VA).i32_trunc_f64_s().local_set(K)
    f.i32_const(ITER_VAL_BASE).local_get(RESI).i32_const(2).i32_shl().i32_add().i32_load().local_set(ARGC)
    _emit_iter_call_fn(f, L, K, ARGC, RESI, _PH_REST_NEXT)
    f.br(3)  # -> $dispatch_now
    f.end()
    f.i32_const(ITER_DONE_BASE).local_get(RESI).i32_add().i32_const(1).i32_store8()
    f.br(1)  # -> $throw_te
    f.end()

    # Defensive fallback -> fallthrough
    f.br(2)

    f.end()  # end D4 ($throw_te) -> now at D3
    _emit_iter_throw_te(f, L)

    f.end()  # end D3 ($dispatch_now) -> now at D2 (exact nesting depth +2)
    br_dispatch()

    f.end()  # end D2 ($fallthrough)
    f.end()  # end D1 ($iter_active)
