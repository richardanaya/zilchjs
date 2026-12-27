from .wasm_emit import WasmFunc, I32
from .layout import TAG_NUM

# ============================================================
# Pure ZeroLang Performance-Tier Safety Leaves (zero-store,
# branchless, total, 100% provable via `zero verify-wasm-leaf`
# & `zero prove` under zerolang-wasm32-leaf-v1)
# ============================================================


def build_leaf_loop_can_fast() -> WasmFunc:
    """leaf_loop_can_fast(i_tag: i32, acc_tag: i32, extra_tag: i32, cond_ok: i32) -> i32:
    Branchless, total fast counted-loop entry guard.
    Returns 1 iff ((i_tag ^ 3) | (acc_tag ^ 3) | (extra_tag ^ 3)) == 0 && cond_ok != 0
    (equivalently i_tag == TAG_NUM && acc_tag == TAG_NUM && extra_tag == TAG_NUM && cond_ok != 0),
    else 0.
    """
    f = WasmFunc([I32, I32, I32, I32], [I32], [])
    f.local_get(0).i32_const(TAG_NUM).i32_xor()
    f.local_get(1).i32_const(TAG_NUM).i32_xor().i32_or()
    f.local_get(2).i32_const(TAG_NUM).i32_xor().i32_or()
    f.i32_eqz()
    f.local_get(3).i32_const(0).i32_ne()
    f.i32_and()
    return f


def build_leaf_arr_idx_safe() -> WasmFunc:
    """leaf_arr_idx_safe(idx: i32, arr_len: i32) -> i32:
    Branchless, total array bounds-check safety guard.
    Returns 1 iff arr_len > 0 && idx >= 0 && idx < arr_len (signed i32), else 0.
    Implemented as (arr_len >_s 0) & (idx <_u arr_len), proved equivalent by Z3
    over all 32-bit inputs (never returns 1 for negative idx or arr_len <= 0).
    """
    f = WasmFunc([I32, I32], [I32], [])
    f.local_get(1).i32_const(0).i32_gt_s()
    f.local_get(0).local_get(1).i32_lt_u()
    f.i32_and()
    return f


def build_leaf_hot_fn_ok() -> WasmFunc:
    """leaf_hot_fn_ok(fn_id: i32, nlocs: i32, disallow_mask: i32, pure_flag: i32) -> i32:
    Branchless, total hot-tier numeric VM eligibility guard.
    Returns 1 iff 0 <= fn_id < 128 && 1 <= nlocs <= 8 && disallow_mask == 0 && pure_flag != 0
    (signed i32 bounds), else 0.
    Implemented as (fn_id <_u 128) & ((nlocs - 1) <_u 8) & (disallow_mask == 0) & (pure_flag != 0),
    proved equivalent by Z3 over all 32-bit inputs.
    """
    f = WasmFunc([I32, I32, I32, I32], [I32], [])
    f.local_get(0).i32_const(128).i32_lt_u()
    f.local_get(1).i32_const(1).i32_sub().i32_const(8).i32_lt_u().i32_and()
    f.local_get(2).i32_eqz().i32_and()
    f.local_get(3).i32_const(0).i32_ne().i32_and()
    return f


# ============================================================
# Formal Z3 Proof Specifications (zerolang-spec-v1)
# Signed 32-bit comparisons are encoded order-isomorphically
# over u32 via XOR 0x80000000 (matching specs/leaf_in_range.spec.json).
# ============================================================

def _lit(v: int) -> dict:
    return {"op": "lit", "sort": "u32", "v": v}


def _param(name: str) -> dict:
    return {"op": "param", "name": name}


def _res() -> dict:
    return {"op": "result", "name": "r"}


def _s32(expr: dict) -> dict:
    return {"op": "bitxor", "a": expr, "b": _lit(0x80000000)}


def _bool_range() -> dict:
    return {
        "op": "or",
        "args": [
            {"op": "eq", "a": _res(), "b": _lit(0)},
            {"op": "eq", "a": _res(), "b": _lit(1)},
        ],
    }


PERF_LEAF_SPECS = {
    "leaf_loop_can_fast": {
        "schema": "zerolang-spec-v1",
        "params": [
            {"name": "i_tag", "kind": "int", "sort": "u32"},
            {"name": "acc_tag", "kind": "int", "sort": "u32"},
            {"name": "extra_tag", "kind": "int", "sort": "u32"},
            {"name": "cond_ok", "kind": "int", "sort": "u32"},
        ],
        "returns": [{"name": "r", "sort": "u32"}],
        "requires": [],
        "ensures": [
            _bool_range(),
            {
                "op": "eq",
                "a": _res(),
                "b": {
                    "op": "ite",
                    "cond": {
                        "op": "and",
                        "args": [
                            {"op": "eq", "a": _param("i_tag"), "b": _lit(TAG_NUM)},
                            {"op": "eq", "a": _param("acc_tag"), "b": _lit(TAG_NUM)},
                            {"op": "eq", "a": _param("extra_tag"), "b": _lit(TAG_NUM)},
                            {"op": "ne", "a": _param("cond_ok"), "b": _lit(0)},
                        ],
                    },
                    "then": _lit(1),
                    "else": _lit(0),
                },
            },
        ],
    },
    "leaf_arr_idx_safe": {
        "schema": "zerolang-spec-v1",
        "params": [
            {"name": "idx", "kind": "int", "sort": "u32"},
            {"name": "arr_len", "kind": "int", "sort": "u32"},
        ],
        "returns": [{"name": "r", "sort": "u32"}],
        "requires": [],
        "ensures": [
            _bool_range(),
            {
                "op": "eq",
                "a": _res(),
                "b": {
                    "op": "ite",
                    "cond": {
                        "op": "and",
                        "args": [
                            {"op": "uge", "a": _s32(_param("idx")), "b": _s32(_lit(0))},
                            {"op": "ugt", "a": _s32(_param("arr_len")), "b": _s32(_lit(0))},
                            {"op": "ult", "a": _s32(_param("idx")), "b": _s32(_param("arr_len"))},
                        ],
                    },
                    "then": _lit(1),
                    "else": _lit(0),
                },
            },
            # Never returns 1 for negative idx (idx <_s 0 => r == 0)
            {
                "op": "or",
                "args": [
                    {"op": "uge", "a": _s32(_param("idx")), "b": _s32(_lit(0))},
                    {"op": "eq", "a": _res(), "b": _lit(0)},
                ],
            },
            # Never returns 1 for arr_len <=_s 0 (arr_len <=_s 0 => r == 0)
            {
                "op": "or",
                "args": [
                    {"op": "ugt", "a": _s32(_param("arr_len")), "b": _s32(_lit(0))},
                    {"op": "eq", "a": _res(), "b": _lit(0)},
                ],
            },
        ],
    },
    "leaf_hot_fn_ok": {
        "schema": "zerolang-spec-v1",
        "params": [
            {"name": "fn_id", "kind": "int", "sort": "u32"},
            {"name": "nlocs", "kind": "int", "sort": "u32"},
            {"name": "disallow_mask", "kind": "int", "sort": "u32"},
            {"name": "pure_flag", "kind": "int", "sort": "u32"},
        ],
        "returns": [{"name": "r", "sort": "u32"}],
        "requires": [],
        "ensures": [
            _bool_range(),
            {
                "op": "eq",
                "a": _res(),
                "b": {
                    "op": "ite",
                    "cond": {
                        "op": "and",
                        "args": [
                            {"op": "uge", "a": _s32(_param("fn_id")), "b": _s32(_lit(0))},
                            {"op": "ult", "a": _s32(_param("fn_id")), "b": _s32(_lit(128))},
                            {"op": "uge", "a": _s32(_param("nlocs")), "b": _s32(_lit(1))},
                            {"op": "ule", "a": _s32(_param("nlocs")), "b": _s32(_lit(8))},
                            {"op": "eq", "a": _param("disallow_mask"), "b": _lit(0)},
                            {"op": "ne", "a": _param("pure_flag"), "b": _lit(0)},
                        ],
                    },
                    "then": _lit(1),
                    "else": _lit(0),
                },
            },
        ],
    },
}
