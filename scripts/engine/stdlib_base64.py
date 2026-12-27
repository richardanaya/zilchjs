from .wasm_emit import WasmFunc, I32
from .layout import (
    STR_OFF_BASE, STR_LEN_BASE, STR_DATA_BASE,
    FN_STR_ALLOC,
)

SCRATCH_B64 = 0x0500
SCRATCH_CAP = 512


def _emit_b64_char(f: WasmFunc, v_local: int) -> None:
    """Emit Wasm32 code that maps 6-bit value in v_local (0..63) to Base64 ASCII on stack."""
    f.local_get(v_local).i32_const(26).i32_lt_s().if_(I32)
    f.local_get(v_local).i32_const(65).i32_add()
    f.else_()
    f.local_get(v_local).i32_const(52).i32_lt_s().if_(I32)
    f.local_get(v_local).i32_const(71).i32_add()
    f.else_()
    f.local_get(v_local).i32_const(62).i32_lt_s().if_(I32)
    f.local_get(v_local).i32_const(4).i32_sub()
    f.else_()
    f.local_get(v_local).i32_const(62).i32_eq().if_(I32)
    f.i32_const(43)
    f.else_()
    f.i32_const(47)
    f.end().end().end().end()


def build_stdlib_btoa() -> WasmFunc:
    """stdlib_btoa(str_id: i32) -> i32: encode bytes to Base64 in scratch 0x0500."""
    # params: 0=sid; locals: 1=off, 2=len, 3=i, 4=out, 5=rem, 6=b0, 7=b1, 8=b2, 9=triple, 10=v
    f = WasmFunc([I32], [I32], [(10, I32)])
    SID, OFF, LEN, I, OUT, REM, B0, B1, B2, TRIPLE, V = range(11)

    f.i32_const(STR_OFF_BASE).local_get(SID).i32_const(2).i32_shl().i32_add().i32_load().local_set(OFF)
    f.i32_const(STR_LEN_BASE).local_get(SID).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)
    f.i32_const(0).local_set(I)
    f.i32_const(0).local_set(OUT)

    f.block().loop()
    f.local_get(I).local_get(LEN).i32_ge_s().br_if(1)
    f.local_get(OUT).i32_const(SCRATCH_CAP - 4).i32_gt_s().br_if(1)

    f.local_get(LEN).local_get(I).i32_sub().local_set(REM)
    f.i32_const(STR_DATA_BASE).local_get(OFF).i32_add().local_get(I).i32_add().i32_load8_u().local_set(B0)

    f.local_get(REM).i32_const(2).i32_ge_s().if_(I32)
    f.i32_const(STR_DATA_BASE).local_get(OFF).i32_add().local_get(I).i32_add().i32_const(1).i32_add().i32_load8_u()
    f.else_()
    f.i32_const(0)
    f.end().local_set(B1)

    f.local_get(REM).i32_const(3).i32_ge_s().if_(I32)
    f.i32_const(STR_DATA_BASE).local_get(OFF).i32_add().local_get(I).i32_add().i32_const(2).i32_add().i32_load8_u()
    f.else_()
    f.i32_const(0)
    f.end().local_set(B2)

    # triple = (b0 << 16) | (b1 << 8) | b2
    f.local_get(B0).i32_const(16).i32_shl()
    f.local_get(B1).i32_const(8).i32_shl().i32_or()
    f.local_get(B2).i32_or().local_set(TRIPLE)

    # out[0] = b64[(triple >> 18) & 63]
    f.local_get(TRIPLE).i32_const(18).i32_shr_u().i32_const(63).i32_and().local_set(V)
    f.i32_const(SCRATCH_B64).local_get(OUT).i32_add()
    _emit_b64_char(f, V)
    f.i32_store8()

    # out[1] = b64[(triple >> 12) & 63]
    f.local_get(TRIPLE).i32_const(12).i32_shr_u().i32_const(63).i32_and().local_set(V)
    f.i32_const(SCRATCH_B64 + 1).local_get(OUT).i32_add()
    _emit_b64_char(f, V)
    f.i32_store8()

    # out[2] = rem >= 2 ? b64[(triple >> 6) & 63] : '='
    f.i32_const(SCRATCH_B64 + 2).local_get(OUT).i32_add()
    f.local_get(REM).i32_const(2).i32_ge_s().if_(I32)
    f.local_get(TRIPLE).i32_const(6).i32_shr_u().i32_const(63).i32_and().local_set(V)
    _emit_b64_char(f, V)
    f.else_()
    f.i32_const(61)
    f.end().i32_store8()

    # out[3] = rem >= 3 ? b64[triple & 63] : '='
    f.i32_const(SCRATCH_B64 + 3).local_get(OUT).i32_add()
    f.local_get(REM).i32_const(3).i32_ge_s().if_(I32)
    f.local_get(TRIPLE).i32_const(63).i32_and().local_set(V)
    _emit_b64_char(f, V)
    f.else_()
    f.i32_const(61)
    f.end().i32_store8()

    f.local_get(OUT).i32_const(4).i32_add().local_set(OUT)
    f.local_get(I).i32_const(3).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.i32_const(SCRATCH_B64).local_get(OUT).call(FN_STR_ALLOC)
    return f


def build_stdlib_atob() -> WasmFunc:
    """stdlib_atob(str_id: i32) -> i32: decode Base64 string into raw bytes in scratch 0x0500."""
    # params: 0=sid; locals: 1=off, 2=len, 3=i, 4=out, 5=c, 6=v, 7=acc, 8=bits
    f = WasmFunc([I32], [I32], [(8, I32)])
    SID, OFF, LEN, I, OUT, C, V, ACC, BITS = range(9)

    f.i32_const(STR_OFF_BASE).local_get(SID).i32_const(2).i32_shl().i32_add().i32_load().local_set(OFF)
    f.i32_const(STR_LEN_BASE).local_get(SID).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)
    f.i32_const(0).local_set(I)
    f.i32_const(0).local_set(OUT)
    f.i32_const(0).local_set(ACC)
    f.i32_const(0).local_set(BITS)

    f.block().loop()
    f.local_get(I).local_get(LEN).i32_ge_s().br_if(1)
    f.i32_const(STR_DATA_BASE).local_get(OFF).i32_add().local_get(I).i32_add().i32_load8_u().local_set(C)

    # Decode ASCII char C -> 6-bit value V (0..63), or -1 for '=' / non-Base64
    f.local_get(C).i32_const(65).i32_ge_s().local_get(C).i32_const(90).i32_le_s().i32_and().if_(I32)
    f.local_get(C).i32_const(65).i32_sub()
    f.else_()
    f.local_get(C).i32_const(97).i32_ge_s().local_get(C).i32_const(122).i32_le_s().i32_and().if_(I32)
    f.local_get(C).i32_const(71).i32_sub()
    f.else_()
    f.local_get(C).i32_const(48).i32_ge_s().local_get(C).i32_const(57).i32_le_s().i32_and().if_(I32)
    f.local_get(C).i32_const(4).i32_add()
    f.else_()
    f.local_get(C).i32_const(43).i32_eq().if_(I32)
    f.i32_const(62)
    f.else_()
    f.local_get(C).i32_const(47).i32_eq().if_(I32)
    f.i32_const(63)
    f.else_()
    f.i32_const(-1)
    f.end().end().end().end().end().local_set(V)

    f.local_get(V).i32_const(0).i32_ge_s().if_()
    f.local_get(ACC).i32_const(6).i32_shl().local_get(V).i32_or().local_set(ACC)
    f.local_get(BITS).i32_const(6).i32_add().local_set(BITS)
    f.local_get(BITS).i32_const(8).i32_ge_s().if_()
    f.local_get(BITS).i32_const(8).i32_sub().local_set(BITS)
    f.local_get(OUT).i32_const(SCRATCH_CAP).i32_lt_s().if_()
    f.i32_const(SCRATCH_B64).local_get(OUT).i32_add()
    f.local_get(ACC).local_get(BITS).i32_shr_u().i32_const(255).i32_and()
    f.i32_store8()
    f.local_get(OUT).i32_const(1).i32_add().local_set(OUT)
    f.end()
    f.end()
    f.end()

    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.i32_const(SCRATCH_B64).local_get(OUT).call(FN_STR_ALLOC)
    return f
