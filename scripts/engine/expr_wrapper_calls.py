"""ES wrapper calls: `Object(x)` and `new Number(x)` / `new Boolean(x)` / `new String(x)`.

Standalone compiler helper module. Does not modify existing engine files.

Exports:
  - `emit_attach_wrapper_methods(...)`:
      Given a freshly created wrapper object on top of the VM stack with its
      primitive value already stored in `__prim__`, attaches 0-arg `valueOf()`
      and `toString()` methods so `typeof new Number(1) === "object"`,
      `new Number(1) + new Number(2) === 3`, `new Number(1).valueOf() === 1`,
      and `new String("a").toString() === "a"` all work with zero new VM opcodes.
  - `emit_expr_new_wrapper(f, C, ...)`:
      Compiles `new Number([x])`, `new Boolean([x])`, `new String([x])`
      (and `new Date([ms])` if desired, though Date is kept separate) into a
      boxed wrapper object `{ __prim__, valueOf, toString }`.
  - `emit_expr_object_call(f, C, ...)`:
      Compiles `Object()` / `Object(x)` (and `new Object([x])`):
        * `Object()` / `Object(null)` / `Object(undefined)` -> `{}`
        * `Object(x)` when `typeof x === "object"` or `typeof x === "function"` -> `x`
        * `Object(prim)` -> boxed wrapper object `{ __prim__: prim, valueOf, toString }`

Wiring instructions for `scripts/engine/compiler_expr.py`:
1. Import at top of `scripts/engine/compiler_expr.py`:
     from .expr_wrapper_calls import emit_expr_object_call, emit_expr_new_wrapper

2. Inside `build_parse_expr()`, in the built-in call block (`TK == TK_LPAREN`):
   Match `Object` (`len == 6`, first byte `'O' == 79`) and call:
     C = dict(MINP=MINP, TK=TK, CUR=CUR, PREC=PREC, OP=OP, P1=P1, P2=P2, BC=BC, CIDX=CIDX, SYM=SYM)
     emit_expr_object_call(f, C, emit_u8, emit_u8_const, emit_u16_placeholder, patch_u16, peek_tk, advance)
     f.br(3)

3. Inside `build_parse_expr()`, in the `new` expression block:
   For `new Number(...)` / `new String(...)` / `new Boolean(...)`, call:
     C = dict(MINP=MINP, TK=TK, CUR=CUR, PREC=PREC, OP=OP, P1=P1, P2=P2, BC=BC, CIDX=CIDX, SYM=SYM)
     emit_expr_new_wrapper(f, C, emit_u8, emit_u8_const, emit_u16_placeholder, patch_u16, peek_tk, advance)
     f.br(2)
"""

from .wasm_emit import WasmFunc
from .layout import (
    TK_LPAREN,
    TK_RPAREN,
    ST_BC_LEN,
    ST_FN_COUNT,
    FN_ARGC_BASE,
    STR_OFF_BASE,
    STR_DATA_BASE,
    TOPRIM_SCRATCH,
    OP_PUSH_UNDEF,
    OP_PUSH_NULL,
    OP_PUSH_FALSE,
    OP_PUSH_STR,
    OP_SEQ,
    OP_EQ,
    OP_JMP,
    OP_JMP_FALSE_POP,
    OP_POP,
    OP_LOAD_VAR,
    OP_STORE_VAR,
    OP_RET,
    OP_NEW_OBJ,
    OP_GET_PROP,
    OP_INIT_PROP,
    OP_TYPEOF,
    OP_PUSH_FN,
    OP_LOAD_THIS,
    OP_TO_NUM,
    OP_TO_STR,
    OP_TO_BOOL,
    OP_DUP,
    FN_INTERN_IDENT,
    FN_PARSE_EXPR,
    FN_STR_ALLOC,
    FN_LEAF_SET_FN_PC,
)

# Static typeof string IDs in vm.py (OP_TYPEOF):
#   0="undefined", 1="object", 2="boolean", 3="number", 4="string", 9="symbol", 10="function"
_STR_ID_OBJECT = 1
_STR_ID_FUNCTION = 10


def _intern_ascii(f: WasmFunc, name: str, dst_local: int):
    """Intern a short ASCII identifier permanently via STR_DATA_BASE + FN_INTERN_IDENT.

    Copies the bytes into the permanent string pool via FN_STR_ALLOC first so
    SYM_OFF_BASE never aliases the reusable TOPRIM_SCRATCH buffer.
    """
    raw = name.encode("ascii")
    for idx, ch in enumerate(raw):
        f.i32_const(TOPRIM_SCRATCH + idx).i32_const(ch).i32_store8()
    f.i32_const(TOPRIM_SCRATCH).i32_const(len(raw)).call(FN_STR_ALLOC).local_set(dst_local)
    f.i32_const(STR_OFF_BASE).local_get(dst_local).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(STR_DATA_BASE).i32_add()
    f.i32_const(len(raw)).call(FN_INTERN_IDENT).local_set(dst_local)


def _emit_u16_const(emit_u8_const, val: int):
    emit_u8_const(val & 0xFF)
    emit_u8_const((val >> 8) & 0xFF)


def emit_attach_wrapper_methods(
    f: WasmFunc,
    C: dict,
    emit_u8,
    emit_u8_const,
    emit_u16_placeholder,
    patch_u16,
):
    """Attach `valueOf` and `toString` methods to a wrapper object on top of the stack.

    Precondition:
      - Top of VM stack is `[obj]` where `obj.__prim__` has already been initialized.
      - Uses only locals `P1`, `CIDX`, `SYM` from `C` (preserves `OP`, `BC`, `P2`).

    Postcondition:
      - Top of VM stack is `[obj]` with `obj.valueOf` and `obj.toString` set.
    """
    P1, CIDX, SYM = C["P1"], C["CIDX"], C["SYM"]

    # Intern "__prim__" into SYM
    _intern_ascii(f, "__prim__", SYM)

    # --- 1. valueOf(): returns this.__prim__ ---
    f.i32_const(ST_FN_COUNT).i32_load().local_tee(CIDX)
    f.i32_const(1).i32_add()
    f.i32_const(ST_FN_COUNT).local_get(CIDX).i32_const(1).i32_add().i32_store()
    f.drop()
    f.i32_const(FN_ARGC_BASE).local_get(CIDX).i32_add().i32_const(0).i32_store8()

    emit_u8_const(OP_JMP)
    emit_u16_placeholder(P1)
    f.local_get(CIDX).i32_const(ST_BC_LEN).i32_load().call(FN_LEAF_SET_FN_PC).drop()
    emit_u8_const(OP_LOAD_THIS)
    emit_u8_const(OP_GET_PROP)
    emit_u8(lambda: f.local_get(SYM))
    emit_u8_const(OP_RET)
    patch_u16(P1)

    emit_u8_const(OP_PUSH_FN)
    emit_u8(lambda: f.local_get(CIDX))
    _intern_ascii(f, "valueOf", CIDX)
    emit_u8_const(OP_INIT_PROP)
    emit_u8(lambda: f.local_get(CIDX))

    # --- 2. toString(): returns String(this.__prim__) ---
    f.i32_const(ST_FN_COUNT).i32_load().local_tee(CIDX)
    f.i32_const(1).i32_add()
    f.i32_const(ST_FN_COUNT).local_get(CIDX).i32_const(1).i32_add().i32_store()
    f.drop()
    f.i32_const(FN_ARGC_BASE).local_get(CIDX).i32_add().i32_const(0).i32_store8()

    emit_u8_const(OP_JMP)
    emit_u16_placeholder(P1)
    f.local_get(CIDX).i32_const(ST_BC_LEN).i32_load().call(FN_LEAF_SET_FN_PC).drop()
    emit_u8_const(OP_LOAD_THIS)
    emit_u8_const(OP_GET_PROP)
    emit_u8(lambda: f.local_get(SYM))
    emit_u8_const(OP_TO_STR)
    emit_u8_const(OP_RET)
    patch_u16(P1)

    emit_u8_const(OP_PUSH_FN)
    emit_u8(lambda: f.local_get(CIDX))
    _intern_ascii(f, "toString", CIDX)
    emit_u8_const(OP_INIT_PROP)
    emit_u8(lambda: f.local_get(CIDX))


def _match_ident_lit(f: WasmFunc, BC: int, OP: int, name: str):
    """Push i32 1 iff mem[BC:BC+OP] equals `name` (ASCII). Modifies no locals."""
    raw = name.encode("ascii")
    f.local_get(OP).i32_const(len(raw)).i32_eq()
    for idx, ch in enumerate(raw):
        f.local_get(BC)
        if idx:
            f.i32_const(idx).i32_add()
        f.i32_load8_u().i32_const(ch).i32_eq().i32_and()


def emit_expr_new_wrapper(
    f: WasmFunc,
    C: dict,
    emit_u8,
    emit_u8_const,
    emit_u16_placeholder,
    patch_u16,
    peek_tk,
    advance,
):
    """Compile `new Number([x])`, `new String([x])`, or `new Boolean([x])`.

    Expects on entry:
      - `BC` holds the source byte offset of the constructor identifier.
      - `OP` holds the byte length of the constructor identifier.
      - The constructor identifier has already been consumed; `(` has NOT been consumed.

    If the identifier is NOT literally `Number`, `Boolean`, or `String`, this is a
    complete no-op: it never modifies `BC`/`OP`/`SYM` or consumes any tokens.
    Otherwise, emits bytecode that pushes a boxed `TAG_OBJ` with `__prim__`,
    `valueOf`, and `toString`, and branches out of the `new` handler (`br 2`).
    """
    TK, BC, SYM, OP, CIDX = C["TK"], C["BC"], C["SYM"], C["OP"], C["CIDX"]

    # new Object() / new Object(x) / new Object
    _match_ident_lit(f, BC, OP, "Object")
    f.if_()
    peek_tk()
    f.local_get(TK).i32_const(TK_LPAREN).i32_eq().if_()
    emit_expr_object_call(
        f, C, emit_u8, emit_u8_const, emit_u16_placeholder, patch_u16, peek_tk, advance
    )
    f.else_()
    emit_u8_const(OP_NEW_OBJ)
    f.end()
    f.br(2)
    f.end()

    _match_ident_lit(f, BC, OP, "Number")
    _match_ident_lit(f, BC, OP, "Boolean")
    f.i32_or()
    _match_ident_lit(f, BC, OP, "String")
    f.i32_or()
    f.if_()

    # Save constructor first byte ('N'=78, 'S'=83, 'B'=66) into OP
    f.local_get(BC).i32_load8_u().local_set(OP)

    peek_tk()
    f.local_get(TK).i32_const(TK_LPAREN).i32_ne().if_().i32_const(-2).ret().end()
    advance()  # consume '('

    # Push fresh wrapper object first so OP_INIT_PROP can populate it
    emit_u8_const(OP_NEW_OBJ)

    peek_tk()
    f.local_get(TK).i32_const(TK_RPAREN).i32_eq().if_()
    # 0-arg defaults: new Number() -> 0, new Boolean() -> false, new String() -> ""
    f.local_get(OP).i32_const(83).i32_eq().if_()
    f.i32_const(TOPRIM_SCRATCH).i32_const(0).call(FN_STR_ALLOC).local_set(CIDX)
    emit_u8_const(OP_PUSH_STR)
    emit_u8(lambda: f.local_get(CIDX).i32_const(0xFF).i32_and())
    emit_u8(lambda: f.local_get(CIDX).i32_const(8).i32_shr_u().i32_const(0xFF).i32_and())
    f.else_()
    emit_u8_const(OP_PUSH_FALSE)
    f.end()
    f.else_()
    f.i32_const(1).call(FN_PARSE_EXPR).if_().i32_const(-2).ret().end()
    peek_tk()
    f.end()

    f.local_get(TK).i32_const(TK_RPAREN).i32_ne().if_().i32_const(-2).ret().end()
    advance()  # consume ')'

    # Coerce argument to target primitive type
    f.local_get(OP).i32_const(78).i32_eq().if_()
    emit_u8_const(OP_TO_NUM)
    f.else_()
    f.local_get(OP).i32_const(83).i32_eq().if_()
    emit_u8_const(OP_TO_STR)
    f.else_()
    emit_u8_const(OP_TO_BOOL)
    f.end().end()

    # Store coerced primitive in obj.__prim__
    _intern_ascii(f, "__prim__", SYM)
    emit_u8_const(OP_INIT_PROP)
    emit_u8(lambda: f.local_get(SYM))

    # Attach valueOf() and toString()
    emit_attach_wrapper_methods(f, C, emit_u8, emit_u8_const, emit_u16_placeholder, patch_u16)

    f.br(2)
    f.end()


def emit_expr_object_call(
    f: WasmFunc,
    C: dict,
    emit_u8,
    emit_u8_const,
    emit_u16_placeholder,
    patch_u16,
    peek_tk,
    advance,
):
    """Compile `Object()` / `Object(x)` (and `new Object([x])`).

    Expects on entry:
      - `Object` identifier has already been consumed; `TK` is `TK_LPAREN` (not yet consumed).

    Runtime semantics:
      - `Object()` -> `{}` (`OP_NEW_OBJ`)
      - `Object(null)` / `Object(undefined)` -> `{}` (`OP_NEW_OBJ`)
      - `Object(x)` where `typeof x === "object"` or `typeof x === "function"` -> `x`
      - `Object(prim)` -> boxed wrapper object `{ __prim__: prim, valueOf, toString }`
    """
    TK, OP, P1, P2, BC, SYM = C["TK"], C["OP"], C["P1"], C["P2"], C["BC"], C["SYM"]

    advance()  # consume '('
    peek_tk()

    # Case 1: Object() with no arguments -> OP_NEW_OBJ
    f.local_get(TK).i32_const(TK_RPAREN).i32_eq().if_()
    advance()  # consume ')'
    emit_u8_const(OP_NEW_OBJ)

    # Case 2: Object(x) with an argument
    f.else_()
    f.i32_const(1).call(FN_PARSE_EXPR).if_().i32_const(-2).ret().end()
    peek_tk()
    f.local_get(TK).i32_const(TK_RPAREN).i32_ne().if_().i32_const(-2).ret().end()
    advance()  # consume ')'

    # 2a. If x == null (covers null and undefined) -> pop x, push {}
    emit_u8_const(OP_DUP)
    emit_u8_const(OP_PUSH_NULL)
    emit_u8_const(OP_EQ)
    emit_u8_const(OP_JMP_FALSE_POP)
    emit_u16_placeholder(P1)          # -> L_not_nullish
    emit_u8_const(OP_POP)
    emit_u8_const(OP_NEW_OBJ)
    emit_u8_const(OP_JMP)
    emit_u16_placeholder(OP)          # -> L_done (1)
    patch_u16(P1)                     # L_not_nullish:

    # 2b. If typeof x === "object" -> keep x
    emit_u8_const(OP_DUP)
    emit_u8_const(OP_TYPEOF)
    emit_u8_const(OP_PUSH_STR)
    _emit_u16_const(emit_u8_const, _STR_ID_OBJECT)
    emit_u8_const(OP_SEQ)
    emit_u8_const(OP_JMP_FALSE_POP)
    emit_u16_placeholder(P1)          # -> L_check_fn
    emit_u8_const(OP_JMP)
    emit_u16_placeholder(BC)          # -> L_done (2)
    patch_u16(P1)                     # L_check_fn:

    # 2c. If typeof x === "function" -> keep x
    emit_u8_const(OP_DUP)
    emit_u8_const(OP_TYPEOF)
    emit_u8_const(OP_PUSH_STR)
    _emit_u16_const(emit_u8_const, _STR_ID_FUNCTION)
    emit_u8_const(OP_SEQ)
    emit_u8_const(OP_JMP_FALSE_POP)
    emit_u16_placeholder(P1)          # -> L_box_prim
    emit_u8_const(OP_JMP)
    emit_u16_placeholder(P2)          # -> L_done (3)
    patch_u16(P1)                     # L_box_prim:

    # 2d. Primitive x -> box into { __prim__: x, valueOf, toString }
    _intern_ascii(f, "__obj_tmp__", SYM)
    emit_u8_const(OP_STORE_VAR)
    emit_u8(lambda: f.local_get(SYM))
    emit_u8_const(OP_POP)
    emit_u8_const(OP_NEW_OBJ)
    emit_u8_const(OP_LOAD_VAR)
    emit_u8(lambda: f.local_get(SYM))
    _intern_ascii(f, "__prim__", SYM)
    emit_u8_const(OP_INIT_PROP)
    emit_u8(lambda: f.local_get(SYM))
    emit_attach_wrapper_methods(f, C, emit_u8, emit_u8_const, emit_u16_placeholder, patch_u16)

    # L_done:
    patch_u16(OP)
    patch_u16(BC)
    patch_u16(P2)
    f.end()
