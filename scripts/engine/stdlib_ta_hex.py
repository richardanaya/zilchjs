"""ES2025 Uint8Array.prototype.toHex() and Uint8Array.fromHex(str) DOD Wasm helpers.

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
    STR_OFF_BASE,
    STR_LEN_BASE,
    STR_DATA_BASE,
    FN_STR_ALLOC,
    FN_LEAF_HEX_VAL,
)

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
