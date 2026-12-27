"""ES2025 Error.isError(x).

Checks whether a value is a JS Error object (`TAG_OBJ` with both own `"name"`
and `"message"` properties, as created by `FN_STDLIB_NEW_ERROR`).

Exact Wiring Instructions
-------------------------
1. `scripts/engine/layout.py`:
   - Add opcode (next free opcode):
       OP_IS_ERROR = <next_op>  # pops val -> pushes TAG_BOOL (1 if Error else 0)
   - Add function index (before FN_LEX, shifting FN_LEX..FN_EVAL by +1):
       FN_STDLIB_IS_ERROR = <next_fn>

2. `scripts/engine/compiler_expr.py`:
   - In member call handling for `Error.isError(arg)`:
     compile 1 argument (or emit `OP_PUSH_UNDEF` if 0 args), then emit
     `OP_IS_ERROR`.

3. `scripts/engine/vm.py`:
   - Add opcode dispatch entry `OP_IS_ERROR` and bump `NUM_OPS` by +1:
     - `pop_a()` -> `(TA, VA)`.
     - Call `FN_STDLIB_IS_ERROR(TA, VA.i32_trunc_f64_s())` -> `R`.
     - `push_val(lambda: f.i32_const(TAG_BOOL), lambda: f.local_get(R).f64_convert_i32_s())`.
     - `br_dispatch(OP_IS_ERROR)`.

4. `scripts/build-wasm.py`:
   - Import `build_stdlib_is_error` from `engine.stdlib_err_is_error`.
   - Register `build_stdlib_is_error()` in the Wasm function table at index
     `FN_STDLIB_IS_ERROR`.
"""

from .wasm_emit import WasmFunc, I32
from .layout import *

# Standalone fallback so this module can be imported before layout.py is patched.
ERR_SCRATCH = globals().get("ERR_SCRATCH", 0x2F720)


def build_stdlib_is_error() -> WasmFunc:
    """stdlib_is_error(tag: i32, val_i32: i32) -> i32 (1 if Error, else 0).

    Returns 1 if `tag == TAG_OBJ` and the object has both own `"name"` and
    `"message"` properties (as created by `FN_STDLIB_NEW_ERROR`), else 0.
    """
    # params: 0=TAG, 1=VAL
    # locals: 2=N, 3=BASE, 4=SYM_NAME, 5=SYM_MSG, 6=I, 7=K, 8=HAS_NAME, 9=HAS_MSG
    f = WasmFunc([I32, I32], [I32], [(8, I32)])
    TAG, VAL, N, BASE, SYM_NAME, SYM_MSG, I, K, HAS_NAME, HAS_MSG = range(10)

    def intern_literal(text: str, dst: int):
        for idx, ch in enumerate(text.encode("ascii")):
            f.i32_const(ERR_SCRATCH + idx).i32_const(ch).i32_store8()
        f.i32_const(ERR_SCRATCH).i32_const(len(text)).call(FN_INTERN_IDENT).local_set(dst)

    # Must be TAG_OBJ
    f.local_get(TAG).i32_const(TAG_OBJ).i32_ne().if_()
    f.i32_const(0).ret()
    f.end()

    # Bounds check obj_id in [0, 512)
    f.local_get(VAL).i32_const(0).i32_lt_s().local_get(VAL).i32_const(512).i32_ge_s().i32_or().if_()
    f.i32_const(0).ret()
    f.end()

    # Load own property count; must be >= 2 to contain both "name" and "message"
    f.i32_const(OBJ_LEN_BASE).local_get(VAL).i32_const(2).i32_shl().i32_add().i32_load().local_set(N)
    f.local_get(N).i32_const(2).i32_lt_s().if_()
    f.i32_const(0).ret()
    f.end()

    # Intern "name" and "message"
    intern_literal("name", SYM_NAME)
    intern_literal("message", SYM_MSG)

    f.local_get(VAL).i32_const(4).i32_shl().local_set(BASE)  # obj_id * 16
    f.i32_const(0).local_set(I)
    f.i32_const(0).local_set(HAS_NAME)
    f.i32_const(0).local_set(HAS_MSG)

    f.block()
    f.loop()
    f.local_get(I).local_get(N).i32_ge_s().br_if(1)

    f.i32_const(OBJ_PKEY_BASE).local_get(BASE).i32_add().local_get(I).i32_add().i32_load8_u().local_set(K)

    f.local_get(K).local_get(SYM_NAME).i32_eq().if_()
    f.i32_const(1).local_set(HAS_NAME)
    f.end()

    f.local_get(K).local_get(SYM_MSG).i32_eq().if_()
    f.i32_const(1).local_set(HAS_MSG)
    f.end()

    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end()
    f.end()

    f.local_get(HAS_NAME).local_get(HAS_MSG).i32_and()
    return f
