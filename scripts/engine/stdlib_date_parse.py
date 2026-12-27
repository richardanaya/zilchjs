"""Pure Wasm32 Date.parse (ISO-8601) stdlib function."""

from .layout import FN_STDLIB_DATE_UTC, STR_DATA_BASE, STR_LEN_BASE, STR_OFF_BASE
from .wasm_emit import F64, I32, WasmFunc


def _emit_parse_uint(f: WasmFunc, ptr_local: int, off: int, width: int) -> None:
    """Push `width`-digit ASCII decimal integer at `mem[ptr_local + off]` as i32."""
    f.local_get(ptr_local).i32_load8_u(off).i32_const(48).i32_sub()
    for i in range(1, width):
        f.i32_const(10).op(0x6C)  # i32.mul
        f.local_get(ptr_local).i32_load8_u(off + i).i32_const(48).i32_sub().i32_add()


def build_stdlib_date_parse(fn_date_utc: int = FN_STDLIB_DATE_UTC) -> WasmFunc:
    """(str_id: i32) -> f64

    Parses ISO-8601 date strings:
      - "YYYY-MM-DD" (len >= 10)
      - "YYYY-MM-DDTHH:MM:SS" or "YYYY-MM-DD HH:MM:SS" (len >= 19)
      - "YYYY-MM-DDTHH:MM:SS.sssZ" (len >= 23)
    Returns UTC milliseconds since epoch as f64, or NaN if slen < 10.
    """
    # param 0: str_id (i32)
    # local 1: slen (i32)
    # local 2: ptr (i32)
    # local 3: ch (i32)
    # local 4: ms (f64)
    f = WasmFunc([I32], [F64], [(3, I32), (1, F64)])
    STR_ID, SLEN, PTR, CH, MS = 0, 1, 2, 3, 4

    # slen = STR_LEN_BASE[str_id]
    f.local_get(STR_ID).i32_const(2).i32_shl().i32_load(STR_LEN_BASE).local_set(SLEN)

    # if slen < 10: return NaN (0.0 / 0.0)
    f.local_get(SLEN).i32_const(10).i32_lt_s().if_()
    f.f64_const(0.0).f64_const(0.0).f64_div().ret()
    f.end()

    # ptr = STR_DATA_BASE + STR_OFF_BASE[str_id]
    f.local_get(STR_ID).i32_const(2).i32_shl().i32_load(STR_OFF_BASE)
    f.i32_const(STR_DATA_BASE).i32_add().local_set(PTR)

    # ms = fn_date_utc(year, month - 1, day)
    _emit_parse_uint(f, PTR, 0, 4)
    _emit_parse_uint(f, PTR, 5, 2)
    f.i32_const(1).i32_sub()
    _emit_parse_uint(f, PTR, 8, 2)
    f.call(fn_date_utc).local_set(MS)

    # if slen >= 19 and (mem[ptr + 10] == 'T' (84) or mem[ptr + 10] == ' ' (32)):
    f.local_get(SLEN).i32_const(19).i32_ge_s().if_()
    f.local_get(PTR).i32_load8_u(10).local_tee(CH)
    f.i32_const(84).i32_eq()
    f.local_get(CH).i32_const(32).i32_eq()
    f.i32_or().if_()

    # ms += f64(hh * 3600000 + mm * 60000 + ss * 1000)
    f.local_get(MS)
    _emit_parse_uint(f, PTR, 11, 2)
    f.i32_const(3600000).op(0x6C)  # i32.mul
    _emit_parse_uint(f, PTR, 14, 2)
    f.i32_const(60000).op(0x6C)  # i32.mul
    f.i32_add()
    _emit_parse_uint(f, PTR, 17, 2)
    f.i32_const(1000).op(0x6C)  # i32.mul
    f.i32_add()
    f.f64_convert_i32_s().f64_add().local_set(MS)

    # if slen >= 23 and mem[ptr + 19] == '.' (46):
    f.local_get(SLEN).i32_const(23).i32_ge_s().if_()
    f.local_get(PTR).i32_load8_u(19).i32_const(46).i32_eq().if_()
    # ms += f64(msec)
    f.local_get(MS)
    _emit_parse_uint(f, PTR, 20, 3)
    f.f64_convert_i32_s().f64_add().local_set(MS)
    f.end()
    f.end()

    f.end()
    f.end()

    f.local_get(MS)
    return f
