from .wasm_emit import WasmFunc, I32, F64
from .layout import (
    ARR_LEN_BASE, ARR_OFF_BASE, ARR_ETAG_BASE, ARR_EVAL_BASE,
    OBJ_LEN_BASE, OBJ_PKEY_BASE, OBJ_PTAG_BASE, OBJ_PVAL_BASE,
    STR_OFF_BASE, STR_LEN_BASE, STR_DATA_BASE,
    TAG_ARR, FN_INTERN_IDENT, FN_LEAF_ALLOC_OBJ,
)


def build_stdlib_obj_from_entries() -> WasmFunc:
    """stdlib_obj_from_entries(arr_id: i32) -> i32: builds a new JS object from [[key, val], ...] entries."""
    # params: 0=arr_id
    # locals: 1=obj, 2=alen, 3=aoff, 4=i, 5=pid, 6=poff, 7=ksid, 8=sym, 9=vtag, 10=dlen, 11=j, 12=found; f64: 13=vval
    f = WasmFunc([I32], [I32], [(12, I32), (1, F64)])
    ARR, OBJ, ALEN, AOFF, I, PID, POFF, KSID, SYM, VTAG, DLEN, J, FOUND, VVAL = range(14)

    f.i32_const(-1).call(FN_LEAF_ALLOC_OBJ).local_set(OBJ)
    f.i32_const(ARR_LEN_BASE).local_get(ARR).i32_const(2).i32_shl().i32_add().i32_load().local_set(ALEN)
    f.i32_const(ARR_OFF_BASE).local_get(ARR).i32_const(2).i32_shl().i32_add().i32_load().local_set(AOFF)
    f.i32_const(0).local_set(DLEN)
    f.i32_const(0).local_set(I)

    f.block().loop()
    f.local_get(I).local_get(ALEN).i32_ge_s().br_if(1)

    f.i32_const(ARR_ETAG_BASE).local_get(AOFF).local_get(I).i32_add().i32_add().i32_load8_u()
    f.i32_const(TAG_ARR).i32_eq().if_()

    f.i32_const(ARR_EVAL_BASE).local_get(AOFF).local_get(I).i32_add().i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(PID)
    f.i32_const(ARR_OFF_BASE).local_get(PID).i32_const(2).i32_shl().i32_add().i32_load().local_set(POFF)
    f.i32_const(ARR_EVAL_BASE).local_get(POFF).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(KSID)
    f.i32_const(ARR_ETAG_BASE).local_get(POFF).i32_const(1).i32_add().i32_add().i32_load8_u().local_set(VTAG)
    f.i32_const(ARR_EVAL_BASE).local_get(POFF).i32_const(1).i32_add().i32_const(3).i32_shl().i32_add().f64_load().local_set(VVAL)

    f.i32_const(STR_DATA_BASE)
    f.i32_const(STR_OFF_BASE).local_get(KSID).i32_const(2).i32_shl().i32_add().i32_load().i32_add()
    f.i32_const(STR_LEN_BASE).local_get(KSID).i32_const(2).i32_shl().i32_add().i32_load()
    f.call(FN_INTERN_IDENT).local_set(SYM)

    f.i32_const(-1).local_set(FOUND)
    f.i32_const(0).local_set(J)
    f.block().loop()
    f.local_get(J).local_get(DLEN).i32_ge_s().br_if(1)
    f.i32_const(OBJ_PKEY_BASE).local_get(OBJ).i32_const(4).i32_shl().local_get(J).i32_add().i32_add().i32_load8_u()
    f.local_get(SYM).i32_eq().if_()
    f.local_get(J).local_set(FOUND)
    f.br(2)
    f.end()
    f.local_get(J).i32_const(1).i32_add().local_set(J)
    f.br(0)
    f.end().end()

    f.local_get(FOUND).i32_const(0).i32_lt_s().if_()
    f.local_get(DLEN).local_set(FOUND)
    f.i32_const(OBJ_PKEY_BASE).local_get(OBJ).i32_const(4).i32_shl().local_get(FOUND).i32_add().i32_add().local_get(SYM).i32_store8()
    f.local_get(DLEN).i32_const(1).i32_add().local_set(DLEN)
    f.end()

    f.i32_const(OBJ_PTAG_BASE).local_get(OBJ).i32_const(4).i32_shl().local_get(FOUND).i32_add().i32_add().local_get(VTAG).i32_store8()
    f.i32_const(OBJ_PVAL_BASE).local_get(OBJ).i32_const(4).i32_shl().local_get(FOUND).i32_add().i32_const(3).i32_shl().i32_add().local_get(VVAL).f64_store()

    f.end()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.i32_const(OBJ_LEN_BASE).local_get(OBJ).i32_const(2).i32_shl().i32_add().local_get(DLEN).i32_store()
    f.local_get(OBJ)
    return f


def build_stdlib_str_codepoint_at() -> WasmFunc:
    """stdlib_str_codepoint_at(str_id: i32, idx: i32) -> i32: returns byte at idx or -1 if out of bounds."""
    # params: 0=str_id, 1=idx
    f = WasmFunc([I32, I32], [I32], [])
    SID, IDX = range(2)

    f.local_get(IDX).i32_const(0).i32_lt_s()
    f.local_get(IDX)
    f.i32_const(STR_LEN_BASE).local_get(SID).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_ge_s()
    f.i32_or().if_()
    f.i32_const(-1).ret()
    f.end()

    f.i32_const(STR_DATA_BASE)
    f.i32_const(STR_OFF_BASE).local_get(SID).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_add().local_get(IDX).i32_add().i32_load8_u()
    return f
