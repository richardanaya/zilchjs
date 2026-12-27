"""TypedArray.prototype.slice(start, end) as a DOD Wasm helper.

TypedArrays in zerolang-js-wasm (TAG_F32ARR) use the Page 3 DOD slab:
- F32_OFF_BASE  (u32[32]): byte offset into F32_DATA_BASE
- F32_LEN_BASE  (u32[32]): element count
- TA_KIND_BASE  (u8[32]):  0=Float32Array, 1=Uint8Array, 2=Int32Array, 3=Float64Array
- F32_DATA_BASE:           raw byte slab
- ST_F32_COUNT:            u32 allocated TypedArray count
- ST_F32_PTR:              u32 bump byte offset into F32_DATA_BASE (8-byte aligned)
"""

from .wasm_emit import WasmFunc, I32
from .layout import (
    F32_OFF_BASE,
    F32_LEN_BASE,
    TA_KIND_BASE,
    F32_DATA_BASE,
    ST_F32_COUNT,
    ST_F32_PTR,
)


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
