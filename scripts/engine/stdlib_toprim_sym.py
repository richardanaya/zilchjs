"""ES6 ToPrimitive `[Symbol.toPrimitive]` lookup helper.

Standalone stdlib module. Does not modify existing engine files.

Provides:
  - `emit_find_symbol_toprimitive(f, obj_local, slot_local, sym_key=WELLKNOWN_SYM_TO_PRIMITIVE)`
  - `build_stdlib_find_prim_v2(sym_key=WELLKNOWN_SYM_TO_PRIMITIVE)`

Matches the exact calling convention and object property table layout of
`FN_STDLIB_FIND_PRIM_METHOD` (`build_stdlib_find_prim_method` in
`scripts/engine/stdlib_object.py`):
  - Signature: `(obj_id: i32, prefer_str: i32) -> i32`
  - Returns `fn_id` (or `128 + clos_id` for closures) if a `TAG_FN` method is
    found, else `-1`.
  - Checks `[Symbol.toPrimitive]` (well-known symbol ID `1`, see
    `scripts/engine/expr_wellknown_sym.py`) via `FN_LEAF_PROTO_LOOKUP` BEFORE
    falling back to `valueOf` / `toString` (per ES6 §7.1.1 `ToPrimitive`).

Wiring instructions for `scripts/engine/stdlib_object.py` (or `build_wasm.py`):
  1. Import `build_stdlib_find_prim_v2` (or `emit_find_symbol_toprimitive`):
       from .stdlib_toprim_sym import build_stdlib_find_prim_v2
  2. Replace `build_stdlib_find_prim_method()` with `build_stdlib_find_prim_v2()`
     when registering `FN_STDLIB_FIND_PRIM_METHOD`.
"""

from .wasm_emit import WasmFunc, I32
from .layout import (
    TAG_FN,
    OBJ_PTAG_BASE,
    OBJ_PVAL_BASE,
    FN_INTERN_IDENT,
    FN_LEAF_PROTO_LOOKUP,
)

# Standalone defaults matching stdlib_object.py
TOPRIM_SCRATCH = 0x2F700
WELLKNOWN_SYM_TO_PRIMITIVE = 1


def emit_find_symbol_toprimitive(
    f: WasmFunc,
    obj_local: int,
    slot_local: int,
    sym_key: int = WELLKNOWN_SYM_TO_PRIMITIVE,
    sym_local: int | None = None,
) -> None:
    """Emit WASM instructions to look up `[Symbol.toPrimitive]` on `obj_local`.

    Uses `FN_LEAF_PROTO_LOOKUP(obj_id, key)` to walk the prototype chain of
    `obj_local` and inspect `OBJ_PTAG_BASE[slot]` / `OBJ_PVAL_BASE[slot]`.
    If a `TAG_FN` property is found, truncates its f64 payload to i32 (`fn_id`,
    or `128 + clos_id` for closures) and returns immediately via `ret`.

    Args:
        f: Target `WasmFunc` (must return `I32`).
        obj_local: Local index holding `obj_id: i32`.
        slot_local: Scratch `i32` local index for the flat property slot.
        sym_key: Constant `u8` property key for `Symbol.toPrimitive`
            (defaults to `WELLKNOWN_SYM_TO_PRIMITIVE = 1`). Ignored when
            `sym_local` is provided.
        sym_local: Optional local index holding a runtime-computed symbol key.
    """
    f.local_get(obj_local)
    if sym_local is not None:
        f.local_get(sym_local)
    else:
        f.i32_const(sym_key)
    f.call(FN_LEAF_PROTO_LOOKUP).local_tee(slot_local)
    f.i32_const(0).i32_ge_s().if_()
    f.i32_const(OBJ_PTAG_BASE).local_get(slot_local).i32_add().i32_load8_u()
    f.i32_const(TAG_FN).i32_eq().if_()
    f.i32_const(OBJ_PVAL_BASE).local_get(slot_local).i32_const(3).i32_shl().i32_add()
    f.f64_load().i32_trunc_f64_s().ret()
    f.end().end()


def build_stdlib_find_prim_v2(
    sym_key: int = WELLKNOWN_SYM_TO_PRIMITIVE,
) -> WasmFunc:
    """stdlib_find_prim_v2(obj_id: i32, prefer_str: i32) -> i32.

    Drop-in replacement for `FN_STDLIB_FIND_PRIM_METHOD` (`build_stdlib_find_prim_method`):
      1. Checks `[Symbol.toPrimitive]` (`sym_key`, default `1`) on `obj_id`
         (and its prototype chain via `FN_LEAF_PROTO_LOOKUP`) first.
      2. Falls back to `valueOf` / `toString` based on `prefer_str`:
         - `prefer_str == 0`: tries `"valueOf"`, falls back to `"toString"`
         - `prefer_str != 0`: tries `"toString"`, falls back to `"valueOf"`

    Returns `fn_id` (or `128 + clos_id` for closures) if a `TAG_FN` method is
    found, else `-1`.
    """
    # params: 0=OBJ, 1=PREFER_STR; locals: 2=SYM, 3=SLOT
    f = WasmFunc([I32, I32], [I32], [(2, I32)])
    OBJ, PREFER_STR, SYM, SLOT = 0, 1, 2, 3

    # 1. Check [Symbol.toPrimitive] first (takes precedence over valueOf/toString)
    emit_find_symbol_toprimitive(f, OBJ, SLOT, sym_key=sym_key)

    # 2. Helper to look up a method by ASCII name
    def emit_try_method(name: str):
        for idx, ch in enumerate(name.encode("ascii")):
            f.i32_const(TOPRIM_SCRATCH + idx).i32_const(ch).i32_store8()
        f.i32_const(TOPRIM_SCRATCH).i32_const(len(name)).call(FN_INTERN_IDENT).local_set(SYM)
        f.local_get(OBJ).local_get(SYM).call(FN_LEAF_PROTO_LOOKUP).local_tee(SLOT)
        f.i32_const(0).i32_ge_s().if_()
        f.i32_const(OBJ_PTAG_BASE).local_get(SLOT).i32_add().i32_load8_u()
        f.i32_const(TAG_FN).i32_eq().if_()
        f.i32_const(OBJ_PVAL_BASE).local_get(SLOT).i32_const(3).i32_shl().i32_add()
        f.f64_load().i32_trunc_f64_s().ret()
        f.end().end()

    # Also check interned "toPrimitive" key (stored by OP_INIT_PROP_DYN for [Symbol.toPrimitive])
    emit_try_method("toPrimitive")

    f.local_get(PREFER_STR).if_()
    emit_try_method("toString")
    emit_try_method("valueOf")
    f.else_()
    emit_try_method("valueOf")
    emit_try_method("toString")
    f.end()

    f.i32_const(-1)
    return f
