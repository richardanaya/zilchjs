"""ES6 Well-Known Symbols (`Symbol.<prop>` without call parens).

Standalone compiler helper module. Does not modify existing engine files.

Handles `Symbol.<prop>` when NOT followed by `(` (e.g. `Symbol.toPrimitive`,
`Symbol.iterator`, `Symbol.toStringTag`, `Symbol.hasInstance`, etc.) by
allocating the property name string via `FN_STR_ALLOC` and emitting
`OP_PUSH_STR <u16 str_id>` followed by `OP_SYM_FOR`. At runtime, `OP_SYM_FOR`
interns the key in the global symbol registry so repeated references to the
same `Symbol.<prop>` always evaluate to the same deterministic `TAG_SYM` value
with zero new VM opcodes required.

Wiring instructions for `scripts/engine/compiler_expr.py`:
1. Import at top of `scripts/engine/compiler_expr.py`:
     from .expr_wellknown_sym import emit_parse_symbol_dot

2. Inside `build_parse_expr()`, replace the body of the
   `# Symbol.for(key) / Symbol.keyFor(sym)` `if_()` block (lines ~540-564) with:
     C = dict(MINP=MINP, TK=TK, CUR=CUR, PREC=PREC, OP=OP, P1=P1, P2=P2, BC=BC, CIDX=CIDX, SYM=SYM)
     emit_parse_symbol_dot(f, C, emit_u8, emit_u8_const, peek_tk, advance)
     f.br(2)
     f.end()
"""

from .wasm_emit import WasmFunc
from .layout import (
    TK_IDENT,
    TK_FOR,
    TK_LPAREN,
    TK_RPAREN,
    TOK_AUX_BASE,
    SYM_OFF_BASE,
    SYM_LEN_BASE,
    OP_PUSH_STR,
    OP_SYM_FOR,
    OP_SYM_KEY_FOR,
    FN_PARSE_EXPR,
    FN_STR_ALLOC,
)


def emit_parse_symbol_dot(
    f: WasmFunc,
    C: dict,
    emit_u8,
    emit_u8_const,
    peek_tk,
    advance,
):
    """Parse `Symbol.<prop>` or `Symbol.for(key)` / `Symbol.keyFor(sym)`.

    Expects on entry:
      - We are inside the `Symbol` + `TK_DOT` `if_()` branch of `build_parse_expr()`.
      - `TK` is `TK_DOT` (not yet consumed).

    Behavior:
      - Consumes `.` and the property token.
      - If followed by `(`: parses `Symbol.for(expr)` or `Symbol.keyFor(expr)`
        and emits `OP_SYM_FOR` / `OP_SYM_KEY_FOR`.
      - If NOT followed by `(`: requires the property token to be `TK_IDENT`
        (returns `-2` otherwise), interns its source slice via `FN_STR_ALLOC`,
        and emits `OP_PUSH_STR <u16 str_id>` + `OP_SYM_FOR` to produce a
        deterministic `TAG_SYM` constant.
    """
    TK, CUR = C["TK"], C["CUR"]
    P1, BC, CIDX, SYM = C["P1"], C["BC"], C["CIDX"], C["SYM"]

    advance()  # consume '.'
    peek_tk()
    # Record whether property is `for` (TK_FOR) or an identifier (TK_IDENT)
    f.local_get(TK).i32_const(TK_FOR).i32_eq().local_set(BC)
    f.local_get(TK).i32_const(TK_IDENT).i32_eq().local_tee(P1).if_()
    f.i32_const(TOK_AUX_BASE).local_get(CUR).i32_const(2).i32_shl().i32_add().i32_load().local_set(SYM)
    f.end()
    advance()  # consume property token
    peek_tk()

    # Branch 1: `Symbol.for(key)` / `Symbol.keyFor(sym)`
    f.local_get(TK).i32_const(TK_LPAREN).i32_eq().if_()
    advance()  # consume '('
    f.i32_const(1).call(FN_PARSE_EXPR).if_().i32_const(-2).ret().end()
    peek_tk()
    f.local_get(TK).i32_const(TK_RPAREN).i32_ne().if_().i32_const(-2).ret().end()
    advance()  # consume ')'
    f.local_get(BC).if_()
    emit_u8_const(OP_SYM_FOR)
    f.else_()
    emit_u8_const(OP_SYM_KEY_FOR)
    f.end()

    # Branch 2: `Symbol.<prop>` well-known symbol (not followed by '(')
    f.else_()
    f.local_get(P1).i32_eqz().if_().i32_const(-2).ret().end()
    # Allocate property name string from SYM_OFF_BASE[SYM] / SYM_LEN_BASE[SYM]
    f.i32_const(SYM_OFF_BASE).local_get(SYM).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(SYM_LEN_BASE).local_get(SYM).i32_const(2).i32_shl().i32_add().i32_load()
    f.call(FN_STR_ALLOC).local_set(CIDX)
    emit_u8_const(OP_PUSH_STR)
    emit_u8(lambda: f.local_get(CIDX).i32_const(0xFF).i32_and())
    emit_u8(lambda: f.local_get(CIDX).i32_const(8).i32_shr_u().i32_const(0xFF).i32_and())
    emit_u8_const(OP_SYM_FOR)
    f.end()
