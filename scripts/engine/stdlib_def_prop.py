from .wasm_emit import WasmFunc, I32, F64
from .layout import (
    SYM_OFF_BASE, SYM_LEN_BASE,
    OBJ_LEN_BASE, OBJ_PKEY_BASE, OBJ_PTAG_BASE, OBJ_PVAL_BASE,
    STR_OFF_BASE, STR_LEN_BASE, STR_DATA_BASE,
    TAG_UNDEF, FN_INTERN_IDENT,
)


def build_stdlib_obj_def_prop() -> WasmFunc:
    """stdlib_obj_def_prop(obj_id: i32, key_str_id: i32, desc_obj_id: i32) -> i32: Object.defineProperty."""
    # params: 0=obj_id, 1=key_str_id, 2=desc_obj_id
    # locals: 3=sym, 4=dlen, 5=i, 6=k, 7=vtag, 8=found; f64: 9=vval
    f = WasmFunc([I32, I32, I32], [I32], [(6, I32), (1, F64)])
    OBJ, KSID, DESC, SYM, DLEN, I, K, VTAG, FOUND, VVAL = range(10)

    # Intern key_str_id -> sym
    f.i32_const(STR_DATA_BASE)
    f.i32_const(STR_OFF_BASE).local_get(KSID).i32_const(2).i32_shl().i32_add().i32_load().i32_add()
    f.i32_const(STR_LEN_BASE).local_get(KSID).i32_const(2).i32_shl().i32_add().i32_load()
    f.call(FN_INTERN_IDENT).local_set(SYM)

    # Default value: (TAG_UNDEF, 0.0)
    f.i32_const(TAG_UNDEF).local_set(VTAG)
    f.f64_const(0.0).local_set(VVAL)

    # Scan desc_obj_id own properties for "value" (len == 5 && byte[0] == 118 'v')
    f.i32_const(OBJ_LEN_BASE).local_get(DESC).i32_const(2).i32_shl().i32_add().i32_load().local_set(DLEN)
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(DLEN).i32_ge_s().br_if(1)
    f.i32_const(OBJ_PKEY_BASE).local_get(DESC).i32_const(4).i32_shl().local_get(I).i32_add().i32_add().i32_load8_u().local_set(K)
    f.i32_const(SYM_LEN_BASE).local_get(K).i32_const(2).i32_shl().i32_add().i32_load().i32_const(5).i32_eq().if_()
    f.i32_const(SYM_OFF_BASE).local_get(K).i32_const(2).i32_shl().i32_add().i32_load().i32_load8_u().i32_const(118).i32_eq().if_()
    f.i32_const(OBJ_PTAG_BASE).local_get(DESC).i32_const(4).i32_shl().local_get(I).i32_add().i32_add().i32_load8_u().local_set(VTAG)
    f.i32_const(OBJ_PVAL_BASE).local_get(DESC).i32_const(4).i32_shl().local_get(I).i32_add().i32_const(3).i32_shl().i32_add().f64_load().local_set(VVAL)
    f.br(3)
    f.end()
    f.end()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    # Update or append (sym, vtag, vval) on obj_id
    f.i32_const(OBJ_LEN_BASE).local_get(OBJ).i32_const(2).i32_shl().i32_add().i32_load().local_set(DLEN)
    f.i32_const(-1).local_set(FOUND)
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(DLEN).i32_ge_s().br_if(1)
    f.i32_const(OBJ_PKEY_BASE).local_get(OBJ).i32_const(4).i32_shl().local_get(I).i32_add().i32_add().i32_load8_u()
    f.local_get(SYM).i32_eq().if_()
    f.local_get(I).local_set(FOUND)
    f.br(2)
    f.end()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.local_get(FOUND).i32_const(0).i32_lt_s().if_()
    f.local_get(DLEN).local_set(FOUND)
    f.i32_const(OBJ_PKEY_BASE).local_get(OBJ).i32_const(4).i32_shl().local_get(FOUND).i32_add().i32_add().local_get(SYM).i32_store8()
    f.i32_const(OBJ_LEN_BASE).local_get(OBJ).i32_const(2).i32_shl().i32_add().local_get(DLEN).i32_const(1).i32_add().i32_store()
    f.end()

    f.i32_const(OBJ_PTAG_BASE).local_get(OBJ).i32_const(4).i32_shl().local_get(FOUND).i32_add().i32_add().local_get(VTAG).i32_store8()
    f.i32_const(OBJ_PVAL_BASE).local_get(OBJ).i32_const(4).i32_shl().local_get(FOUND).i32_add().i32_const(3).i32_shl().i32_add().local_get(VVAL).f64_store()

    f.local_get(OBJ)
    return f
