"""TypedArray.prototype.fill(val) as a DOD Wasm helper.

TypedArrays in zerolang-js-wasm (TAG_F32ARR) use the Page 3 DOD slab:
- F32_OFF_BASE  (u32[32]): byte offset into F32_DATA_BASE
- F32_LEN_BASE  (u32[32]): element count
- TA_KIND_BASE  (u8[32]):  0=Float32Array, 1=Uint8Array, 2=Int32Array, 3=Float64Array
- F32_DATA_BASE:           raw byte slab
"""

from .wasm_emit import WasmFunc, I32, F64
from .layout import *
from .layout import (
    F32_OFF_BASE,
    F32_LEN_BASE,
    TA_KIND_BASE,
    F32_DATA_BASE,
)


def build_stdlib_ta_fill() -> WasmFunc:
    """stdlib_ta_fill(ta_id: i32, val: f64) -> i32 (ta_id).

    Fills all elements 0..len-1 of ta_id with val, handling all 4 TypedArray
    kinds (0=Float32Array, 1=Uint8Array, 2=Int32Array, 3=Float64Array),
    and returns ta_id.
    """
    # params: 0=ta_id (i32), 1=val (f64)
    # i32 locals: 2=len, 3=base, 4=kind, 5=i
    f = WasmFunc([I32, F64], [I32], [(4, I32)])
    TA_ID, VAL, LEN, BASE, KIND, I = range(6)

    # len = F32_LEN_BASE[ta_id]
    f.i32_const(F32_LEN_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)
    # base = F32_DATA_BASE + F32_OFF_BASE[ta_id]
    f.i32_const(F32_OFF_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(F32_DATA_BASE).i32_add().local_set(BASE)
    # kind = TA_KIND_BASE[ta_id]
    f.i32_const(TA_KIND_BASE).local_get(TA_ID).i32_add().i32_load8_u().local_set(KIND)

    # i = 0 .. len - 1
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(LEN).i32_ge_s().br_if(1)

    f.local_get(KIND).i32_eqz().if_()
    # kind 0: Float32Array
    f.local_get(BASE).local_get(I).i32_const(2).i32_shl().i32_add()
    f.local_get(VAL).f32_demote_f64().f32_store()
    f.else_()
    f.local_get(KIND).i32_const(1).i32_eq().if_()
    # kind 1: Uint8Array
    f.local_get(BASE).local_get(I).i32_add()
    f.local_get(VAL).i32_trunc_f64_s().i32_store8()
    f.else_()
    f.local_get(KIND).i32_const(2).i32_eq().if_()
    # kind 2: Int32Array
    f.local_get(BASE).local_get(I).i32_const(2).i32_shl().i32_add()
    f.local_get(VAL).i32_trunc_f64_s().i32_store()
    f.else_()
    # kind 3: Float64Array
    f.local_get(BASE).local_get(I).i32_const(3).i32_shl().i32_add()
    f.local_get(VAL).f64_store()
    f.end().end().end()

    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.local_get(TA_ID)
    return f

# --- merged from stdlib_ta_slice.py ---


def build_stdlib_ta_slice() -> WasmFunc:
    """stdlib_ta_slice(ta_id: i32, start: i32, end: i32) -> i32 (new_ta_id).

    Clamps start/end (supporting negative indices relative to len), allocates a
    new TypedArray of the same kind in the Page 3 DOD slab with 8-byte aligned
    ST_F32_PTR advancement, copies nlen * elem_bytes bytes, and returns new_ta_id.
    """
    # params: 0=ta_id, 1=start, 2=end
    # i32 locals: 3=len, 4=kind, 5=elem_shift, 6=nlen, 7=nbytes,
    #             8=nid, 9=dst_off, 10=src_ptr, 11=dst_ptr, 12=i
    f = WasmFunc([I32, I32, I32], [I32], [(10, I32)])
    (
        TA_ID, START, END,
        LEN, KIND, ELEM_SHIFT, NLEN, NBYTES,
        NID, DST_OFF, SRC_PTR, DST_PTR, I,
    ) = range(13)

    # len = F32_LEN_BASE[ta_id]
    f.i32_const(F32_LEN_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)
    # kind = TA_KIND_BASE[ta_id]
    f.i32_const(TA_KIND_BASE).local_get(TA_ID).i32_add().i32_load8_u().local_set(KIND)

    # Clamp start: if start < 0 -> max(0, len + start); else min(len, start)
    f.local_get(START).i32_const(0).i32_lt_s().if_()
    f.local_get(START).local_get(LEN).i32_add().local_tee(START)
    f.i32_const(0).i32_lt_s().if_()
    f.i32_const(0).local_set(START)
    f.end()
    f.else_()
    f.local_get(START).local_get(LEN).i32_gt_s().if_()
    f.local_get(LEN).local_set(START)
    f.end()
    f.end()

    # Clamp end: if end < 0 -> max(0, len + end); else min(len, end)
    f.local_get(END).i32_const(0).i32_lt_s().if_()
    f.local_get(END).local_get(LEN).i32_add().local_tee(END)
    f.i32_const(0).i32_lt_s().if_()
    f.i32_const(0).local_set(END)
    f.end()
    f.else_()
    f.local_get(END).local_get(LEN).i32_gt_s().if_()
    f.local_get(LEN).local_set(END)
    f.end()
    f.end()

    # nlen = max(0, end - start)
    f.local_get(END).local_get(START).i32_sub().local_tee(NLEN)
    f.i32_const(0).i32_lt_s().if_()
    f.i32_const(0).local_set(NLEN)
    f.end()

    # elem_shift: 0 for kind 1 (Uint8Array, 1B), 3 for kind 3 (Float64Array, 8B),
    #             2 for kinds 0/2 (Float32Array/Int32Array, 4B)
    f.local_get(KIND).i32_const(1).i32_eq().if_()
    f.i32_const(0).local_set(ELEM_SHIFT)
    f.else_()
    f.local_get(KIND).i32_const(3).i32_eq().if_()
    f.i32_const(3).local_set(ELEM_SHIFT)
    f.else_()
    f.i32_const(2).local_set(ELEM_SHIFT)
    f.end().end()

    # nbytes = nlen << elem_shift
    f.local_get(NLEN).local_get(ELEM_SHIFT).i32_shl().local_set(NBYTES)

    # nid = ST_F32_COUNT++
    f.i32_const(ST_F32_COUNT).i32_load().local_set(NID)
    f.i32_const(ST_F32_COUNT).local_get(NID).i32_const(1).i32_add().i32_store()

    # TA_KIND_BASE[nid] = kind
    f.i32_const(TA_KIND_BASE).local_get(NID).i32_add().local_get(KIND).i32_store8()
    # F32_LEN_BASE[nid] = nlen
    f.i32_const(F32_LEN_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(NLEN).i32_store()

    # dst_off = ST_F32_PTR; F32_OFF_BASE[nid] = dst_off
    f.i32_const(ST_F32_PTR).i32_load().local_set(DST_OFF)
    f.i32_const(F32_OFF_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(DST_OFF).i32_store()

    # ST_F32_PTR = dst_off + ((nbytes + 7) & ~7)
    f.i32_const(ST_F32_PTR)
    f.local_get(DST_OFF)
    f.local_get(NBYTES).i32_const(7).i32_add().i32_const(-8).i32_and()
    f.i32_add()
    f.i32_store()

    # src_ptr = F32_DATA_BASE + F32_OFF_BASE[ta_id] + (start << elem_shift)
    f.i32_const(F32_OFF_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(F32_DATA_BASE).i32_add()
    f.local_get(START).local_get(ELEM_SHIFT).i32_shl().i32_add()
    f.local_set(SRC_PTR)

    # dst_ptr = F32_DATA_BASE + dst_off
    f.i32_const(F32_DATA_BASE).local_get(DST_OFF).i32_add().local_set(DST_PTR)

    # Byte copy loop: i = 0 .. nbytes - 1
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(NBYTES).i32_ge_s().br_if(1)
    f.local_get(DST_PTR).local_get(I).i32_add()
    f.local_get(SRC_PTR).local_get(I).i32_add().i32_load8_u()
    f.i32_store8()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.local_get(NID)
    return f

# --- merged from stdlib_ta_ops.py ---


def build_stdlib_ta_reverse() -> WasmFunc:
    """stdlib_ta_reverse(ta_id: i32) -> i32 (ta_id).

    Reverses elements 0..len-1 of ta_id in-place for all 4 TypedArray kinds
    (0=Float32Array, 1=Uint8Array, 2=Int32Array, 3=Float64Array) and returns ta_id.
    """
    # params: 0=ta_id (i32)
    # i32 locals: 1=len, 2=base, 3=kind, 4=lo, 5=hi, 6=p_lo, 7=p_hi, 8=tmp_i
    # f64 locals: 9=tmp_f
    f = WasmFunc([I32], [I32], [(8, I32), (1, F64)])
    TA_ID, LEN, BASE, KIND, LO, HI, P_LO, P_HI, TMP_I, TMP_F = range(10)

    # len = F32_LEN_BASE[ta_id]
    f.i32_const(F32_LEN_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)
    # base = F32_DATA_BASE + F32_OFF_BASE[ta_id]
    f.i32_const(F32_OFF_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(F32_DATA_BASE).i32_add().local_set(BASE)
    # kind = TA_KIND_BASE[ta_id]
    f.i32_const(TA_KIND_BASE).local_get(TA_ID).i32_add().i32_load8_u().local_set(KIND)

    # lo = 0, hi = len - 1
    f.i32_const(0).local_set(LO)
    f.local_get(LEN).i32_const(1).i32_sub().local_set(HI)

    f.block().loop()
    f.local_get(LO).local_get(HI).i32_ge_s().br_if(1)

    f.local_get(KIND).i32_const(1).i32_eq().if_()
    # kind 1: Uint8Array (1 byte)
    f.local_get(BASE).local_get(LO).i32_add().local_set(P_LO)
    f.local_get(BASE).local_get(HI).i32_add().local_set(P_HI)
    f.local_get(P_LO).i32_load8_u().local_set(TMP_I)
    f.local_get(P_LO).local_get(P_HI).i32_load8_u().i32_store8()
    f.local_get(P_HI).local_get(TMP_I).i32_store8()
    f.else_()
    f.local_get(KIND).i32_const(3).i32_eq().if_()
    # kind 3: Float64Array (8 bytes)
    f.local_get(BASE).local_get(LO).i32_const(3).i32_shl().i32_add().local_set(P_LO)
    f.local_get(BASE).local_get(HI).i32_const(3).i32_shl().i32_add().local_set(P_HI)
    f.local_get(P_LO).f64_load().local_set(TMP_F)
    f.local_get(P_LO).local_get(P_HI).f64_load().f64_store()
    f.local_get(P_HI).local_get(TMP_F).f64_store()
    f.else_()
    # kind 0 (Float32Array) or kind 2 (Int32Array): raw 4-byte swap
    f.local_get(BASE).local_get(LO).i32_const(2).i32_shl().i32_add().local_set(P_LO)
    f.local_get(BASE).local_get(HI).i32_const(2).i32_shl().i32_add().local_set(P_HI)
    f.local_get(P_LO).i32_load().local_set(TMP_I)
    f.local_get(P_LO).local_get(P_HI).i32_load().i32_store()
    f.local_get(P_HI).local_get(TMP_I).i32_store()
    f.end().end()

    f.local_get(LO).i32_const(1).i32_add().local_set(LO)
    f.local_get(HI).i32_const(1).i32_sub().local_set(HI)
    f.br(0)
    f.end().end()

    f.local_get(TA_ID)
    return f


def build_stdlib_ta_indexof() -> WasmFunc:
    """stdlib_ta_indexof(ta_id: i32, val: f64) -> i32 (idx or -1).

    Scans elements 0..len-1 of ta_id as f64 (promoting f32/u8/i32 appropriately)
    and returns the first index i where elem == val, or -1 if not found.
    """
    # params: 0=ta_id (i32), 1=val (f64)
    # i32 locals: 2=len, 3=base, 4=kind, 5=i
    # f64 locals: 6=elem
    f = WasmFunc([I32, F64], [I32], [(4, I32), (1, F64)])
    TA_ID, VAL, LEN, BASE, KIND, I, ELEM = range(7)

    # len = F32_LEN_BASE[ta_id]
    f.i32_const(F32_LEN_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)
    # base = F32_DATA_BASE + F32_OFF_BASE[ta_id]
    f.i32_const(F32_OFF_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(F32_DATA_BASE).i32_add().local_set(BASE)
    # kind = TA_KIND_BASE[ta_id]
    f.i32_const(TA_KIND_BASE).local_get(TA_ID).i32_add().i32_load8_u().local_set(KIND)

    # i = 0 .. len - 1
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(LEN).i32_ge_s().br_if(1)

    f.local_get(KIND).i32_eqz().if_()
    # kind 0: Float32Array
    f.local_get(BASE).local_get(I).i32_const(2).i32_shl().i32_add().f32_load().f64_promote_f32().local_set(ELEM)
    f.else_()
    f.local_get(KIND).i32_const(1).i32_eq().if_()
    # kind 1: Uint8Array (0..255 fits in non-negative i32)
    f.local_get(BASE).local_get(I).i32_add().i32_load8_u().f64_convert_i32_s().local_set(ELEM)
    f.else_()
    f.local_get(KIND).i32_const(2).i32_eq().if_()
    # kind 2: Int32Array
    f.local_get(BASE).local_get(I).i32_const(2).i32_shl().i32_add().i32_load().f64_convert_i32_s().local_set(ELEM)
    f.else_()
    # kind 3: Float64Array
    f.local_get(BASE).local_get(I).i32_const(3).i32_shl().i32_add().f64_load().local_set(ELEM)
    f.end().end().end()

    f.local_get(ELEM).local_get(VAL).f64_eq().if_()
    f.local_get(I).ret()
    f.end()

    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.i32_const(-1)
    return f

# --- merged from stdlib_ta_join.py ---


def build_stdlib_ta_join() -> WasmFunc:
    """stdlib_ta_join(ta_id: i32, sep_str_id: i32) -> i32 (str_id).

    Joins elements 0..len-1 of ta_id into a string separated by sep_str_id
    across all 4 TypedArray kinds (0=Float32Array, 1=Uint8Array, 2=Int32Array,
    3=Float64Array), converting each element via FN_LEAF_TO_STRING(TAG_NUM, elem)
    and concatenating with FN_STR_CONCAT.
    """
    # params: 0=ta_id (i32), 1=sep_str_id (i32)
    # i32 locals: 2=len, 3=base, 4=kind, 5=i, 6=acc, 7=part
    # f64 locals: 8=elem
    f = WasmFunc([I32, I32], [I32], [(6, I32), (1, F64)])
    TA_ID, SEP_ID, LEN, BASE, KIND, I, ACC, PART, ELEM = range(9)

    # len = F32_LEN_BASE[ta_id]
    f.i32_const(F32_LEN_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)
    # base = F32_DATA_BASE + F32_OFF_BASE[ta_id]
    f.i32_const(F32_OFF_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(F32_DATA_BASE).i32_add().local_set(BASE)
    # kind = TA_KIND_BASE[ta_id]
    f.i32_const(TA_KIND_BASE).local_get(TA_ID).i32_add().i32_load8_u().local_set(KIND)

    # acc = ""
    f.i32_const(0x2F60).i32_const(0).call(FN_STR_ALLOC).local_set(ACC)

    # i = 0 .. len - 1
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(LEN).i32_ge_s().br_if(1)

    # if i > 0: acc = concat(acc, sep_str_id)
    f.local_get(I).i32_const(0).i32_gt_s().if_()
    f.local_get(ACC).local_get(SEP_ID).call(FN_STR_CONCAT).local_set(ACC)
    f.end()

    # load element i as f64 according to kind
    f.local_get(KIND).i32_eqz().if_()
    # kind 0: Float32Array
    f.local_get(BASE).local_get(I).i32_const(2).i32_shl().i32_add().f32_load().f64_promote_f32().local_set(ELEM)
    f.else_()
    f.local_get(KIND).i32_const(1).i32_eq().if_()
    # kind 1: Uint8Array (0..255 fits in non-negative i32)
    f.local_get(BASE).local_get(I).i32_add().i32_load8_u().f64_convert_i32_s().local_set(ELEM)
    f.else_()
    f.local_get(KIND).i32_const(2).i32_eq().if_()
    # kind 2: Int32Array
    f.local_get(BASE).local_get(I).i32_const(2).i32_shl().i32_add().i32_load().f64_convert_i32_s().local_set(ELEM)
    f.else_()
    # kind 3: Float64Array
    f.local_get(BASE).local_get(I).i32_const(3).i32_shl().i32_add().f64_load().local_set(ELEM)
    f.end().end().end()

    # part = leaf_to_string(TAG_NUM, elem); acc = concat(acc, part)
    f.i32_const(TAG_NUM).local_get(ELEM).call(FN_LEAF_TO_STRING).local_set(PART)
    f.local_get(ACC).local_get(PART).call(FN_STR_CONCAT).local_set(ACC)

    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.local_get(ACC)
    return f

# --- merged from stdlib_ta_set.py ---


def build_stdlib_ta_set() -> WasmFunc:
    """stdlib_ta_set(dst_ta_id: i32, src_tag: i32, src_id: i32, offset: i32) -> i32.

    Copies elements from src (TAG_ARR or TAG_F32ARR) into dst_ta_id starting at
    offset, converting across all 4 TypedArray kinds (0=Float32Array,
    1=Uint8Array, 2=Int32Array, 3=Float64Array). Clamps to destination bounds,
    handles overlapping self-copies safely, and returns 0.
    """
    # params: 0=dst_ta_id, 1=src_tag, 2=src_id, 3=offset (all i32)
    # i32 locals:
    #   4=dst_len, 5=dst_base, 6=dst_kind,
    #   7=src_len, 8=src_base_or_off, 9=src_kind,
    #   10=n, 11=i, 12=step, 13=dst_idx
    # f64 locals:
    #   14=val
    f = WasmFunc([I32, I32, I32, I32], [I32], [(10, I32), (1, F64)])
    (
        DST_ID, SRC_TAG, SRC_ID, OFFSET,
        DST_LEN, DST_BASE, DST_KIND,
        SRC_LEN, SRC_BASE, SRC_KIND,
        N, I, STEP, DST_IDX,
        VAL,
    ) = range(15)

    # Load destination metadata
    # dst_len = F32_LEN_BASE[dst_ta_id]
    f.i32_const(F32_LEN_BASE).local_get(DST_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(DST_LEN)
    # dst_base = F32_DATA_BASE + F32_OFF_BASE[dst_ta_id]
    f.i32_const(F32_OFF_BASE).local_get(DST_ID).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(F32_DATA_BASE).i32_add().local_set(DST_BASE)
    # dst_kind = TA_KIND_BASE[dst_ta_id]
    f.i32_const(TA_KIND_BASE).local_get(DST_ID).i32_add().i32_load8_u().local_set(DST_KIND)

    # Early exit if offset < 0 or offset >= dst_len
    f.local_get(OFFSET).i32_const(0).i32_lt_s().if_()
    f.i32_const(0).ret()
    f.end()
    f.local_get(OFFSET).local_get(DST_LEN).i32_ge_s().if_()
    f.i32_const(0).ret()
    f.end()

    # Load source metadata based on src_tag
    f.local_get(SRC_TAG).i32_const(TAG_ARR).i32_eq().if_()
    # TAG_ARR: src_len = ARR_LEN_BASE[src_id], src_base = ARR_OFF_BASE[src_id] (elem index)
    f.i32_const(ARR_LEN_BASE).local_get(SRC_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(SRC_LEN)
    f.i32_const(ARR_OFF_BASE).local_get(SRC_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(SRC_BASE)
    f.else_()
    f.local_get(SRC_TAG).i32_const(TAG_F32ARR).i32_eq().if_()
    # TAG_F32ARR: src_len = F32_LEN_BASE[src_id], src_base = F32_DATA_BASE + F32_OFF_BASE[src_id], src_kind = TA_KIND_BASE[src_id]
    f.i32_const(F32_LEN_BASE).local_get(SRC_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(SRC_LEN)
    f.i32_const(F32_OFF_BASE).local_get(SRC_ID).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(F32_DATA_BASE).i32_add().local_set(SRC_BASE)
    f.i32_const(TA_KIND_BASE).local_get(SRC_ID).i32_add().i32_load8_u().local_set(SRC_KIND)
    f.else_()
    # Unsupported source tag
    f.i32_const(0).ret()
    f.end().end()

    # Clamp copy count n = min(src_len, dst_len - offset)
    f.local_get(DST_LEN).local_get(OFFSET).i32_sub().local_set(N)
    f.local_get(SRC_LEN).local_get(N).i32_lt_s().if_()
    f.local_get(SRC_LEN).local_set(N)
    f.end()

    f.local_get(N).i32_const(0).i32_le_s().if_()
    f.i32_const(0).ret()
    f.end()

    # Default forward iteration: i = 0, step = 1
    f.i32_const(0).local_set(I)
    f.i32_const(1).local_set(STEP)

    # If overlapping self-copy (TAG_F32ARR, same base, offset > 0), iterate backward
    f.local_get(SRC_TAG).i32_const(TAG_F32ARR).i32_eq().if_()
    f.local_get(SRC_BASE).local_get(DST_BASE).i32_eq().if_()
    f.local_get(OFFSET).i32_const(0).i32_gt_s().if_()
    f.local_get(N).i32_const(1).i32_sub().local_set(I)
    f.i32_const(-1).local_set(STEP)
    f.end().end().end()

    # Copy loop
    f.block().loop()
    f.local_get(I).i32_const(0).i32_lt_s().br_if(1)
    f.local_get(I).local_get(N).i32_ge_s().br_if(1)

    # 1. Read val: f64 from source[i]
    f.local_get(SRC_TAG).i32_const(TAG_ARR).i32_eq().if_()
    # TAG_ARR: ARR_EVAL_BASE + ((src_base + i) << 3)
    f.i32_const(ARR_EVAL_BASE)
    f.local_get(SRC_BASE).local_get(I).i32_add().i32_const(3).i32_shl().i32_add()
    f.f64_load().local_set(VAL)
    f.else_()
    # TAG_F32ARR: dispatch on src_kind
    f.local_get(SRC_KIND).i32_eqz().if_()
    # kind 0: Float32Array
    f.local_get(SRC_BASE).local_get(I).i32_const(2).i32_shl().i32_add().f32_load().f64_promote_f32().local_set(VAL)
    f.else_()
    f.local_get(SRC_KIND).i32_const(1).i32_eq().if_()
    # kind 1: Uint8Array
    f.local_get(SRC_BASE).local_get(I).i32_add().i32_load8_u().f64_convert_i32_s().local_set(VAL)
    f.else_()
    f.local_get(SRC_KIND).i32_const(2).i32_eq().if_()
    # kind 2: Int32Array
    f.local_get(SRC_BASE).local_get(I).i32_const(2).i32_shl().i32_add().i32_load().f64_convert_i32_s().local_set(VAL)
    f.else_()
    # kind 3: Float64Array
    f.local_get(SRC_BASE).local_get(I).i32_const(3).i32_shl().i32_add().f64_load().local_set(VAL)
    f.end().end().end()
    f.end()

    # 2. Write val: f64 to dst[offset + i]
    f.local_get(OFFSET).local_get(I).i32_add().local_set(DST_IDX)

    f.local_get(DST_KIND).i32_eqz().if_()
    # kind 0: Float32Array
    f.local_get(DST_BASE).local_get(DST_IDX).i32_const(2).i32_shl().i32_add()
    f.local_get(VAL).f32_demote_f64().f32_store()
    f.else_()
    f.local_get(DST_KIND).i32_const(1).i32_eq().if_()
    # kind 1: Uint8Array
    f.local_get(DST_BASE).local_get(DST_IDX).i32_add()
    f.local_get(VAL).i32_trunc_f64_s().i32_store8()
    f.else_()
    f.local_get(DST_KIND).i32_const(2).i32_eq().if_()
    # kind 2: Int32Array
    f.local_get(DST_BASE).local_get(DST_IDX).i32_const(2).i32_shl().i32_add()
    f.local_get(VAL).i32_trunc_f64_s().i32_store()
    f.else_()
    # kind 3: Float64Array
    f.local_get(DST_BASE).local_get(DST_IDX).i32_const(3).i32_shl().i32_add()
    f.local_get(VAL).f64_store()
    f.end().end().end()

    # i += step
    f.local_get(I).local_get(STEP).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.i32_const(0)
    return f

# --- merged from stdlib_ta_search.py ---


def build_stdlib_ta_last_indexof() -> WasmFunc:
    """stdlib_ta_last_indexof(ta_id: i32, val: f64) -> i32 (idx or -1).

    Scans elements len-1..0 of ta_id as f64 (promoting f32/u8/i32 appropriately)
    and returns the last index i where elem == val, or -1 if not found.
    """
    # params: 0=ta_id (i32), 1=val (f64)
    # i32 locals: 2=len, 3=base, 4=kind, 5=i
    # f64 locals: 6=elem
    f = WasmFunc([I32, F64], [I32], [(4, I32), (1, F64)])
    TA_ID, VAL, LEN, BASE, KIND, I, ELEM = range(7)

    # len = F32_LEN_BASE[ta_id]
    f.i32_const(F32_LEN_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)
    # base = F32_DATA_BASE + F32_OFF_BASE[ta_id]
    f.i32_const(F32_OFF_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(F32_DATA_BASE).i32_add().local_set(BASE)
    # kind = TA_KIND_BASE[ta_id]
    f.i32_const(TA_KIND_BASE).local_get(TA_ID).i32_add().i32_load8_u().local_set(KIND)

    # i = len - 1 .. 0
    f.local_get(LEN).i32_const(1).i32_sub().local_set(I)
    f.block().loop()
    f.local_get(I).i32_const(0).i32_lt_s().br_if(1)

    f.local_get(KIND).i32_eqz().if_()
    # kind 0: Float32Array
    f.local_get(BASE).local_get(I).i32_const(2).i32_shl().i32_add().f32_load().f64_promote_f32().local_set(ELEM)
    f.else_()
    f.local_get(KIND).i32_const(1).i32_eq().if_()
    # kind 1: Uint8Array (0..255 fits in non-negative i32)
    f.local_get(BASE).local_get(I).i32_add().i32_load8_u().f64_convert_i32_s().local_set(ELEM)
    f.else_()
    f.local_get(KIND).i32_const(2).i32_eq().if_()
    # kind 2: Int32Array
    f.local_get(BASE).local_get(I).i32_const(2).i32_shl().i32_add().i32_load().f64_convert_i32_s().local_set(ELEM)
    f.else_()
    # kind 3: Float64Array
    f.local_get(BASE).local_get(I).i32_const(3).i32_shl().i32_add().f64_load().local_set(ELEM)
    f.end().end().end()

    f.local_get(ELEM).local_get(VAL).f64_eq().if_()
    f.local_get(I).ret()
    f.end()

    f.local_get(I).i32_const(1).i32_sub().local_set(I)
    f.br(0)
    f.end().end()

    f.i32_const(-1)
    return f


def build_stdlib_ta_at() -> WasmFunc:
    """stdlib_ta_at(ta_id: i32, idx: i32) -> f64 (element or NaN).

    Supports negative indices (idx < 0 -> idx + len). Returns the element at
    idx promoted to f64 across all 4 TypedArray kinds, or NaN if out of bounds.
    """
    # params: 0=ta_id (i32), 1=idx (i32)
    # i32 locals: 2=len, 3=base, 4=kind
    f = WasmFunc([I32, I32], [F64], [(3, I32)])
    TA_ID, IDX, LEN, BASE, KIND = range(5)

    # len = F32_LEN_BASE[ta_id]
    f.i32_const(F32_LEN_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)

    # if idx < 0: idx += len
    f.local_get(IDX).i32_const(0).i32_lt_s().if_()
    f.local_get(IDX).local_get(LEN).i32_add().local_set(IDX)
    f.end()

    # if idx < 0 or idx >= len: return NaN
    f.local_get(IDX).i32_const(0).i32_lt_s()
    f.local_get(IDX).local_get(LEN).i32_ge_s()
    f.i32_or().if_()
    f.f64_const(float("nan")).ret()
    f.end()

    # base = F32_DATA_BASE + F32_OFF_BASE[ta_id]
    f.i32_const(F32_OFF_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(F32_DATA_BASE).i32_add().local_set(BASE)
    # kind = TA_KIND_BASE[ta_id]
    f.i32_const(TA_KIND_BASE).local_get(TA_ID).i32_add().i32_load8_u().local_set(KIND)

    # kind 0: Float32Array
    f.local_get(KIND).i32_eqz().if_()
    f.local_get(BASE).local_get(IDX).i32_const(2).i32_shl().i32_add().f32_load().f64_promote_f32().ret()
    f.end()

    # kind 1: Uint8Array
    f.local_get(KIND).i32_const(1).i32_eq().if_()
    f.local_get(BASE).local_get(IDX).i32_add().i32_load8_u().f64_convert_i32_s().ret()
    f.end()

    # kind 2: Int32Array
    f.local_get(KIND).i32_const(2).i32_eq().if_()
    f.local_get(BASE).local_get(IDX).i32_const(2).i32_shl().i32_add().i32_load().f64_convert_i32_s().ret()
    f.end()

    # kind 3: Float64Array
    f.local_get(BASE).local_get(IDX).i32_const(3).i32_shl().i32_add().f64_load()
    return f

# --- merged from stdlib_ta_bytelength.py ---


def build_stdlib_ta_byte_len() -> WasmFunc:
    """stdlib_ta_byte_len(ta_id: i32) -> i32 (byteLength).

    Returns F32_LEN_BASE[ta_id] << elem_shift, where elem_shift is:
    - 0 for kind 1 (Uint8Array, 1 byte/elem)
    - 3 for kind 3 (Float64Array, 8 bytes/elem)
    - 2 for kinds 0/2 (Float32Array/Int32Array, 4 bytes/elem)
    """
    # params: 0=ta_id
    # i32 locals: 1=kind, 2=elem_shift
    f = WasmFunc([I32], [I32], [(2, I32)])
    TA_ID, KIND, ELEM_SHIFT = range(3)

    # kind = TA_KIND_BASE[ta_id]
    f.i32_const(TA_KIND_BASE).local_get(TA_ID).i32_add().i32_load8_u().local_set(KIND)

    # elem_shift: 0 for kind 1 (Uint8Array, 1B), 3 for kind 3 (Float64Array, 8B),
    #             2 for kinds 0/2 (Float32Array/Int32Array, 4B)
    f.local_get(KIND).i32_const(1).i32_eq().if_()
    f.i32_const(0).local_set(ELEM_SHIFT)
    f.else_()
    f.local_get(KIND).i32_const(3).i32_eq().if_()
    f.i32_const(3).local_set(ELEM_SHIFT)
    f.else_()
    f.i32_const(2).local_set(ELEM_SHIFT)
    f.end().end()

    # return F32_LEN_BASE[ta_id] << elem_shift
    f.i32_const(F32_LEN_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load()
    f.local_get(ELEM_SHIFT).i32_shl()
    return f

# --- merged from stdlib_ta_sort.py ---


def build_stdlib_ta_sort() -> WasmFunc:
    """stdlib_ta_sort(ta_id: i32) -> i32 (ta_id).

    Sorts elements 0..len-1 of ta_id in-place in ascending numeric order
    (stable insertion sort, NaN sorted last for float kinds) across all 4
    TypedArray kinds (0=Float32Array, 1=Uint8Array, 2=Int32Array,
    3=Float64Array) and returns ta_id.
    """
    # params: 0=ta_id (i32)
    # i32 locals: 1=len, 2=base, 3=kind, 4=i, 5=j, 6=key_i, 7=cur_i
    # f64 locals: 8=key_f, 9=cur_f
    f = WasmFunc([I32], [I32], [(7, I32), (2, F64)])
    TA_ID, LEN, BASE, KIND, I, J, KEY_I, CUR_I, KEY_F, CUR_F = range(10)

    # len = F32_LEN_BASE[ta_id]
    f.i32_const(F32_LEN_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)
    # if len <= 1: return ta_id
    f.local_get(LEN).i32_const(1).i32_le_s().if_()
    f.local_get(TA_ID).ret()
    f.end()

    # base = F32_DATA_BASE + F32_OFF_BASE[ta_id]
    f.i32_const(F32_OFF_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(F32_DATA_BASE).i32_add().local_set(BASE)
    # kind = TA_KIND_BASE[ta_id]
    f.i32_const(TA_KIND_BASE).local_get(TA_ID).i32_add().i32_load8_u().local_set(KIND)

    def emit_float_should_shift() -> None:
        # (cur_f > key_f) | ((cur_f != cur_f) & (key_f == key_f))
        f.local_get(CUR_F).local_get(KEY_F).f64_gt()
        f.local_get(CUR_F).local_get(CUR_F).f64_ne()
        f.local_get(KEY_F).local_get(KEY_F).f64_eq()
        f.i32_and()
        f.i32_or()

    f.local_get(KIND).i32_eqz().if_()
    # ------------------------------------------------------------------
    # kind 0: Float32Array (4 bytes, promoted to f64 for comparison)
    # ------------------------------------------------------------------
    f.i32_const(1).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(LEN).i32_ge_s().br_if(1)

    f.local_get(BASE).local_get(I).i32_const(2).i32_shl().i32_add().f32_load().f64_promote_f32().local_set(KEY_F)
    f.local_get(I).i32_const(1).i32_sub().local_set(J)

    f.block().loop()
    f.local_get(J).i32_const(0).i32_lt_s().br_if(1)
    f.local_get(BASE).local_get(J).i32_const(2).i32_shl().i32_add().f32_load().f64_promote_f32().local_set(CUR_F)
    emit_float_should_shift()
    f.i32_eqz().br_if(1)
    f.local_get(BASE).local_get(J).i32_const(1).i32_add().i32_const(2).i32_shl().i32_add()
    f.local_get(CUR_F).f32_demote_f64().f32_store()
    f.local_get(J).i32_const(1).i32_sub().local_set(J)
    f.br(0)
    f.end().end()

    f.local_get(BASE).local_get(J).i32_const(1).i32_add().i32_const(2).i32_shl().i32_add()
    f.local_get(KEY_F).f32_demote_f64().f32_store()

    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.else_()
    f.local_get(KIND).i32_const(1).i32_eq().if_()
    # ------------------------------------------------------------------
    # kind 1: Uint8Array (1 byte, 0..255)
    # ------------------------------------------------------------------
    f.i32_const(1).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(LEN).i32_ge_s().br_if(1)

    f.local_get(BASE).local_get(I).i32_add().i32_load8_u().local_set(KEY_I)
    f.local_get(I).i32_const(1).i32_sub().local_set(J)

    f.block().loop()
    f.local_get(J).i32_const(0).i32_lt_s().br_if(1)
    f.local_get(BASE).local_get(J).i32_add().i32_load8_u().local_set(CUR_I)
    f.local_get(CUR_I).local_get(KEY_I).i32_le_s().br_if(1)
    f.local_get(BASE).local_get(J).i32_const(1).i32_add().i32_add()
    f.local_get(CUR_I).i32_store8()
    f.local_get(J).i32_const(1).i32_sub().local_set(J)
    f.br(0)
    f.end().end()

    f.local_get(BASE).local_get(J).i32_const(1).i32_add().i32_add()
    f.local_get(KEY_I).i32_store8()

    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.else_()
    f.local_get(KIND).i32_const(2).i32_eq().if_()
    # ------------------------------------------------------------------
    # kind 2: Int32Array (4 bytes, signed i32)
    # ------------------------------------------------------------------
    f.i32_const(1).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(LEN).i32_ge_s().br_if(1)

    f.local_get(BASE).local_get(I).i32_const(2).i32_shl().i32_add().i32_load().local_set(KEY_I)
    f.local_get(I).i32_const(1).i32_sub().local_set(J)

    f.block().loop()
    f.local_get(J).i32_const(0).i32_lt_s().br_if(1)
    f.local_get(BASE).local_get(J).i32_const(2).i32_shl().i32_add().i32_load().local_set(CUR_I)
    f.local_get(CUR_I).local_get(KEY_I).i32_le_s().br_if(1)
    f.local_get(BASE).local_get(J).i32_const(1).i32_add().i32_const(2).i32_shl().i32_add()
    f.local_get(CUR_I).i32_store()
    f.local_get(J).i32_const(1).i32_sub().local_set(J)
    f.br(0)
    f.end().end()

    f.local_get(BASE).local_get(J).i32_const(1).i32_add().i32_const(2).i32_shl().i32_add()
    f.local_get(KEY_I).i32_store()

    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.else_()
    # ------------------------------------------------------------------
    # kind 3: Float64Array (8 bytes, f64)
    # ------------------------------------------------------------------
    f.i32_const(1).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(LEN).i32_ge_s().br_if(1)

    f.local_get(BASE).local_get(I).i32_const(3).i32_shl().i32_add().f64_load().local_set(KEY_F)
    f.local_get(I).i32_const(1).i32_sub().local_set(J)

    f.block().loop()
    f.local_get(J).i32_const(0).i32_lt_s().br_if(1)
    f.local_get(BASE).local_get(J).i32_const(3).i32_shl().i32_add().f64_load().local_set(CUR_F)
    emit_float_should_shift()
    f.i32_eqz().br_if(1)
    f.local_get(BASE).local_get(J).i32_const(1).i32_add().i32_const(3).i32_shl().i32_add()
    f.local_get(CUR_F).f64_store()
    f.local_get(J).i32_const(1).i32_sub().local_set(J)
    f.br(0)
    f.end().end()

    f.local_get(BASE).local_get(J).i32_const(1).i32_add().i32_const(3).i32_shl().i32_add()
    f.local_get(KEY_F).f64_store()

    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.end().end().end()

    f.local_get(TA_ID)
    return f

# --- merged from stdlib_ta_copywithin.py ---


def _emit_clamp_index(f: WasmFunc, idx_local: int, len_local: int) -> None:
    """Clamp idx_local in-place: negative -> max(0, len + idx), else min(len, idx)."""
    f.local_get(idx_local).i32_const(0).i32_lt_s().if_()
    f.local_get(idx_local).local_get(len_local).i32_add().local_tee(idx_local)
    f.i32_const(0).i32_lt_s().if_()
    f.i32_const(0).local_set(idx_local)
    f.end()
    f.else_()
    f.local_get(idx_local).local_get(len_local).i32_gt_s().if_()
    f.local_get(len_local).local_set(idx_local)
    f.end()
    f.end()


def build_stdlib_ta_copy_within() -> WasmFunc:
    """stdlib_ta_copy_within(ta_id: i32, target: i32, start: i32, end: i32) -> i32 (ta_id).

    Clamps target/start/end (supporting negative indices relative to len),
    computes count = min(end - start, len - target), and performs an in-place
    byte copy across all 4 TypedArray kinds (forward when target < start,
    backward when target > start to handle overlapping regions). Returns ta_id.
    """
    # params: 0=ta_id, 1=target, 2=start, 3=end
    # i32 locals: 4=len, 5=kind, 6=elem_shift, 7=count, 8=rem,
    #             9=nbytes, 10=base_ptr, 11=src_ptr, 12=dst_ptr, 13=i
    f = WasmFunc([I32, I32, I32, I32], [I32], [(10, I32)])
    (
        TA_ID, TARGET, START, END,
        LEN, KIND, ELEM_SHIFT, COUNT, REM,
        NBYTES, BASE_PTR, SRC_PTR, DST_PTR, I,
    ) = range(14)

    # len = F32_LEN_BASE[ta_id]
    f.i32_const(F32_LEN_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)
    # kind = TA_KIND_BASE[ta_id]
    f.i32_const(TA_KIND_BASE).local_get(TA_ID).i32_add().i32_load8_u().local_set(KIND)

    # Clamp target, start, end to [0, len]
    _emit_clamp_index(f, TARGET, LEN)
    _emit_clamp_index(f, START, LEN)
    _emit_clamp_index(f, END, LEN)

    # count = min(end - start, len - target)
    f.local_get(END).local_get(START).i32_sub().local_set(COUNT)
    f.local_get(LEN).local_get(TARGET).i32_sub().local_set(REM)
    f.local_get(REM).local_get(COUNT).i32_lt_s().if_()
    f.local_get(REM).local_set(COUNT)
    f.end()

    # Only copy when count > 0 and target != start
    f.local_get(COUNT).i32_const(0).i32_gt_s()
    f.local_get(TARGET).local_get(START).i32_ne()
    f.i32_and().if_()

    # elem_shift: 0 for kind 1 (Uint8Array, 1B), 3 for kind 3 (Float64Array, 8B),
    #             2 for kinds 0/2 (Float32Array/Int32Array, 4B)
    f.local_get(KIND).i32_const(1).i32_eq().if_()
    f.i32_const(0).local_set(ELEM_SHIFT)
    f.else_()
    f.local_get(KIND).i32_const(3).i32_eq().if_()
    f.i32_const(3).local_set(ELEM_SHIFT)
    f.else_()
    f.i32_const(2).local_set(ELEM_SHIFT)
    f.end().end()

    # nbytes = count << elem_shift
    f.local_get(COUNT).local_get(ELEM_SHIFT).i32_shl().local_set(NBYTES)

    # base_ptr = F32_DATA_BASE + F32_OFF_BASE[ta_id]
    f.i32_const(F32_OFF_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(F32_DATA_BASE).i32_add().local_set(BASE_PTR)

    # src_ptr = base_ptr + (start << elem_shift)
    f.local_get(BASE_PTR)
    f.local_get(START).local_get(ELEM_SHIFT).i32_shl().i32_add()
    f.local_set(SRC_PTR)

    # dst_ptr = base_ptr + (target << elem_shift)
    f.local_get(BASE_PTR)
    f.local_get(TARGET).local_get(ELEM_SHIFT).i32_shl().i32_add()
    f.local_set(DST_PTR)

    # Overlap-safe byte copy: backward if target > start, forward if target < start
    f.local_get(TARGET).local_get(START).i32_gt_s().if_()

    # Backward copy: i = nbytes - 1 down to 0
    f.local_get(NBYTES).i32_const(1).i32_sub().local_set(I)
    f.block().loop()
    f.local_get(I).i32_const(0).i32_lt_s().br_if(1)
    f.local_get(DST_PTR).local_get(I).i32_add()
    f.local_get(SRC_PTR).local_get(I).i32_add().i32_load8_u()
    f.i32_store8()
    f.local_get(I).i32_const(1).i32_sub().local_set(I)
    f.br(0)
    f.end().end()

    f.else_()

    # Forward copy: i = 0 up to nbytes - 1
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(NBYTES).i32_ge_s().br_if(1)
    f.local_get(DST_PTR).local_get(I).i32_add()
    f.local_get(SRC_PTR).local_get(I).i32_add().i32_load8_u()
    f.i32_store8()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.end()  # end target > start
    f.end()  # end count > 0 && target != start

    f.local_get(TA_ID)
    return f

# --- merged from stdlib_ta_includes.py ---


def build_stdlib_ta_includes() -> WasmFunc:
    """stdlib_ta_includes(ta_id: i32, val: f64) -> i32 (0 or 1).

    Scans elements 0..len-1 of ta_id as f64 (promoting f32/u8/i32 appropriately)
    using SameValueZero semantics (-0 === +0, NaN matches NaN in Float32Array
    and Float64Array) and returns 1 if found, 0 otherwise.
    """
    # params: 0=ta_id (i32), 1=val (f64)
    # i32 locals: 2=len, 3=base, 4=kind, 5=i, 6=val_nan
    # f64 locals: 7=elem
    f = WasmFunc([I32, F64], [I32], [(5, I32), (1, F64)])
    TA_ID, VAL, LEN, BASE, KIND, I, VAL_NAN, ELEM = range(8)

    # len = F32_LEN_BASE[ta_id]
    f.i32_const(F32_LEN_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)
    # base = F32_DATA_BASE + F32_OFF_BASE[ta_id]
    f.i32_const(F32_OFF_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(F32_DATA_BASE).i32_add().local_set(BASE)
    # kind = TA_KIND_BASE[ta_id]
    f.i32_const(TA_KIND_BASE).local_get(TA_ID).i32_add().i32_load8_u().local_set(KIND)

    # val_nan = (val != val)
    f.local_get(VAL).local_get(VAL).f64_ne().local_set(VAL_NAN)

    # i = 0 .. len - 1
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(LEN).i32_ge_s().br_if(1)

    f.local_get(KIND).i32_eqz().if_()
    # kind 0: Float32Array
    f.local_get(BASE).local_get(I).i32_const(2).i32_shl().i32_add().f32_load().f64_promote_f32().local_set(ELEM)
    f.else_()
    f.local_get(KIND).i32_const(1).i32_eq().if_()
    # kind 1: Uint8Array (0..255 fits in non-negative i32)
    f.local_get(BASE).local_get(I).i32_add().i32_load8_u().f64_convert_i32_s().local_set(ELEM)
    f.else_()
    f.local_get(KIND).i32_const(2).i32_eq().if_()
    # kind 2: Int32Array
    f.local_get(BASE).local_get(I).i32_const(2).i32_shl().i32_add().i32_load().f64_convert_i32_s().local_set(ELEM)
    f.else_()
    # kind 3: Float64Array
    f.local_get(BASE).local_get(I).i32_const(3).i32_shl().i32_add().f64_load().local_set(ELEM)
    f.end().end().end()

    # SameValueZero: if val is NaN, match when elem is NaN; else elem == val
    f.local_get(VAL_NAN).if_()
    f.local_get(ELEM).local_get(ELEM).f64_ne().if_()
    f.i32_const(1).ret()
    f.end()
    f.else_()
    f.local_get(ELEM).local_get(VAL).f64_eq().if_()
    f.i32_const(1).ret()
    f.end()
    f.end()

    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.i32_const(0)
    return f

# --- merged from stdlib_ta_es2023.py ---


def build_stdlib_ta_to_reversed() -> WasmFunc:
    """stdlib_ta_to_reversed(ta_id: i32) -> i32 (new_ta_id).

    Clones ta_id via FN_STDLIB_TA_SLICE(ta_id, 0, F32_LEN_BASE[ta_id]),
    reverses the clone in-place via FN_STDLIB_TA_REVERSE(nid), and returns nid.
    """
    # params: 0=ta_id (i32)
    f = WasmFunc([I32], [I32], [])
    TA_ID = 0

    f.local_get(TA_ID)
    f.i32_const(0)
    f.i32_const(F32_LEN_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load()
    f.call(FN_STDLIB_TA_SLICE)
    f.call(FN_STDLIB_TA_REVERSE)
    return f


def build_stdlib_ta_to_sorted() -> WasmFunc:
    """stdlib_ta_to_sorted(ta_id: i32) -> i32 (new_ta_id).

    Clones ta_id via FN_STDLIB_TA_SLICE(ta_id, 0, F32_LEN_BASE[ta_id]),
    sorts the clone in-place via FN_STDLIB_TA_SORT(nid), and returns nid.
    """
    # params: 0=ta_id (i32)
    f = WasmFunc([I32], [I32], [])
    TA_ID = 0

    f.local_get(TA_ID)
    f.i32_const(0)
    f.i32_const(F32_LEN_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load()
    f.call(FN_STDLIB_TA_SLICE)
    f.call(FN_STDLIB_TA_SORT)
    return f

# --- merged from stdlib_ta_with.py ---


def build_stdlib_ta_with() -> WasmFunc:
    """stdlib_ta_with(ta_id: i32, idx: i32, val: f64) -> i32 (new_ta_id).

    Clones the TypedArray via FN_STDLIB_TA_SLICE(ta_id, 0, len), normalizes a
    negative idx relative to len, writes val at idx across all 4 TypedArray
    kinds (0=f32, 1=u8, 2=i32, 3=f64) if in bounds, and returns new_ta_id.
    """
    # params: 0=ta_id (i32), 1=idx (i32), 2=val (f64)
    # i32 locals: 3=len, 4=kind, 5=nid, 6=base
    f = WasmFunc([I32, I32, F64], [I32], [(4, I32)])
    TA_ID, IDX, VAL, LEN, KIND, NID, BASE = range(7)

    # len = F32_LEN_BASE[ta_id]
    f.i32_const(F32_LEN_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)

    # nid = stdlib_ta_slice(ta_id, 0, len)
    f.local_get(TA_ID).i32_const(0).local_get(LEN).call(FN_STDLIB_TA_SLICE).local_set(NID)

    # Normalize negative idx: if idx < 0 -> idx += len
    f.local_get(IDX).i32_const(0).i32_lt_s().if_()
    f.local_get(IDX).local_get(LEN).i32_add().local_set(IDX)
    f.end()

    # Write val at idx if 0 <= idx < len (unsigned comparison checks both bounds)
    f.local_get(IDX).local_get(LEN).i32_lt_u().if_()

    # kind = TA_KIND_BASE[nid]
    f.i32_const(TA_KIND_BASE).local_get(NID).i32_add().i32_load8_u().local_set(KIND)

    # base = F32_DATA_BASE + F32_OFF_BASE[nid]
    f.i32_const(F32_OFF_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(F32_DATA_BASE).i32_add().local_set(BASE)

    # Dispatch by kind: 0=Float32Array, 1=Uint8Array, 2=Int32Array, 3=Float64Array
    f.local_get(KIND).i32_eqz().if_()
    # kind 0: f32 (4B)
    f.local_get(BASE).local_get(IDX).i32_const(2).i32_shl().i32_add()
    f.local_get(VAL).f32_demote_f64()
    f.f32_store()
    f.else_()
    f.local_get(KIND).i32_const(1).i32_eq().if_()
    # kind 1: u8 (1B)
    f.local_get(BASE).local_get(IDX).i32_add()
    f.local_get(VAL).i32_trunc_f64_s()
    f.i32_store8()
    f.else_()
    f.local_get(KIND).i32_const(2).i32_eq().if_()
    # kind 2: i32 (4B)
    f.local_get(BASE).local_get(IDX).i32_const(2).i32_shl().i32_add()
    f.local_get(VAL).i32_trunc_f64_s()
    f.i32_store()
    f.else_()
    # kind 3: f64 (8B)
    f.local_get(BASE).local_get(IDX).i32_const(3).i32_shl().i32_add()
    f.local_get(VAL)
    f.f64_store()
    f.end().end().end()

    f.end()

    f.local_get(NID)
    return f

# --- merged from stdlib_ta_hex.py ---

_HEX_SCRATCH = 0x0500


def build_stdlib_ta_to_hex() -> WasmFunc:
    """stdlib_ta_to_hex(ta_id: i32) -> i32 (str_id).

    Converts each byte of a Uint8Array to 2 lowercase ASCII hex characters in
    the 0x0500 scratch buffer and allocates the resulting string via FN_STR_ALLOC.
    """
    # params: 0=ta_id
    # i32 locals: 1=len, 2=src_ptr, 3=i, 4=b, 5=nib, 6=dst_off
    f = WasmFunc([I32], [I32], [(6, I32)])
    TA_ID, LEN, SRC_PTR, I, B, NIB, DST_OFF = range(7)

    # len = F32_LEN_BASE[ta_id]
    f.i32_const(F32_LEN_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)
    # src_ptr = F32_DATA_BASE + F32_OFF_BASE[ta_id]
    f.i32_const(F32_OFF_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(F32_DATA_BASE).i32_add().local_set(SRC_PTR)

    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(LEN).i32_ge_s().br_if(1)

    # b = src_ptr[i]
    f.local_get(SRC_PTR).local_get(I).i32_add().i32_load8_u().local_set(B)
    # dst_off = 0x0500 + (i << 1)
    f.i32_const(_HEX_SCRATCH).local_get(I).i32_const(1).i32_shl().i32_add().local_set(DST_OFF)

    # High nibble -> lowercase hex ASCII ('0'=48, 'a'=97=10+87)
    f.local_get(B).i32_const(4).i32_shr_u().local_set(NIB)
    f.local_get(DST_OFF)
    f.local_get(NIB).i32_const(10).i32_lt_s().if_(I32)
    f.local_get(NIB).i32_const(48).i32_add()
    f.else_()
    f.local_get(NIB).i32_const(87).i32_add()
    f.end()
    f.i32_store8()

    # Low nibble -> lowercase hex ASCII
    f.local_get(B).i32_const(15).i32_and().local_set(NIB)
    f.local_get(DST_OFF).i32_const(1).i32_add()
    f.local_get(NIB).i32_const(10).i32_lt_s().if_(I32)
    f.local_get(NIB).i32_const(48).i32_add()
    f.else_()
    f.local_get(NIB).i32_const(87).i32_add()
    f.end()
    f.i32_store8()

    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    # Return FN_STR_ALLOC(0x0500, len << 1)
    f.i32_const(_HEX_SCRATCH).local_get(LEN).i32_const(1).i32_shl().call(FN_STR_ALLOC)
    return f


def build_stdlib_ta_from_hex() -> WasmFunc:
    """stdlib_ta_from_hex(str_id: i32) -> i32 (ta_id).

    Decodes pairs of ASCII hex characters from str_id using FN_LEAF_HEX_VAL
    into a newly allocated Uint8Array (TA_KIND=1) in the Page 3 DOD slab.
    """
    # params: 0=str_id
    # i32 locals: 1=slen, 2=nlen, 3=src_ptr, 4=nid, 5=dst_off, 6=dst_ptr, 7=i, 8=hi
    f = WasmFunc([I32], [I32], [(8, I32)])
    STR_ID, SLEN, NLEN, SRC_PTR, NID, DST_OFF, DST_PTR, I, HI = range(9)

    # slen = STR_LEN_BASE[str_id]; nlen = slen >> 1
    f.i32_const(STR_LEN_BASE).local_get(STR_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(SLEN)
    f.local_get(SLEN).i32_const(1).i32_shr_u().local_set(NLEN)

    # src_ptr = STR_DATA_BASE + STR_OFF_BASE[str_id]
    f.i32_const(STR_OFF_BASE).local_get(STR_ID).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(STR_DATA_BASE).i32_add().local_set(SRC_PTR)

    # nid = ST_F32_COUNT++
    f.i32_const(ST_F32_COUNT).i32_load().local_set(NID)
    f.i32_const(ST_F32_COUNT).local_get(NID).i32_const(1).i32_add().i32_store()

    # TA_KIND_BASE[nid] = 1 (Uint8Array)
    f.i32_const(TA_KIND_BASE).local_get(NID).i32_add().i32_const(1).i32_store8()
    # F32_LEN_BASE[nid] = nlen
    f.i32_const(F32_LEN_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(NLEN).i32_store()

    # dst_off = ST_F32_PTR; F32_OFF_BASE[nid] = dst_off
    f.i32_const(ST_F32_PTR).i32_load().local_set(DST_OFF)
    f.i32_const(F32_OFF_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(DST_OFF).i32_store()

    # ST_F32_PTR = dst_off + ((nlen + 7) & ~7)
    f.i32_const(ST_F32_PTR)
    f.local_get(DST_OFF)
    f.local_get(NLEN).i32_const(7).i32_add().i32_const(-8).i32_and()
    f.i32_add()
    f.i32_store()

    # dst_ptr = F32_DATA_BASE + dst_off
    f.i32_const(F32_DATA_BASE).local_get(DST_OFF).i32_add().local_set(DST_PTR)

    # Decode pairs: i = 0 .. nlen - 1
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(NLEN).i32_ge_s().br_if(1)

    # hi = FN_LEAF_HEX_VAL(src_ptr[i << 1])
    f.local_get(SRC_PTR).local_get(I).i32_const(1).i32_shl().i32_add().i32_load8_u()
    f.call(FN_LEAF_HEX_VAL).local_set(HI)

    # dst_ptr[i] = (hi << 4) | FN_LEAF_HEX_VAL(src_ptr[(i << 1) + 1])
    f.local_get(DST_PTR).local_get(I).i32_add()
    f.local_get(HI).i32_const(4).i32_shl()
    f.local_get(SRC_PTR).local_get(I).i32_const(1).i32_shl().i32_const(1).i32_add().i32_add().i32_load8_u()
    f.call(FN_LEAF_HEX_VAL)
    f.i32_or()
    f.i32_store8()

    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.local_get(NID)
    return f

# --- merged from stdlib_dataview.py ---


def build_stdlib_dv_get_i32() -> WasmFunc:
    """stdlib_dv_get_i32(ta_id: i32, byte_off: i32, little_endian: i32) -> i32.

    Reads a 32-bit signed integer at `byte_off` from the raw byte buffer of
    `ta_id`. Uses little-endian when `little_endian != 0`, and big-endian
    (the DataView default) when `little_endian == 0`.
    """
    # params: 0=ta_id (i32), 1=byte_off (i32), 2=little_endian (i32)
    # i32 locals: 3=addr
    f = WasmFunc([I32, I32, I32], [I32], [(1, I32)])
    TA_ID, BYTE_OFF, LITTLE_ENDIAN, ADDR = range(4)

    # addr = F32_DATA_BASE + F32_OFF_BASE[ta_id] + byte_off
    f.i32_const(F32_OFF_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(F32_DATA_BASE).i32_add()
    f.local_get(BYTE_OFF).i32_add()
    f.local_set(ADDR)

    f.local_get(LITTLE_ENDIAN).if_(I32)
    # Little-endian: Wasm linear memory is little-endian; align=0 allows unaligned access
    f.local_get(ADDR).i32_load(off=0, align=0)
    f.else_()
    # Big-endian: (b0 << 24) | (b1 << 16) | (b2 << 8) | b3
    f.local_get(ADDR).i32_load8_u(off=0).i32_const(24).i32_shl()
    f.local_get(ADDR).i32_load8_u(off=1).i32_const(16).i32_shl().i32_or()
    f.local_get(ADDR).i32_load8_u(off=2).i32_const(8).i32_shl().i32_or()
    f.local_get(ADDR).i32_load8_u(off=3).i32_or()
    f.end()

    return f


def build_stdlib_dv_set_i32() -> WasmFunc:
    """stdlib_dv_set_i32(ta_id: i32, byte_off: i32, val: i32, little_endian: i32) -> i32.

    Writes a 32-bit integer `val` at `byte_off` in the raw byte buffer of
    `ta_id`. Uses little-endian when `little_endian != 0`, and big-endian
    (the DataView default) when `little_endian == 0`. Returns 0.
    """
    # params: 0=ta_id (i32), 1=byte_off (i32), 2=val (i32), 3=little_endian (i32)
    # i32 locals: 4=addr
    f = WasmFunc([I32, I32, I32, I32], [I32], [(1, I32)])
    TA_ID, BYTE_OFF, VAL, LITTLE_ENDIAN, ADDR = range(5)

    # addr = F32_DATA_BASE + F32_OFF_BASE[ta_id] + byte_off
    f.i32_const(F32_OFF_BASE).local_get(TA_ID).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(F32_DATA_BASE).i32_add()
    f.local_get(BYTE_OFF).i32_add()
    f.local_set(ADDR)

    f.local_get(LITTLE_ENDIAN).if_()
    # Little-endian: align=0 allows unaligned store
    f.local_get(ADDR).local_get(VAL).i32_store(off=0, align=0)
    f.else_()
    # Big-endian: store bytes MSB -> LSB (i32_store8 masks low 8 bits)
    f.local_get(ADDR).local_get(VAL).i32_const(24).i32_shr_u().i32_store8(off=0)
    f.local_get(ADDR).local_get(VAL).i32_const(16).i32_shr_u().i32_store8(off=1)
    f.local_get(ADDR).local_get(VAL).i32_const(8).i32_shr_u().i32_store8(off=2)
    f.local_get(ADDR).local_get(VAL).i32_store8(off=3)
    f.end()

    f.i32_const(0)
    return f

# --- merged from stdlib_dataview_ext.py ---


def _emit_addr(f: WasmFunc, ta_id: int, byte_off: int, addr: int) -> None:
    """Emit: addr = F32_DATA_BASE + F32_OFF_BASE[ta_id] + byte_off."""
    f.i32_const(F32_OFF_BASE).local_get(ta_id).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(F32_DATA_BASE).i32_add()
    f.local_get(byte_off).i32_add()
    f.local_set(addr)


def build_stdlib_dv_get_f64() -> WasmFunc:
    """stdlib_dv_get_f64(ta_id: i32, byte_off: i32, little_endian: i32) -> f64.

    Reads an IEEE-754 64-bit float at `byte_off` from the raw byte buffer of
    `ta_id`. Uses little-endian when `little_endian != 0`, and big-endian
    (the DataView default) when `little_endian == 0`.
    """
    # params: 0=ta_id (i32), 1=byte_off (i32), 2=little_endian (i32)
    # i32 locals: 3=addr
    f = WasmFunc([I32, I32, I32], [F64], [(1, I32)])
    TA_ID, BYTE_OFF, LITTLE_ENDIAN, ADDR = range(4)

    _emit_addr(f, TA_ID, BYTE_OFF, ADDR)

    f.local_get(LITTLE_ENDIAN).if_(F64)
    # Little-endian: Wasm linear memory is little-endian; align=0 allows unaligned access
    f.local_get(ADDR).f64_load(off=0, align=0)
    f.else_()
    # Big-endian: byte-swap 8 bytes into ERR_SCRATCH, then f64.load
    for i in range(8):
        f.i32_const(ERR_SCRATCH).local_get(ADDR).i32_load8_u(off=7 - i).i32_store8(off=i)
    f.i32_const(ERR_SCRATCH).f64_load(off=0, align=3)
    f.end()

    return f


def build_stdlib_dv_set_f64() -> WasmFunc:
    """stdlib_dv_set_f64(ta_id: i32, byte_off: i32, val: f64, little_endian: i32) -> i32.

    Writes an IEEE-754 64-bit float `val` at `byte_off` in the raw byte buffer
    of `ta_id`. Uses little-endian when `little_endian != 0`, and big-endian
    (the DataView default) when `little_endian == 0`. Returns 0.
    """
    # params: 0=ta_id (i32), 1=byte_off (i32), 2=val (f64), 3=little_endian (i32)
    # i32 locals: 4=addr
    f = WasmFunc([I32, I32, F64, I32], [I32], [(1, I32)])
    TA_ID, BYTE_OFF, VAL, LITTLE_ENDIAN, ADDR = range(5)

    _emit_addr(f, TA_ID, BYTE_OFF, ADDR)

    f.local_get(LITTLE_ENDIAN).if_()
    # Little-endian: align=0 allows unaligned store
    f.local_get(ADDR).local_get(VAL).f64_store(off=0, align=0)
    f.else_()
    # Big-endian: f64.store into ERR_SCRATCH, then copy 8 bytes reversed to addr
    f.i32_const(ERR_SCRATCH).local_get(VAL).f64_store(off=0, align=3)
    for i in range(8):
        f.local_get(ADDR).i32_const(ERR_SCRATCH).i32_load8_u(off=7 - i).i32_store8(off=i)
    f.end()

    f.i32_const(0)
    return f


def build_stdlib_dv_get_u16() -> WasmFunc:
    """stdlib_dv_get_u16(ta_id: i32, byte_off: i32, little_endian: i32) -> i32.

    Reads an unsigned 16-bit integer (0..65535) at `byte_off` from the raw byte
    buffer of `ta_id`. Uses little-endian when `little_endian != 0`, and
    big-endian (the DataView default) when `little_endian == 0`.
    """
    # params: 0=ta_id (i32), 1=byte_off (i32), 2=little_endian (i32)
    # i32 locals: 3=addr
    f = WasmFunc([I32, I32, I32], [I32], [(1, I32)])
    TA_ID, BYTE_OFF, LITTLE_ENDIAN, ADDR = range(4)

    _emit_addr(f, TA_ID, BYTE_OFF, ADDR)

    f.local_get(LITTLE_ENDIAN).if_(I32)
    # Little-endian: b0 | (b1 << 8)
    f.local_get(ADDR).i32_load8_u(off=0)
    f.local_get(ADDR).i32_load8_u(off=1).i32_const(8).i32_shl().i32_or()
    f.else_()
    # Big-endian: (b0 << 8) | b1
    f.local_get(ADDR).i32_load8_u(off=0).i32_const(8).i32_shl()
    f.local_get(ADDR).i32_load8_u(off=1).i32_or()
    f.end()

    return f


def build_stdlib_dv_set_u16() -> WasmFunc:
    """stdlib_dv_set_u16(ta_id: i32, byte_off: i32, val: i32, little_endian: i32) -> i32.

    Writes the low 16 bits of `val` at `byte_off` in the raw byte buffer of
    `ta_id`. Uses little-endian when `little_endian != 0`, and big-endian
    (the DataView default) when `little_endian == 0`. Returns 0.
    """
    # params: 0=ta_id (i32), 1=byte_off (i32), 2=val (i32), 3=little_endian (i32)
    # i32 locals: 4=addr
    f = WasmFunc([I32, I32, I32, I32], [I32], [(1, I32)])
    TA_ID, BYTE_OFF, VAL, LITTLE_ENDIAN, ADDR = range(5)

    _emit_addr(f, TA_ID, BYTE_OFF, ADDR)

    f.local_get(LITTLE_ENDIAN).if_()
    # Little-endian: LSB at off=0, MSB at off=1 (i32_store8 masks low 8 bits)
    f.local_get(ADDR).local_get(VAL).i32_store8(off=0)
    f.local_get(ADDR).local_get(VAL).i32_const(8).i32_shr_u().i32_store8(off=1)
    f.else_()
    # Big-endian: MSB at off=0, LSB at off=1
    f.local_get(ADDR).local_get(VAL).i32_const(8).i32_shr_u().i32_store8(off=0)
    f.local_get(ADDR).local_get(VAL).i32_store8(off=1)
    f.end()

    f.i32_const(0)
    return f
