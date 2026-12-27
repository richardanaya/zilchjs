"""Pure Wasm32 Date stdlib functions (Howard Hinnant civil calendar algorithms)."""

from .wasm_emit import WasmFunc, I32, F64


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
