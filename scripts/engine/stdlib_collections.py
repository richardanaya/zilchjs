from .wasm_emit import WasmFunc, I32, F64
from .layout import *

# --- merged from stdlib_set_es2025.py ---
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

# --- merged from stdlib_set_init.py ---
def build_stdlib_set_from_arr() -> WasmFunc:
    """stdlib_set_from_arr(src_arr_id: i32) -> i32 (new_set_arr_id).

    Allocates a new TAG_ARR and copies all unique elements from src_arr_id,
    preserving insertion order and deduplicating via FN_LEAF_STRICT_EQ.
    """
    # params: 0=src_arr_id
    # i32 locals: 1=slen, 2=soff, 3=nid, 4=doff, 5=dlen, 6=i, 7=j, 8=etag, 9=found
    # f64 locals: 10=eval_
    f = WasmFunc([I32], [I32], [(9, I32), (1, F64)])
    (
        SRC_ID,
        SLEN, SOFF,
        NID, DOFF, DLEN,
        I, J, ETAG, FOUND,
        EVAL,
    ) = range(11)

    # Load source array length and element offset
    f.i32_const(ARR_LEN_BASE).local_get(SRC_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(SLEN)
    f.i32_const(ARR_OFF_BASE).local_get(SRC_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(SOFF)

    # Begin allocating destination TAG_ARR
    f.i32_const(ST_ARR_COUNT).i32_load().local_set(NID)
    f.i32_const(ST_ARR_ELEM_N).i32_load().local_set(DOFF)
    f.i32_const(0).local_set(DLEN)

    # Iterate over source elements and append unique values
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(SLEN).i32_ge_s().br_if(1)

    # Load (ETAG, EVAL) at SOFF + I
    f.i32_const(ARR_ETAG_BASE).local_get(SOFF).local_get(I).i32_add().i32_add().i32_load8_u().local_set(ETAG)
    f.i32_const(ARR_EVAL_BASE).local_get(SOFF).local_get(I).i32_add().i32_const(3).i32_shl().i32_add().f64_load().local_set(EVAL)

    # Check if (ETAG, EVAL) is already in [DOFF .. DOFF + DLEN)
    f.i32_const(0).local_set(FOUND)
    f.i32_const(0).local_set(J)
    f.block().loop()
    f.local_get(J).local_get(DLEN).i32_ge_s().br_if(1)
    f.i32_const(ARR_ETAG_BASE).local_get(DOFF).local_get(J).i32_add().i32_add().i32_load8_u()
    f.i32_const(ARR_EVAL_BASE).local_get(DOFF).local_get(J).i32_add().i32_const(3).i32_shl().i32_add().f64_load()
    f.local_get(ETAG).local_get(EVAL).call(FN_LEAF_STRICT_EQ).if_()
    f.i32_const(1).local_set(FOUND)
    f.br(2)
    f.end()
    f.local_get(J).i32_const(1).i32_add().local_set(J)
    f.br(0)
    f.end().end()

    # Append if not already present
    f.local_get(FOUND).i32_eqz().if_()
    f.i32_const(ARR_ETAG_BASE).local_get(DOFF).local_get(DLEN).i32_add().i32_add().local_get(ETAG).i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(DOFF).local_get(DLEN).i32_add().i32_const(3).i32_shl().i32_add().local_get(EVAL).f64_store()
    f.local_get(DLEN).i32_const(1).i32_add().local_set(DLEN)
    f.end()

    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    # Finalize destination TAG_ARR metadata
    f.i32_const(ARR_LEN_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(DLEN).i32_store()
    f.i32_const(ARR_OFF_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(DOFF).i32_store()
    f.i32_const(ST_ARR_COUNT).local_get(NID).i32_const(1).i32_add().i32_store()
    f.i32_const(ST_ARR_ELEM_N).local_get(DOFF).local_get(DLEN).i32_add().i32_store()

    f.local_get(NID)
    return f

# --- merged from stdlib_set_mut.py ---
def build_stdlib_set_delete() -> WasmFunc:
    """stdlib_set_delete(set_arr_id: i32, val_tag: i32, val_f64: f64) -> i32.

    Scans set_arr_id for an element equal to (val_tag, val_f64) via
    FN_LEAF_STRICT_EQ. If found at index i, shifts elements i+1..len-1
    left by 1, decrements ARR_LEN_BASE[set_arr_id], and returns 1 (true).
    Otherwise returns 0 (false).
    """
    # params: 0=set_arr_id, 1=val_tag, 2=val_f64
    # i32 locals: 3=len, 4=off, 5=i, 6=j
    f = WasmFunc([I32, I32, F64], [I32], [(4, I32)])
    SET_ID, VAL_TAG, VAL_F64, LEN, OFF, I, J = range(7)

    # Load length and element offset of set_arr_id
    f.i32_const(ARR_LEN_BASE).local_get(SET_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)
    f.i32_const(ARR_OFF_BASE).local_get(SET_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(OFF)

    # Scan i = 0 .. LEN - 1
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(LEN).i32_ge_s().br_if(1)

    # Compare elem[i] with (VAL_TAG, VAL_F64)
    f.i32_const(ARR_ETAG_BASE).local_get(OFF).local_get(I).i32_add().i32_add().i32_load8_u()
    f.i32_const(ARR_EVAL_BASE).local_get(OFF).local_get(I).i32_add().i32_const(3).i32_shl().i32_add().f64_load()
    f.local_get(VAL_TAG).local_get(VAL_F64).call(FN_LEAF_STRICT_EQ).if_()

    # Found at index I: shift elements I+1..LEN-1 left by 1
    f.local_get(I).local_set(J)
    f.block().loop()
    f.local_get(J).i32_const(1).i32_add().local_get(LEN).i32_ge_s().br_if(1)

    # ARR_ETAG_BASE[OFF + J] = ARR_ETAG_BASE[OFF + J + 1]
    f.i32_const(ARR_ETAG_BASE).local_get(OFF).local_get(J).i32_add().i32_add()
    f.i32_const(ARR_ETAG_BASE).local_get(OFF).local_get(J).i32_add().i32_const(1).i32_add().i32_add().i32_load8_u()
    f.i32_store8()

    # ARR_EVAL_BASE[OFF + J] = ARR_EVAL_BASE[OFF + J + 1]
    f.i32_const(ARR_EVAL_BASE).local_get(OFF).local_get(J).i32_add().i32_const(3).i32_shl().i32_add()
    f.i32_const(ARR_EVAL_BASE).local_get(OFF).local_get(J).i32_add().i32_const(1).i32_add().i32_const(3).i32_shl().i32_add().f64_load()
    f.f64_store()

    f.local_get(J).i32_const(1).i32_add().local_set(J)
    f.br(0)
    f.end().end()

    # Decrement ARR_LEN_BASE[set_arr_id]
    f.i32_const(ARR_LEN_BASE).local_get(SET_ID).i32_const(2).i32_shl().i32_add()
    f.local_get(LEN).i32_const(1).i32_sub()
    f.i32_store()

    f.i32_const(1).ret()
    f.end()

    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    # Not found
    f.i32_const(0)
    return f


def build_stdlib_set_clear() -> WasmFunc:
    """stdlib_set_clear(set_arr_id: i32) -> i32.

    Sets ARR_LEN_BASE[set_arr_id] = 0 and returns 0.
    """
    f = WasmFunc([I32], [I32], [])
    SET_ID = 0

    f.i32_const(ARR_LEN_BASE).local_get(SET_ID).i32_const(2).i32_shl().i32_add()
    f.i32_const(0)
    f.i32_store()

    f.i32_const(0)
    return f

# --- merged from stdlib_map_ops.py ---
def build_stdlib_map_has() -> WasmFunc:
    """Map.prototype.has(key): (obj_id: i32, key_str_id: i32) -> i32 (1 if present, else 0)."""
    # params: 0=obj_id, 1=key_str_id
    f = WasmFunc([I32, I32], [I32], [])
    OBJ_ID, KEY_STR_ID = 0, 1

    # FN_LEAF_PROTO_LOOKUP(obj_id, FN_INTERN_IDENT(STR_DATA_BASE + STR_OFF_BASE[key_str_id], STR_LEN_BASE[key_str_id]))
    f.local_get(OBJ_ID)
    f.i32_const(STR_DATA_BASE)
    f.i32_const(STR_OFF_BASE).local_get(KEY_STR_ID).i32_const(2).i32_shl().i32_add().i32_load().i32_add()
    f.i32_const(STR_LEN_BASE).local_get(KEY_STR_ID).i32_const(2).i32_shl().i32_add().i32_load()
    f.call(FN_INTERN_IDENT)
    f.call(FN_LEAF_PROTO_LOOKUP)
    f.i32_const(0).i32_ge_s()
    return f


def build_stdlib_map_clear() -> WasmFunc:
    """Map.prototype.clear(): (obj_id: i32) -> i32 (sets OBJ_LEN_BASE[obj_id] = 0, returns 0)."""
    # params: 0=obj_id
    f = WasmFunc([I32], [I32], [])
    OBJ_ID = 0

    f.i32_const(OBJ_LEN_BASE).local_get(OBJ_ID).i32_const(2).i32_shl().i32_add()
    f.i32_const(0).i32_store()
    f.i32_const(0)
    return f

# --- merged from stdlib_map_kv.py ---
def build_stdlib_map_set() -> WasmFunc:
    """Map.prototype.set: (obj_id: i32, key_str_id: i32, vtag: i32, vval: f64) -> i32.

    Sets own property key_str_id = (vtag, vval) on obj_id via FN_STDLIB_REFLECT_SET
    and returns obj_id for chaining.

    Note:
      - Map.prototype.get(k) reuses FN_STDLIB_REFLECT_GET directly:
        (obj_id: i32, key_str_id: i32) -> i32 (writes RES_TAG/RES_VAL, returns 0).
      - Map.prototype.delete(k) reuses FN_STDLIB_REFLECT_DEL directly:
        (obj_id: i32, key_str_id: i32) -> i32 (returns 1 if allowed/deleted else 0).
    """
    # params: 0=obj_id, 1=key_str_id, 2=vtag, 3=vval
    f = WasmFunc([I32, I32, I32, F64], [I32], [])
    OBJ, KSID, VTAG, VVAL = range(4)

    f.local_get(OBJ).local_get(KSID).local_get(VTAG).local_get(VVAL)
    f.call(FN_STDLIB_REFLECT_SET).drop()
    f.local_get(OBJ)
    return f
