"""Destructuring & lexical parameter binding helper for `catch (...)`.

Standalone Wasm compiler emitter for `scripts/engine/stmt_finally.py` /
`scripts/engine/compiler_stmt.py`.

Supported `catch` parameter forms:
  - Simple identifier (including contextual `let`/`async`/`await`/`yield`):
      `catch (e)` — lexically scoped via `FN_LEX_BIND_SYM` at top level, or
      bound to a function-local slot when `ST_IN_FN != 0`.
  - Arbitrary nested ArrayPattern / ObjectPattern via `FN_PARSE_DSTR_PAT(1)`:
      `catch ([a, [b, c] = [1, 2], ...rest])`
      `catch ({ x, y: { z } = {}, "k": v, 0: n, [expr]: w, ...rest })`

Runtime stack contract:
  - On entry, the thrown value is on top of the VM value stack.
  - On exit, all bound variables have been stored and the thrown value has been
    consumed (popped).
"""

from .wasm_emit import WasmFunc
from .layout import (
    BC_BASE,
    FN_INTERN_IDENT,
    FN_LEAF_EMIT_U8,
    FN_LEAF_FIND_LOCAL,
    FN_LEX_BIND_SYM,
    FN_PARSE_DSTR_PAT,
    LOC_SYM_BASE,
    OP_POP,
    OP_STORE_LOC,
    OP_STORE_VAR,
    ST_BC_LEN,
    ST_IN_FN,
    ST_LOC_COUNT,
    TK_ASYNC,
    TK_AWAIT,
    TK_IDENT,
    TK_LBRACE,
    TK_LBRACKET,
    TK_LET,
    TK_RPAREN,
    TK_YIELD,
    TOK_AUX_BASE,
)
from .stmt_with_forlet import emit_check_strict_catch_param

_CATCH_BIND_KW = (
    (TK_LET, 3),
    (TK_ASYNC, 5),
    (TK_AWAIT, 5),
    (TK_YIELD, 5),
)


def _emit_u8_const(f: WasmFunc, v: int) -> None:
    f.i32_const(ST_BC_LEN).i32_const(BC_BASE).i32_const(v).call(FN_LEAF_EMIT_U8).drop()


def _emit_u8_local(f: WasmFunc, local_idx: int) -> None:
    f.i32_const(ST_BC_LEN).i32_const(BC_BASE).local_get(local_idx).call(FN_LEAF_EMIT_U8).drop()


def emit_catch_param_binding(
    f: WasmFunc,
    TK: int,
    CUR: int,
    SYM: int,
    BC: int,
    ARGC: int,
    PSYM: int,
    peek_tk,
    advance,
) -> None:
    """Emit `catch (<param>)` parameter parsing and bytecode binding.

    Preconditions:
      - `TK_LPAREN` has already been consumed via `advance()`.
      - At runtime, the thrown value is on top of the VM value stack.
      - Enclosing `stmt_finally.py` pushes/pops the lexical catch scope around
        this parameter binding and the catch block when `ST_IN_FN == 0`.

    Postconditions:
      - Consumes through the matching `TK_RPAREN`.
      - Emits bytecode to bind all target variables and consumes the thrown value.
      - Returns `-2` immediately on syntax error.
    """
    peek_tk()

    # ------------------------------------------------------------------
    # Case 1: ArrayPattern / ObjectPattern destructuring -> FN_PARSE_DSTR_PAT(1)
    # ------------------------------------------------------------------
    f.local_get(TK).i32_const(TK_LBRACKET).i32_eq()
    f.local_get(TK).i32_const(TK_LBRACE).i32_eq().i32_or().if_()
    f.i32_const(1).call(FN_PARSE_DSTR_PAT).if_().i32_const(-2).ret().end()
    peek_tk()
    f.local_get(TK).i32_const(TK_RPAREN).i32_ne().if_().i32_const(-2).ret().end()
    advance()

    # ------------------------------------------------------------------
    # Case 2: Simple identifier: catch (e) (also accepts let/async/await/yield)
    # ------------------------------------------------------------------
    f.else_()
    f.local_get(TK).i32_const(TK_IDENT).i32_eq().if_()
    f.i32_const(TOK_AUX_BASE).local_get(CUR).i32_const(2).i32_shl().i32_add().i32_load().local_set(SYM)
    f.else_()
    f.i32_const(0).local_set(PSYM)
    for kw_tk, kw_len in _CATCH_BIND_KW:
        f.local_get(TK).i32_const(kw_tk).i32_eq().if_()
        f.i32_const(kw_len).local_set(PSYM)
        f.end()
    f.local_get(PSYM).i32_eqz().if_().i32_const(-2).ret().end()
    f.i32_const(TOK_AUX_BASE).local_get(CUR).i32_const(2).i32_shl().i32_add().i32_load()
    f.local_get(PSYM).call(FN_INTERN_IDENT).local_tee(SYM)
    f.i32_const(0).i32_lt_s().if_().i32_const(-2).ret().end()
    f.end()
    advance()

    peek_tk()
    f.local_get(TK).i32_const(TK_RPAREN).i32_ne().if_().i32_const(-2).ret().end()
    advance()

    # Strict-mode catch parameter check (rejects catch(eval) / catch(arguments))
    emit_check_strict_catch_param(f, SYM, BC, PSYM)

    # Bind in local slot (inside function) or lexical catch scope (top level)
    f.i32_const(ST_IN_FN).i32_load().if_()
    f.local_get(SYM).call(FN_LEAF_FIND_LOCAL).local_tee(PSYM).i32_const(0).i32_lt_s().if_()
    f.i32_const(ST_LOC_COUNT).i32_load().local_tee(PSYM)
    f.i32_const(LOC_SYM_BASE).i32_add().local_get(SYM).i32_store8()
    f.i32_const(ST_LOC_COUNT).local_get(PSYM).i32_const(1).i32_add().i32_store()
    f.end()
    _emit_u8_const(f, OP_STORE_LOC)
    _emit_u8_local(f, PSYM)
    f.else_()
    f.local_get(SYM).call(FN_LEX_BIND_SYM).local_set(SYM)
    _emit_u8_const(f, OP_STORE_VAR)
    _emit_u8_local(f, SYM)
    f.end()
    _emit_u8_const(f, OP_POP)
    f.end()
