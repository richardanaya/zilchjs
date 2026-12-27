"""Pure Wasm32 Math helpers: asinh, acosh, atanh."""

from .layout import FN_LEAF_MATH_LOG
from .wasm_emit import F64, WasmFunc


def build_leaf_math_asinh(fn_log: int = FN_LEAF_MATH_LOG) -> WasmFunc:
    """(x: f64) -> f64: Math.asinh(x) = -log(-x + sqrt(x*x + 1)) if x < 0 else log(x + sqrt(x*x + 1))."""
    f = WasmFunc([F64], [F64], [])
    f.local_get(0).f64_const(0.0).f64_lt().if_(F64)
    f.local_get(0).f64_neg()
    f.local_get(0).local_get(0).f64_mul().f64_const(1.0).f64_add().f64_sqrt()
    f.f64_add().call(fn_log).f64_neg()
    f.else_()
    f.local_get(0)
    f.local_get(0).local_get(0).f64_mul().f64_const(1.0).f64_add().f64_sqrt()
    f.f64_add().call(fn_log)
    f.end()
    return f


def build_leaf_math_acosh(fn_log: int = FN_LEAF_MATH_LOG) -> WasmFunc:
    """(x: f64) -> f64: Math.acosh(x) = NaN if x < 1 else log(x + sqrt(x*x - 1))."""
    f = WasmFunc([F64], [F64], [])
    f.local_get(0).f64_const(1.0).f64_lt().if_(F64)
    f.f64_const(0.0).f64_const(0.0).f64_div()
    f.else_()
    f.local_get(0)
    f.local_get(0).local_get(0).f64_mul().f64_const(1.0).f64_sub().f64_sqrt()
    f.f64_add().call(fn_log)
    f.end()
    return f


def build_leaf_math_atanh(fn_log: int = FN_LEAF_MATH_LOG) -> WasmFunc:
    """(x: f64) -> f64: Math.atanh(x) = 0.5 * log((1 + x) / (1 - x)) with domain/pole checks."""
    f = WasmFunc([F64], [F64], [])

    f.local_get(0).f64_abs().f64_const(1.0).f64_gt().if_()
    f.f64_const(0.0).f64_const(0.0).f64_div().ret()
    f.end()

    f.local_get(0).f64_const(1.0).f64_eq().if_()
    f.f64_const(1.0).f64_const(0.0).f64_div().ret()
    f.end()

    f.local_get(0).f64_const(-1.0).f64_eq().if_()
    f.f64_const(-1.0).f64_const(0.0).f64_div().ret()
    f.end()

    f.f64_const(0.5)
    f.f64_const(1.0).local_get(0).f64_add()
    f.f64_const(1.0).local_get(0).f64_sub()
    f.f64_div().call(fn_log).f64_mul()
    return f
