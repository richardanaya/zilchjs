from .wasm_emit import WasmFunc, I32
from .layout import *


def build_stdlib_obj_def_props() -> WasmFunc:
    """stdlib_obj_def_props(obj_id: i32, props_id: i32) -> i32: Object.defineProperties."""
    # params: 0=obj_id, 1=props_id
    # locals: 2=plen, 3=i, 4=sym, 5=dtag, 6=desc_id, 7=ksid
    f = WasmFunc([I32, I32], [I32], [(6, I32)])
    OBJ, PROPS, PLEN, I, SYM, DTAG, DESC, KSID = range(8)

    f.i32_const(OBJ_LEN_BASE).local_get(PROPS).i32_const(2).i32_shl().i32_add().i32_load().local_set(PLEN)
    f.i32_const(0).local_set(I)

    f.block().loop()
    f.local_get(I).local_get(PLEN).i32_ge_s().br_if(1)

    # Read own property (sym, dtag, dval) from props_id
    f.i32_const(OBJ_PKEY_BASE).local_get(PROPS).i32_const(4).i32_shl().local_get(I).i32_add().i32_add().i32_load8_u().local_set(SYM)
    f.i32_const(OBJ_PTAG_BASE).local_get(PROPS).i32_const(4).i32_shl().local_get(I).i32_add().i32_add().i32_load8_u().local_set(DTAG)

    f.local_get(DTAG).i32_const(TAG_OBJ).i32_eq().if_()
    f.i32_const(OBJ_PVAL_BASE).local_get(PROPS).i32_const(4).i32_shl().local_get(I).i32_add().i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(DESC)

    # Convert sym -> key_str_id via FN_STR_ALLOC(SYM_OFF_BASE[sym], SYM_LEN_BASE[sym])
    f.i32_const(SYM_OFF_BASE).local_get(SYM).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(SYM_LEN_BASE).local_get(SYM).i32_const(2).i32_shl().i32_add().i32_load()
    f.call(FN_STR_ALLOC).local_set(KSID)

    # Define property on obj_id using FN_STDLIB_DEF_PROP
    f.local_get(OBJ).local_get(KSID).local_get(DESC).call(FN_STDLIB_DEF_PROP).drop()
    f.end()

    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.local_get(OBJ)
    return f


def build_stdlib_obj_get_descs() -> WasmFunc:
    """stdlib_obj_get_descs(obj_id: i32) -> i32: Object.getOwnPropertyDescriptors."""
    # params: 0=obj_id
    # locals: 1=res, 2=olen, 3=i, 4=sym, 5=ksid, 6=desc, 7=rlen
    f = WasmFunc([I32], [I32], [(7, I32)])
    OBJ, RES, OLEN, I, SYM, KSID, DESC, RLEN = range(8)

    # Allocate result object
    f.i32_const(-1).call(FN_LEAF_ALLOC_OBJ).local_set(RES)
    f.i32_const(OBJ_LEN_BASE).local_get(OBJ).i32_const(2).i32_shl().i32_add().i32_load().local_set(OLEN)
    f.i32_const(0).local_set(RLEN)
    f.i32_const(0).local_set(I)

    f.block().loop()
    f.local_get(I).local_get(OLEN).i32_ge_s().br_if(1)

    # Read own property key sym
    f.i32_const(OBJ_PKEY_BASE).local_get(OBJ).i32_const(4).i32_shl().local_get(I).i32_add().i32_add().i32_load8_u().local_set(SYM)

    # Convert sym -> key_str_id via FN_STR_ALLOC(SYM_OFF_BASE[sym], SYM_LEN_BASE[sym])
    f.i32_const(SYM_OFF_BASE).local_get(SYM).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(SYM_LEN_BASE).local_get(SYM).i32_const(2).i32_shl().i32_add().i32_load()
    f.call(FN_STR_ALLOC).local_set(KSID)

    # Get descriptor via FN_STDLIB_GET_DESC(obj_id, ksid)
    f.local_get(OBJ).local_get(KSID).call(FN_STDLIB_GET_DESC).local_set(DESC)

    f.local_get(DESC).i32_const(0).i32_ge_s().if_()
    f.i32_const(OBJ_PKEY_BASE).local_get(RES).i32_const(4).i32_shl().local_get(RLEN).i32_add().i32_add().local_get(SYM).i32_store8()
    f.i32_const(OBJ_PTAG_BASE).local_get(RES).i32_const(4).i32_shl().local_get(RLEN).i32_add().i32_add().i32_const(TAG_OBJ).i32_store8()
    f.i32_const(OBJ_PVAL_BASE).local_get(RES).i32_const(4).i32_shl().local_get(RLEN).i32_add().i32_const(3).i32_shl().i32_add().local_get(DESC).f64_convert_i32_s().f64_store()
    f.local_get(RLEN).i32_const(1).i32_add().local_set(RLEN)
    f.end()

    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.i32_const(OBJ_LEN_BASE).local_get(RES).i32_const(2).i32_shl().i32_add().local_get(RLEN).i32_store()
    f.local_get(RES)
    return f
