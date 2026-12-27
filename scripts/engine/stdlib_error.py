"""ES Error Constructors: new Error(msg), new TypeError(msg), new RangeError(msg),
new ReferenceError(msg), new SyntaxError(msg), new URIError(msg).

Allocates a standard JS object (`TAG_OBJ`) with `.name` and `.message` string
properties using a 16-byte Page 3 scratch buffer (`ERR_SCRATCH = 0x2F720`,
zero collisions with `TOPRIM_SCRATCH = 0x2F700..0x2F70F` and
`PROXY_TTAG_BASE = 0x2FA00`).

Exact Wiring Instructions
-------------------------
1. `scripts/engine/layout.py`:
   - Add scratch constant in Page 3:
       ERR_SCRATCH = 0x2F720  # u8[16]: scratch buffer for Error name/message interning
   - Add opcode (next free after OP_SET_OP = 180):
       OP_NEW_ERROR = 181     # + u8 err_kind (0..5); pops msg -> pushes TAG_OBJ
   - Add function index (before FN_LEX, shifting FN_LEX..FN_EVAL by +1):
       FN_STDLIB_NEW_ERROR = 146

2. `scripts/engine/compiler_expr.py`:
   - In `new <Ident>(...)` and direct `<Ident>(...)` call handling, recognize
     the 6 built-in Error constructor names:
       "Error" (0), "TypeError" (1), "RangeError" (2),
       "ReferenceError" (3), "SyntaxError" (4), "URIError" (5).
   - Compile 1 optional argument (or emit `OP_PUSH_UNDEF` if 0 args), then emit
     `OP_NEW_ERROR` followed by `u8(err_kind)`.

3. `scripts/engine/vm.py`:
   - Add opcode dispatch entry `OP_NEW_ERROR` (181) and bump `NUM_OPS` by +1:
     - Read `u8 err_kind` from bytecode (`K`).
     - `pop_a()` -> `(TA, VA)`.
     - Call `FN_STDLIB_NEW_ERROR(K, TA, VA)` -> `IDX`.
     - `push_val(lambda: f.i32_const(TAG_OBJ), lambda: f.local_get(IDX).f64_convert_i32_s())`.
     - `br_dispatch(OP_NEW_ERROR)`.

4. `scripts/build-wasm.py`:
   - Import `build_stdlib_new_error` from `engine.stdlib_error`.
   - Register `build_stdlib_new_error()` in the Wasm function table at index
     `FN_STDLIB_NEW_ERROR` (right before `build_lex`).
"""

from .wasm_emit import WasmFunc, I32, F64
from .layout import *

# Standalone defaults so this module can be imported & verified before layout.py is patched.
ERR_SCRATCH         = globals().get("ERR_SCRATCH",         0x2F720)
OP_NEW_ERROR        = globals().get("OP_NEW_ERROR",        181)
FN_STDLIB_NEW_ERROR = globals().get("FN_STDLIB_NEW_ERROR", 146)

ERR_NAMES = (
    "Error",           # 0
    "TypeError",       # 1
    "RangeError",      # 2
    "ReferenceError",  # 3
    "SyntaxError",     # 4
    "URIError",        # 5
)


def build_stdlib_new_error() -> WasmFunc:
    """stdlib_new_error(err_kind: i32, msg_tag: i32, msg_val: f64) -> i32 (obj_id).

    Allocates a JS Error object `{ name: <ErrorName>, message: <msg_str> }`:
      - `err_kind`: 0="Error", 1="TypeError", 2="RangeError",
                    3="ReferenceError", 4="SyntaxError", 5="URIError"
                    (any other value defaults to "Error").
      - `message`: `FN_LEAF_TO_STRING(msg_tag, msg_val)` if `msg_tag != TAG_UNDEF`,
                   else `""` (empty string).
    """
    # params: 0=KIND, 1=MTAG, 2=MVAL(f64)
    # locals: 3=OBJ, 4=BASE, 5=SYM, 6=SID
    f = WasmFunc([I32, I32, F64], [I32], [(4, I32)])
    KIND, MTAG, MVAL, OBJ, BASE, SYM, SID = 0, 1, 2, 3, 4, 5, 6

    def write_scratch(text: str):
        for idx, ch in enumerate(text.encode("ascii")):
            f.i32_const(ERR_SCRATCH + idx).i32_const(ch).i32_store8()

    def alloc_str_literal(text: str):
        write_scratch(text)
        f.i32_const(ERR_SCRATCH).i32_const(len(text)).call(FN_STR_ALLOC).local_set(SID)

    def intern_literal(text: str):
        write_scratch(text)
        f.i32_const(ERR_SCRATCH).i32_const(len(text)).call(FN_INTERN_IDENT).local_set(SYM)

    # Allocate new object with null prototype (-1)
    f.i32_const(-1).call(FN_LEAF_ALLOC_OBJ).local_set(OBJ)
    f.local_get(OBJ).i32_const(4).i32_shl().local_set(BASE)  # obj_id * 16

    # Allocate error name string based on err_kind (default: "Error")
    f.local_get(KIND).i32_const(1).i32_eq().if_()
    alloc_str_literal("TypeError")
    f.else_()
    f.local_get(KIND).i32_const(2).i32_eq().if_()
    alloc_str_literal("RangeError")
    f.else_()
    f.local_get(KIND).i32_const(3).i32_eq().if_()
    alloc_str_literal("ReferenceError")
    f.else_()
    f.local_get(KIND).i32_const(4).i32_eq().if_()
    alloc_str_literal("SyntaxError")
    f.else_()
    f.local_get(KIND).i32_const(5).i32_eq().if_()
    alloc_str_literal("URIError")
    f.else_()
    alloc_str_literal("Error")
    f.end().end().end().end().end()

    # Property 0: "name" = (TAG_STR, SID)
    intern_literal("name")
    f.i32_const(OBJ_PKEY_BASE).local_get(BASE).i32_add().local_get(SYM).i32_store8()
    f.i32_const(OBJ_PTAG_BASE).local_get(BASE).i32_add().i32_const(TAG_STR).i32_store8()
    f.i32_const(OBJ_PVAL_BASE).local_get(BASE).i32_const(3).i32_shl().i32_add()
    f.local_get(SID).f64_convert_i32_s().f64_store()

    # Allocate message string: ToString(msg) if msg_tag != TAG_UNDEF else ""
    f.local_get(MTAG).i32_const(TAG_UNDEF).i32_ne().if_()
    f.local_get(MTAG).local_get(MVAL).call(FN_LEAF_TO_STRING).local_set(SID)
    f.else_()
    f.i32_const(ERR_SCRATCH).i32_const(0).call(FN_STR_ALLOC).local_set(SID)
    f.end()

    # Property 1: "message" = (TAG_STR, SID)
    intern_literal("message")
    f.i32_const(OBJ_PKEY_BASE).local_get(BASE).i32_const(1).i32_add().i32_add().local_get(SYM).i32_store8()
    f.i32_const(OBJ_PTAG_BASE).local_get(BASE).i32_const(1).i32_add().i32_add().i32_const(TAG_STR).i32_store8()
    f.i32_const(OBJ_PVAL_BASE).local_get(BASE).i32_const(1).i32_add().i32_const(3).i32_shl().i32_add()
    f.local_get(SID).f64_convert_i32_s().f64_store()

    # OBJ_LEN[obj] = 2
    f.i32_const(OBJ_LEN_BASE).local_get(OBJ).i32_const(2).i32_shl().i32_add().i32_const(2).i32_store()

    f.local_get(OBJ)
    return f
