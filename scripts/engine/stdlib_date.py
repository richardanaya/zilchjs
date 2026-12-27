from .wasm_emit import WasmFunc, I32, F64
from .layout import *

# --- from stdlib_date.py ---
"""Pure Wasm32 Date stdlib functions (Howard Hinnant civil calendar algorithms)."""



def _i32_mul(f: WasmFunc) -> WasmFunc:
    return f.op(0x6C)


def _i32_div_s(f: WasmFunc) -> WasmFunc:
    return f.op(0x6D)


def build_stdlib_date_utc() -> WasmFunc:
    """(year: i32, month: i32, day: i32) -> f64

    Computes UTC milliseconds since Unix epoch (1970-01-01T00:00:00Z).
    month is 0-indexed (0=Jan..11=Dec), day is 1-indexed (1..31).
    Uses Howard Hinnant's days_from_civil(y, m+1, d).
    """
    # params: 0=year, 1=month, 2=day
    # locals: 3=y, 4=m, 5=era, 6=yoe, 7=doy, 8=doe
    f = WasmFunc([I32, I32, I32], [F64], [(6, I32)])

    # m = month + 1
    f.local_get(1).i32_const(1).i32_add().local_set(4)

    # y = year - (m <= 2)
    f.local_get(0).local_get(4).i32_const(2).i32_le_s().i32_sub().local_set(3)

    # era = (y >= 0 ? y : y - 399) / 400
    f.local_get(3).i32_const(0).i32_ge_s().if_(I32)
    f.local_get(3)
    f.else_()
    f.local_get(3).i32_const(399).i32_sub()
    f.end()
    f.i32_const(400)
    _i32_div_s(f).local_set(5)

    # yoe = y - era * 400
    f.local_get(3).local_get(5).i32_const(400)
    _i32_mul(f).i32_sub().local_set(6)

    # doy = (153 * (m + (m > 2 ? -3 : 9)) + 2) / 5 + d - 1
    f.i32_const(153)
    f.local_get(4)
    f.local_get(4).i32_const(2).i32_gt_s().if_(I32)
    f.i32_const(-3)
    f.else_()
    f.i32_const(9)
    f.end()
    f.i32_add()
    _i32_mul(f)
    f.i32_const(2).i32_add().i32_const(5)
    _i32_div_s(f)
    f.local_get(2).i32_add().i32_const(1).i32_sub().local_set(7)

    # doe = yoe * 365 + yoe / 4 - yoe / 100 + doy
    f.local_get(6).i32_const(365)
    _i32_mul(f)
    f.local_get(6).i32_const(4)
    _i32_div_s(f).i32_add()
    f.local_get(6).i32_const(100)
    _i32_div_s(f).i32_sub()
    f.local_get(7).i32_add().local_set(8)

    # days = era * 146097 + doe - 719468
    f.local_get(5).i32_const(146097)
    _i32_mul(f)
    f.local_get(8).i32_add().i32_const(719468).i32_sub()

    # return f64(days) * 86400000.0
    f.f64_convert_i32_s().f64_const(86400000.0).f64_mul()
    return f


def build_stdlib_date_get_part() -> WasmFunc:
    """(ms: f64, part: i32) -> i32

    Extracts a UTC date/time component from milliseconds since Unix epoch:
      0 = getUTCFullYear
      1 = getUTCMonth (0..11)
      2 = getUTCDate (1..31)
      3 = getUTCDay (0=Sun..6=Sat)
      4 = getUTCHours (0..23)
      5 = getUTCMinutes (0..59)
      6 = getUTCSeconds (0..59)
      7 = getUTCMilliseconds (0..999)
    """
    # params: 0=ms (f64), 1=part (i32)
    # locals: 2=days, 3=rem_ms, 4=z, 5=era, 6=doe, 7=yoe, 8=y, 9=doy, 10=mp, 11=d, 12=m
    f = WasmFunc([F64, I32], [I32], [(11, I32)])

    # days = i32(floor(ms / 86400000.0))
    f.local_get(0).f64_const(86400000.0).f64_div().f64_floor().i32_trunc_f64_s().local_set(2)

    # rem_ms = i32(ms - f64(days) * 86400000.0)
    f.local_get(0).local_get(2).f64_convert_i32_s().f64_const(86400000.0).f64_mul().f64_sub()
    f.i32_trunc_f64_s().local_set(3)

    # part == 4: hours = rem_ms / 3600000
    f.local_get(1).i32_const(4).i32_eq().if_()
    f.local_get(3).i32_const(3600000)
    _i32_div_s(f).ret()
    f.end()

    # part == 5: minutes = (rem_ms / 60000) % 60
    f.local_get(1).i32_const(5).i32_eq().if_()
    f.local_get(3).i32_const(60000)
    _i32_div_s(f).i32_const(60).i32_rem_s().ret()
    f.end()

    # part == 6: seconds = (rem_ms / 1000) % 60
    f.local_get(1).i32_const(6).i32_eq().if_()
    f.local_get(3).i32_const(1000)
    _i32_div_s(f).i32_const(60).i32_rem_s().ret()
    f.end()

    # part == 7: milliseconds = rem_ms % 1000
    f.local_get(1).i32_const(7).i32_eq().if_()
    f.local_get(3).i32_const(1000).i32_rem_s().ret()
    f.end()

    # part == 3: day of week = ((days + 4) % 7 + 7) % 7
    f.local_get(1).i32_const(3).i32_eq().if_()
    f.local_get(2).i32_const(4).i32_add().i32_const(7).i32_rem_s()
    f.i32_const(7).i32_add().i32_const(7).i32_rem_s().ret()
    f.end()

    # Howard Hinnant's civil_from_days(days) for parts 0..2
    # z = days + 719468
    f.local_get(2).i32_const(719468).i32_add().local_set(4)

    # era = (z >= 0 ? z : z - 146096) / 146097
    f.local_get(4).i32_const(0).i32_ge_s().if_(I32)
    f.local_get(4)
    f.else_()
    f.local_get(4).i32_const(146096).i32_sub()
    f.end()
    f.i32_const(146097)
    _i32_div_s(f).local_set(5)

    # doe = z - era * 146097
    f.local_get(4).local_get(5).i32_const(146097)
    _i32_mul(f).i32_sub().local_set(6)

    # yoe = (doe - doe/1460 + doe/36524 - doe/146096) / 365
    f.local_get(6)
    f.local_get(6).i32_const(1460)
    _i32_div_s(f).i32_sub()
    f.local_get(6).i32_const(36524)
    _i32_div_s(f).i32_add()
    f.local_get(6).i32_const(146096)
    _i32_div_s(f).i32_sub()
    f.i32_const(365)
    _i32_div_s(f).local_set(7)

    # y = yoe + era * 400
    f.local_get(7).local_get(5).i32_const(400)
    _i32_mul(f).i32_add().local_set(8)

    # doy = doe - (365*yoe + yoe/4 - yoe/100)
    f.local_get(6)
    f.local_get(7).i32_const(365)
    _i32_mul(f)
    f.local_get(7).i32_const(4)
    _i32_div_s(f).i32_add()
    f.local_get(7).i32_const(100)
    _i32_div_s(f).i32_sub()
    f.i32_sub().local_set(9)

    # mp = (5*doy + 2) / 153
    f.i32_const(5).local_get(9)
    _i32_mul(f).i32_const(2).i32_add().i32_const(153)
    _i32_div_s(f).local_set(10)

    # d = doy - (153*mp + 2) / 5 + 1
    f.local_get(9)
    f.i32_const(153).local_get(10)
    _i32_mul(f).i32_const(2).i32_add().i32_const(5)
    _i32_div_s(f).i32_sub().i32_const(1).i32_add().local_set(11)

    # m = mp + (mp < 10 ? 3 : -9)
    f.local_get(10)
    f.local_get(10).i32_const(10).i32_lt_s().if_(I32)
    f.i32_const(3)
    f.else_()
    f.i32_const(-9)
    f.end()
    f.i32_add().local_set(12)

    # y += (m <= 2)
    f.local_get(8).local_get(12).i32_const(2).i32_le_s().i32_add().local_set(8)

    # part == 0: y
    f.local_get(1).i32_const(0).i32_eq().if_()
    f.local_get(8).ret()
    f.end()

    # part == 1: m - 1
    f.local_get(1).i32_const(1).i32_eq().if_()
    f.local_get(12).i32_const(1).i32_sub().ret()
    f.end()

    # part == 2: d
    f.local_get(1).i32_const(2).i32_eq().if_()
    f.local_get(11).ret()
    f.end()

    f.i32_const(0)
    return f


# --- from stdlib_date_iso.py ---
"""Pure Wasm32 Date.prototype.toISOString stdlib function."""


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


# --- from stdlib_date_parse.py ---
"""Pure Wasm32 Date.parse (ISO-8601) stdlib function."""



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

# --- merged from stdlib_date_utcstr.py ---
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

# --- merged from stdlib_date_strs.py ---
_DATE_STR_BUF = 0x0500

_DAYS = ("Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat")
_MONTHS = (
    "Jan", "Feb", "Mar", "Apr", "May", "Jun",
    "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
)


def _emit_digits(f: WasmFunc, off: int, width: int) -> None:
    """Write `width` zero-padded ASCII decimal digits of local 1 (`v`) at `_DATE_STR_BUF + off`."""
    for i in range(width - 1, -1, -1):
        f.i32_const(_DATE_STR_BUF + off + i)
        f.local_get(1).i32_const(10).i32_rem_s().i32_const(48).i32_add()
        f.i32_store8()
        if i > 0:
            f.local_get(1).i32_const(10).op(0x6D).local_set(1)  # i32.div_s


def _emit_char(f: WasmFunc, off: int, ch: str) -> None:
    f.i32_const(_DATE_STR_BUF + off).i32_const(ord(ch)).i32_store8()


def _emit_table3(f: WasmFunc, off: int, names: tuple[str, ...]) -> None:
    """Write 3-char ASCII name selected by local 1 (`v`) at `_DATE_STR_BUF + off`."""
    for idx, name in enumerate(names):
        f.local_get(1).i32_const(idx).i32_eq().if_()
        for j, ch in enumerate(name):
            _emit_char(f, off + j, ch)
        f.end()


def build_stdlib_date_to_date_str(fn_date_part: int = FN_STDLIB_DATE_PART) -> WasmFunc:
    """(ms: f64) -> i32

    Formats UTC milliseconds `ms` as "DDD MMM DD YYYY" (15 ASCII bytes,
    e.g. "Thu Jan 01 1970") into scratch buffer 0x0500 and allocates a string
    via FN_STR_ALLOC.
    """
    # param 0: ms (f64)
    # local 1: v (i32)
    f = WasmFunc([F64], [I32], [(1, I32)])

    # day of week (part 3: 0=Sun..6=Sat) -> 3 chars at 0..2, ' ' at 3
    f.local_get(0).i32_const(3).call(fn_date_part).local_set(1)
    _emit_table3(f, 0, _DAYS)
    _emit_char(f, 3, " ")

    # month (part 1: 0=Jan..11=Dec) -> 3 chars at 4..6, ' ' at 7
    f.local_get(0).i32_const(1).call(fn_date_part).local_set(1)
    _emit_table3(f, 4, _MONTHS)
    _emit_char(f, 7, " ")

    # date (part 2: 1..31) -> 2 digits at 8..9, ' ' at 10
    f.local_get(0).i32_const(2).call(fn_date_part).local_set(1)
    _emit_digits(f, 8, 2)
    _emit_char(f, 10, " ")

    # year (part 0) -> 4 digits at 11..14
    f.local_get(0).i32_const(0).call(fn_date_part).local_set(1)
    _emit_digits(f, 11, 4)

    # return FN_STR_ALLOC(0x0500, 15)
    f.i32_const(_DATE_STR_BUF).i32_const(15).call(FN_STR_ALLOC)
    return f


def build_stdlib_date_to_time_str(fn_date_part: int = FN_STDLIB_DATE_PART) -> WasmFunc:
    """(ms: f64) -> i32

    Formats UTC milliseconds `ms` as "HH:MM:SS GMT" (12 ASCII bytes,
    e.g. "00:00:00 GMT") into scratch buffer 0x0500 and allocates a string
    via FN_STR_ALLOC.
    """
    # param 0: ms (f64)
    # local 1: v (i32)
    f = WasmFunc([F64], [I32], [(1, I32)])

    # hours (part 4) -> 2 digits at 0..1, ':' at 2
    f.local_get(0).i32_const(4).call(fn_date_part).local_set(1)
    _emit_digits(f, 0, 2)
    _emit_char(f, 2, ":")

    # minutes (part 5) -> 2 digits at 3..4, ':' at 5
    f.local_get(0).i32_const(5).call(fn_date_part).local_set(1)
    _emit_digits(f, 3, 2)
    _emit_char(f, 5, ":")

    # seconds (part 6) -> 2 digits at 6..7, " GMT" at 8..11
    f.local_get(0).i32_const(6).call(fn_date_part).local_set(1)
    _emit_digits(f, 6, 2)
    _emit_char(f, 8, " ")
    _emit_char(f, 9, "G")
    _emit_char(f, 10, "M")
    _emit_char(f, 11, "T")

    # return FN_STR_ALLOC(0x0500, 12)
    f.i32_const(_DATE_STR_BUF).i32_const(12).call(FN_STR_ALLOC)
    return f
