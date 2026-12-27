"""
Destructuring binding helpers for `let / const / var` declarations (including
`for (let/const/var <BindingPattern> = <Initializer>; ...)` loop headers).

Provides standalone Python Wasm emitter helpers for `scripts/engine/compiler_stmt.py`:
  - `emit_obj_dstr_decl(...)`: `{ a, b: c, d = expr, e: f = expr }`
  - `emit_arr_dstr_decl(...)`: `[x, , y = expr, ...rest]`

How it works without an AST:
  Because JS syntax places the BindingPattern before `= Initializer` while
  stack-VM bytecode must evaluate `Initializer` first, each helper:
    1. Scans the BindingPattern once, recording up to 16 entries in scratch RAM
       (`DSTR_PROP_BASE`, `DSTR_TGT_BASE`, `DSTR_IDX_BASE`, `DSTR_DEF_BASE`,
       `DSTR_FLAG_BASE`), including the token cursor (`ST_CUR_TOK`) of any
       `= DefaultExpr` (skipping balanced parens/brackets/braces to the next
       `,` or closing delimiter).
    2. Consumes `=` and compiles `Initializer` via `FN_PARSE_EXPR`, leaving the
       RHS value on top of the VM stack, then saves the post-RHS `ST_CUR_TOK`.
    3. Iterates over the recorded entries:
         - Extracts the property (`OP_GET_PROP`) or element (`OP_GET_ELEM`)
         - If `default_tok >= 0`, emits:
             OP_DUP; OP_PUSH_UNDEF; OP_SEQ; OP_JMP_FALSE_POP <skip>;
             OP_POP; <compile DefaultExpr at saved token cursor>; <skip>:
         - Stores into local slot (if `ST_IN_FN`) or global var (`OP_STORE_VAR`)
           and pops.
    4. Pops the RHS value, restores `ST_CUR_TOK` to post-RHS, and calls
       `skip_semi()`.
"""

from .wasm_emit import WasmFunc
from .layout import (
    BC_BASE,
    CONST_BASE,
    FN_LEAF_EMIT_U8,
    FN_LEAF_FIND_LOCAL,
    FN_LEAF_PATCH_U16,
    FN_PARSE_EXPR,
    LOC_SYM_BASE,
    OP_DUP,
    OP_GET_ELEM,
    OP_GET_PROP,
    OP_JMP_FALSE_POP,
    OP_NEW_ARR,
    OP_POP,
    OP_PUSH_NUM,
    OP_PUSH_UNDEF,
    OP_SEQ,
    OP_STORE_LOC,
    OP_STORE_VAR,
    ST_BC_LEN,
    ST_CONST_COUNT,
    ST_CUR_TOK,
    ST_IN_FN,
    ST_LOC_COUNT,
    TK_ASSIGN,
    TK_COLON,
    TK_COMMA,
    TK_EOF,
    TK_IDENT,
    TK_LBRACE,
    TK_LBRACKET,
    TK_LPAREN,
    TK_RBRACE,
    TK_RBRACKET,
    TK_RPAREN,
    TK_SPREAD,
    TOK_AUX_BASE,
    TOK_KIND_BASE,
)

# Scratch tables in upper RAM (replaces the old 16-byte 0xFE50 table)
DSTR_MAX_ENTRIES = 16
DSTR_PROP_BASE   = 0xFE50  # u8[16]: property sym_id (object) or unused (array)
DSTR_TGT_BASE    = 0xFE60  # u8[16]: target binding sym_id
DSTR_IDX_BASE    = 0xFE70  # u8[16]: element index (array)
DSTR_FLAG_BASE   = 0xFE80  # u8[16]: bit 0 = has_default, bit 1 = is_rest
DSTR_DEF_BASE    = 0xFE90  # u32[16]: token index of default initializer (0xFE90..0xFECF)
DSTR_POST_RHS    = 0xFED0  # u32: saved ST_CUR_TOK immediately after RHS expr


def _make_emit_helpers(f: WasmFunc):
    def emit_u8(val_code_fn):
        f.i32_const(ST_BC_LEN).i32_const(BC_BASE)
        val_code_fn()
        f.call(FN_LEAF_EMIT_U8).drop()

    def emit_u8_const(v: int):
        emit_u8(lambda: f.i32_const(v))

    def emit_u16_placeholder(save_local: int):
        f.i32_const(ST_BC_LEN).i32_const(BC_BASE).i32_const(0).call(
            FN_LEAF_EMIT_U8
        ).local_set(save_local)
        emit_u8_const(0)

    def patch_u16(patch_local: int):
        f.local_get(patch_local).i32_const(BC_BASE).i32_const(
            ST_BC_LEN
        ).i32_load().call(FN_LEAF_PATCH_U16).drop()

    return emit_u8, emit_u8_const, emit_u16_placeholder, patch_u16


def _emit_skip_balanced_expr(
    f: WasmFunc,
    TK: int,
    CUR: int,
    DEPTH: int,
    close_tk: int,
    peek_tk,
    advance,
):
    """Advance past a default-value expression until top-level `,` or `close_tk`."""
    f.i32_const(0).local_set(DEPTH)
    f.block().loop()
    peek_tk()
    f.local_get(TK).i32_const(TK_EOF).i32_eq().if_().i32_const(-2).ret().end()
    # Stop at top-level comma or closing delimiter
    f.local_get(DEPTH).i32_eqz().if_()
    f.local_get(TK).i32_const(TK_COMMA).i32_eq()
    f.local_get(TK).i32_const(close_tk).i32_eq().i32_or().br_if(2)
    f.end()
    # Track nesting depth for (), [], {}
    f.local_get(TK).i32_const(TK_LPAREN).i32_eq()
    f.local_get(TK).i32_const(TK_LBRACKET).i32_eq().i32_or()
    f.local_get(TK).i32_const(TK_LBRACE).i32_eq().i32_or().if_()
    f.local_get(DEPTH).i32_const(1).i32_add().local_set(DEPTH)
    f.end()
    f.local_get(TK).i32_const(TK_RPAREN).i32_eq()
    f.local_get(TK).i32_const(TK_RBRACKET).i32_eq().i32_or()
    f.local_get(TK).i32_const(TK_RBRACE).i32_eq().i32_or().if_()
    f.local_get(DEPTH).i32_const(1).i32_sub().local_set(DEPTH)
    f.end()
    advance()
    f.br(0)
    f.end().end()


def _emit_store_binding(f: WasmFunc, SYM: int, PSYM: int, emit_u8, emit_u8_const):
    """Emit OP_STORE_LOC (inside fn) or OP_STORE_VAR (global), then OP_POP."""
    f.i32_const(ST_IN_FN).i32_load().if_()
    f.local_get(SYM).call(FN_LEAF_FIND_LOCAL).local_tee(PSYM).i32_const(0).i32_lt_s().if_()
    f.i32_const(ST_LOC_COUNT).i32_load().local_tee(PSYM)
    f.i32_const(LOC_SYM_BASE).i32_add().local_get(SYM).i32_store8()
    f.i32_const(ST_LOC_COUNT).local_get(PSYM).i32_const(1).i32_add().i32_store()
    f.end()
    emit_u8_const(OP_STORE_LOC)
    emit_u8(lambda: f.local_get(PSYM))
    f.else_()
    emit_u8_const(OP_STORE_VAR)
    emit_u8(lambda: f.local_get(SYM))
    f.end()
    emit_u8_const(OP_POP)


def _emit_default_fallback(
    f: WasmFunc,
    ENTRY_IDX: int,
    P1: int,
    emit_u8_const,
    emit_u16_placeholder,
    patch_u16,
):
    """If flag bit 0 is set, emit undefined-check + compile saved default expr."""
    f.i32_const(DSTR_FLAG_BASE).local_get(ENTRY_IDX).i32_add().i32_load8_u()
    f.i32_const(1).i32_and().if_()
    emit_u8_const(OP_DUP)
    emit_u8_const(OP_PUSH_UNDEF)
    emit_u8_const(OP_SEQ)
    emit_u8_const(OP_JMP_FALSE_POP)
    emit_u16_placeholder(P1)
    emit_u8_const(OP_POP)
    # Seek to saved default expression token index and compile it
    f.i32_const(ST_CUR_TOK)
    f.i32_const(DSTR_DEF_BASE).local_get(ENTRY_IDX).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_store()
    f.i32_const(1).call(FN_PARSE_EXPR).if_().i32_const(-2).ret().end()
    patch_u16(P1)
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
):
    """
    Emit Wasm for `let/const/var { ... } = expr;` (when current token is TK_LBRACE).
    Supports:
      - empty `{}`
      - shorthand `{ a, b }`
      - renamed `{ a: b }`
      - defaults `{ a = expr }` and `{ a: b = expr }`
      - trailing comma
    """
    emit_u8, emit_u8_const, emit_u16_placeholder, patch_u16 = _make_emit_helpers(f)

    f.local_get(TK).i32_const(TK_LBRACE).i32_eq().if_()
    advance()
    f.i32_const(0).local_set(ARGC)
    f.block().loop()
    peek_tk()
    f.local_get(TK).i32_const(TK_RBRACE).i32_eq().br_if(1)
    f.local_get(TK).i32_const(TK_IDENT).i32_ne().if_().i32_const(-2).ret().end()
    # Property name sym_id -> SYM
    f.i32_const(TOK_AUX_BASE).local_get(CUR).i32_const(2).i32_shl().i32_add().i32_load().local_set(SYM)
    f.i32_const(DSTR_PROP_BASE).local_get(ARGC).i32_add().local_get(SYM).i32_store8()
    f.i32_const(DSTR_TGT_BASE).local_get(ARGC).i32_add().local_get(SYM).i32_store8()
    f.i32_const(DSTR_FLAG_BASE).local_get(ARGC).i32_add().i32_const(0).i32_store8()
    advance()
    peek_tk()
    # Optional `: targetIdent`
    f.local_get(TK).i32_const(TK_COLON).i32_eq().if_()
    advance()
    peek_tk()
    f.local_get(TK).i32_const(TK_IDENT).i32_ne().if_().i32_const(-2).ret().end()
    f.i32_const(DSTR_TGT_BASE).local_get(ARGC).i32_add()
    f.i32_const(TOK_AUX_BASE).local_get(CUR).i32_const(2).i32_shl().i32_add().i32_load().i32_store8()
    advance()
    peek_tk()
    f.end()
    # Optional `= defaultExpr`
    f.local_get(TK).i32_const(TK_ASSIGN).i32_eq().if_()
    advance()
    f.i32_const(DSTR_FLAG_BASE).local_get(ARGC).i32_add().i32_const(1).i32_store8()
    f.i32_const(DSTR_DEF_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add()
    f.i32_const(ST_CUR_TOK).i32_load().i32_store()
    _emit_skip_balanced_expr(f, TK, CUR, P2, TK_RBRACE, peek_tk, advance)
    f.end()
    f.local_get(ARGC).i32_const(1).i32_add().local_set(ARGC)
    peek_tk()
    f.local_get(TK).i32_const(TK_COMMA).i32_ne().br_if(1)
    advance()
    f.br(0)
    f.end().end()
    peek_tk()
    f.local_get(TK).i32_const(TK_RBRACE).i32_ne().if_().i32_const(-2).ret().end()
    advance()
    peek_tk()
    f.local_get(TK).i32_const(TK_ASSIGN).i32_ne().if_().i32_const(-2).ret().end()
    advance()
    f.i32_const(1).call(FN_PARSE_EXPR).if_().i32_const(-2).ret().end()
    # Save post-RHS token cursor
    f.i32_const(DSTR_POST_RHS).i32_const(ST_CUR_TOK).i32_load().i32_store()
    # Emit extractions
    f.i32_const(0).local_set(LPC)
    f.block().loop()
    f.local_get(LPC).local_get(ARGC).i32_ge_s().br_if(1)
    f.i32_const(DSTR_PROP_BASE).local_get(LPC).i32_add().i32_load8_u().local_set(SYM)
    emit_u8_const(OP_DUP)
    emit_u8_const(OP_GET_PROP)
    emit_u8(lambda: f.local_get(SYM))
    _emit_default_fallback(f, LPC, P1, emit_u8_const, emit_u16_placeholder, patch_u16)
    f.i32_const(DSTR_TGT_BASE).local_get(LPC).i32_add().i32_load8_u().local_set(SYM)
    _emit_store_binding(f, SYM, PSYM, emit_u8, emit_u8_const)
    f.local_get(LPC).i32_const(1).i32_add().local_set(LPC)
    f.br(0)
    f.end().end()
    emit_u8_const(OP_POP)
    # Restore post-RHS token cursor
    f.i32_const(ST_CUR_TOK).i32_const(DSTR_POST_RHS).i32_load().i32_store()
    skip_semi()
    f.i32_const(0).ret()
    f.end()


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
):
    """
    Emit Wasm for `let/const/var [ ... ] = expr;` (when current token is TK_LBRACKET).
    Supports:
      - empty `[]`
      - elisions `[, , x]`
      - defaults `[x = expr]`
      - rest binding `[...rest]` (note: emits empty-array placeholder unless
        wired to an array-slice opcode; see module docstring)
      - trailing comma
    """
    emit_u8, emit_u8_const, emit_u16_placeholder, patch_u16 = _make_emit_helpers(f)

    f.local_get(TK).i32_const(TK_LBRACKET).i32_eq().if_()
    advance()
    f.i32_const(0).local_set(ARGC)  # number of recorded bindings
    f.i32_const(0).local_set(LPC)   # current array element index (counts elisions)
    f.block().loop()
    peek_tk()
    f.local_get(TK).i32_const(TK_RBRACKET).i32_eq().br_if(1)
    # Elision: bare comma
    f.local_get(TK).i32_const(TK_COMMA).i32_eq().if_()
    advance()
    f.local_get(LPC).i32_const(1).i32_add().local_set(LPC)
    f.br(1)
    f.end()
    # Optional `...rest`
    f.local_get(TK).i32_const(TK_SPREAD).i32_eq().if_()
    advance()
    peek_tk()
    f.local_get(TK).i32_const(TK_IDENT).i32_ne().if_().i32_const(-2).ret().end()
    f.i32_const(DSTR_TGT_BASE).local_get(ARGC).i32_add()
    f.i32_const(TOK_AUX_BASE).local_get(CUR).i32_const(2).i32_shl().i32_add().i32_load().i32_store8()
    f.i32_const(DSTR_IDX_BASE).local_get(ARGC).i32_add().local_get(LPC).i32_store8()
    f.i32_const(DSTR_FLAG_BASE).local_get(ARGC).i32_add().i32_const(2).i32_store8()
    advance()
    f.local_get(ARGC).i32_const(1).i32_add().local_set(ARGC)
    f.br(1)
    f.end()
    # Normal binding identifier
    f.local_get(TK).i32_const(TK_IDENT).i32_ne().if_().i32_const(-2).ret().end()
    f.i32_const(DSTR_TGT_BASE).local_get(ARGC).i32_add()
    f.i32_const(TOK_AUX_BASE).local_get(CUR).i32_const(2).i32_shl().i32_add().i32_load().i32_store8()
    f.i32_const(DSTR_IDX_BASE).local_get(ARGC).i32_add().local_get(LPC).i32_store8()
    f.i32_const(DSTR_FLAG_BASE).local_get(ARGC).i32_add().i32_const(0).i32_store8()
    advance()
    peek_tk()
    # Optional `= defaultExpr`
    f.local_get(TK).i32_const(TK_ASSIGN).i32_eq().if_()
    advance()
    f.i32_const(DSTR_FLAG_BASE).local_get(ARGC).i32_add().i32_const(1).i32_store8()
    f.i32_const(DSTR_DEF_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add()
    f.i32_const(ST_CUR_TOK).i32_load().i32_store()
    _emit_skip_balanced_expr(f, TK, CUR, P2, TK_RBRACKET, peek_tk, advance)
    f.end()
    f.local_get(ARGC).i32_const(1).i32_add().local_set(ARGC)
    f.local_get(LPC).i32_const(1).i32_add().local_set(LPC)
    peek_tk()
    f.local_get(TK).i32_const(TK_COMMA).i32_ne().br_if(1)
    advance()
    f.br(0)
    f.end().end()
    peek_tk()
    f.local_get(TK).i32_const(TK_RBRACKET).i32_ne().if_().i32_const(-2).ret().end()
    advance()
    peek_tk()
    f.local_get(TK).i32_const(TK_ASSIGN).i32_ne().if_().i32_const(-2).ret().end()
    advance()
    f.i32_const(1).call(FN_PARSE_EXPR).if_().i32_const(-2).ret().end()
    # Save post-RHS token cursor
    f.i32_const(DSTR_POST_RHS).i32_const(ST_CUR_TOK).i32_load().i32_store()
    # Emit extractions
    f.i32_const(0).local_set(LPC)
    f.block().loop()
    f.local_get(LPC).local_get(ARGC).i32_ge_s().br_if(1)
    f.i32_const(DSTR_FLAG_BASE).local_get(LPC).i32_add().i32_load8_u()
    f.i32_const(2).i32_and().if_()
    # Rest element: push empty array placeholder (slice opcode can replace this)
    emit_u8_const(OP_NEW_ARR)
    emit_u8_const(0)
    f.else_()
    emit_u8_const(OP_DUP)
    # Push element index as f64 constant
    f.i32_const(ST_CONST_COUNT).i32_load().local_set(BC)
    f.i32_const(CONST_BASE).local_get(BC).i32_const(3).i32_shl().i32_add()
    f.i32_const(DSTR_IDX_BASE).local_get(LPC).i32_add().i32_load8_u().f64_convert_i32_s().f64_store()
    f.i32_const(ST_CONST_COUNT).local_get(BC).i32_const(1).i32_add().i32_store()
    emit_u8_const(OP_PUSH_NUM)
    emit_u8(lambda: f.local_get(BC).i32_const(0xFF).i32_and())
    emit_u8(lambda: f.local_get(BC).i32_const(8).i32_shr_u().i32_const(0xFF).i32_and())
    emit_u8_const(OP_GET_ELEM)
    _emit_default_fallback(f, LPC, P1, emit_u8_const, emit_u16_placeholder, patch_u16)
    f.end()
    f.i32_const(DSTR_TGT_BASE).local_get(LPC).i32_add().i32_load8_u().local_set(SYM)
    _emit_store_binding(f, SYM, PSYM, emit_u8, emit_u8_const)
    f.local_get(LPC).i32_const(1).i32_add().local_set(LPC)
    f.br(0)
    f.end().end()
    emit_u8_const(OP_POP)
    # Restore post-RHS token cursor
    f.i32_const(ST_CUR_TOK).i32_const(DSTR_POST_RHS).i32_load().i32_store()
    skip_semi()
    f.i32_const(0).ret()
    f.end()
