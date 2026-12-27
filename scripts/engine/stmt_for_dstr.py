"""Destructuring binding helpers for `let / const / var` declarations (including
`for (let/const/var <BindingPattern> = <Initializer>; ...)` loop headers).

Delegates all pattern parsing and bytecode emission to the unified recursive
Wasm compiler function `FN_PARSE_DSTR_PAT(mode)` in `stmt_dstr_rec.py`, using
zero shared RAM scratch tables.

Exports:
  - `emit_dstr_var_decl(f, TK, CUR, P1, P2, BC, peek_tk, advance, mode=None, mode_local=None)`:
      Parses a single `<BindingPattern> = <Initializer>` declarator when `TK` is
      `TK_LBRACKET` or `TK_LBRACE`, leaving `ST_CUR_TOK` positioned on `,` or `;`
      so comma-separated declarators (`let [a] = [1], b = 2;`) work seamlessly.
  - `emit_obj_dstr_decl(...)` / `emit_arr_dstr_decl(...)`:
      Backward-compatible wrappers matching the legacy `compiler_stmt.py` call sites,
      also supporting comma-separated chains (`let [a] = [1], {b} = {b: 2}, c = 3;`).
"""

from .wasm_emit import WasmFunc
from .layout import (
    FN_PARSE_DSTR_PAT,
    FN_PARSE_EXPR,
    ST_CUR_TOK,
    TK_ASSIGN,
    TK_COMMA,
    TK_EOF,
    TK_LBRACE,
    TK_LBRACKET,
    TK_LPAREN,
    TK_RBRACE,
    TK_RBRACKET,
    TK_RPAREN,
    TK_VAR,
    TOK_KIND_BASE,
)


def _emit_resolve_decl_mode(f: WasmFunc, CUR: int, dst_local: int, mode, mode_local) -> None:
    """Set `dst_local` to destructuring mode: 0 (`var`) or 2 (`let`/`const`)."""
    if mode_local is not None:
        f.local_get(mode_local).local_set(dst_local)
    elif mode is not None:
        f.i32_const(mode).local_set(dst_local)
    else:
        # Auto-detect from immediately preceding keyword token (`var` -> 0, else 2)
        f.i32_const(2).local_set(dst_local)
        f.local_get(CUR).i32_const(0).i32_gt_s().if_()
        f.i32_const(TOK_KIND_BASE).local_get(CUR).i32_const(1).i32_sub().i32_add().i32_load8_u()
        f.i32_const(TK_VAR).i32_eq().if_()
        f.i32_const(0).local_set(dst_local)
        f.end().end()


def emit_dstr_var_decl(
    f: WasmFunc,
    TK: int,
    CUR: int,
    P1: int,
    P2: int,
    BC: int,
    peek_tk,
    advance,
    mode: int | None = None,
    mode_local: int | None = None,
) -> None:
    """Emit Wasm for `<BindingPattern> = <Initializer>` when `TK` is `[` or `{`.

    How it works without an AST or scratch RAM:
      1. Saves `PAT_START = CUR` into `P1` and resolves `mode` (0 for `var`, 2 for
         `let`/`const`) into `BC`.
      2. Skips the balanced `[...]` / `{...}` pattern using `P2` as nesting depth.
      3. Expects `TK_ASSIGN` (`=`), advances past it, and compiles the RHS
         `AssignmentExpression` via `FN_PARSE_EXPR(1)` (stops at `,` or `;`).
      4. Saves `AFTER_RHS = ST_CUR_TOK` into `P2`.
      5. Rewinds `ST_CUR_TOK = PAT_START` (`P1`) and calls `FN_PARSE_DSTR_PAT(BC)`
         (which destructures the RHS on top of the VM stack and pops it).
      6. Restores `ST_CUR_TOK = AFTER_RHS` (`P2`), leaving cursor on `,` or `;`.
    """
    f.local_get(TK).i32_const(TK_LBRACKET).i32_eq()
    f.local_get(TK).i32_const(TK_LBRACE).i32_eq().i32_or().if_()

    # 1. Save pattern start and determine mode (0=var, 2=let/const)
    f.local_get(CUR).local_set(P1)
    _emit_resolve_decl_mode(f, CUR, BC, mode, mode_local)

    # 2. Skip balanced brackets/braces/parens until depth returns to 0
    f.i32_const(0).local_set(P2)
    f.block().loop()
    peek_tk()
    f.local_get(TK).i32_const(TK_EOF).i32_eq().if_().i32_const(-2).ret().end()
    f.local_get(TK).i32_const(TK_LBRACKET).i32_eq()
    f.local_get(TK).i32_const(TK_LBRACE).i32_eq().i32_or()
    f.local_get(TK).i32_const(TK_LPAREN).i32_eq().i32_or().if_()
    f.local_get(P2).i32_const(1).i32_add().local_set(P2)
    f.else_()
    f.local_get(TK).i32_const(TK_RBRACKET).i32_eq()
    f.local_get(TK).i32_const(TK_RBRACE).i32_eq().i32_or()
    f.local_get(TK).i32_const(TK_RPAREN).i32_eq().i32_or().if_()
    f.local_get(P2).i32_const(1).i32_sub().local_set(P2)
    f.end().end()
    advance()
    f.local_get(P2).i32_eqz().br_if(1)
    f.br(0)
    f.end().end()

    # 3. Expect `=` and compile RHS AssignmentExpression (min_prec=1 stops at `,`)
    peek_tk()
    f.local_get(TK).i32_const(TK_ASSIGN).i32_ne().if_().i32_const(-2).ret().end()
    advance()
    f.i32_const(1).call(FN_PARSE_EXPR).if_().i32_const(-2).ret().end()

    # 4. Save post-RHS token cursor
    f.i32_const(ST_CUR_TOK).i32_load().local_set(P2)

    # 5. Rewind to pattern start and invoke unified recursive pattern compiler
    f.i32_const(ST_CUR_TOK).local_get(P1).i32_store()
    f.local_get(BC).call(FN_PARSE_DSTR_PAT).local_tee(BC).if_()
    f.local_get(BC).ret()
    f.end()

    # 6. Restore post-RHS cursor (pointing at `,` or `;`)
    f.i32_const(ST_CUR_TOK).local_get(P2).i32_store()
    f.end()


def _emit_compat_dstr_decl(
    f: WasmFunc,
    trigger_tk: int,
    TK: int,
    CUR: int,
    P1: int,
    P2: int,
    BC: int,
    LPC: int,
    peek_tk,
    advance,
    skip_semi,
) -> None:
    """Legacy wrapper for `compiler_stmt.py` call sites before the ident declarator loop.

    Handles chains of destructuring declarators and falls through cleanly into
    the caller's identifier loop on mixed declarations like `let [a] = [1], b = 2;`.
    """
    f.local_get(TK).i32_const(trigger_tk).i32_eq().if_()
    _emit_resolve_decl_mode(f, CUR, LPC, mode=None, mode_local=None)

    f.block().loop()
    emit_dstr_var_decl(f, TK, CUR, P1, P2, BC, peek_tk, advance, mode_local=LPC)
    peek_tk()
    f.local_get(TK).i32_const(TK_COMMA).i32_ne().if_()
    skip_semi()
    f.i32_const(0).ret()
    f.end()
    advance()
    peek_tk()
    f.local_get(TK).i32_const(TK_LBRACKET).i32_eq()
    f.local_get(TK).i32_const(TK_LBRACE).i32_eq().i32_or().br_if(0)
    f.br(1)  # next declarator is an identifier -> fall through to caller's loop
    f.end().end()
    f.end()


def emit_obj_dstr_decl(
    f: WasmFunc,
    TK: int,
    CUR: int,
    SYM: int,
    P1: int,
    P2: int,
    BC: int,
    LPC: int,
    ARGC: int,
    PSYM: int,
    peek_tk,
    advance,
    skip_semi,
) -> None:
    """Backward-compatible wrapper for `let/const/var { ... } = expr;`."""
    _emit_compat_dstr_decl(f, TK_LBRACE, TK, CUR, P1, P2, BC, LPC, peek_tk, advance, skip_semi)


def emit_arr_dstr_decl(
    f: WasmFunc,
    TK: int,
    CUR: int,
    SYM: int,
    P1: int,
    P2: int,
    BC: int,
    LPC: int,
    ARGC: int,
    PSYM: int,
    peek_tk,
    advance,
    skip_semi,
) -> None:
    """Backward-compatible wrapper for `let/const/var [ ... ] = expr;`."""
    _emit_compat_dstr_decl(f, TK_LBRACKET, TK, CUR, P1, P2, BC, LPC, peek_tk, advance, skip_semi)
