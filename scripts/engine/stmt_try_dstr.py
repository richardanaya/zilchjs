"""
Destructuring parameter binding helper for `catch ([a, b])` and `catch ({x, y})`.

Standalone Wasm compiler emitter for `scripts/engine/stmt_finally.py` /
`scripts/engine/compiler_stmt.py`.

Supported `catch` parameter forms:
  - Simple identifier:
      `catch (e)`
  - Array destructuring (with elisions, default initializers, and rest element):
      `catch ([a, b])`
      `catch ([, b = 1, ...rest])`
  - Object destructuring (with shorthand, renamed bindings, and default initializers):
      `catch ({x, y})`
      `catch ({x: a, y = 2, z: b = 3})`
      `catch ({})`

Runtime stack contract:
  - On entry, the thrown value is on top of the VM value stack.
  - On exit, all bound variables have been stored via `OP_STORE_VAR` and the
    thrown value has been popped via `OP_POP`.
"""

from .wasm_emit import WasmFunc
from .layout import (
    BC_BASE,
    CONST_BASE,
    FN_LEAF_EMIT_U8,
    FN_LEAF_PATCH_U16,
    FN_PARSE_EXPR,
    OP_ARR_TOSPLICE,
    OP_DUP,
    OP_GET_ELEM,
    OP_GET_PROP,
    OP_JMP_FALSE_POP,
    OP_POP,
    OP_PUSH_NUM,
    OP_PUSH_UNDEF,
    OP_SEQ,
    OP_STORE_VAR,
    ST_BC_LEN,
    ST_CONST_COUNT,
    TK_ASSIGN,
    TK_COLON,
    TK_COMMA,
    TK_IDENT,
    TK_LBRACE,
    TK_LBRACKET,
    TK_RBRACE,
    TK_RBRACKET,
    TK_RPAREN,
    TK_SPREAD,
    TOK_AUX_BASE,
)


def _emit_u8_const(f: WasmFunc, v: int) -> None:
    f.i32_const(ST_BC_LEN).i32_const(BC_BASE).i32_const(v).call(FN_LEAF_EMIT_U8).drop()


def _emit_u8_local(f: WasmFunc, local_idx: int) -> None:
    f.i32_const(ST_BC_LEN).i32_const(BC_BASE).local_get(local_idx).call(FN_LEAF_EMIT_U8).drop()


def _emit_u16_placeholder(f: WasmFunc, save_local: int) -> None:
    f.i32_const(ST_BC_LEN).i32_const(BC_BASE).i32_const(0).call(FN_LEAF_EMIT_U8).local_set(save_local)
    _emit_u8_const(f, 0)


def _patch_u16_here(f: WasmFunc, patch_local: int) -> None:
    f.local_get(patch_local).i32_const(BC_BASE).i32_const(ST_BC_LEN).i32_load().call(FN_LEAF_PATCH_U16).drop()


def _emit_push_i32_as_num(f: WasmFunc, val_local: int, const_idx_local: int) -> None:
    """Append `val_local` (converted to f64) to the constant pool and emit OP_PUSH_NUM."""
    f.i32_const(ST_CONST_COUNT).i32_load().local_set(const_idx_local)
    f.i32_const(CONST_BASE).local_get(const_idx_local).i32_const(3).i32_shl().i32_add()
    f.local_get(val_local).f64_convert_i32_s().f64_store()
    f.i32_const(ST_CONST_COUNT).local_get(const_idx_local).i32_const(1).i32_add().i32_store()
    _emit_u8_const(f, OP_PUSH_NUM)
    f.i32_const(ST_BC_LEN).i32_const(BC_BASE).local_get(const_idx_local).i32_const(0xFF).i32_and().call(FN_LEAF_EMIT_U8).drop()
    f.i32_const(ST_BC_LEN).i32_const(BC_BASE).local_get(const_idx_local).i32_const(8).i32_shr_u().i32_const(0xFF).i32_and().call(FN_LEAF_EMIT_U8).drop()


def _emit_push_const_zero(f: WasmFunc, const_idx_local: int) -> None:
    """Append 0.0 to the constant pool and emit OP_PUSH_NUM."""
    f.i32_const(ST_CONST_COUNT).i32_load().local_set(const_idx_local)
    f.i32_const(CONST_BASE).local_get(const_idx_local).i32_const(3).i32_shl().i32_add()
    f.f64_const(0.0).f64_store()
    f.i32_const(ST_CONST_COUNT).local_get(const_idx_local).i32_const(1).i32_add().i32_store()
    _emit_u8_const(f, OP_PUSH_NUM)
    f.i32_const(ST_BC_LEN).i32_const(BC_BASE).local_get(const_idx_local).i32_const(0xFF).i32_and().call(FN_LEAF_EMIT_U8).drop()
    f.i32_const(ST_BC_LEN).i32_const(BC_BASE).local_get(const_idx_local).i32_const(8).i32_shr_u().i32_const(0xFF).i32_and().call(FN_LEAF_EMIT_U8).drop()


def _emit_optional_default(
    f: WasmFunc,
    TK: int,
    PATCH: int,
    peek_tk,
    advance,
) -> None:
    """
    If next token is `=`, emit default-initializer evaluation:
      if (top === undefined) { pop; eval(default_expr); }
    Uses `PATCH` as a temporary local for the u16 jump patch offset.
    """
    peek_tk()
    f.local_get(TK).i32_const(TK_ASSIGN).i32_eq().if_()
    advance()
    _emit_u8_const(f, OP_DUP)
    _emit_u8_const(f, OP_PUSH_UNDEF)
    _emit_u8_const(f, OP_SEQ)
    _emit_u8_const(f, OP_JMP_FALSE_POP)
    _emit_u16_placeholder(f, PATCH)
    _emit_u8_const(f, OP_POP)
    f.i32_const(1).call(FN_PARSE_EXPR).if_().i32_const(-2).ret().end()
    _patch_u16_here(f, PATCH)
    f.end()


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
    """
    Emit `catch (<param>)` parameter parsing and bytecode binding.

    Preconditions:
      - `TK_LPAREN` has already been consumed.
      - `peek_tk()` has been called so `TK` holds the first token after `(`.
      - At runtime, the thrown value is on top of the VM value stack.

    Postconditions:
      - Consumes through the matching `TK_RPAREN`.
      - Emits bytecode to bind all target variables and pops the thrown value.
      - Returns `-2` immediately on syntax error.
    """
    # ------------------------------------------------------------------
    # Case 1: Array destructuring: catch ([a, b, , c = 1, ...rest])
    # ------------------------------------------------------------------
    f.local_get(TK).i32_const(TK_LBRACKET).i32_eq().if_()
    advance()
    f.i32_const(0).local_set(ARGC)  # element index

    f.block().loop()
    peek_tk()
    f.local_get(TK).i32_const(TK_RBRACKET).i32_eq().br_if(1)

    # Elision: `,` with no binding
    f.local_get(TK).i32_const(TK_COMMA).i32_eq().if_()
    advance()
    f.local_get(ARGC).i32_const(1).i32_add().local_set(ARGC)
    f.br(1)  # continue loop
    f.end()

    # Rest element: `...ident`
    f.local_get(TK).i32_const(TK_SPREAD).i32_eq().if_()
    advance()
    peek_tk()
    f.local_get(TK).i32_const(TK_IDENT).i32_ne().if_().i32_const(-2).ret().end()
    f.i32_const(TOK_AUX_BASE).local_get(CUR).i32_const(2).i32_shl().i32_add().i32_load().local_set(SYM)
    advance()
    # Non-mutating slice: arr.toSpliced(0, ARGC) -> elements from ARGC to end
    _emit_u8_const(f, OP_DUP)
    _emit_push_const_zero(f, BC)
    _emit_push_i32_as_num(f, ARGC, BC)
    _emit_u8_const(f, OP_ARR_TOSPLICE)
    _emit_u8_const(f, OP_STORE_VAR)
    _emit_u8_local(f, SYM)
    _emit_u8_const(f, OP_POP)
    f.br(2)  # rest element must be last; exit loop
    f.end()

    # SingleNameBinding: `ident [= defaultExpr]`
    f.local_get(TK).i32_const(TK_IDENT).i32_ne().if_().i32_const(-2).ret().end()
    f.i32_const(TOK_AUX_BASE).local_get(CUR).i32_const(2).i32_shl().i32_add().i32_load().local_set(SYM)
    advance()

    _emit_u8_const(f, OP_DUP)
    _emit_push_i32_as_num(f, ARGC, BC)
    _emit_u8_const(f, OP_GET_ELEM)

    _emit_optional_default(f, TK, PSYM, peek_tk, advance)

    _emit_u8_const(f, OP_STORE_VAR)
    _emit_u8_local(f, SYM)
    _emit_u8_const(f, OP_POP)

    f.local_get(ARGC).i32_const(1).i32_add().local_set(ARGC)
    peek_tk()
    f.local_get(TK).i32_const(TK_COMMA).i32_ne().br_if(1)
    advance()
    f.br(0)
    f.end().end()  # end loop, end block

    peek_tk()
    f.local_get(TK).i32_const(TK_RBRACKET).i32_ne().if_().i32_const(-2).ret().end()
    advance()
    peek_tk()
    f.local_get(TK).i32_const(TK_RPAREN).i32_ne().if_().i32_const(-2).ret().end()
    advance()
    _emit_u8_const(f, OP_POP)  # pop thrown array

    # ------------------------------------------------------------------
    # Case 2: Object destructuring: catch ({x, y: a, z = 1, w: b = 2})
    # ------------------------------------------------------------------
    f.else_()
    f.local_get(TK).i32_const(TK_LBRACE).i32_eq().if_()
    advance()

    f.block().loop()
    peek_tk()
    f.local_get(TK).i32_const(TK_RBRACE).i32_eq().br_if(1)

    # Property key identifier
    f.local_get(TK).i32_const(TK_IDENT).i32_ne().if_().i32_const(-2).ret().end()
    f.i32_const(TOK_AUX_BASE).local_get(CUR).i32_const(2).i32_shl().i32_add().i32_load().local_tee(PSYM).local_set(SYM)
    advance()

    # Optional `: targetIdent`
    peek_tk()
    f.local_get(TK).i32_const(TK_COLON).i32_eq().if_()
    advance()
    peek_tk()
    f.local_get(TK).i32_const(TK_IDENT).i32_ne().if_().i32_const(-2).ret().end()
    f.i32_const(TOK_AUX_BASE).local_get(CUR).i32_const(2).i32_shl().i32_add().i32_load().local_set(SYM)
    advance()
    f.end()

    _emit_u8_const(f, OP_DUP)
    _emit_u8_const(f, OP_GET_PROP)
    _emit_u8_local(f, PSYM)

    _emit_optional_default(f, TK, BC, peek_tk, advance)

    _emit_u8_const(f, OP_STORE_VAR)
    _emit_u8_local(f, SYM)
    _emit_u8_const(f, OP_POP)

    peek_tk()
    f.local_get(TK).i32_const(TK_COMMA).i32_ne().br_if(1)
    advance()
    f.br(0)
    f.end().end()  # end loop, end block

    peek_tk()
    f.local_get(TK).i32_const(TK_RBRACE).i32_ne().if_().i32_const(-2).ret().end()
    advance()
    peek_tk()
    f.local_get(TK).i32_const(TK_RPAREN).i32_ne().if_().i32_const(-2).ret().end()
    advance()
    _emit_u8_const(f, OP_POP)  # pop thrown object

    # ------------------------------------------------------------------
    # Case 3: Simple identifier: catch (e)
    # ------------------------------------------------------------------
    f.else_()
    f.local_get(TK).i32_const(TK_IDENT).i32_ne().if_().i32_const(-2).ret().end()
    f.i32_const(TOK_AUX_BASE).local_get(CUR).i32_const(2).i32_shl().i32_add().i32_load().local_set(SYM)
    advance()
    peek_tk()
    f.local_get(TK).i32_const(TK_RPAREN).i32_ne().if_().i32_const(-2).ret().end()
    advance()
    _emit_u8_const(f, OP_STORE_VAR)
    _emit_u8_local(f, SYM)
    _emit_u8_const(f, OP_POP)
    f.end()
    f.end()
