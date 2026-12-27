"""Pure Wasm32 Math helpers: log2, log10, cbrt, hypot, atan."""

from .layout import FN_LEAF_MATH_LOG
from .wasm_emit import F64, I32, WasmFunc

LOG2E = 1.4426950408889634     # 1 / ln(2)
LOG10E = 0.4342944819032518    # 1 / ln(10)
PI_4 = 0.7853981633974483      # pi / 4
PI_2 = 1.5707963267948966      # pi / 2
TAN_PI_8 = 0.41421356237309503 # sqrt(2) - 1


def build_leaf_math_log2(fn_log: int = FN_LEAF_MATH_LOG) -> WasmFunc:
    """(x: f64) -> f64: Math.log2(x) = ln(x) * LOG2E."""
    f = WasmFunc([F64], [F64], [])
    f.local_get(0).call(fn_log).f64_const(LOG2E).f64_mul()
    return f


def build_leaf_math_log10(fn_log: int = FN_LEAF_MATH_LOG) -> WasmFunc:
    """(x: f64) -> f64: Math.log10(x) = ln(x) * LOG10E."""
    f = WasmFunc([F64], [F64], [])
    f.local_get(0).call(fn_log).f64_const(LOG10E).f64_mul()
    return f


def build_leaf_math_cbrt() -> WasmFunc:
    """(x: f64) -> f64: Math.cbrt(x) via 20 Newton-Raphson iterations."""
    # locals: 0=x(f64), 1=a(f64), 2=y(f64), 3=neg(i32), 4=i(i32)
    f = WasmFunc([F64], [F64], [(2, F64), (2, I32)])

    # if x == 0.0: return 0.0
    f.local_get(0).f64_const(0.0).f64_eq().if_()
    f.f64_const(0.0).ret()
    f.end()

    # neg = x < 0.0
    f.local_get(0).f64_const(0.0).f64_lt().local_set(3)
    # a = abs(x)
    f.local_get(0).f64_abs().local_tee(1)

    # y = a if a < 1.0 else 1.0
    f.f64_const(1.0).f64_lt().if_(F64)
    f.local_get(1)
    f.else_()
    f.f64_const(1.0)
    f.end().local_set(2)

    # i = 0; loop 20 times: y = (2.0 * y + a / (y * y)) / 3.0
    f.i32_const(0).local_set(4)
    f.block().loop()
    f.local_get(4).i32_const(20).i32_ge_s().br_if(1)
    f.f64_const(2.0).local_get(2).f64_mul()
    f.local_get(1).local_get(2).local_get(2).f64_mul().f64_div()
    f.f64_add().f64_const(3.0).f64_div().local_set(2)
    f.local_get(4).i32_const(1).i32_add().local_set(4)
    f.br(0)
    f.end().end()

    # return -y if neg else y
    f.local_get(3).if_(F64)
    f.local_get(2).f64_neg()
    f.else_()
    f.local_get(2)
    f.end()
    return f


def build_leaf_math_hypot() -> WasmFunc:
    """(a: f64, b: f64) -> f64: Math.hypot(a, b) = sqrt(a*a + b*b)."""
    f = WasmFunc([F64, F64], [F64], [])
    f.local_get(0).local_get(0).f64_mul()
    f.local_get(1).local_get(1).f64_mul()
    f.f64_add().f64_sqrt()
    return f


def build_leaf_math_atan() -> WasmFunc:
    """(x: f64) -> f64: Math.atan(x) via range reduction + odd Taylor series."""
    # locals: 0=x(f64), 1=a(f64), 2=t(f64), 3=t2(f64), 4=res(f64),
    #         5=neg(i32), 6=inv(i32), 7=shift(i32)
    f = WasmFunc([F64], [F64], [(4, F64), (3, I32)])

    # neg = x < 0.0; a = abs(x)
    f.local_get(0).f64_const(0.0).f64_lt().local_set(5)
    f.local_get(0).f64_abs().local_set(1)

    # if a > 1.0: a = 1.0 / a; inv = 1
    f.local_get(1).f64_const(1.0).f64_gt().if_()
    f.f64_const(1.0).local_get(1).f64_div().local_set(1)
    f.i32_const(1).local_set(6)
    f.end()

    # if a > tan(pi/8): t = (a - 1.0) / (a + 1.0); shift = 1 else t = a
    f.local_get(1).f64_const(TAN_PI_8).f64_gt().if_()
    f.local_get(1).f64_const(1.0).f64_sub()
    f.local_get(1).f64_const(1.0).f64_add().f64_div().local_set(2)
    f.i32_const(1).local_set(7)
    f.else_()
    f.local_get(1).local_set(2)
    f.end()

    # t2 = t * t
    f.local_get(2).local_get(2).f64_mul().local_set(3)

    # Horner form of t - t^3/3 + t^5/5 - t^7/7 + t^9/9 - t^11/11
    f.f64_const(-1.0 / 11.0)
    f.local_get(3).f64_mul().f64_const(1.0 / 9.0).f64_add()
    f.local_get(3).f64_mul().f64_const(-1.0 / 7.0).f64_add()
    f.local_get(3).f64_mul().f64_const(1.0 / 5.0).f64_add()
    f.local_get(3).f64_mul().f64_const(-1.0 / 3.0).f64_add()
    f.local_get(3).f64_mul().f64_const(1.0).f64_add()
    f.local_get(2).f64_mul().local_set(4)

    # if shift: res = pi/4 + res
    f.local_get(7).if_()
    f.f64_const(PI_4).local_get(4).f64_add().local_set(4)
    f.end()

    # if inv: res = pi/2 - res
    f.local_get(6).if_()
    f.f64_const(PI_2).local_get(4).f64_sub().local_set(4)
    f.end()

    # return -res if neg else res
    f.local_get(5).if_(F64)
    f.local_get(4).f64_neg()
    f.else_()
    f.local_get(4)
    f.end()
    return f
