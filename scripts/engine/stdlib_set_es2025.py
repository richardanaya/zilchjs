"""ES2025 Set methods (union, intersection, difference, symmetricDifference,
isSubsetOf, isSupersetOf, isDisjointFrom) as a single DOD Wasm helper.

Sets in zerolang-js-wasm are represented as DOD arrays (TAG_ARR).
"""

from .wasm_emit import WasmFunc, I32, F64
from .layout import (
    ARR_LEN_BASE,
    ARR_OFF_BASE,
    ARR_ETAG_BASE,
    ARR_EVAL_BASE,
    ST_ARR_COUNT,
    ST_ARR_ELEM_N,
    FN_LEAF_STRICT_EQ,
)

# op_kind constants for build_stdlib_set_op
SET_OP_UNION     = 0
SET_OP_INTERSECT = 1
SET_OP_DIFF      = 2
SET_OP_SYM_DIFF  = 3
SET_OP_IS_SUBSET = 4
SET_OP_IS_SUPER  = 5
SET_OP_IS_DISJ   = 6


def build_stdlib_set_op() -> WasmFunc:
    """stdlib_set_op(set_a: i32, set_b: i32, op_kind: i32) -> i32.

    op_kind:
      0 = union(a, b)               -> new TAG_ARR id
      1 = intersection(a, b)        -> new TAG_ARR id
      2 = difference(a, b)          -> new TAG_ARR id
      3 = symmetricDifference(a, b) -> new TAG_ARR id
      4 = isSubsetOf(a, b)          -> 1 or 0
      5 = isSupersetOf(a, b)        -> 1 or 0
      6 = isDisjointFrom(a, b)      -> 1 or 0
    """
    # params: 0=set_a, 1=set_b, 2=op_kind
    # i32 locals: 3=len_a, 4=off_a, 5=len_b, 6=off_b, 7=nid, 8=doff, 9=dlen,
    #             10=i, 11=j, 12=etag, 13=found, 14=found2
    # f64 locals: 15=eval_
    f = WasmFunc([I32, I32, I32], [I32], [(12, I32), (1, F64)])
    (
        SET_A, SET_B, OP_KIND,
        LEN_A, OFF_A, LEN_B, OFF_B,
        NID, DOFF, DLEN,
        I, J, ETAG, FOUND, FOUND2,
        EVAL,
    ) = range(16)

    # Load lengths and element offsets of set_a and set_b
    f.i32_const(ARR_LEN_BASE).local_get(SET_A).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN_A)
    f.i32_const(ARR_OFF_BASE).local_get(SET_A).i32_const(2).i32_shl().i32_add().i32_load().local_set(OFF_A)
    f.i32_const(ARR_LEN_BASE).local_get(SET_B).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN_B)
    f.i32_const(ARR_OFF_BASE).local_get(SET_B).i32_const(2).i32_shl().i32_add().i32_load().local_set(OFF_B)

    def emit_load_elem(off_loc: int, idx_loc: int) -> None:
        """Load (ETAG, EVAL) from array slice at off_loc + idx_loc."""
        f.i32_const(ARR_ETAG_BASE).local_get(off_loc).local_get(idx_loc).i32_add().i32_add().i32_load8_u().local_set(ETAG)
        f.i32_const(ARR_EVAL_BASE).local_get(off_loc).local_get(idx_loc).i32_add().i32_const(3).i32_shl().i32_add().f64_load().local_set(EVAL)

    def emit_contains(off_loc: int, len_loc: int, out_loc: int) -> None:
        """Set out_loc = 1 if (ETAG, EVAL) is in [off_loc .. off_loc + len_loc), else 0."""
        f.i32_const(0).local_set(out_loc)
        f.i32_const(0).local_set(J)
        f.block().loop()
        f.local_get(J).local_get(len_loc).i32_ge_s().br_if(1)
        f.i32_const(ARR_ETAG_BASE).local_get(off_loc).local_get(J).i32_add().i32_add().i32_load8_u()
        f.i32_const(ARR_EVAL_BASE).local_get(off_loc).local_get(J).i32_add().i32_const(3).i32_shl().i32_add().f64_load()
        f.local_get(ETAG).local_get(EVAL).call(FN_LEAF_STRICT_EQ).if_()
        f.i32_const(1).local_set(out_loc)
        f.br(2)
        f.end()
        f.local_get(J).i32_const(1).i32_add().local_set(J)
        f.br(0)
        f.end().end()

    def emit_alloc_start() -> None:
        f.i32_const(ST_ARR_COUNT).i32_load().local_set(NID)
        f.i32_const(ST_ARR_ELEM_N).i32_load().local_set(DOFF)
        f.i32_const(0).local_set(DLEN)

    def emit_append_unique() -> None:
        """Append (ETAG, EVAL) to result array [DOFF .. DOFF + DLEN) if not already present."""
        emit_contains(DOFF, DLEN, FOUND2)
        f.local_get(FOUND2).i32_eqz().if_()
        f.i32_const(ARR_ETAG_BASE).local_get(DOFF).local_get(DLEN).i32_add().i32_add().local_get(ETAG).i32_store8()
        f.i32_const(ARR_EVAL_BASE).local_get(DOFF).local_get(DLEN).i32_add().i32_const(3).i32_shl().i32_add().local_get(EVAL).f64_store()
        f.local_get(DLEN).i32_const(1).i32_add().local_set(DLEN)
        f.end()

    def emit_alloc_finish() -> None:
        f.i32_const(ARR_LEN_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(DLEN).i32_store()
        f.i32_const(ARR_OFF_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(DOFF).i32_store()
        f.i32_const(ST_ARR_COUNT).local_get(NID).i32_const(1).i32_add().i32_store()
        f.i32_const(ST_ARR_ELEM_N).local_get(DOFF).local_get(DLEN).i32_add().i32_store()

    # --- op_kind == 0: union(a, b) ---
    f.local_get(OP_KIND).i32_const(SET_OP_UNION).i32_eq().if_()
    emit_alloc_start()
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(LEN_A).i32_ge_s().br_if(1)
    emit_load_elem(OFF_A, I)
    emit_append_unique()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(LEN_B).i32_ge_s().br_if(1)
    emit_load_elem(OFF_B, I)
    emit_append_unique()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()
    emit_alloc_finish()
    f.local_get(NID).ret()
    f.end()

    # --- op_kind == 1: intersection(a, b) ---
    f.local_get(OP_KIND).i32_const(SET_OP_INTERSECT).i32_eq().if_()
    emit_alloc_start()
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(LEN_A).i32_ge_s().br_if(1)
    emit_load_elem(OFF_A, I)
    emit_contains(OFF_B, LEN_B, FOUND)
    f.local_get(FOUND).if_()
    emit_append_unique()
    f.end()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()
    emit_alloc_finish()
    f.local_get(NID).ret()
    f.end()

    # --- op_kind == 2: difference(a, b) ---
    f.local_get(OP_KIND).i32_const(SET_OP_DIFF).i32_eq().if_()
    emit_alloc_start()
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(LEN_A).i32_ge_s().br_if(1)
    emit_load_elem(OFF_A, I)
    emit_contains(OFF_B, LEN_B, FOUND)
    f.local_get(FOUND).i32_eqz().if_()
    emit_append_unique()
    f.end()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()
    emit_alloc_finish()
    f.local_get(NID).ret()
    f.end()

    # --- op_kind == 3: symmetricDifference(a, b) ---
    f.local_get(OP_KIND).i32_const(SET_OP_SYM_DIFF).i32_eq().if_()
    emit_alloc_start()
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(LEN_A).i32_ge_s().br_if(1)
    emit_load_elem(OFF_A, I)
    emit_contains(OFF_B, LEN_B, FOUND)
    f.local_get(FOUND).i32_eqz().if_()
    emit_append_unique()
    f.end()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(LEN_B).i32_ge_s().br_if(1)
    emit_load_elem(OFF_B, I)
    emit_contains(OFF_A, LEN_A, FOUND)
    f.local_get(FOUND).i32_eqz().if_()
    emit_append_unique()
    f.end()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()
    emit_alloc_finish()
    f.local_get(NID).ret()
    f.end()

    # --- op_kind == 4: isSubsetOf(a, b) ---
    f.local_get(OP_KIND).i32_const(SET_OP_IS_SUBSET).i32_eq().if_()
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(LEN_A).i32_ge_s().br_if(1)
    emit_load_elem(OFF_A, I)
    emit_contains(OFF_B, LEN_B, FOUND)
    f.local_get(FOUND).i32_eqz().if_()
    f.i32_const(0).ret()
    f.end()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()
    f.i32_const(1).ret()
    f.end()

    # --- op_kind == 5: isSupersetOf(a, b) ---
    f.local_get(OP_KIND).i32_const(SET_OP_IS_SUPER).i32_eq().if_()
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(LEN_B).i32_ge_s().br_if(1)
    emit_load_elem(OFF_B, I)
    emit_contains(OFF_A, LEN_A, FOUND)
    f.local_get(FOUND).i32_eqz().if_()
    f.i32_const(0).ret()
    f.end()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()
    f.i32_const(1).ret()
    f.end()

    # --- op_kind == 6: isDisjointFrom(a, b) ---
    f.local_get(OP_KIND).i32_const(SET_OP_IS_DISJ).i32_eq().if_()
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(LEN_A).i32_ge_s().br_if(1)
    emit_load_elem(OFF_A, I)
    emit_contains(OFF_B, LEN_B, FOUND)
    f.local_get(FOUND).if_()
    f.i32_const(0).ret()
    f.end()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()
    f.i32_const(1).ret()
    f.end()

    f.i32_const(0)
    return f
