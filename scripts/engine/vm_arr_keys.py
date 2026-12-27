"""Helper for OP_OBJ_KEYS (opcode 78) supporting TAG_ARR index key enumeration."""
from .layout import (
    TAG_STACK_BASE, VAL_STACK_BASE,
    TAG_NUM, TAG_STR, TAG_ARR,
    ARR_LEN_BASE, ARR_OFF_BASE, ARR_ETAG_BASE, ARR_EVAL_BASE,
    ST_ARR_COUNT, ST_ARR_ELEM_N,
    FN_LEAF_TO_STRING, FN_STDLIB_OBJ_ITER,
)


def emit_vm_obj_keys(f, L):
    """Emit OP_OBJ_KEYS (opcode 78): obj/arr -> Array of key strings.

    When the top-of-stack value has tag TAG_ARR, builds a new TAG_ARR of
    index strings ["0", "1", ..., str(arr.length - 1)] instead of passing
    arr_id into FN_STDLIB_OBJ_ITER (which indexes OBJ_LEN_BASE/OBJ_PKEY_BASE).
    For all other tags, delegates to FN_STDLIB_OBJ_ITER(id, 0) as before.
    """
    SP = L["SP"]
    RESI = L["RESI"]
    TA = L["TA"]
    TB = L["TB"]
    ARGC = L["ARGC"]
    IDX = L["IDX"]
    PSYM = L["PSYM"]
    K = L["K"]

    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_load8_u().local_set(TA)
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ARGC)

    f.local_get(TA).i32_const(TAG_ARR).i32_eq().if_()
    # TB = arr.length
    f.i32_const(ARR_LEN_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().local_set(TB)
    # Allocate result array: IDX = new arr_id, PSYM = new elem offset
    f.i32_const(ST_ARR_COUNT).i32_load().local_set(IDX)
    f.i32_const(ST_ARR_ELEM_N).i32_load().local_set(PSYM)
    f.i32_const(ARR_LEN_BASE).local_get(IDX).i32_const(2).i32_shl().i32_add().local_get(TB).i32_store()
    f.i32_const(ARR_OFF_BASE).local_get(IDX).i32_const(2).i32_shl().i32_add().local_get(PSYM).i32_store()
    f.i32_const(ST_ARR_COUNT).local_get(IDX).i32_const(1).i32_add().i32_store()
    f.i32_const(ST_ARR_ELEM_N).local_get(PSYM).local_get(TB).i32_add().i32_store()
    # Populate ["0", "1", ..., str(TB - 1)]
    f.i32_const(0).local_set(K)
    f.block().loop()
    f.local_get(K).local_get(TB).i32_ge_s().br_if(1)
    f.i32_const(TAG_NUM).local_get(K).f64_convert_i32_s().call(FN_LEAF_TO_STRING).local_set(ARGC)
    f.i32_const(ARR_ETAG_BASE).local_get(PSYM).local_get(K).i32_add().i32_add().i32_const(TAG_STR).i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(PSYM).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().local_get(ARGC).f64_convert_i32_s().f64_store()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()
    f.else_()
    f.local_get(ARGC).i32_const(0).call(FN_STDLIB_OBJ_ITER).local_set(IDX)
    f.end()

    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_ARR).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().local_get(IDX).f64_convert_i32_s().f64_store()
