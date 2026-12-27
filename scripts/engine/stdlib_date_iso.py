"""Pure Wasm32 Date.prototype.toISOString stdlib function."""

from .layout import FN_STDLIB_DATE_PART, FN_STR_ALLOC
from .wasm_emit import WasmFunc, I32, F64

_ISO_BUF = 0x0500


def _emit_digits(f: WasmFunc, off: int, width: int) -> None:
    """Write `width` zero-padded ASCII decimal digits of local 1 (`v`) at `_ISO_BUF + off`."""
    for i in range(width - 1, -1, -1):
        f.i32_const(_ISO_BUF + off + i)
        f.local_get(1).i32_const(10).i32_rem_s().i32_const(48).i32_add()
        f.i32_store8()
        if i > 0:
            f.local_get(1).i32_const(10).op(0x6D).local_set(1)  # i32.div_s


def _emit_char(f: WasmFunc, off: int, ch: str) -> None:
    f.i32_const(_ISO_BUF + off).i32_const(ord(ch)).i32_store8()


def build_stdlib_date_to_iso(fn_date_part: int = FN_STDLIB_DATE_PART) -> WasmFunc:
    """(ms: f64) -> i32

    Formats UTC milliseconds `ms` as "YYYY-MM-DDTHH:MM:SS.sssZ" (24 ASCII bytes)
    into scratch buffer 0x0500 and allocates a string via FN_STR_ALLOC.
    """
    # param 0: ms (f64)
    # local 1: v (i32)
    f = WasmFunc([F64], [I32], [(1, I32)])

    # year (part 0) -> 4 digits at 0..3, '-' at 4
    f.local_get(0).i32_const(0).call(fn_date_part).local_set(1)
    _emit_digits(f, 0, 4)
    _emit_char(f, 4, "-")

    # month (part 1) + 1 -> 2 digits at 5..6, '-' at 7
    f.local_get(0).i32_const(1).call(fn_date_part).i32_const(1).i32_add().local_set(1)
    _emit_digits(f, 5, 2)
    _emit_char(f, 7, "-")

    # day (part 2) -> 2 digits at 8..9, 'T' at 10
    f.local_get(0).i32_const(2).call(fn_date_part).local_set(1)
    _emit_digits(f, 8, 2)
    _emit_char(f, 10, "T")

    # hour (part 4) -> 2 digits at 11..12, ':' at 13
    f.local_get(0).i32_const(4).call(fn_date_part).local_set(1)
    _emit_digits(f, 11, 2)
    _emit_char(f, 13, ":")

    # min (part 5) -> 2 digits at 14..15, ':' at 16
    f.local_get(0).i32_const(5).call(fn_date_part).local_set(1)
    _emit_digits(f, 14, 2)
    _emit_char(f, 16, ":")

    # sec (part 6) -> 2 digits at 17..18, '.' at 19
    f.local_get(0).i32_const(6).call(fn_date_part).local_set(1)
    _emit_digits(f, 17, 2)
    _emit_char(f, 19, ".")

    # msec (part 7) -> 3 digits at 20..22, 'Z' at 23
    f.local_get(0).i32_const(7).call(fn_date_part).local_set(1)
    _emit_digits(f, 20, 3)
    _emit_char(f, 23, "Z")

    # return FN_STR_ALLOC(0x0500, 24)
    f.i32_const(_ISO_BUF).i32_const(24).call(FN_STR_ALLOC)
    return f
