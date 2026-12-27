from .wasm_emit import WasmFunc, I32, F64
from .layout import *


def build_stdlib_reflect_get() -> WasmFunc:
    """Reflect.get: (obj_id: i32, key_str_id: i32) -> i32.

    Looks up key_str_id on obj_id (walking prototype chain via FN_LEAF_PROTO_LOOKUP),
    stores (tag, val) into (RES_TAG, RES_VAL) (or (TAG_UNDEF, 0.0) if not found),
    and returns 0.
    """
    # params: 0=obj_id, 1=key_str_id
    # locals: 2=slot
    f = WasmFunc([I32, I32], [I32], [(1, I32)])
    OBJ, KSID, SLOT = 0, 1, 2

    # slot = leaf_proto_lookup(obj_id, intern_ident(STR_DATA_BASE + STR_OFF_BASE[ksid], STR_LEN_BASE[ksid]))
    f.local_get(OBJ)
    f.i32_const(STR_DATA_BASE)
    f.i32_const(STR_OFF_BASE).local_get(KSID).i32_const(2).i32_shl().i32_add().i32_load().i32_add()
    f.i32_const(STR_LEN_BASE).local_get(KSID).i32_const(2).i32_shl().i32_add().i32_load()
    f.call(FN_INTERN_IDENT)
    f.call(FN_LEAF_PROTO_LOOKUP).local_tee(SLOT)

    f.i32_const(0).i32_ge_s().if_()
    f.i32_const(RES_TAG)
    f.i32_const(OBJ_PTAG_BASE).local_get(SLOT).i32_add().i32_load8_u()
    f.i32_store()
    f.i32_const(RES_VAL)
    f.i32_const(OBJ_PVAL_BASE).local_get(SLOT).i32_const(3).i32_shl().i32_add().f64_load()
    f.f64_store()
    f.else_()
    f.i32_const(RES_TAG).i32_const(TAG_UNDEF).i32_store()
    f.i32_const(RES_VAL).f64_const(0.0).f64_store()
    f.end()

    f.i32_const(0)
    return f


def build_stdlib_reflect_set() -> WasmFunc:
    """Reflect.set: (obj_id: i32, key_str_id: i32, vtag: i32, vval: f64) -> i32.

    Interns key_str_id, checks FN_STDLIB_OBJ_CAN_MUTATE(obj_id, is_existing),
    updates or appends the own property on obj_id, and returns 1 if succeeded else 0.
    """
    # params: 0=obj_id, 1=key_str_id, 2=vtag, 3=vval
    # locals: 4=sym, 5=olen, 6=base, 7=i
    f = WasmFunc([I32, I32, I32, F64], [I32], [(4, I32)])
    OBJ, KSID, VTAG, VVAL, SYM, OLEN, BASE, I = range(8)

    # sym = intern_ident(STR_DATA_BASE + STR_OFF_BASE[ksid], STR_LEN_BASE[ksid])
    f.i32_const(STR_DATA_BASE)
    f.i32_const(STR_OFF_BASE).local_get(KSID).i32_const(2).i32_shl().i32_add().i32_load().i32_add()
    f.i32_const(STR_LEN_BASE).local_get(KSID).i32_const(2).i32_shl().i32_add().i32_load()
    f.call(FN_INTERN_IDENT).local_set(SYM)

    f.i32_const(OBJ_LEN_BASE).local_get(OBJ).i32_const(2).i32_shl().i32_add().i32_load().local_set(OLEN)
    f.local_get(OBJ).i32_const(4).i32_shl().local_set(BASE)
    f.i32_const(0).local_set(I)

    # Scan existing own properties
    f.block().loop()
    f.local_get(I).local_get(OLEN).i32_ge_s().br_if(1)
    f.i32_const(OBJ_PKEY_BASE).local_get(BASE).local_get(I).i32_add().i32_add().i32_load8_u()
    f.local_get(SYM).i32_eq().if_()
    f.local_get(OBJ).i32_const(1).call(FN_STDLIB_OBJ_CAN_MUTATE).i32_eqz().if_()
    f.i32_const(0).ret()
    f.end()
    f.i32_const(OBJ_PTAG_BASE).local_get(BASE).local_get(I).i32_add().i32_add().local_get(VTAG).i32_store8()
    f.i32_const(OBJ_PVAL_BASE).local_get(BASE).local_get(I).i32_add().i32_const(3).i32_shl().i32_add().local_get(VVAL).f64_store()
    f.i32_const(1).ret()
    f.end()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    # Append new own property
    f.local_get(OBJ).i32_const(0).call(FN_STDLIB_OBJ_CAN_MUTATE).i32_eqz().if_()
    f.i32_const(0).ret()
    f.end()
    f.local_get(OLEN).i32_const(16).i32_ge_s().if_()
    f.i32_const(0).ret()
    f.end()

    f.i32_const(OBJ_PKEY_BASE).local_get(BASE).local_get(OLEN).i32_add().i32_add().local_get(SYM).i32_store8()
    f.i32_const(OBJ_PTAG_BASE).local_get(BASE).local_get(OLEN).i32_add().i32_add().local_get(VTAG).i32_store8()
    f.i32_const(OBJ_PVAL_BASE).local_get(BASE).local_get(OLEN).i32_add().i32_const(3).i32_shl().i32_add().local_get(VVAL).f64_store()
    f.i32_const(OBJ_LEN_BASE).local_get(OBJ).i32_const(2).i32_shl().i32_add().local_get(OLEN).i32_const(1).i32_add().i32_store()

    f.i32_const(1)
    return f


def build_stdlib_reflect_del() -> WasmFunc:
    """Reflect.deleteProperty: (obj_id: i32, key_str_id: i32) -> i32.

    Interns key_str_id, checks FN_STDLIB_OBJ_CAN_DELETE(obj_id), deletes own
    property if present (shifting remaining slots left), and returns 1 if allowed else 0.
    """
    # params: 0=obj_id, 1=key_str_id
    # locals: 2=sym, 3=olen, 4=base, 5=i
    f = WasmFunc([I32, I32], [I32], [(4, I32)])
    OBJ, KSID, SYM, OLEN, BASE, I = range(6)

    # sym = intern_ident(STR_DATA_BASE + STR_OFF_BASE[ksid], STR_LEN_BASE[ksid])
    f.i32_const(STR_DATA_BASE)
    f.i32_const(STR_OFF_BASE).local_get(KSID).i32_const(2).i32_shl().i32_add().i32_load().i32_add()
    f.i32_const(STR_LEN_BASE).local_get(KSID).i32_const(2).i32_shl().i32_add().i32_load()
    f.call(FN_INTERN_IDENT).local_set(SYM)

    f.local_get(OBJ).call(FN_STDLIB_OBJ_CAN_DELETE).i32_eqz().if_()
    f.i32_const(0).ret()
    f.end()

    f.i32_const(OBJ_LEN_BASE).local_get(OBJ).i32_const(2).i32_shl().i32_add().i32_load().local_set(OLEN)
    f.local_get(OBJ).i32_const(4).i32_shl().local_set(BASE)
    f.i32_const(0).local_set(I)

    f.block().loop()
    f.local_get(I).local_get(OLEN).i32_ge_s().br_if(1)
    f.i32_const(OBJ_PKEY_BASE).local_get(BASE).local_get(I).i32_add().i32_add().i32_load8_u()
    f.local_get(SYM).i32_eq().if_()
    # Shift [I+1 .. OLEN-1] left by 1
    f.block().loop()
    f.local_get(I).i32_const(1).i32_add().local_get(OLEN).i32_ge_s().br_if(1)
    f.i32_const(OBJ_PKEY_BASE).local_get(BASE).local_get(I).i32_add().i32_add()
    f.i32_const(OBJ_PKEY_BASE).local_get(BASE).local_get(I).i32_add().i32_const(1).i32_add().i32_add().i32_load8_u().i32_store8()
    f.i32_const(OBJ_PTAG_BASE).local_get(BASE).local_get(I).i32_add().i32_add()
    f.i32_const(OBJ_PTAG_BASE).local_get(BASE).local_get(I).i32_add().i32_const(1).i32_add().i32_add().i32_load8_u().i32_store8()
    f.i32_const(OBJ_PVAL_BASE).local_get(BASE).local_get(I).i32_add().i32_const(3).i32_shl().i32_add()
    f.i32_const(OBJ_PVAL_BASE).local_get(BASE).local_get(I).i32_add().i32_const(1).i32_add().i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()
    f.i32_const(OBJ_LEN_BASE).local_get(OBJ).i32_const(2).i32_shl().i32_add().local_get(OLEN).i32_const(1).i32_sub().i32_store()
    f.i32_const(1).ret()
    f.end()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.i32_const(1)
    return f
