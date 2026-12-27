"""Object.prototype.toString() and Object.prototype.valueOf() stdlib helpers.

Standalone stdlib module. Does not modify existing engine files.

Provides:
  - `build_stdlib_obj_proto_to_string()`:
      `(tag: i32, val: f64) -> i32` (str_id)
      Implements `Object.prototype.toString()` (ES6 §19.1.3.6):
        - TAG_UNDEF  -> "[object Undefined]"
        - TAG_NULL   -> "[object Null]"
        - TAG_BOOL   -> "[object Boolean]"
        - TAG_NUM    -> "[object Number]"
        - TAG_STR    -> "[object String]"
        - TAG_ARR    -> "[object Array]"
        - TAG_FN     -> "[object Function]"
        - TAG_PROM   -> "[object Promise]"
        - TAG_F32ARR -> "[object Float32Array]"
        - TAG_SYM    -> "[object Symbol]"
        - TAG_BIGINT -> "[object BigInt]"
        - TAG_GEN    -> "[object Generator]"
        - TAG_OBJ / TAG_PROXY / other -> "[object Object]"

  - `build_stdlib_obj_proto_value_of()`:
      `(tag: i32, val: f64) -> f64`
      Implements `Object.prototype.valueOf()` (ES6 §19.1.3.7), returning `this`
      (`val` unchanged; the receiver's `tag` on the VM stack is preserved).

  - `build_stdlib_find_own_or_proto_method(method_name: str)`:
      `(obj_id: i32) -> i32`
      Interns `method_name` (e.g. `"toString"` or `"valueOf"`) and walks the
      prototype chain of `obj_id` via `FN_LEAF_PROTO_LOOKUP`. Returns `fn_id`
      (or `128 + clos_id` for closures) if a `TAG_FN` property is found, else `-1`.

  - `emit_alloc_ascii_str(f, text, scratch_addr=OBJ_PROTO_SCRATCH)`:
      Helper that writes `text` into linear memory scratch space and calls
      `FN_STR_ALLOC`, leaving `str_id: i32` on the WASM stack.

Wiring instructions (when integrating into the engine):
  1. Register `build_stdlib_obj_proto_to_string()` and
     `build_stdlib_obj_proto_value_of()` (and optionally
     `build_stdlib_find_own_or_proto_method("toString")` /
     `build_stdlib_find_own_or_proto_method("valueOf")`) in `layout.py` and
     `build_wasm.py`.
  2. In `compiler_expr.py`:
     - `.toString()` (currently compiles to `OP_TO_STR`) can check for an own/
       prototype `toString` method on `TAG_OBJ`, and otherwise fall back to
       `FN_STDLIB_OBJ_PROTO_TO_STRING`.
     - `.valueOf()` (len=7, 'v'=118, 5th='O'=79) can compile to an opcode that
       checks for an own/prototype `valueOf` method on `TAG_OBJ`, and otherwise
       leaves `(tag, val)` (`this`) on the VM stack.
"""

from .wasm_emit import WasmFunc, I32, F64
from .layout import (
    TAG_UNDEF,
    TAG_NULL,
    TAG_BOOL,
    TAG_NUM,
    TAG_STR,
    TAG_ARR,
    TAG_OBJ,
    TAG_FN,
    TAG_PROM,
    TAG_F32ARR,
    TAG_SYM,
    TAG_BIGINT,
    TAG_PROXY,
    TAG_GEN,
    OBJ_PTAG_BASE,
    OBJ_PVAL_BASE,
    FN_STR_ALLOC,
    FN_INTERN_IDENT,
    FN_LEAF_PROTO_LOOKUP,
)

# Scratch buffer in linear memory for ASCII string allocation & ident interning
OBJ_PROTO_SCRATCH = 0x2F740

# Tag -> Object.prototype.toString() tag string mapping
_TAG_TO_STRING_MAP: tuple[tuple[int, str], ...] = (
    (TAG_UNDEF,  "[object Undefined]"),
    (TAG_NULL,   "[object Null]"),
    (TAG_BOOL,   "[object Boolean]"),
    (TAG_NUM,    "[object Number]"),
    (TAG_STR,    "[object String]"),
    (TAG_ARR,    "[object Array]"),
    (TAG_FN,     "[object Function]"),
    (TAG_PROM,   "[object Promise]"),
    (TAG_F32ARR, "[object Float32Array]"),
    (TAG_SYM,    "[object Symbol]"),
    (TAG_BIGINT, "[object BigInt]"),
    (TAG_GEN,    "[object Generator]"),
)


def emit_alloc_ascii_str(
    f: WasmFunc,
    text: str,
    scratch_addr: int = OBJ_PROTO_SCRATCH,
) -> None:
    """Emit WASM instructions to allocate an ASCII string via `FN_STR_ALLOC`.

    Writes `text` bytes to `scratch_addr` and calls `FN_STR_ALLOC(scratch_addr, len)`,
    leaving the resulting `str_id: i32` on the WASM operand stack.
    """
    raw = text.encode("ascii")
    for idx, byte in enumerate(raw):
        f.i32_const(scratch_addr + idx).i32_const(byte).i32_store8()
    f.i32_const(scratch_addr).i32_const(len(raw)).call(FN_STR_ALLOC)


def build_stdlib_obj_proto_to_string(
    scratch_addr: int = OBJ_PROTO_SCRATCH,
) -> WasmFunc:
    """stdlib_obj_proto_to_string(tag: i32, val: f64) -> i32 (str_id).

    Returns the standard `Object.prototype.toString()` tag string for any
    runtime value `(tag, val)`:
      - plain objects (`TAG_OBJ`, `TAG_PROXY`, etc.) -> `"[object Object]"`
      - arrays (`TAG_ARR`) -> `"[object Array]"`
      - functions (`TAG_FN`) -> `"[object Function]"`
      - primitives (`TAG_UNDEF`, `TAG_NULL`, `TAG_BOOL`, `TAG_NUM`, `TAG_STR`,
        `TAG_SYM`, `TAG_BIGINT`) -> corresponding `"[object <Type>]"`
      - built-ins (`TAG_PROM`, `TAG_F32ARR`, `TAG_GEN`) -> corresponding tag
    """
    # params: 0=TAG (i32), 1=VAL (f64)
    f = WasmFunc([I32, F64], [I32], [])
    TAG = 0

    for tag_val, label in _TAG_TO_STRING_MAP:
        f.local_get(TAG).i32_const(tag_val).i32_eq().if_()
        emit_alloc_ascii_str(f, label, scratch_addr=scratch_addr)
        f.ret()
        f.end()

    # Default for TAG_OBJ, TAG_PROXY, and any other object-like tag
    emit_alloc_ascii_str(f, "[object Object]", scratch_addr=scratch_addr)
    return f


def build_stdlib_obj_proto_value_of() -> WasmFunc:
    """stdlib_obj_proto_value_of(tag: i32, val: f64) -> f64.

    Implements default `Object.prototype.valueOf()` (returns `this`).
    Returns `val` unchanged; the caller preserves `tag` on the VM value stack.
    """
    # params: 0=TAG (i32), 1=VAL (f64)
    f = WasmFunc([I32, F64], [F64], [])
    VAL = 1
    f.local_get(VAL)
    return f


def build_stdlib_find_own_or_proto_method(
    method_name: str,
    scratch_addr: int = OBJ_PROTO_SCRATCH,
) -> WasmFunc:
    """stdlib_find_<method>(obj_id: i32) -> i32 (fn_id or -1).

    Looks up `method_name` (e.g. `"toString"` or `"valueOf"`) on `obj_id`
    and its prototype chain via `FN_LEAF_PROTO_LOOKUP`.
    Returns `fn_id` (or `128 + clos_id` for closures) if a `TAG_FN` method
    is found, else `-1` (signalling that the caller should fall back to
    `Object.prototype.toString` / `Object.prototype.valueOf`).
    """
    # params: 0=OBJ (i32); locals: 1=SYM (i32), 2=SLOT (i32)
    f = WasmFunc([I32], [I32], [(2, I32)])
    OBJ, SYM, SLOT = 0, 1, 2

    raw = method_name.encode("ascii")
    for idx, byte in enumerate(raw):
        f.i32_const(scratch_addr + idx).i32_const(byte).i32_store8()
    f.i32_const(scratch_addr).i32_const(len(raw)).call(FN_INTERN_IDENT).local_set(SYM)

    f.local_get(OBJ).local_get(SYM).call(FN_LEAF_PROTO_LOOKUP).local_tee(SLOT)
    f.i32_const(0).i32_ge_s().if_()
    f.i32_const(OBJ_PTAG_BASE).local_get(SLOT).i32_add().i32_load8_u()
    f.i32_const(TAG_FN).i32_eq().if_()
    f.i32_const(OBJ_PVAL_BASE).local_get(SLOT).i32_const(3).i32_shl().i32_add()
    f.f64_load().i32_trunc_f64_s().ret()
    f.end().end()

    f.i32_const(-1)
    return f
