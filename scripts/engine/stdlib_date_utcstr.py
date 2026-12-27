"""Pure Wasm32 Date.prototype.toUTCString stdlib function."""

from .wasm_emit import WasmFunc, I32, F64
from .layout import FN_STDLIB_DATE_PART, FN_STR_ALLOC


_UTC_BUF = 0x0500

_DAYS = ("Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat")
_MONTHS = (
    "Jan", "Feb", "Mar", "Apr", "May", "Jun",
    "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
)


def _emit_digits(f: WasmFunc, off: int, width: int) -> None:
    """Write `width` zero-padded ASCII decimal digits of local 1 (`v`) at `_UTC_BUF + off`."""
    for i in range(width - 1, -1, -1):
        f.i32_const(_UTC_BUF + off + i)
        f.local_get(1).i32_const(10).i32_rem_s().i32_const(48).i32_add()
        f.i32_store8()
        if i > 0:
            f.local_get(1).i32_const(10).op(0x6D).local_set(1)  # i32.div_s


def _emit_char(f: WasmFunc, off: int, ch: str) -> None:
    f.i32_const(_UTC_BUF + off).i32_const(ord(ch)).i32_store8()


def _emit_table3(f: WasmFunc, off: int, names: tuple[str, ...]) -> None:
    """Write 3-char ASCII name selected by local 1 (`v`) at `_UTC_BUF + off`."""
    for idx, name in enumerate(names):
        f.local_get(1).i32_const(idx).i32_eq().if_()
        for j, ch in enumerate(name):
            _emit_char(f, off + j, ch)
        f.end()


def build_stdlib_date_to_utc_str(fn_date_part: int = FN_STDLIB_DATE_PART) -> WasmFunc:
    """(ms: f64) -> i32

    Formats UTC milliseconds `ms` as "DDD, DD MMM YYYY HH:MM:SS GMT" (29 ASCII bytes)
    into scratch buffer 0x0500 and allocates a string via FN_STR_ALLOC.
    """
    # param 0: ms (f64)
    # local 1: v (i32)
    f = WasmFunc([F64], [I32], [(1, I32)])

    # day of week (part 3: 0=Sun..6=Sat) -> 3 chars at 0..2, ", " at 3..4
    f.local_get(0).i32_const(3).call(fn_date_part).local_set(1)
    _emit_table3(f, 0, _DAYS)
    _emit_char(f, 3, ",")
    _emit_char(f, 4, " ")

    # date (part 2: 1..31) -> 2 digits at 5..6, ' ' at 7
    f.local_get(0).i32_const(2).call(fn_date_part).local_set(1)
    _emit_digits(f, 5, 2)
    _emit_char(f, 7, " ")

    # month (part 1: 0=Jan..11=Dec) -> 3 chars at 8..10, ' ' at 11
    f.local_get(0).i32_const(1).call(fn_date_part).local_set(1)
    _emit_table3(f, 8, _MONTHS)
    _emit_char(f, 11, " ")

    # year (part 0) -> 4 digits at 12..15, ' ' at 16
    f.local_get(0).i32_const(0).call(fn_date_part).local_set(1)
    _emit_digits(f, 12, 4)
    _emit_char(f, 16, " ")

    # hours (part 4) -> 2 digits at 17..18, ':' at 19
    f.local_get(0).i32_const(4).call(fn_date_part).local_set(1)
    _emit_digits(f, 17, 2)
    _emit_char(f, 19, ":")

    # minutes (part 5) -> 2 digits at 20..21, ':' at 22
    f.local_get(0).i32_const(5).call(fn_date_part).local_set(1)
    _emit_digits(f, 20, 2)
    _emit_char(f, 22, ":")

    # seconds (part 6) -> 2 digits at 23..24, " GMT" at 25..28
    f.local_get(0).i32_const(6).call(fn_date_part).local_set(1)
    _emit_digits(f, 23, 2)
    _emit_char(f, 25, " ")
    _emit_char(f, 26, "G")
    _emit_char(f, 27, "M")
    _emit_char(f, 28, "T")

    # return FN_STR_ALLOC(0x0500, 29)
    f.i32_const(_UTC_BUF).i32_const(29).call(FN_STR_ALLOC)
    return f
