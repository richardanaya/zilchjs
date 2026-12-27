"""Pure Wasm32 Math helpers: atan2, asin, acos."""

from .layout import FN_LEAF_MATH_ATAN
from .wasm_emit import F64, WasmFunc

PI = 3.141592653589793
PI_2 = 1.5707963267948966  # pi / 2


def build_leaf_math_atan2(fn_atan: int = FN_LEAF_MATH_ATAN) -> WasmFunc:
    """(y: f64, x: f64) -> f64: Math.atan2(y, x)."""
    # locals: 0=y(f64), 1=x(f64)
    f = WasmFunc([F64, F64], [F64], [])

    # if x > 0.0: return atan(y / x)
    f.local_get(1).f64_const(0.0).f64_gt().if_()
    f.local_get(0).local_get(1).f64_div().call(fn_atan).ret()
    f.end()

    # if x < 0.0: return atan(y / x) + pi if y >= 0.0 else atan(y / x) - pi
    f.local_get(1).f64_const(0.0).f64_lt().if_()
    f.local_get(0).local_get(1).f64_div().call(fn_atan)
    f.local_get(0).f64_const(0.0).f64_ge().if_(F64)
    f.f64_const(PI)
    f.else_()
    f.f64_const(-PI)
    f.end()
    f.f64_add().ret()
    f.end()

    # if x == 0.0: if y > 0.0 -> pi/2; if y < 0.0 -> -pi/2; else -> 0.0
    f.local_get(1).f64_const(0.0).f64_eq().if_()
    f.local_get(0).f64_const(0.0).f64_gt().if_()
    f.f64_const(PI_2).ret()
    f.end()
    f.local_get(0).f64_const(0.0).f64_lt().if_()
    f.f64_const(-PI_2).ret()
    f.end()
    f.f64_const(0.0).ret()
    f.end()

    # x is NaN -> return NaN
    f.f64_const(0.0).f64_const(0.0).f64_div()
    return f


def build_leaf_math_asin(fn_atan: int = FN_LEAF_MATH_ATAN) -> WasmFunc:
    """(x: f64) -> f64: Math.asin(x) = atan(x / sqrt(1 - x*x))."""
    # locals: 0=x(f64)
    f = WasmFunc([F64], [F64], [])

    # if x > 1.0 or x < -1.0: return NaN
    f.local_get(0).f64_const(1.0).f64_gt()
    f.local_get(0).f64_const(-1.0).f64_lt()
    f.i32_or().if_()
    f.f64_const(0.0).f64_const(0.0).f64_div().ret()
    f.end()

    # if x == 1.0: return pi/2
    f.local_get(0).f64_const(1.0).f64_eq().if_()
    f.f64_const(PI_2).ret()
    f.end()

    # if x == -1.0: return -pi/2
    f.local_get(0).f64_const(-1.0).f64_eq().if_()
    f.f64_const(-PI_2).ret()
    f.end()

    # return atan(x / sqrt(1.0 - x * x))
    f.local_get(0)
    f.f64_const(1.0).local_get(0).local_get(0).f64_mul().f64_sub().f64_sqrt()
    f.f64_div().call(fn_atan)
    return f


def build_leaf_math_acos(fn_atan: int = FN_LEAF_MATH_ATAN) -> WasmFunc:
    """(x: f64) -> f64: Math.acos(x) = pi/2 - atan(x / sqrt(1 - x*x))."""
    # locals: 0=x(f64)
    f = WasmFunc([F64], [F64], [])

    # if x > 1.0 or x < -1.0: return NaN
    f.local_get(0).f64_const(1.0).f64_gt()
    f.local_get(0).f64_const(-1.0).f64_lt()
    f.i32_or().if_()
    f.f64_const(0.0).f64_const(0.0).f64_div().ret()
    f.end()

    # if x == 1.0: return 0.0
    f.local_get(0).f64_const(1.0).f64_eq().if_()
    f.f64_const(0.0).ret()
    f.end()

    # if x == -1.0: return pi
    f.local_get(0).f64_const(-1.0).f64_eq().if_()
    f.f64_const(PI).ret()
    f.end()

    # return pi/2 - atan(x / sqrt(1.0 - x * x))
    f.f64_const(PI_2)
    f.local_get(0)
    f.f64_const(1.0).local_get(0).local_get(0).f64_mul().f64_sub().f64_sqrt()
    f.f64_div().call(fn_atan)
    f.f64_sub()
    return f
