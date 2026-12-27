from .wasm_emit import WasmFunc, I32
from .layout import (
    TAG_NUM,
    STR_OFF_BASE,
    STR_LEN_BASE,
    STR_DATA_BASE,
    ARR_LEN_BASE,
    ARR_OFF_BASE,
    ARR_ETAG_BASE,
    ARR_EVAL_BASE,
    ST_ARR_COUNT,
    ST_ARR_ELEM_N,
)


def build_stdlib_str_to_codepoints() -> WasmFunc:
    """stdlib_str_to_codepoints(str_id: i32) -> i32 (arr_id).

    Decodes a UTF-8 TAG_STR into a DOD TAG_ARR of TAG_NUM Unicode code points,
    handling 1-, 2-, 3-, and 4-byte UTF-8 sequences (and emitting U+FFFD for
    invalid or truncated byte sequences).
    """
    # params: 0=str_id
    # locals: 1=slen, 2=ptr, 3=nid, 4=doff, 5=i, 6=count, 7=b0, 8=cp
    f = WasmFunc([I32], [I32], [(8, I32)])
    SID, SLEN, PTR, NID, DOFF, I, COUNT, B0, CP = range(9)

    # Load string byte length and data pointer: ptr = STR_DATA_BASE + STR_OFF_BASE[str_id]
    f.i32_const(STR_LEN_BASE).local_get(SID).i32_const(2).i32_shl().i32_add().i32_load().local_set(SLEN)
    f.i32_const(STR_DATA_BASE)
    f.i32_const(STR_OFF_BASE).local_get(SID).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_add().local_set(PTR)

    # Allocate output array header upfront; final length & ST_ARR_ELEM_N updated after loop
    f.i32_const(ST_ARR_COUNT).i32_load().local_set(NID)
    f.i32_const(ST_ARR_ELEM_N).i32_load().local_set(DOFF)
    f.i32_const(ARR_OFF_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(DOFF).i32_store()
    f.i32_const(ST_ARR_COUNT).local_get(NID).i32_const(1).i32_add().i32_store()

    f.i32_const(0).local_set(I)
    f.i32_const(0).local_set(COUNT)

    f.block().loop()
    f.local_get(I).local_get(SLEN).i32_ge_s().br_if(1)

    # b0 = mem_u8[ptr + i]
    f.local_get(PTR).local_get(I).i32_add().i32_load8_u().local_set(B0)

    # 1-byte ASCII: b0 < 0x80
    f.local_get(B0).i32_const(0x80).i32_lt_u().if_()
    f.local_get(B0).local_set(CP)
    f.local_get(I).i32_const(1).i32_add().local_set(I)

    f.else_()
    # 2-byte UTF-8: (b0 & 0xE0) == 0xC0 && i + 1 < slen
    f.local_get(B0).i32_const(0xE0).i32_and().i32_const(0xC0).i32_eq()
    f.local_get(I).i32_const(1).i32_add().local_get(SLEN).i32_lt_s()
    f.i32_and().if_()
    f.local_get(B0).i32_const(0x1F).i32_and().i32_const(6).i32_shl()
    f.local_get(PTR).local_get(I).i32_add().i32_const(1).i32_add().i32_load8_u().i32_const(0x3F).i32_and()
    f.i32_or().local_set(CP)
    f.local_get(I).i32_const(2).i32_add().local_set(I)

    f.else_()
    # 3-byte UTF-8: (b0 & 0xF0) == 0xE0 && i + 2 < slen
    f.local_get(B0).i32_const(0xF0).i32_and().i32_const(0xE0).i32_eq()
    f.local_get(I).i32_const(2).i32_add().local_get(SLEN).i32_lt_s()
    f.i32_and().if_()
    f.local_get(B0).i32_const(0x0F).i32_and().i32_const(12).i32_shl()
    f.local_get(PTR).local_get(I).i32_add().i32_const(1).i32_add().i32_load8_u().i32_const(0x3F).i32_and().i32_const(6).i32_shl()
    f.i32_or()
    f.local_get(PTR).local_get(I).i32_add().i32_const(2).i32_add().i32_load8_u().i32_const(0x3F).i32_and()
    f.i32_or().local_set(CP)
    f.local_get(I).i32_const(3).i32_add().local_set(I)

    f.else_()
    # 4-byte UTF-8: (b0 & 0xF8) == 0xF0 && i + 3 < slen
    f.local_get(B0).i32_const(0xF8).i32_and().i32_const(0xF0).i32_eq()
    f.local_get(I).i32_const(3).i32_add().local_get(SLEN).i32_lt_s()
    f.i32_and().if_()
    f.local_get(B0).i32_const(0x07).i32_and().i32_const(18).i32_shl()
    f.local_get(PTR).local_get(I).i32_add().i32_const(1).i32_add().i32_load8_u().i32_const(0x3F).i32_and().i32_const(12).i32_shl()
    f.i32_or()
    f.local_get(PTR).local_get(I).i32_add().i32_const(2).i32_add().i32_load8_u().i32_const(0x3F).i32_and().i32_const(6).i32_shl()
    f.i32_or()
    f.local_get(PTR).local_get(I).i32_add().i32_const(3).i32_add().i32_load8_u().i32_const(0x3F).i32_and()
    f.i32_or().local_set(CP)
    f.local_get(I).i32_const(4).i32_add().local_set(I)

    f.else_()
    # Invalid or truncated sequence -> U+FFFD, advance 1 byte
    f.i32_const(0xFFFD).local_set(CP)
    f.local_get(I).i32_const(1).i32_add().local_set(I)

    f.end().end().end().end()

    # Store (TAG_NUM, f64(cp)) at ARR_ETAG_BASE[doff + count] / ARR_EVAL_BASE[doff + count]
    f.i32_const(ARR_ETAG_BASE).local_get(DOFF).local_get(COUNT).i32_add().i32_add()
    f.i32_const(TAG_NUM).i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(DOFF).local_get(COUNT).i32_add().i32_const(3).i32_shl().i32_add()
    f.local_get(CP).f64_convert_i32_s().f64_store()

    f.local_get(COUNT).i32_const(1).i32_add().local_set(COUNT)
    f.br(0)
    f.end().end()

    # Finalize array length and element bump pointer
    f.i32_const(ARR_LEN_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(COUNT).i32_store()
    f.i32_const(ST_ARR_ELEM_N).local_get(DOFF).local_get(COUNT).i32_add().i32_store()

    f.local_get(NID)
    return f
