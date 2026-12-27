"""Built-in Error `instanceof` support (`lhs instanceof Error` / subclasses).

Standalone compiler helper module. Does not modify existing engine files.

Handles `lhs instanceof Error`, `TypeError`, `RangeError`, `ReferenceError`,
`SyntaxError`, and `URIError` directly in `compiler_expr.py` with zero new VM
opcodes:
  - `lhs instanceof Error`:
      Emits `OP_IS_ERROR`, which checks `FN_STDLIB_IS_ERROR(lhs)` (true for
      `Error` and all built-in Error subclasses created by `FN_STDLIB_NEW_ERROR`).
  - `lhs instanceof <SubError>` (`TypeError`, `RangeError`, `ReferenceError`,
    `SyntaxError`, `URIError`):
      Emits a short-circuiting check equivalent to:
        `OP_IS_ERROR(lhs) && (lhs.name === "<SubError>")`
      using `OP_DUP`, `OP_IS_ERROR`, `OP_JMP_FALSE_POP`, `OP_GET_PROP "name"`,
      `OP_PUSH_STR "<SubError>"`, `OP_SEQ`, `OP_JMP`, `OP_POP`, `OP_PUSH_FALSE`.
  - Any other RHS (`lhs instanceof Foo`, `lhs instanceof getCtor()`, etc.):
      Falls back to the standard `FN_PARSE_EXPR(PREC + 1)` + `OP_INSTOF`.

Wiring instructions for `scripts/engine/compiler_expr.py`:
1. Import at top of `scripts/engine/compiler_expr.py`:
     from .expr_error_instanceof import emit_expr_error_instanceof

2. Inside `build_parse_expr()`, right after the `TK_AND` / `TK_OR` / `TK_NULLISH`
   `if_()` block and BEFORE the generic binary operator fallback (`advance()` +
   `FN_PARSE_EXPR` + `emit_u8(OP)` around line ~3150), insert:
     C = dict(MINP=MINP, TK=TK, CUR=CUR, PREC=PREC, OP=OP, P1=P1, P2=P2, BC=BC, CIDX=CIDX, SYM=SYM)
     emit_expr_error_instanceof(
         f, C, emit_u8, emit_u8_const, emit_u16_placeholder, patch_u16, peek_tk, advance
     )
"""

from .wasm_emit import WasmFunc
from .layout import (
    TK_IDENT,
    TK_INSTOF,
    TOK_AUX_BASE,
    SYM_OFF_BASE,
    SYM_LEN_BASE,
    ERR_SCRATCH,
    OP_DUP,
    OP_POP,
    OP_PUSH_FALSE,
    OP_PUSH_STR,
    OP_GET_PROP,
    OP_SEQ,
    OP_JMP,
    OP_JMP_FALSE_POP,
    OP_INSTOF,
    OP_IS_ERROR,
    FN_PARSE_EXPR,
    FN_STR_ALLOC,
    FN_INTERN_IDENT,
)

ERROR_SUBCLASSES = (
    "TypeError",
    "RangeError",
    "ReferenceError",
    "SyntaxError",
    "URIError",
)


def emit_expr_error_instanceof(
    f: WasmFunc,
    C: dict,
    emit_u8,
    emit_u8_const,
    emit_u16_placeholder,
    patch_u16,
    peek_tk,
    advance,
):
    """Emit Pratt-loop handling for `lhs instanceof <rhs>`.

    Expects on entry:
      - We are inside the Pratt `loop` of `build_parse_expr()`, after the
        precedence check (`PREC >= MINP`).
      - `lhs` has already been compiled onto the VM value stack.
      - `TK` holds the current infix operator token kind.
      - `PREC` holds its precedence (9 for `TK_INSTOF`).

    If `TK == TK_INSTOF`, consumes `instanceof`, handles `Error` and its 5
    built-in subclasses (`TypeError`, `RangeError`, `ReferenceError`,
    `SyntaxError`, `URIError`) or falls back to `OP_INSTOF`, and branches back
    to the enclosing Pratt `loop` via `f.br(1)`.
    """
    TK, CUR, PREC = C["TK"], C["CUR"], C["PREC"]
    OP, P1, P2, BC, CIDX, SYM = C["OP"], C["P1"], C["P2"], C["BC"], C["CIDX"], C["SYM"]

    def check_sym_exact(text: str):
        """Leave i32 (1 if SYM bytes == text else 0) on Wasm stack.

        Assumes `OP` holds `SYM_LEN_BASE[SYM]` and `CIDX` holds `SYM_OFF_BASE[SYM]`.
        """
        raw = text.encode("ascii")
        f.local_get(OP).i32_const(len(raw)).i32_eq()
        for idx, ch in enumerate(raw):
            f.local_get(CIDX)
            if idx:
                f.i32_const(idx).i32_add()
            f.i32_load8_u().i32_const(ch).i32_eq().i32_and()

    f.local_get(TK).i32_const(TK_INSTOF).i32_eq().if_()
    advance()  # consume `instanceof`
    peek_tk()

    # BC = 0 (generic), 1 (Error), 2 (Error subclass)
    f.i32_const(0).local_set(BC)
    f.local_get(TK).i32_const(TK_IDENT).i32_eq().if_()
    f.i32_const(TOK_AUX_BASE).local_get(CUR).i32_const(2).i32_shl().i32_add().i32_load().local_set(SYM)
    f.i32_const(SYM_LEN_BASE).local_get(SYM).i32_const(2).i32_shl().i32_add().i32_load().local_set(OP)
    f.i32_const(SYM_OFF_BASE).local_get(SYM).i32_const(2).i32_shl().i32_add().i32_load().local_set(CIDX)

    check_sym_exact("Error")
    f.if_().i32_const(1).local_set(BC).end()

    for sub in ERROR_SUBCLASSES:
        check_sym_exact(sub)
        f.if_().i32_const(2).local_set(BC).end()
    f.end()

    # Branch 1: `lhs instanceof Error` -> OP_IS_ERROR
    f.local_get(BC).i32_const(1).i32_eq().if_()
    advance()  # consume `Error`
    emit_u8_const(OP_IS_ERROR)

    # Branch 2: `lhs instanceof <SubError>` -> OP_IS_ERROR(lhs) && lhs.name === "<SubError>"
    f.else_()
    f.local_get(BC).i32_const(2).i32_eq().if_()
    advance()  # consume `<SubError>`
    emit_u8_const(OP_DUP)
    emit_u8_const(OP_IS_ERROR)
    emit_u8_const(OP_JMP_FALSE_POP)
    emit_u16_placeholder(P1)

    # Intern "name" property symbol into CIDX
    for idx, ch in enumerate(b"name"):
        f.i32_const(ERR_SCRATCH + idx).i32_const(ch).i32_store8()
    f.i32_const(ERR_SCRATCH).i32_const(4).call(FN_INTERN_IDENT).local_set(CIDX)
    emit_u8_const(OP_GET_PROP)
    emit_u8(lambda: f.local_get(CIDX))

    # Allocate "<SubError>" string literal from SYM_OFF_BASE[SYM] / SYM_LEN_BASE[SYM]
    f.i32_const(SYM_OFF_BASE).local_get(SYM).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(SYM_LEN_BASE).local_get(SYM).i32_const(2).i32_shl().i32_add().i32_load()
    f.call(FN_STR_ALLOC).local_set(CIDX)
    emit_u8_const(OP_PUSH_STR)
    emit_u8(lambda: f.local_get(CIDX).i32_const(0xFF).i32_and())
    emit_u8(lambda: f.local_get(CIDX).i32_const(8).i32_shr_u().i32_const(0xFF).i32_and())
    emit_u8_const(OP_SEQ)
    emit_u8_const(OP_JMP)
    emit_u16_placeholder(P2)

    # False path: pop duplicated lhs, push false
    patch_u16(P1)
    emit_u8_const(OP_POP)
    emit_u8_const(OP_PUSH_FALSE)
    patch_u16(P2)

    # Branch 3: generic `lhs instanceof rhs` -> OP_INSTOF
    f.else_()
    f.local_get(PREC).i32_const(1).i32_add().call(FN_PARSE_EXPR).if_().i32_const(-2).ret().end()
    emit_u8_const(OP_INSTOF)
    f.end()
    f.end()

    f.br(1)
    f.end()
