"""Standalone VM helper for own properties on `TAG_FN` values.

Allows own properties (e.g. `assert.throws = ...`, `f.valueOf = ...`) to be
stored and read on `TAG_FN` values without colliding with `OBJ_*` (`obj_id`),
while preserving `fn.length` (`FN_ARGC_BASE[fn_id]`) when reading `"length"`.

Memory layout in free Page 2 space (`0x1D300..0x1E7FF`, after `FN_PROTO_BASE`
`0x1D200..0x1D2FF` and well before `CLOS_FN_BASE` `0x1FC00`):
  - `FN_PLEN_BASE = 0x1D300`  # u8[128]  (0x1D300..0x1D37F): prop count per fn_slot
  - `FN_PKEY_BASE = 0x1D380`  # u8[512]  (0x1D380..0x1D57F): 128 fns * 4 props sym_id
  - `FN_PTAG_BASE = 0x1D580`  # u8[512]  (0x1D580..0x1D77F): 128 fns * 4 props tag
  - `FN_PVAL_BASE = 0x1D800`  # f64[512] (0x1D800..0x1E7FF): 128 fns * 4 props val

Wiring instructions for `scripts/engine/vm.py`:
  1. Import:
       from .vm_fn_props import emit_vm_fn_get_prop, emit_vm_fn_set_prop
  2. In `OP_GET_PROP` (op 36), right after `emit_vm_proxy_get(...)` (or inside
     the non-`TAG_OBJ` branch):
       emit_vm_fn_get_prop(f, L, lambda: f.br(NUM_OPS - 36 + 2))
     (`br_dispatch` is called at nesting depth +1 inside `if (TA == TAG_FN)`.)
  3. In `emit_set_prop_body` (`OP_SET_PROP` op 37 / `OP_INIT_PROP` op 38),
     right after `emit_vm_proxy_set(...)`:
       emit_vm_fn_set_prop(f, L, lambda: f.br(NUM_OPS - op_num + 2), keep_obj=keep_obj)
     (`br_dispatch` is called at nesting depth +1 inside `if (tag == TAG_FN)`.)
"""

from .wasm_emit import WasmFunc, I32
from .layout import (
    TAG_UNDEF,
    TAG_NUM,
    TAG_STR,
    TAG_FN,
    TAG_STACK_BASE,
    VAL_STACK_BASE,
    SYM_OFF_BASE,
    SYM_LEN_BASE,
    FN_ARGC_BASE,
    FN_NAME_STR_BASE,
    CLOS_FN_BASE,
    FN_INTERN_IDENT,
    FN_STR_ALLOC,
    TOPRIM_SCRATCH,
)
from .vm_toprim_sym_hint import TOPRIM_CALL_KIND_ADDR, TOPRIM_KIND_ORDINARY

# Dedicated DOD table in free Page 2 memory (0x1D300..0x1E7FF)
FN_PROP_MAX_FNS = 128
FN_PROP_MAX_PROPS = 4
FN_PROP_SHIFT = 2  # log2(FN_PROP_MAX_PROPS)

FN_PLEN_BASE = 0x1D300  # u8[128]  (0x1D300..0x1D37F)
FN_PKEY_BASE = 0x1D380  # u8[512]  (0x1D380..0x1D57F)
FN_PTAG_BASE = 0x1D580  # u8[512]  (0x1D580..0x1D77F)
FN_PVAL_BASE = 0x1D800  # f64[512] (0x1D800..0x1E7FF, 8-byte aligned)


def _emit_resolve_fn_slot(f: WasmFunc, raw_fn_local: int, out_slot_local: int) -> None:
    """Resolve `raw_fn_local` (plain `fn_id` or closure `128 + clos_id`) to `0..127`."""
    f.local_get(raw_fn_local).i32_const(128).i32_ge_s()
    f.local_get(raw_fn_local).i32_const(256).i32_lt_s().i32_and().if_(I32)
    f.i32_const(CLOS_FN_BASE).local_get(raw_fn_local).i32_const(128).i32_sub().i32_add().i32_load8_u()
    f.else_()
    f.local_get(raw_fn_local)
    f.end()
    f.i32_const(FN_PROP_MAX_FNS - 1).i32_and().local_set(out_slot_local)


def emit_vm_fn_get_prop(f: WasmFunc, L: dict, br_dispatch) -> None:
    """Emit `OP_GET_PROP` fast-path for `TAG_FN` values.

    Expects VM locals as set at the start of `OP_GET_PROP`:
      - `IDX`: property `sym_id`
      - `RESI`: `SP - 1` (stack slot of receiver, overwritten with result)
      - `TA`: receiver tag (`TAG_STACK_BASE[RESI]`)
      - `ARGC`: receiver payload (`i32(VAL_STACK_BASE[RESI])`)

    Looks up `IDX` in the dedicated `FN_P*` table first (so own overrides like
    `static name()` or `fn.name = ...` take precedence). If not found:
      - `"length"` -> `(TAG_NUM, FN_ARGC_BASE[fn_slot])`
      - `"name"`   -> `(TAG_STR, FN_NAME_STR_BASE[fn_slot])` if `>= 0`, else `""`
      - otherwise  -> `(TAG_UNDEF, 0.0)`
    Calls `br_dispatch()` at nesting depth +1 (inside `if (TA == TAG_FN)`).
    """
    IDX = L["IDX"]
    TA = L["TA"]
    TB = L["TB"]
    RESI = L["RESI"]
    ARGC = L["ARGC"]
    K = L["K"]
    PSYM = L["PSYM"]

    f.local_get(TA).i32_const(TAG_FN).i32_eq().if_()
    # Resolve fn_slot (0..127) into ARGC (preserving resolved fn_id for FN_ARGC_BASE / FN_NAME_STR_BASE)
    _emit_resolve_fn_slot(f, ARGC, ARGC)
    f.i32_const(FN_PLEN_BASE).local_get(ARGC).i32_add().i32_load8_u().local_set(TB)
    f.local_get(ARGC).i32_const(FN_PROP_SHIFT).i32_shl().local_set(PSYM)
    f.i32_const(0).local_set(K)

    f.block()  # $done
    f.block()  # $not_found
    f.loop()
    f.local_get(K).local_get(TB).i32_ge_s().br_if(1)
    f.i32_const(FN_PKEY_BASE).local_get(PSYM).local_get(K).i32_add().i32_add().i32_load8_u()
    f.local_get(IDX).i32_eq().if_()
    # Found own property on function
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add()
    f.i32_const(FN_PTAG_BASE).local_get(PSYM).local_get(K).i32_add().i32_add().i32_load8_u().i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add()
    f.i32_const(FN_PVAL_BASE).local_get(PSYM).local_get(K).i32_add().i32_const(3).i32_shl().i32_add()
    f.f64_load().f64_store()
    f.br(3)  # break $done
    f.end()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()  # end loop, $not_found

    # Not found in own props: check if property name is "length" (len=6, 'l'=108, 'h'=104)
    f.i32_const(SYM_LEN_BASE).local_get(IDX).i32_const(2).i32_shl().i32_add().i32_load().i32_const(6).i32_eq()
    f.i32_const(SYM_OFF_BASE).local_get(IDX).i32_const(2).i32_shl().i32_add().i32_load().local_tee(K)
    f.i32_load8_u().i32_const(108).i32_eq().i32_and()
    f.local_get(K).i32_const(5).i32_add().i32_load8_u().i32_const(104).i32_eq().i32_and().if_()
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_NUM).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add()
    f.i32_const(FN_ARGC_BASE).local_get(ARGC).i32_add().i32_load8_u().f64_convert_i32_s().f64_store()
    f.else_()
    # Check if property name is "name" (len=4, 'n'=110, 'a'=97, 'm'=109, 'e'=101)
    f.i32_const(SYM_LEN_BASE).local_get(IDX).i32_const(2).i32_shl().i32_add().i32_load().i32_const(4).i32_eq()
    f.local_get(K).i32_load8_u().i32_const(110).i32_eq().i32_and()
    f.local_get(K).i32_const(1).i32_add().i32_load8_u().i32_const(97).i32_eq().i32_and()
    f.local_get(K).i32_const(2).i32_add().i32_load8_u().i32_const(109).i32_eq().i32_and()
    f.local_get(K).i32_const(3).i32_add().i32_load8_u().i32_const(101).i32_eq().i32_and().if_()
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_STR).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add()
    f.i32_const(FN_NAME_STR_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().local_tee(K)
    f.i32_const(0).i32_ge_s().if_(I32)
    f.local_get(K)
    f.else_()
    f.i32_const(0).i32_const(0).call(FN_STR_ALLOC)
    f.end()
    f.f64_convert_i32_s().f64_store()
    f.else_()
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_UNDEF).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_const(0.0).f64_store()
    f.end()
    f.end()
    f.end()  # end $done

    if br_dispatch is not None:
        br_dispatch()
    f.end()  # end if (TA == TAG_FN)


def _emit_fn_try_own_method(f: WasmFunc, L: dict, name: str, found_br_depth: int) -> None:
    """Search own props of resolved `fn_slot` (already in `IDX`) for `TAG_FN` method `name`.

    Clobbers ONLY `PSYM` and `K`. Preserves `IDX` and all operand locals
    (`TA`, `VA`, `TB`, `VB`, `RESI`, `SP`, `ARGC`).
    If found, stores `fn_id` in `PSYM`, resets `TOPRIM_CALL_KIND_ADDR = 0`, and
    branches `found_br_depth + 4` out (escaping the enclosing target block).
    """
    IDX = L["IDX"]
    PSYM = L["PSYM"]
    K = L["K"]

    for i, ch in enumerate(name.encode("ascii")):
        f.i32_const(TOPRIM_SCRATCH + i).i32_const(ch).i32_store8()
    f.i32_const(TOPRIM_SCRATCH).i32_const(len(name)).call(FN_INTERN_IDENT).local_set(PSYM)

    f.i32_const(0).local_set(K)
    f.block()  # depth +1
    f.loop()   # depth +2
    f.local_get(K).i32_const(FN_PLEN_BASE).local_get(IDX).i32_add().i32_load8_u().i32_ge_s().br_if(1)
    f.i32_const(FN_PKEY_BASE).local_get(IDX).i32_const(FN_PROP_SHIFT).i32_shl().local_get(K).i32_add().i32_add().i32_load8_u()
    f.local_get(PSYM).i32_eq().if_()  # depth +3
    f.i32_const(FN_PTAG_BASE).local_get(IDX).i32_const(FN_PROP_SHIFT).i32_shl().local_get(K).i32_add().i32_add().i32_load8_u()
    f.i32_const(TAG_FN).i32_eq().if_()  # depth +4
    f.i32_const(FN_PVAL_BASE).local_get(IDX).i32_const(FN_PROP_SHIFT).i32_shl().local_get(K).i32_add().i32_const(3).i32_shl().i32_add()
    f.f64_load().i32_trunc_f64_s().local_set(PSYM)
    f.i32_const(TOPRIM_CALL_KIND_ADDR).i32_const(TOPRIM_KIND_ORDINARY).i32_store8()
    f.br(found_br_depth + 4)
    f.end()
    f.end()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()


def emit_vm_fn_find_named(f: WasmFunc, L: dict, fn_val_local: int, name: str) -> None:
    """Search own properties of a `TAG_FN` value for a single `TAG_FN` method `name`.

    Leaves the found `fn_id` in `PSYM`, or `-1` if none found.
    Preserves `fn_val_local` (when not `IDX`/`K`/`PSYM`) and all operand locals
    (`TA`, `VA`, `TB`, `VB`, `RESI`, `SP`, `ARGC`).
    """
    IDX = L["IDX"]
    PSYM = L["PSYM"]

    f.i32_const(-1).local_set(PSYM)
    _emit_resolve_fn_slot(f, fn_val_local, IDX)
    f.i32_const(FN_PLEN_BASE).local_get(IDX).i32_add().i32_load8_u().if_()
    f.block()  # $done
    _emit_fn_try_own_method(f, L, name, found_br_depth=0)
    f.i32_const(-1).local_set(PSYM)
    f.end()
    f.end()


def emit_vm_fn_find_prim(f: WasmFunc, L: dict, fn_val_local: int, prefer_str_val=None) -> None:
    """Search own properties of a `TAG_FN` value for `valueOf` / `toString` ToPrimitive methods.

    Resolves `fn_slot` for `fn_val_local` (plain `fn_id` or closure `128 + clos_id`),
    checks own properties in `FN_PKEY_BASE[fn_slot*4 .. +FN_PLEN_BASE[fn_slot]]`:
      - `prefer_str == 0` / falsy / `None`: tries `"valueOf"` first, then `"toString"`.
      - `prefer_str == 1` / truthy: tries `"toString"` first, then `"valueOf"`.
      - callable `prefer_str_val`: emits runtime i32 condition selecting order.
    Leaves the found `TAG_FN` `fn_id` in `PSYM` (and resets `TOPRIM_CALL_KIND_ADDR = 0`),
    or `-1` if none found. Preserves `fn_val_local` (`ARGC`) and operand locals
    (`TA`, `VA`, `TB`, `VB`, `RESI`, `SP`).
    """
    IDX = L["IDX"]
    PSYM = L["PSYM"]

    f.i32_const(-1).local_set(PSYM)
    _emit_resolve_fn_slot(f, fn_val_local, IDX)
    f.i32_const(FN_PLEN_BASE).local_get(IDX).i32_add().i32_load8_u().if_()
    f.block()  # $done
    if prefer_str_val is None:
        _emit_fn_try_own_method(f, L, "valueOf", found_br_depth=0)
        _emit_fn_try_own_method(f, L, "toString", found_br_depth=0)
        f.i32_const(-1).local_set(PSYM)
    elif callable(prefer_str_val):
        prefer_str_val()
        f.if_()
        _emit_fn_try_own_method(f, L, "toString", found_br_depth=1)
        _emit_fn_try_own_method(f, L, "valueOf", found_br_depth=1)
        f.else_()
        _emit_fn_try_own_method(f, L, "valueOf", found_br_depth=1)
        _emit_fn_try_own_method(f, L, "toString", found_br_depth=1)
        f.end()
        f.i32_const(-1).local_set(PSYM)
    elif prefer_str_val:
        _emit_fn_try_own_method(f, L, "toString", found_br_depth=0)
        _emit_fn_try_own_method(f, L, "valueOf", found_br_depth=0)
        f.i32_const(-1).local_set(PSYM)
    else:
        _emit_fn_try_own_method(f, L, "valueOf", found_br_depth=0)
        _emit_fn_try_own_method(f, L, "toString", found_br_depth=0)
        f.i32_const(-1).local_set(PSYM)
    f.end()  # end $done
    f.end()  # end if (plen > 0)


def emit_vm_fn_set_prop(f: WasmFunc, L: dict, br_dispatch, keep_obj: bool = False) -> None:
    """Emit `OP_SET_PROP` / `OP_INIT_PROP` fast-path for `TAG_FN` values.

    Expects VM locals as set at the start of `emit_set_prop_body`:
      - `IDX`: property `sym_id`
      - `(TA, VA)`: value to assign
      - `RESI`: `SP - 1` (stack slot of receiver)
      - `ARGC`: receiver payload (`i32(VAL_STACK_BASE[RESI])`)

    If `TAG_STACK_BASE[RESI] == TAG_FN`, updates an existing own property or
    appends a new one (up to `FN_PROP_MAX_PROPS = 4`) in the dedicated `FN_P*`
    table without touching `OBJ_*`. When `keep_obj` is False, replaces `RESI`
    with `(TA, VA)`. Calls `br_dispatch()` at nesting depth +1.
    """
    IDX = L["IDX"]
    TA = L["TA"]
    TB = L["TB"]
    RESI = L["RESI"]
    ARGC = L["ARGC"]
    K = L["K"]
    PSYM = L["PSYM"]
    VA = L["VA"]

    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_load8_u()
    f.i32_const(TAG_FN).i32_eq().if_()
    _emit_resolve_fn_slot(f, ARGC, ARGC)
    f.i32_const(FN_PLEN_BASE).local_get(ARGC).i32_add().i32_load8_u().local_set(TB)
    f.local_get(ARGC).i32_const(FN_PROP_SHIFT).i32_shl().local_set(PSYM)
    f.i32_const(0).local_set(K)

    f.block()  # $found_or_added
    f.block()  # $not_found
    f.loop()
    f.local_get(K).local_get(TB).i32_ge_s().br_if(1)
    f.i32_const(FN_PKEY_BASE).local_get(PSYM).local_get(K).i32_add().i32_add().i32_load8_u()
    f.local_get(IDX).i32_eq().if_()
    f.i32_const(FN_PTAG_BASE).local_get(PSYM).local_get(K).i32_add().i32_add().local_get(TA).i32_store8()
    f.i32_const(FN_PVAL_BASE).local_get(PSYM).local_get(K).i32_add().i32_const(3).i32_shl().i32_add()
    f.local_get(VA).f64_store()
    f.br(3)  # break $found_or_added
    f.end()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()  # end loop, $not_found

    # Append new property if space remains (< FN_PROP_MAX_PROPS)
    f.local_get(TB).i32_const(FN_PROP_MAX_PROPS).i32_lt_s().if_()
    f.i32_const(FN_PKEY_BASE).local_get(PSYM).local_get(TB).i32_add().i32_add().local_get(IDX).i32_store8()
    f.i32_const(FN_PTAG_BASE).local_get(PSYM).local_get(TB).i32_add().i32_add().local_get(TA).i32_store8()
    f.i32_const(FN_PVAL_BASE).local_get(PSYM).local_get(TB).i32_add().i32_const(3).i32_shl().i32_add()
    f.local_get(VA).f64_store()
    f.i32_const(FN_PLEN_BASE).local_get(ARGC).i32_add().local_get(TB).i32_const(1).i32_add().i32_store8()
    f.end()
    f.end()  # end $found_or_added

    if not keep_obj:
        f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().local_get(TA).i32_store8()
        f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().local_get(VA).f64_store()

    if br_dispatch is not None:
        br_dispatch()
    f.end()  # end if (tag == TAG_FN)
