"""Getter- and enumerability-aware VM handler for `OP_OBJ_REST (226)`.

Implements ES2018 `CopyDataProperties` for object rest destructuring (`{a, ...rest} = src`):
  1. Skips non-enumerable own properties (`(OBJ_PFLAGS_BASE[(src << 4) + k] & 2) != 0`).
  2. Skips keys listed in `excl_arr` (`TAG_NUM` sym_id, `TAG_STR`, or `TAG_SYM`).
  3. Invokes enumerable `TAG_ACCESSOR` getters with `this = (TAG_OBJ, src)` via a
     VM continuation frame (`OREST_CSP_ACTIVE[CSP] = 1`, `CALL_RET_PC[CSP] = PC - 1`),
     supporting plain functions, closures (`>= 128`), bound functions (`>= 256`),
     rest parameters, and generator functions; setter-only accessors yield `undefined`.
  4. Copies each resulting property onto `dst` as a fresh data property with
     `OBJ_PFLAGS_BASE = 0` (`writable: true, enumerable: true, configurable: true`).

Exports for `scripts/engine/vm.py`:
  - `emit_vm_obj_rest_init(f: WasmFunc) -> None`
      Zeroes `OREST_CSP_ACTIVE[0..63]` and resets `OREST_DST = -1` (uses zero locals).
  - `emit_vm_obj_rest_clear_phase(f: WasmFunc, L: dict) -> None`
      Clears `OREST_CSP_ACTIVE[CSP..63]` on `OP_THROW` unwind (and resets `OREST_DST = -1`
      iff an unwound frame had an active `OP_OBJ_REST` getter call).
  - `emit_vm_obj_rest(f: WasmFunc, L: dict, pop_a, push_val, num_ops: int) -> None`
      Full VM handler for opcode `226 OP_OBJ_REST` (starts with `f.end()`, finishes
      with `f.br(num_ops - OP_OBJ_REST)`).
  - `emit_vm_obj_rest_ret_hook(f: WasmFunc, L: dict, br_dispatch) -> None`
      1-byte fast-path `OP_RET` continuation hook (place right after
      `emit_vm_iter_ret_hook`, BEFORE `push_val(TA, VA)`). Invokes `br_dispatch()`
      at exact nesting depth **+1** (pass `lambda: f.br(NUM_OPS - 29 + 1)`).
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
    FN_ARGC_BASE,
    FN_INTERN_IDENT,
    FN_IS_GEN_BASE,
    FN_LEAF_ALLOC_OBJ,
    FN_PC_BASE,
    FN_REST_BASE,
    FN_STDLIB_FN_BIND_PREP,
    FN_STDLIB_GEN_NEW,
    FN_STDLIB_SYM_KEY_FOR,
    GEN_CALL_ID,
    ITER_CSP_PHASE,
    OBJ_LEN_BASE,
    OBJ_PFLAGS_BASE,
    OBJ_PKEY_BASE,
    OBJ_PTAG_BASE,
    OBJ_PVAL_BASE,
    OP_OBJ_REST,
    OREST_CSP_ACTIVE,
    OREST_DST,
    OREST_EXCL,
    OREST_IDX,
    OREST_KEY,
    OREST_SRC,
    ST_ARR_COUNT,
    ST_ARR_ELEM_N,
    STR_DATA_BASE,
    STR_LEN_BASE,
    STR_OFF_BASE,
    TAG_ACCESSOR,
    TAG_ARR,
    TAG_GEN,
    TAG_NUM,
    TAG_OBJ,
    TAG_STACK_BASE,
    TAG_STR,
    TAG_SYM,
    TAG_UNDEF,
    VAL_STACK_BASE,
)
from .vm_fast_call import emit_vm_mark_slow_call

GEN_NO_FRAME = 0xFF


def emit_vm_obj_rest_init(f: WasmFunc) -> None:
    """Zero `OREST_CSP_ACTIVE[0..63]` and reset `OREST_DST = -1` (uses zero locals)."""
    for off in range(0, 64, 8):
        f.i32_const(OREST_CSP_ACTIVE + off).i64_const(0).i64_store()
    f.i32_const(OREST_DST).i32_const(-1).i32_store()


def emit_vm_obj_rest_clear_phase(f: WasmFunc, L: dict) -> None:
    """Clear `OREST_CSP_ACTIVE[CSP..63]` on `OP_THROW` unwind (clobbers only `K`).

    Only resets `OREST_DST = -1` when an unwound frame (`K >= CSP`) actually had
    `OREST_CSP_ACTIVE[K] != 0`, so a `try/catch` caught *inside* a getter never
    corrupts the outer in-progress `OP_OBJ_REST` state.
    """
    CSP, K = L["CSP"], L["K"]

    f.local_get(CSP).local_set(K)
    f.block().loop()
    f.local_get(K).i32_const(64).i32_ge_s().br_if(1)
    f.i32_const(OREST_CSP_ACTIVE).local_get(K).i32_add().i32_load8_u().if_()
    f.i32_const(OREST_CSP_ACTIVE).local_get(K).i32_add().i32_const(0).i32_store8()
    f.i32_const(OREST_DST).i32_const(-1).i32_store()
    f.end()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()


def _emit_append_dst_prop(
    f: WasmFunc,
    dst_local: int,
    key_expr,
    tag_expr,
    val_expr,
    tmp_len: int,
    tmp_slot: int,
) -> None:
    """Append `(key, tag, val)` with `OBJ_PFLAGS_BASE = 0` onto `dst_local` if len < 16."""
    f.i32_const(OBJ_LEN_BASE).local_get(dst_local).i32_const(2).i32_shl().i32_add().i32_load().local_tee(tmp_len)
    f.i32_const(16).i32_lt_s().if_()
    f.local_get(dst_local).i32_const(4).i32_shl().local_get(tmp_len).i32_add().local_set(tmp_slot)
    f.i32_const(OBJ_PKEY_BASE).local_get(tmp_slot).i32_add()
    key_expr()
    f.i32_store8()
    f.i32_const(OBJ_PTAG_BASE).local_get(tmp_slot).i32_add()
    tag_expr()
    f.i32_store8()
    f.i32_const(OBJ_PVAL_BASE).local_get(tmp_slot).i32_const(3).i32_shl().i32_add()
    val_expr()
    f.f64_store()
    f.i32_const(OBJ_PFLAGS_BASE).local_get(tmp_slot).i32_add().i32_const(0).i32_store8()
    f.i32_const(OBJ_LEN_BASE).local_get(dst_local).i32_const(2).i32_shl().i32_add()
    f.local_get(tmp_len).i32_const(1).i32_add().i32_store()
    f.end()


def _emit_orest_call_getter(f: WasmFunc, L: dict, fn_val_local: int) -> None:
    """Invoke 0-arg getter `fn_val_local` with `this = (TAG_OBJ, OREST_SRC)`.

    Saves a slow call frame at `CSP` with `CALL_RET_PC[CSP] = PC - 1` (re-entering
    `OP_OBJ_REST` upon return) and `OREST_CSP_ACTIVE[CSP] = 1`.
    Handles plain functions, closures (`>= 128`), bound functions (`>= 256`),
    rest parameters, and generator functions.
    """
    PC, SP, CSP, SSP = L["PC"], L["SP"], L["CSP"], L["SSP"]
    CLOS, THIST, THISV = L["CLOS"], L["THIST"], L["THISV"]
    TA, TB, IDX, K, PSYM, ARGC, RESI = (
        L["TA"], L["TB"], L["IDX"], L["K"], L["PSYM"], L["ARGC"], L["RESI"]
    )
    FUEL = L.get("FUEL", 15)

    # Preserve fn_val_local into TA before touching IDX
    f.local_get(fn_val_local).local_set(TA)

    # Fuel guard against infinite recursion via getters
    f.local_get(FUEL).i32_const(1).i32_sub().local_tee(FUEL).i32_eqz().if_().i32_const(-6).ret().end()

    # Save caller frame at CSP with CALL_RET_PC = PC - 1 (OP_OBJ_REST opcode address)
    f.local_get(CSP).i32_const(2).i32_shl().local_set(IDX)
    f.i32_const(CALL_RET_PC).local_get(IDX).i32_add().local_get(PC).i32_const(1).i32_sub().i32_store()
    f.i32_const(CALL_OLD_BP).local_get(IDX).i32_add().local_get(SSP).i32_store()
    f.i32_const(CALL_OLD_SP).local_get(IDX).i32_add().local_get(SP).i32_store()
    f.i32_const(CALL_OLD_CLOS).local_get(CSP).i32_add().local_get(CLOS).i32_store8()
    f.i32_const(CALL_IS_NEW).local_get(CSP).i32_add().i32_const(0).i32_store8()
    f.i32_const(CALL_THIS_TAG).local_get(CSP).i32_add().local_get(THIST).i32_store8()
    f.i32_const(CALL_THIS_VAL).local_get(CSP).i32_const(3).i32_shl().i32_add().local_get(THISV).f64_store()
    f.i32_const(GEN_CALL_ID).local_get(CSP).i32_add().i32_const(GEN_NO_FRAME).i32_store8()
    f.i32_const(ITER_CSP_PHASE).local_get(CSP).i32_add().i32_const(0).i32_store8()
    emit_vm_mark_slow_call(f, L)
    f.i32_const(0x2FE00).local_get(CSP).i32_add().i32_const(0).i32_store8()
    f.i32_const(OREST_CSP_ACTIVE).local_get(CSP).i32_add().i32_const(1).i32_store8()
    f.local_get(CSP).i32_const(1).i32_add().local_set(CSP)

    # Bind `this` = (TAG_OBJ, OREST_SRC), new BP = SP, initial call_argc = 0
    f.i32_const(TAG_OBJ).local_set(THIST)
    f.i32_const(OREST_SRC).i32_load().f64_convert_i32_s().local_set(THISV)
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

    # Generator getter intercept: allocate generator, restore frame, append to OREST_DST, re-enter OP_OBJ_REST
    f.i32_const(FN_IS_GEN_BASE).local_get(TA).i32_add().i32_load8_u().if_()
    f.local_get(TA).local_get(CLOS).local_get(THIST).local_get(THISV)
    f.local_get(SSP).local_get(IDX).call(FN_STDLIB_GEN_NEW).local_set(K)
    f.local_get(CSP).i32_const(1).i32_sub().local_set(CSP)
    f.i32_const(OREST_CSP_ACTIVE).local_get(CSP).i32_add().i32_const(0).i32_store8()
    f.i32_const(CALL_OLD_CLOS).local_get(CSP).i32_add().i32_load8_u().local_set(CLOS)
    f.i32_const(CALL_THIS_TAG).local_get(CSP).i32_add().i32_load8_u().local_set(THIST)
    f.i32_const(CALL_THIS_VAL).local_get(CSP).i32_const(3).i32_shl().i32_add().f64_load().local_set(THISV)
    f.local_get(CSP).i32_const(2).i32_shl().local_set(IDX)
    f.i32_const(CALL_RET_PC).local_get(IDX).i32_add().i32_load().local_set(PC)
    f.i32_const(CALL_OLD_BP).local_get(IDX).i32_add().i32_load().local_set(SSP)
    f.i32_const(CALL_OLD_SP).local_get(IDX).i32_add().i32_load().local_set(SP)
    f.i32_const(OREST_DST).i32_load().local_set(RESI)
    _emit_append_dst_prop(
        f,
        RESI,
        lambda: f.i32_const(OREST_KEY).i32_load(),
        lambda: f.i32_const(TAG_GEN),
        lambda: f.local_get(K).f64_convert_i32_s(),
        IDX,
        PSYM,
    )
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

    # Zero-fill omitted params/locals [IDX .. fn_argc - 1] with TAG_UNDEF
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

    # Jump to getter entry PC
    f.i32_const(FN_PC_BASE).local_get(TA).i32_const(1).i32_shl().i32_add().i32_load8_u()
    f.i32_const(FN_PC_BASE + 1).local_get(TA).i32_const(1).i32_shl().i32_add().i32_load8_u()
    f.i32_const(8).i32_shl().i32_or().local_set(PC)
    f.end()


def emit_vm_obj_rest(f: WasmFunc, L: dict, pop_a, push_val, num_ops: int) -> None:
    """Emit full VM handler for opcode `226 OP_OBJ_REST`.

    Starts with `f.end()` (closing its dispatch block) and finishes with
    `f.br(num_ops - OP_OBJ_REST)` back to `$dispatch`.

    Stack contract:
      - Fresh entry (`OREST_DST < 0`): pops `[src, excl_arr]` -> pushes `[dst_obj]`
        (or suspends with `OREST_DST >= 0` while a getter executes).
      - Resume entry (`OREST_DST >= 0`): stack is already popped; continues copying
        from `k = OREST_IDX` and pushes `[dst_obj]` when finished.
    """
    TA, VA, TB = L["TA"], L["VA"], L["TB"]
    IDX, RESI, ARGC, PSYM, K = L["IDX"], L["RESI"], L["ARGC"], L["PSYM"], L["K"]

    f.end()
    f.block()  # D0: $done_226

    # --- Entry mode dispatch: resume (OREST_DST >= 0) vs fresh (OREST_DST < 0) ---
    f.i32_const(OREST_DST).i32_load().i32_const(0).i32_ge_s().if_()  # D1
    # Resume after getter returned: load cursor k = OREST_IDX
    f.i32_const(OREST_IDX).i32_load().local_set(K)
    f.else_()  # D1: fresh entry
    # Pop excl_arr -> OREST_EXCL
    pop_a()
    f.local_get(TA).i32_const(TAG_ARR).i32_eq().if_(I32)
    f.local_get(VA).i32_trunc_f64_s()
    f.else_()
    f.i32_const(-1)
    f.end().local_set(IDX)
    f.i32_const(OREST_EXCL).local_get(IDX).i32_store()

    # Pop src -> (TA, VA)
    pop_a()

    # Allocate fresh dst object & zero all 16 descriptor flag bytes (W/E/C = true)
    f.i32_const(-1).call(FN_LEAF_ALLOC_OBJ).local_set(RESI)
    f.i32_const(OBJ_PFLAGS_BASE).local_get(RESI).i32_const(4).i32_shl().i32_add().i64_const(0).i64_store()
    f.i32_const(OBJ_PFLAGS_BASE + 8).local_get(RESI).i32_const(4).i32_shl().i32_add().i64_const(0).i64_store()

    # Non-object primitive source -> push empty dst_obj and finish (OREST_DST remains -1)
    f.local_get(TA).i32_const(TAG_OBJ).i32_ne().if_()  # D2
    push_val(lambda: f.i32_const(TAG_OBJ), lambda: f.local_get(RESI).f64_convert_i32_s())
    f.br(2)  # -> $done_226
    f.end()

    f.local_get(VA).i32_trunc_f64_s().local_tee(ARGC)
    f.i32_const(0).i32_lt_s().if_()  # D2
    push_val(lambda: f.i32_const(TAG_OBJ), lambda: f.local_get(RESI).f64_convert_i32_s())
    f.br(2)  # -> $done_226
    f.end()

    # Store active state and start cursor at K = 0
    f.i32_const(OREST_SRC).local_get(ARGC).i32_store()
    f.i32_const(OREST_DST).local_get(RESI).i32_store()
    f.i32_const(0).local_set(K)
    f.end()  # end D1

    # --- Property copy loop: k = K .. OBJ_LEN[OREST_SRC] - 1 ---
    f.block()  # D1: $loop_done
    f.loop()   # D2: $prop_loop
    # Exit if K >= OBJ_LEN[src] or OBJ_LEN[dst] >= 16
    f.local_get(K)
    f.i32_const(OBJ_LEN_BASE).i32_const(OREST_SRC).i32_load().i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_ge_s().br_if(1)  # -> $loop_done
    f.i32_const(OBJ_LEN_BASE).i32_const(OREST_DST).i32_load().i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(16).i32_ge_s().br_if(1)  # -> $loop_done

    f.block()  # D3: $next_prop (break here to skip property & advance K)
    # PSYM = (OREST_SRC << 4) + K
    f.i32_const(OREST_SRC).i32_load().i32_const(4).i32_shl().local_get(K).i32_add().local_set(PSYM)

    # 1. Skip non-enumerable properties: (OBJ_PFLAGS_BASE[PSYM] & 2) != 0
    f.i32_const(OBJ_PFLAGS_BASE).local_get(PSYM).i32_add().i32_load8_u()
    f.i32_const(2).i32_and().br_if(0)  # -> $next_prop

    # 2. Skip excluded keys in OREST_EXCL (ARGC = pkey)
    f.i32_const(OBJ_PKEY_BASE).local_get(PSYM).i32_add().i32_load8_u().local_set(ARGC)
    f.i32_const(OREST_EXCL).i32_load().local_tee(TA).i32_const(0).i32_ge_s().if_()  # D4
    f.i32_const(ARR_LEN_BASE).local_get(TA).i32_const(2).i32_shl().i32_add().i32_load().local_set(TB)
    f.i32_const(ARR_OFF_BASE).local_get(TA).i32_const(2).i32_shl().i32_add().i32_load().local_set(RESI)
    f.i32_const(0).local_set(IDX)
    f.block()  # D5: $excl_done
    f.loop()   # D6: $excl_loop
    f.local_get(IDX).local_get(TB).i32_ge_s().br_if(1)  # -> $excl_done
    f.i32_const(ARR_ETAG_BASE).local_get(RESI).local_get(IDX).i32_add().i32_add().i32_load8_u().local_set(TA)

    # Decode excl element into TA (sym_id or -1)
    f.local_get(TA).i32_const(TAG_NUM).i32_eq().if_()
    f.i32_const(ARR_EVAL_BASE).local_get(RESI).local_get(IDX).i32_add().i32_const(3).i32_shl().i32_add()
    f.f64_load().i32_trunc_f64_s().local_set(TA)
    f.else_()
    f.local_get(TA).i32_const(TAG_STR).i32_eq().if_()
    f.i32_const(ARR_EVAL_BASE).local_get(RESI).local_get(IDX).i32_add().i32_const(3).i32_shl().i32_add()
    f.f64_load().i32_trunc_f64_s().local_set(TA)
    f.i32_const(STR_OFF_BASE).local_get(TA).i32_const(2).i32_shl().i32_add().i32_load().i32_const(STR_DATA_BASE).i32_add()
    f.i32_const(STR_LEN_BASE).local_get(TA).i32_const(2).i32_shl().i32_add().i32_load()
    f.call(FN_INTERN_IDENT).local_set(TA)
    f.else_()
    f.local_get(TA).i32_const(TAG_SYM).i32_eq().if_()
    f.i32_const(ARR_EVAL_BASE).local_get(RESI).local_get(IDX).i32_add().i32_const(3).i32_shl().i32_add()
    f.f64_load().i32_trunc_f64_s().call(FN_STDLIB_SYM_KEY_FOR).local_tee(TA)
    f.i32_const(0).i32_ge_s().if_()
    f.i32_const(STR_OFF_BASE).local_get(TA).i32_const(2).i32_shl().i32_add().i32_load().i32_const(STR_DATA_BASE).i32_add()
    f.i32_const(STR_LEN_BASE).local_get(TA).i32_const(2).i32_shl().i32_add().i32_load()
    f.call(FN_INTERN_IDENT).local_set(TA)
    f.end()
    f.else_()
    f.i32_const(-1).local_set(TA)
    f.end().end().end()

    f.local_get(TA).local_get(ARGC).i32_eq().if_()  # D7
    f.br(4)  # D7 -> D6 -> D5 -> D4 -> D3 ($next_prop)
    f.end()
    f.local_get(IDX).i32_const(1).i32_add().local_set(IDX)
    f.br(0)  # -> $excl_loop
    f.end().end()  # end D6, D5
    f.end()  # end D4

    # 3. Inspect property value (TA, VA); invoke getter if TAG_ACCESSOR
    f.i32_const(OBJ_PTAG_BASE).local_get(PSYM).i32_add().i32_load8_u().local_set(TA)
    f.i32_const(OBJ_PVAL_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add().f64_load().local_set(VA)

    f.local_get(TA).i32_const(TAG_ACCESSOR).i32_eq().if_()  # D4
    f.i32_const(ACC_GET_BASE).local_get(VA).i32_trunc_f64_s().i32_const(2).i32_shl().i32_add().i32_load().local_tee(IDX)
    f.i32_const(0).i32_ge_s().if_()  # D5
    # Save continuation cursor (K + 1) and active property key (ARGC)
    f.i32_const(OREST_IDX).local_get(K).i32_const(1).i32_add().i32_store()
    f.i32_const(OREST_KEY).local_get(ARGC).i32_store()
    _emit_orest_call_getter(f, L, IDX)
    f.br(5)  # D5 -> D4 -> D3 -> D2 -> D1 -> D0 ($done_226 -> $dispatch)
    f.else_()
    # Setter-only accessor: evaluates to undefined
    f.i32_const(TAG_UNDEF).local_set(TA)
    f.f64_const(0.0).local_set(VA)
    f.end()  # end D5
    f.end()  # end D4

    # 4. Plain data property (or setter-only undefined): append to dst with pflags = 0
    f.i32_const(OREST_DST).i32_load().local_set(RESI)
    _emit_append_dst_prop(
        f,
        RESI,
        lambda: f.local_get(ARGC),
        lambda: f.local_get(TA),
        lambda: f.local_get(VA),
        IDX,
        PSYM,
    )

    f.end()  # end D3 ($next_prop)
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)  # -> $prop_loop
    f.end().end()  # end D2 ($prop_loop), D1 ($loop_done)

    # All properties copied: reset OREST_DST = -1 and push dst_obj
    f.i32_const(OREST_DST).i32_load().local_set(RESI)
    f.i32_const(OREST_DST).i32_const(-1).i32_store()
    push_val(lambda: f.i32_const(TAG_OBJ), lambda: f.local_get(RESI).f64_convert_i32_s())

    f.end()  # end D0 ($done_226)
    f.br(num_ops - OP_OBJ_REST)


def emit_vm_obj_rest_ret_hook(f: WasmFunc, L: dict, br_dispatch) -> None:
    """`OP_RET` continuation hook for `OP_OBJ_REST` getter calls.

    Call in `OP_RET (29)` immediately after `emit_vm_iter_ret_hook(...)` and
    BEFORE `push_val(TA, VA)`.
    Fast path is a single byte load (`OREST_CSP_ACTIVE[CSP] == 0`).

    Branch depth:
      `br_dispatch()` is called inside exactly **1** enclosing `if_()` (exact
      nesting depth **+1**), so callers in `vm.py` must pass:
        `lambda: f.br(NUM_OPS - 29 + 1)`
      Because `CALL_RET_PC[CSP]` was saved as `PC - 1`, branching to `$dispatch`
      re-enters `OP_OBJ_REST` with `OREST_DST >= 0` to copy remaining properties.
    """
    CSP = L["CSP"]
    TA, VA = L["TA"], L["VA"]
    IDX, RESI, PSYM = L["IDX"], L["RESI"], L["PSYM"]

    # 1-byte fast path: if OREST_CSP_ACTIVE[CSP] != 0 (nesting depth +1)
    f.i32_const(OREST_CSP_ACTIVE).local_get(CSP).i32_add().i32_load8_u().if_()
    f.i32_const(OREST_CSP_ACTIVE).local_get(CSP).i32_add().i32_const(0).i32_store8()

    f.i32_const(OREST_DST).i32_load().local_tee(RESI)
    f.i32_const(0).i32_ge_s().if_()
    _emit_append_dst_prop(
        f,
        RESI,
        lambda: f.i32_const(OREST_KEY).i32_load(),
        lambda: f.local_get(TA),
        lambda: f.local_get(VA),
        IDX,
        PSYM,
    )
    f.end()

    # Exact nesting depth +1 -> re-enters OP_OBJ_REST at PC = CALL_RET_PC
    br_dispatch()
    f.end()
