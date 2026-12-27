from .wasm_emit import WasmFunc, I32
from .layout import (
    STR_OFF_BASE, STR_LEN_BASE, STR_DATA_BASE,
    FN_STR_ALLOC, FN_LEAF_IS_HEX_DIGIT, FN_LEAF_HEX_VAL,
)

SCRATCH_URI = 0x0500
SCRATCH_CAP = 512


def build_stdlib_encode_uri_comp() -> WasmFunc:
    """stdlib_encode_uri_comp(str_id: i32) -> i32: encodeURIComponent into scratch 0x0500."""
    # params: 0=sid; locals: 1=off, 2=len, 3=i, 4=out, 5=c, 6=nib
    f = WasmFunc([I32], [I32], [(6, I32)])
    SID, OFF, LEN, I, OUT, C, NIB = range(7)

    f.i32_const(STR_OFF_BASE).local_get(SID).i32_const(2).i32_shl().i32_add().i32_load().local_set(OFF)
    f.i32_const(STR_LEN_BASE).local_get(SID).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)
    f.i32_const(0).local_set(I)
    f.i32_const(0).local_set(OUT)

    f.block().loop()
    f.local_get(I).local_get(LEN).i32_ge_s().br_if(1)
    f.i32_const(STR_DATA_BASE).local_get(OFF).i32_add().local_get(I).i32_add().i32_load8_u().local_set(C)

    # Check unescaped: A-Z (65..90), a-z (97..122), 0-9 (48..57),
    # '-' (45), '_' (95), '.' (46), '!' (33), '~' (126), '*' (42), '\'' (39), '(' (40), ')' (41)
    f.local_get(C).i32_const(65).i32_ge_s().local_get(C).i32_const(90).i32_le_s().i32_and()
    f.local_get(C).i32_const(97).i32_ge_s().local_get(C).i32_const(122).i32_le_s().i32_and().i32_or()
    f.local_get(C).i32_const(48).i32_ge_s().local_get(C).i32_const(57).i32_le_s().i32_and().i32_or()
    f.local_get(C).i32_const(45).i32_eq().i32_or()
    f.local_get(C).i32_const(95).i32_eq().i32_or()
    f.local_get(C).i32_const(46).i32_eq().i32_or()
    f.local_get(C).i32_const(33).i32_eq().i32_or()
    f.local_get(C).i32_const(126).i32_eq().i32_or()
    f.local_get(C).i32_const(42).i32_eq().i32_or()
    f.local_get(C).i32_const(39).i32_eq().i32_or()
    f.local_get(C).i32_const(40).i32_eq().i32_or()
    f.local_get(C).i32_const(41).i32_eq().i32_or()
    f.if_()
    # Copy byte as-is if within 512-byte cap
    f.local_get(OUT).i32_const(SCRATCH_CAP).i32_ge_s().br_if(2)
    f.i32_const(SCRATCH_URI).local_get(OUT).i32_add().local_get(C).i32_store8()
    f.local_get(OUT).i32_const(1).i32_add().local_set(OUT)
    f.else_()
    # Encode as %XX if 3 bytes fit within 512-byte cap
    f.local_get(OUT).i32_const(SCRATCH_CAP - 3).i32_gt_s().br_if(2)
    f.i32_const(SCRATCH_URI).local_get(OUT).i32_add().i32_const(37).i32_store8()
    # High nibble
    f.local_get(C).i32_const(4).i32_shr_u().i32_const(15).i32_and().local_set(NIB)
    f.i32_const(SCRATCH_URI + 1).local_get(OUT).i32_add()
    f.local_get(NIB).i32_const(10).i32_lt_s().if_(I32)
    f.local_get(NIB).i32_const(48).i32_add()
    f.else_()
    f.local_get(NIB).i32_const(55).i32_add()
    f.end().i32_store8()
    # Low nibble
    f.local_get(C).i32_const(15).i32_and().local_set(NIB)
    f.i32_const(SCRATCH_URI + 2).local_get(OUT).i32_add()
    f.local_get(NIB).i32_const(10).i32_lt_s().if_(I32)
    f.local_get(NIB).i32_const(48).i32_add()
    f.else_()
    f.local_get(NIB).i32_const(55).i32_add()
    f.end().i32_store8()
    f.local_get(OUT).i32_const(3).i32_add().local_set(OUT)
    f.end()

    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.i32_const(SCRATCH_URI).local_get(OUT).call(FN_STR_ALLOC)
    return f


def build_stdlib_decode_uri_comp() -> WasmFunc:
    """stdlib_decode_uri_comp(str_id: i32) -> i32: decodeURIComponent into scratch 0x0500."""
    # params: 0=sid; locals: 1=off, 2=len, 3=i, 4=out, 5=c, 6=h1, 7=h2
    f = WasmFunc([I32], [I32], [(7, I32)])
    SID, OFF, LEN, I, OUT, C, H1, H2 = range(8)

    f.i32_const(STR_OFF_BASE).local_get(SID).i32_const(2).i32_shl().i32_add().i32_load().local_set(OFF)
    f.i32_const(STR_LEN_BASE).local_get(SID).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)
    f.i32_const(0).local_set(I)
    f.i32_const(0).local_set(OUT)

    f.block().loop()
    f.local_get(I).local_get(LEN).i32_ge_s().br_if(1)
    f.local_get(OUT).i32_const(SCRATCH_CAP).i32_ge_s().br_if(1)
    f.i32_const(STR_DATA_BASE).local_get(OFF).i32_add().local_get(I).i32_add().i32_load8_u().local_set(C)

    # Check if '%' and i + 2 < len
    f.local_get(C).i32_const(37).i32_eq()
    f.local_get(I).i32_const(2).i32_add().local_get(LEN).i32_lt_s()
    f.i32_and().if_()
    f.i32_const(STR_DATA_BASE).local_get(OFF).i32_add().local_get(I).i32_add().i32_const(1).i32_add().i32_load8_u().local_set(H1)
    f.i32_const(STR_DATA_BASE).local_get(OFF).i32_add().local_get(I).i32_add().i32_const(2).i32_add().i32_load8_u().local_set(H2)
    f.local_get(H1).call(FN_LEAF_IS_HEX_DIGIT)
    f.local_get(H2).call(FN_LEAF_IS_HEX_DIGIT)
    f.i32_and().if_()
    # Decode %XX -> single byte
    f.i32_const(SCRATCH_URI).local_get(OUT).i32_add()
    f.local_get(H1).call(FN_LEAF_HEX_VAL).i32_const(4).i32_shl()
    f.local_get(H2).call(FN_LEAF_HEX_VAL).i32_or()
    f.i32_store8()
    f.local_get(OUT).i32_const(1).i32_add().local_set(OUT)
    f.local_get(I).i32_const(3).i32_add().local_set(I)
    f.else_()
    # Invalid hex after '%': copy '%' as-is
    f.i32_const(SCRATCH_URI).local_get(OUT).i32_add().local_get(C).i32_store8()
    f.local_get(OUT).i32_const(1).i32_add().local_set(OUT)
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.end()
    f.else_()
    # Regular byte: copy as-is
    f.i32_const(SCRATCH_URI).local_get(OUT).i32_add().local_get(C).i32_store8()
    f.local_get(OUT).i32_const(1).i32_add().local_set(OUT)
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.end()

    f.br(0)
    f.end().end()

    f.i32_const(SCRATCH_URI).local_get(OUT).call(FN_STR_ALLOC)
    return f
