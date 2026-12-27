"""
Compile-time lexical block scope renaming module for zerolang-js-wasm.

Exports 5 WasmFunc builders matching the function indices in layout.py:
  - build_lex_resolve_sym()    -> FN_LEX_RESOLVE_SYM   ([I32], [I32])
  - build_lex_push_scope()     -> FN_LEX_PUSH_SCOPE    ([], [I32])
  - build_lex_pop_scope()      -> FN_LEX_POP_SCOPE     ([], [I32])
  - build_lex_bind_sym()       -> FN_LEX_BIND_SYM      ([I32], [I32])
  - build_lex_prescan_block()  -> FN_LEX_PRESCAN_BLOCK ([I32, I32], [I32])

Memory layout (from layout.py, 0x45840..0x4591F):
  ST_LEX_TOP       = 0x45840  u32      active rename stack top (0..64)
  ST_LEX_DEPTH     = 0x45844  u32      active scope nesting depth (0..16)
  ST_LEX_NEXT_SYM  = 0x45848  u32      next fresh renamed sym (counts down from 254)
  LEX_OLD_SYM      = 0x45860  u8[64]   original sym IDs
  LEX_NEW_SYM      = 0x458A0  u8[64]   renamed sym IDs
  LEX_DEPTH_MARK   = 0x458E0  u32[16]  saved ST_LEX_TOP at each scope entry
"""

from .wasm_emit import WasmFunc, I32
from .layout import *


LEX_MAX_STACK = 64
LEX_MAX_DEPTH = 16
LEX_SYM_START = 254
TOK_MAX_BOUND = 4095


def build_lex_resolve_sym() -> WasmFunc:
    """
    FN_LEX_RESOLVE_SYM: (sym: i32) -> resolved_sym: i32
    Fast path: if ST_LEX_TOP <= 0, immediately return sym.
    Otherwise scan i from ST_LEX_TOP - 1 down to 0:
      if LEX_OLD_SYM[i] == sym: return LEX_NEW_SYM[i]
    Return sym if not found.
    """
    # params: 0=sym; locals: 1=i
    f = WasmFunc([I32], [I32], [(1, I32)])
    SYM, I = 0, 1

    f.i32_const(ST_LEX_TOP).i32_load().local_tee(I)
    f.i32_const(0).i32_le_s().if_()
    f.local_get(SYM).ret()
    f.end()

    f.block()
    f.loop()
    f.local_get(I).i32_const(1).i32_sub().local_tee(I)
    f.i32_const(LEX_OLD_SYM).i32_add().i32_load8_u()
    f.local_get(SYM).i32_eq().if_()
    f.local_get(I).i32_const(LEX_NEW_SYM).i32_add().i32_load8_u().ret()
    f.end()
    f.local_get(I).i32_const(0).i32_gt_s().br_if(0)
    f.end()
    f.end()

    f.local_get(SYM)
    return f


def build_lex_push_scope() -> WasmFunc:
    """
    FN_LEX_PUSH_SCOPE: () -> depth: i32
    d = ST_LEX_DEPTH (guard d < 16).
    LEX_DEPTH_MARK[d] = ST_LEX_TOP.
    ST_LEX_DEPTH = d + 1.
    Returns d + 1 (or d if already at max depth).
    """
    # locals: 0=d
    f = WasmFunc([], [I32], [(1, I32)])
    D = 0

    f.i32_const(ST_LEX_DEPTH).i32_load().local_tee(D)
    f.i32_const(LEX_MAX_DEPTH).i32_ge_u().if_()
    f.local_get(D).ret()
    f.end()

    # LEX_DEPTH_MARK[d] = ST_LEX_TOP
    f.i32_const(LEX_DEPTH_MARK).local_get(D).i32_const(2).i32_shl().i32_add()
    f.i32_const(ST_LEX_TOP).i32_load().i32_store()

    # ST_LEX_DEPTH = d + 1
    f.i32_const(ST_LEX_DEPTH)
    f.local_get(D).i32_const(1).i32_add().local_tee(D)
    f.i32_store()

    f.local_get(D)
    return f


def build_lex_pop_scope() -> WasmFunc:
    """
    FN_LEX_POP_SCOPE: () -> depth: i32
    If ST_LEX_DEPTH <= 0, return 0.
    d = ST_LEX_DEPTH - 1.
    ST_LEX_DEPTH = d.
    ST_LEX_TOP = LEX_DEPTH_MARK[d].
    Returns d.
    """
    # locals: 0=d
    f = WasmFunc([], [I32], [(1, I32)])
    D = 0

    f.i32_const(ST_LEX_DEPTH).i32_load().local_tee(D)
    f.i32_const(0).i32_le_s().if_()
    f.i32_const(0).ret()
    f.end()

    # d = d - 1; ST_LEX_DEPTH = d
    f.local_get(D).i32_const(1).i32_sub().local_set(D)
    f.i32_const(ST_LEX_DEPTH).local_get(D).i32_store()

    # ST_LEX_TOP = LEX_DEPTH_MARK[d]
    f.i32_const(ST_LEX_TOP)
    f.i32_const(LEX_DEPTH_MARK).local_get(D).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_store()

    f.local_get(D)
    return f


def build_lex_bind_sym() -> WasmFunc:
    """
    FN_LEX_BIND_SYM: (sym: i32) -> new_sym: i32
    - If ST_LEX_DEPTH <= 0: return sym (top-level global scope, no renaming).
    - If sym is already bound in the current (innermost) scope
      (i from ST_LEX_TOP - 1 down to LEX_DEPTH_MARK[ST_LEX_DEPTH - 1]):
      return existing LEX_NEW_SYM[i].
    - Guard ST_LEX_TOP < 64.
    - Allocate fresh sym ns counting down from 254 (initializing 0 -> 254).
      If ns <= ST_SYM_COUNT + 2, return sym (collision guard).
      ST_LEX_NEXT_SYM = ns - 1.
    - Push (sym, ns) at ST_LEX_TOP, increment ST_LEX_TOP.
    - Set VAR_TAG_BASE[ns] = TAG_TDZ.
    - Return ns.
    """
    # params: 0=sym; locals: 1=depth, 2=top, 3=mark, 4=i, 5=ns
    f = WasmFunc([I32], [I32], [(5, I32)])
    SYM, DEPTH, TOP, MARK, I, NS = 0, 1, 2, 3, 4, 5

    # If ST_LEX_DEPTH <= 0 -> global scope, no renaming
    f.i32_const(ST_LEX_DEPTH).i32_load().local_tee(DEPTH)
    f.i32_const(0).i32_le_s().if_()
    f.local_get(SYM).ret()
    f.end()

    # Load mark = LEX_DEPTH_MARK[depth - 1] and top = ST_LEX_TOP
    f.i32_const(LEX_DEPTH_MARK)
    f.local_get(DEPTH).i32_const(1).i32_sub().i32_const(2).i32_shl().i32_add()
    f.i32_load().local_set(MARK)
    f.i32_const(ST_LEX_TOP).i32_load().local_set(TOP)

    # Scan current scope [top - 1 .. mark] for an existing binding of sym
    f.local_get(TOP).local_get(MARK).i32_gt_s().if_()
    f.local_get(TOP).local_set(I)
    f.block()
    f.loop()
    f.local_get(I).i32_const(1).i32_sub().local_tee(I)
    f.i32_const(LEX_OLD_SYM).i32_add().i32_load8_u()
    f.local_get(SYM).i32_eq().if_()
    f.local_get(I).i32_const(LEX_NEW_SYM).i32_add().i32_load8_u().ret()
    f.end()
    f.local_get(I).local_get(MARK).i32_gt_s().br_if(0)
    f.end()
    f.end()
    f.end()

    # Guard stack capacity (top < 64)
    f.local_get(TOP).i32_const(LEX_MAX_STACK).i32_ge_u().if_()
    f.local_get(SYM).ret()
    f.end()

    # Allocate fresh sym counting down from 254
    f.i32_const(ST_LEX_NEXT_SYM).i32_load().local_tee(NS)
    f.i32_eqz().if_()
    f.i32_const(LEX_SYM_START).local_set(NS)
    f.end()

    # Collision guard: if ns <= ST_SYM_COUNT + 2, return sym
    f.local_get(NS)
    f.i32_const(ST_SYM_COUNT).i32_load().i32_const(2).i32_add()
    f.i32_le_s().if_()
    f.local_get(SYM).ret()
    f.end()

    # ST_LEX_NEXT_SYM = ns - 1
    f.i32_const(ST_LEX_NEXT_SYM).local_get(NS).i32_const(1).i32_sub().i32_store()

    # LEX_OLD_SYM[top] = sym; LEX_NEW_SYM[top] = ns; ST_LEX_TOP = top + 1
    f.i32_const(LEX_OLD_SYM).local_get(TOP).i32_add().local_get(SYM).i32_store8()
    f.i32_const(LEX_NEW_SYM).local_get(TOP).i32_add().local_get(NS).i32_store8()
    f.i32_const(ST_LEX_TOP).local_get(TOP).i32_const(1).i32_add().i32_store()

    # Ensure VAR_TAG_BASE[ns] = TAG_TDZ
    f.i32_const(VAR_TAG_BASE).local_get(NS).i32_add().i32_const(TAG_TDZ).i32_store8()

    f.local_get(NS)
    return f


def build_lex_prescan_block() -> WasmFunc:
    """
    FN_LEX_PRESCAN_BLOCK: (start_tok: i32, is_switch: i32) -> bound_count: i32
    Pre-scans a block `{ ... }` (or `switch (...) { ... }`) starting right AFTER
    the opening `{` at `start_tok`, binding all top-level (bdepth==0 && pdepth==0)
    lexical declarations until the matching closing `}` or `TK_EOF`:
      - `let` / `const` simple idents, destructuring patterns (`[...]` / `{...}`),
        and comma-separated declarator lists (`let a = 1, b = 2;`)
      - `class Name`
      - `function* Name` (always lexical; plain `function Name` is sloppy Annex B)
      - `async function [*] Name`
    Returns the number of lexical bindings registered.
    """
    # params: 0=start_tok, 1=is_switch
    # locals: 2=i, 3=tk, 4=bdepth, 5=pdepth, 6=bound,
    #         7=j, 8=t1, 9=d1, 10=d2, 11=flag, 12=prev, 13=tmp
    f = WasmFunc([I32, I32], [I32], [(12, I32)])
    START_TOK, IS_SWITCH = 0, 1
    I, TK, BDEPTH, PDEPTH, BOUND, J, T1, D1, D2, FLAG, PREV, TMP = range(2, 14)

    def load_tk(idx_local: int, dst_local: int):
        f.i32_const(TOK_KIND_BASE).local_get(idx_local).i32_add().i32_load8_u().local_set(dst_local)

    def bind_tok_aux(idx_local: int):
        f.i32_const(TOK_AUX_BASE).local_get(idx_local).i32_const(2).i32_shl().i32_add().i32_load()
        f.call(FN_LEX_BIND_SYM).drop()
        f.local_get(BOUND).i32_const(1).i32_add().local_set(BOUND)

    def emit_in_set(val_local: int, toks):
        for k_idx, k in enumerate(toks):
            f.local_get(val_local).i32_const(k).i32_eq()
            if k_idx > 0:
                f.i32_or()

    def load_prev_tk():
        f.local_get(I).local_get(START_TOK).i32_gt_s().if_()
        f.i32_const(TOK_KIND_BASE).local_get(I).i32_const(1).i32_sub().i32_add().i32_load8_u().local_set(PREV)
        f.else_()
        f.i32_const(TK_SEMI).local_set(PREV)
        f.end()

    # Tokens that indicate `class` / `function*` / `async function` is an
    # expression or property access rather than a lexical declaration.
    EXPR_PREFIX_TOKS = (
        TK_DOT, TK_QDOT, TK_ASSIGN, TK_PLUSEQ, TK_MINUSEQ, TK_STAREQ, TK_SLASHEQ, TK_MODEQ,
        TK_RETURN, TK_THROW, TK_YIELD, TK_AWAIT, TK_VOID, TK_TYPEOF, TK_NEW, TK_DELETE,
        TK_EXTENDS, TK_CASE, TK_COMMA, TK_QMARK, TK_ARROW,
        TK_BANG, TK_PLUS, TK_MINUS, TK_STAR, TK_SLASH, TK_MOD,
        TK_AND, TK_OR, TK_NULLISH, TK_EQ, TK_NE, TK_SEQ, TK_SNE,
        TK_LT, TK_LE, TK_GT, TK_GE,
        TK_BAND, TK_BOR, TK_BXOR, TK_BNOT, TK_SHL, TK_SHR, TK_USHR, TK_POW,
        TK_IN, TK_INSTOF,
    )

    # Statement-starting keywords that terminate an un-semicoloned `let`/`const`
    # initializer via ASI (unless preceded by `.` or `?.`).
    STMT_START_TOKS = (
        TK_LET, TK_CONST, TK_VAR, TK_IF, TK_WHILE, TK_FOR, TK_DO,
        TK_SWITCH, TK_CASE, TK_DEFAULT, TK_RETURN, TK_THROW, TK_TRY,
        TK_BREAK, TK_CONTINUE, TK_EXPORT, TK_IMPORT,
    )

    # Tokens that cannot follow a value-ending token at depth (0, 0) without ASI.
    POST_VAL_ASI_TOKS = (
        TK_IDENT, TK_CLASS, TK_FUNCTION, TK_ASYNC,
        TK_NUM, TK_STR, TK_TRUE, TK_FALSE, TK_NULL, TK_UNDEF,
        TK_NAN, TK_INF, TK_BIGINT, TK_THIS,
        TK_NEW, TK_TYPEOF, TK_VOID, TK_DELETE,
    )

    # Value-ending tokens inside an initializer expression.
    VAL_END_TOKS = (
        TK_IDENT, TK_NUM, TK_STR, TK_TRUE, TK_FALSE, TK_NULL, TK_UNDEF,
        TK_NAN, TK_INF, TK_BIGINT, TK_THIS,
    )

    # Emit check: is current container in pattern scan an object pattern `{...}`?
    # True iff D1 > 0 && D1 <= 31 && ((D2 >> (D1 - 1)) & 1) != 0
    def emit_pat_is_obj():
        f.local_get(D1).i32_const(0).i32_gt_s()
        f.local_get(D1).i32_const(31).i32_le_s().i32_and()
        f.if_(I32)
        f.local_get(D2).local_get(D1).i32_const(1).i32_sub().i32_shr_u()
        f.i32_const(1).i32_and()
        f.else_()
        f.i32_const(0)
        f.end()

    f.local_get(START_TOK).local_set(I)
    f.i32_const(0).local_set(BDEPTH)
    f.i32_const(0).local_set(PDEPTH)
    f.i32_const(0).local_set(BOUND)

    # Main token scan loop
    f.block()  # main_block (depth 1 from main_loop)
    f.loop()   # main_loop  (depth 0)

    f.local_get(I).i32_const(TOK_MAX_BOUND).i32_ge_u().br_if(1)
    load_tk(I, TK)
    f.local_get(TK).i32_const(TK_EOF).i32_eq().br_if(1)

    # Track `{` and `}`
    f.local_get(TK).i32_const(TK_LBRACE).i32_eq().if_()
    f.local_get(BDEPTH).i32_const(1).i32_add().local_set(BDEPTH)
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(1)  # continue main_loop
    f.end()

    f.local_get(TK).i32_const(TK_RBRACE).i32_eq().if_()
    f.local_get(BDEPTH).i32_eqz().br_if(2)  # matching closing `}` -> break main_block
    f.local_get(BDEPTH).i32_const(1).i32_sub().local_set(BDEPTH)
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(1)  # continue main_loop
    f.end()

    # Track `(` / `[` and `)` / `]`
    f.local_get(TK).i32_const(TK_LPAREN).i32_eq()
    f.local_get(TK).i32_const(TK_LBRACKET).i32_eq().i32_or().if_()
    f.local_get(PDEPTH).i32_const(1).i32_add().local_set(PDEPTH)
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(1)  # continue main_loop
    f.end()

    f.local_get(TK).i32_const(TK_RPAREN).i32_eq()
    f.local_get(TK).i32_const(TK_RBRACKET).i32_eq().i32_or().if_()
    f.local_get(PDEPTH).i32_const(0).i32_gt_s().if_()
    f.local_get(PDEPTH).i32_const(1).i32_sub().local_set(PDEPTH)
    f.end()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(1)  # continue main_loop
    f.end()

    # Only scan lexical declarations at bdepth == 0 && pdepth == 0
    f.local_get(BDEPTH).i32_eqz()
    f.local_get(PDEPTH).i32_eqz().i32_and().if_()  # depth: if_d0=0, main_loop=1, main_block=2

    # ------------------------------------------------------------
    # Case 1: TK_LET or TK_CONST
    #   Handles simple idents, nested [...] / {...} destructuring,
    #   and comma-separated declarators (e.g. `let a = 1, b = 2;`).
    # ------------------------------------------------------------
    f.local_get(TK).i32_const(TK_LET).i32_eq()
    f.local_get(TK).i32_const(TK_CONST).i32_eq().i32_or().if_()  # 0=if_let, 1=if_d0, 2=main_loop
    load_prev_tk()
    f.local_get(I).i32_const(1).i32_add().local_set(J)
    f.local_get(J).i32_const(TOK_MAX_BOUND).i32_lt_u().if_(I32)
    f.i32_const(TOK_KIND_BASE).local_get(J).i32_add().i32_load8_u()
    f.else_()
    f.i32_const(TK_EOF)
    f.end().local_set(T1)

    f.local_get(PREV).i32_const(TK_DOT).i32_ne()
    f.local_get(PREV).i32_const(TK_QDOT).i32_ne().i32_and()
    f.local_get(T1).i32_const(TK_IDENT).i32_eq()
    f.local_get(T1).i32_const(TK_LBRACKET).i32_eq().i32_or()
    f.local_get(T1).i32_const(TK_LBRACE).i32_eq().i32_or().i32_and()
    f.if_()  # 0=if_ok, 1=if_let, 2=if_d0, 3=main_loop

    # Declarator list loop
    f.block()  # decl_blk  (depth 1 from decl_loop)
    f.loop()   # decl_loop (depth 0)
    f.local_get(J).i32_const(TOK_MAX_BOUND).i32_ge_u().br_if(1)
    load_tk(J, T1)

    # Step 1: Binding target (ident or destructuring pattern)
    f.local_get(T1).i32_const(TK_IDENT).i32_eq().if_()
    bind_tok_aux(J)
    f.local_get(J).i32_const(1).i32_add().local_set(J)
    f.else_()
    f.local_get(T1).i32_const(TK_LBRACKET).i32_eq()
    f.local_get(T1).i32_const(TK_LBRACE).i32_eq().i32_or().if_()
    # Destructuring pattern scanner
    f.i32_const(0).local_set(D1)    # pat_depth
    f.i32_const(0).local_set(D2)    # is_obj bitmask
    f.i32_const(0).local_set(FLAG)  # after_colon / after_spread
    f.block()  # pat_blk  (depth 1 from pat_loop)
    f.loop()   # pat_loop (depth 0)
    f.local_get(J).i32_const(TOK_MAX_BOUND).i32_ge_u().br_if(1)
    load_tk(J, T1)
    f.local_get(T1).i32_const(TK_EOF).i32_eq().br_if(1)

    # `{` opens an object pattern
    f.local_get(T1).i32_const(TK_LBRACE).i32_eq().if_()
    f.local_get(D1).i32_const(31).i32_lt_s().if_()
    f.local_get(D2).i32_const(1).local_get(D1).i32_shl().i32_or().local_set(D2)
    f.end()
    f.local_get(D1).i32_const(1).i32_add().local_set(D1)
    f.i32_const(0).local_set(FLAG)
    f.local_get(J).i32_const(1).i32_add().local_set(J)
    f.br(1)  # continue pat_loop
    f.end()

    # `[` is either a computed property key `[expr]` inside `{...}` (when FLAG == 0)
    # or an array destructuring pattern `[...]`.
    f.local_get(T1).i32_const(TK_LBRACKET).i32_eq().if_()
    emit_pat_is_obj()
    f.local_get(FLAG).i32_eqz().i32_and().if_()
    # Skip balanced computed property key `[ ... ]`
    f.local_get(J).i32_const(1).i32_add().local_set(J)
    f.i32_const(1).local_set(TMP)
    f.block()  # ck_blk
    f.loop()   # ck_loop
    f.local_get(TMP).i32_const(0).i32_le_s().br_if(1)
    f.local_get(J).i32_const(TOK_MAX_BOUND).i32_ge_u().br_if(1)
    load_tk(J, T1)
    f.local_get(T1).i32_const(TK_EOF).i32_eq().br_if(1)
    f.local_get(T1).i32_const(TK_LBRACKET).i32_eq().if_()
    f.local_get(TMP).i32_const(1).i32_add().local_set(TMP)
    f.else_()
    f.local_get(T1).i32_const(TK_RBRACKET).i32_eq().if_()
    f.local_get(TMP).i32_const(1).i32_sub().local_set(TMP)
    f.end()
    f.end()
    f.local_get(J).i32_const(1).i32_add().local_set(J)
    f.br(0)  # continue ck_loop
    f.end()
    f.end()
    f.else_()
    # Open array destructuring pattern `[`
    f.local_get(D1).i32_const(31).i32_lt_s().if_()
    f.local_get(D2).i32_const(1).local_get(D1).i32_shl().i32_const(-1).i32_xor().i32_and().local_set(D2)
    f.end()
    f.local_get(D1).i32_const(1).i32_add().local_set(D1)
    f.i32_const(0).local_set(FLAG)
    f.local_get(J).i32_const(1).i32_add().local_set(J)
    f.end()
    f.br(1)  # continue pat_loop
    f.end()

    # `}` or `]` closes current pattern container
    f.local_get(T1).i32_const(TK_RBRACE).i32_eq()
    f.local_get(T1).i32_const(TK_RBRACKET).i32_eq().i32_or().if_()
    f.local_get(D1).i32_const(1).i32_sub().local_set(D1)
    f.i32_const(0).local_set(FLAG)
    f.local_get(J).i32_const(1).i32_add().local_set(J)
    f.local_get(D1).i32_const(0).i32_le_s().br_if(2)  # break pat_blk
    f.br(1)  # continue pat_loop
    f.end()

    # `=` skips a default-value expression until top-level `,`, `}`, or `]`
    f.local_get(T1).i32_const(TK_ASSIGN).i32_eq().if_()
    f.local_get(J).i32_const(1).i32_add().local_set(J)
    f.i32_const(0).local_set(TMP)
    f.block()  # def_blk
    f.loop()   # def_loop
    f.local_get(J).i32_const(TOK_MAX_BOUND).i32_ge_u().br_if(1)
    load_tk(J, T1)
    f.local_get(T1).i32_const(TK_EOF).i32_eq().br_if(1)
    f.local_get(TMP).i32_eqz()
    f.local_get(T1).i32_const(TK_COMMA).i32_eq()
    f.local_get(T1).i32_const(TK_RBRACE).i32_eq().i32_or()
    f.local_get(T1).i32_const(TK_RBRACKET).i32_eq().i32_or()
    f.i32_and().br_if(1)  # stop AT delimiter without consuming it
    f.local_get(T1).i32_const(TK_LPAREN).i32_eq()
    f.local_get(T1).i32_const(TK_LBRACKET).i32_eq().i32_or()
    f.local_get(T1).i32_const(TK_LBRACE).i32_eq().i32_or().if_()
    f.local_get(TMP).i32_const(1).i32_add().local_set(TMP)
    f.else_()
    f.local_get(T1).i32_const(TK_RPAREN).i32_eq()
    f.local_get(T1).i32_const(TK_RBRACKET).i32_eq().i32_or()
    f.local_get(T1).i32_const(TK_RBRACE).i32_eq().i32_or().if_()
    f.local_get(TMP).i32_const(0).i32_gt_s().if_()
    f.local_get(TMP).i32_const(1).i32_sub().local_set(TMP)
    f.end()
    f.end()
    f.end()
    f.local_get(J).i32_const(1).i32_add().local_set(J)
    f.br(0)  # continue def_loop
    f.end()
    f.end()
    f.i32_const(0).local_set(FLAG)
    f.br(1)  # continue pat_loop
    f.end()

    # `,` resets FLAG = 0
    f.local_get(T1).i32_const(TK_COMMA).i32_eq().if_()
    f.i32_const(0).local_set(FLAG)
    f.local_get(J).i32_const(1).i32_add().local_set(J)
    f.br(1)  # continue pat_loop
    f.end()

    # `:` or `...` sets FLAG = 1 (next item is a binding target)
    f.local_get(T1).i32_const(TK_COLON).i32_eq()
    f.local_get(T1).i32_const(TK_SPREAD).i32_eq().i32_or().if_()
    f.i32_const(1).local_set(FLAG)
    f.local_get(J).i32_const(1).i32_add().local_set(J)
    f.br(1)  # continue pat_loop
    f.end()

    # TK_IDENT: property key if inside `{...}` && FLAG == 0 && next is `:`; otherwise bind!
    f.local_get(T1).i32_const(TK_IDENT).i32_eq().if_()
    emit_pat_is_obj()
    f.local_get(FLAG).i32_eqz().i32_and()
    f.local_get(J).i32_const(1).i32_add().i32_const(TOK_MAX_BOUND).i32_lt_u().i32_and()
    f.if_(I32)
    f.i32_const(TOK_KIND_BASE).local_get(J).i32_const(1).i32_add().i32_add().i32_load8_u()
    f.i32_const(TK_COLON).i32_eq()
    f.else_()
    f.i32_const(0)
    f.end().if_()
    # Property key `prop:` -> skip both ident and `:`, set FLAG = 1
    f.local_get(J).i32_const(2).i32_add().local_set(J)
    f.i32_const(1).local_set(FLAG)
    f.else_()
    # Actual binding target
    bind_tok_aux(J)
    f.i32_const(0).local_set(FLAG)
    f.local_get(J).i32_const(1).i32_add().local_set(J)
    f.end()
    f.br(1)  # continue pat_loop
    f.end()

    # Any other token in pattern (e.g. string/number/keyword property key)
    f.local_get(J).i32_const(1).i32_add().local_set(J)
    f.br(0)  # continue pat_loop
    f.end()  # end pat_loop
    f.end()  # end pat_blk
    f.else_()
    # Not ident / `[` / `{` -> stop declarator list
    # Depth here: 0=else(if_lbrk_lbrace), 1=else(if_ident), 2=decl_loop, 3=decl_blk
    f.br(3)
    f.end()
    f.end()

    # Step 2: Check token following the binding target at J
    f.local_get(J).i32_const(TOK_MAX_BOUND).i32_ge_u().br_if(1)
    load_tk(J, T1)

    # `,` -> consume and parse next declarator
    f.local_get(T1).i32_const(TK_COMMA).i32_eq().if_()
    f.local_get(J).i32_const(1).i32_add().local_set(J)
    f.br(1)  # continue decl_loop
    f.end()

    # `;` -> consume and finish declarator list
    f.local_get(T1).i32_const(TK_SEMI).i32_eq().if_()
    f.local_get(J).i32_const(1).i32_add().local_set(J)
    f.br(2)  # break decl_blk
    f.end()

    # `=` -> scan initializer expression until `,`, `;`, `}`, EOF, or ASI boundary
    f.local_get(T1).i32_const(TK_ASSIGN).i32_eq().if_()  # 0=if_eq, 1=decl_loop, 2=decl_blk
    f.local_get(J).i32_const(1).i32_add().local_set(J)
    f.i32_const(0).local_set(D1)    # init brace depth
    f.i32_const(0).local_set(D2)    # init paren/bracket depth
    f.i32_const(0).local_set(FLAG)  # prev_was_val
    f.block()  # init_blk  (depth 1 from init_loop)
    f.loop()   # init_loop (depth 0)
    f.local_get(J).i32_const(TOK_MAX_BOUND).i32_ge_u().br_if(1)
    load_tk(J, T1)
    f.local_get(T1).i32_const(TK_EOF).i32_eq().br_if(1)

    # Check top-level boundaries when D1 == 0 && D2 == 0
    f.local_get(D1).i32_eqz()
    f.local_get(D2).i32_eqz().i32_and().if_()  # 0=if_id0, 1=init_loop, 2=init_blk
    # `,`, `;`, `}` always terminate the initializer
    f.local_get(T1).i32_const(TK_COMMA).i32_eq()
    f.local_get(T1).i32_const(TK_SEMI).i32_eq().i32_or()
    f.local_get(T1).i32_const(TK_RBRACE).i32_eq().i32_or().br_if(2)  # break init_blk

    # Property access after `.` / `?.` is never an ASI boundary (e.g. `obj.default`)
    f.i32_const(TOK_KIND_BASE).local_get(J).i32_const(1).i32_sub().i32_add().i32_load8_u().local_set(TMP)
    f.local_get(TMP).i32_const(TK_DOT).i32_ne()
    f.local_get(TMP).i32_const(TK_QDOT).i32_ne().i32_and().if_()  # 0=if_ndot, 1=if_id0, 2=init_loop, 3=init_blk
    # Unconditional statement-starting keyword (ASI)
    emit_in_set(T1, STMT_START_TOKS)
    f.br_if(3)  # break init_blk
    # Value followed by value/decl starter (ASI)
    f.local_get(FLAG).if_()  # 0=if_fv, 1=if_ndot, 2=if_id0, 3=init_loop, 4=init_blk
    emit_in_set(T1, POST_VAL_ASI_TOKS)
    f.br_if(4)  # break init_blk
    f.end()
    f.end()
    f.end()  # end if_id0

    # Update initializer nesting depths and prev_was_val (FLAG)
    f.local_get(T1).i32_const(TK_LBRACE).i32_eq().if_()
    f.local_get(D1).i32_const(1).i32_add().local_set(D1)
    f.i32_const(0).local_set(FLAG)
    f.else_()
    f.local_get(T1).i32_const(TK_RBRACE).i32_eq().if_()
    f.local_get(D1).i32_const(0).i32_gt_s().if_()
    f.local_get(D1).i32_const(1).i32_sub().local_set(D1)
    f.end()
    f.i32_const(1).local_set(FLAG)
    f.else_()
    f.local_get(T1).i32_const(TK_LPAREN).i32_eq()
    f.local_get(T1).i32_const(TK_LBRACKET).i32_eq().i32_or().if_()
    f.local_get(D2).i32_const(1).i32_add().local_set(D2)
    f.i32_const(0).local_set(FLAG)
    f.else_()
    f.local_get(T1).i32_const(TK_RPAREN).i32_eq()
    f.local_get(T1).i32_const(TK_RBRACKET).i32_eq().i32_or().if_()
    f.local_get(D2).i32_const(0).i32_gt_s().if_()
    f.local_get(D2).i32_const(1).i32_sub().local_set(D2)
    f.end()
    f.i32_const(1).local_set(FLAG)
    f.else_()
    # Keep FLAG unchanged for prefix/postfix ++ and --
    f.local_get(T1).i32_const(TK_PLUSPLUS).i32_ne()
    f.local_get(T1).i32_const(TK_MINUSMINUS).i32_ne().i32_and().if_()
    # Property name after `.` / `?.` always ends a value expression
    f.i32_const(TOK_KIND_BASE).local_get(J).i32_const(1).i32_sub().i32_add().i32_load8_u().local_set(TMP)
    f.local_get(TMP).i32_const(TK_DOT).i32_eq()
    f.local_get(TMP).i32_const(TK_QDOT).i32_eq().i32_or().if_()
    f.i32_const(1).local_set(FLAG)
    f.else_()
    emit_in_set(T1, VAL_END_TOKS)
    f.local_set(FLAG)
    f.end()
    f.end()
    f.end()
    f.end()
    f.end()
    f.end()

    f.local_get(J).i32_const(1).i32_add().local_set(J)
    f.br(0)  # continue init_loop
    f.end()  # end init_loop
    f.end()  # end init_blk

    # Inspect terminating token at J
    f.local_get(J).i32_const(TOK_MAX_BOUND).i32_lt_u().if_()  # 0=if_jlt, 1=if_eq, 2=decl_loop, 3=decl_blk
    load_tk(J, T1)
    f.local_get(T1).i32_const(TK_COMMA).i32_eq().if_()  # 0=if_c, 1=if_jlt, 2=if_eq, 3=decl_loop
    f.local_get(J).i32_const(1).i32_add().local_set(J)
    f.br(3)  # continue decl_loop
    f.end()
    f.local_get(T1).i32_const(TK_SEMI).i32_eq().if_()  # 0=if_s, 1=if_jlt, 2=if_eq, 3=decl_loop, 4=decl_blk
    f.local_get(J).i32_const(1).i32_add().local_set(J)
    f.br(4)  # break decl_blk
    f.end()
    f.end()
    f.br(2)  # break decl_blk (stopped at `}`, EOF, or ASI next statement)
    f.end()  # end if_eq

    # Anything else following binding -> stop declarator list without consuming J
    f.br(1)  # break decl_blk
    f.end()  # end decl_loop
    f.end()  # end decl_blk

    # Resume main loop directly at J
    f.local_get(J).local_set(I)
    f.br(3)  # continue main_loop (0=if_ok, 1=if_let, 2=if_d0, 3=main_loop)
    f.end()  # end if_ok
    f.end()  # end if_let

    # ------------------------------------------------------------
    # Case 2: TK_CLASS -> `class Ident`
    # ------------------------------------------------------------
    f.local_get(TK).i32_const(TK_CLASS).i32_eq().if_()  # 0=if_cls, 1=if_d0, 2=main_loop
    load_prev_tk()
    emit_in_set(PREV, EXPR_PREFIX_TOKS)
    f.i32_eqz()
    f.local_get(I).i32_const(1).i32_add().local_tee(J).i32_const(TOK_MAX_BOUND).i32_lt_u().i32_and()
    f.if_()  # 0=if_ok, 1=if_cls, 2=if_d0, 3=main_loop
    load_tk(J, T1)
    f.local_get(T1).i32_const(TK_IDENT).i32_eq().if_()  # 0=if_id, 1=if_ok, 2=if_cls, 3=if_d0, 4=main_loop
    bind_tok_aux(J)
    f.local_get(J).i32_const(1).i32_add().local_set(I)
    f.br(4)  # continue main_loop
    f.end()
    f.end()
    f.end()

    # ------------------------------------------------------------
    # Case 3: TK_FUNCTION -> `function* Ident` (always lexical;
    #   plain `function Ident` is sloppy Annex B in blocks & switches)
    # ------------------------------------------------------------
    f.local_get(TK).i32_const(TK_FUNCTION).i32_eq().if_()  # 0=if_fn, 1=if_d0, 2=main_loop
    load_prev_tk()
    emit_in_set(PREV, EXPR_PREFIX_TOKS)
    f.i32_eqz()
    f.local_get(I).i32_const(2).i32_add().i32_const(TOK_MAX_BOUND).i32_lt_u().i32_and()
    f.if_()  # 0=if_ok, 1=if_fn, 2=if_d0, 3=main_loop
    f.i32_const(TOK_KIND_BASE).local_get(I).i32_const(1).i32_add().i32_add().i32_load8_u()
    f.i32_const(TK_STAR).i32_eq()
    f.i32_const(TOK_KIND_BASE).local_get(I).i32_const(2).i32_add().i32_add().i32_load8_u()
    f.i32_const(TK_IDENT).i32_eq().i32_and()
    f.if_()  # 0=if_gen, 1=if_ok, 2=if_fn, 3=if_d0, 4=main_loop
    f.local_get(I).i32_const(2).i32_add().local_set(J)
    bind_tok_aux(J)
    f.local_get(I).i32_const(3).i32_add().local_set(I)
    f.br(4)  # continue main_loop
    f.end()
    f.end()
    f.end()

    # ------------------------------------------------------------
    # Case 4: TK_ASYNC -> `async function [*] Ident` (always lexical)
    # ------------------------------------------------------------
    f.local_get(TK).i32_const(TK_ASYNC).i32_eq().if_()  # 0=if_as, 1=if_d0, 2=main_loop
    load_prev_tk()
    emit_in_set(PREV, EXPR_PREFIX_TOKS)
    f.i32_eqz()
    f.local_get(I).i32_const(1).i32_add().local_tee(J).i32_const(TOK_MAX_BOUND).i32_lt_u().i32_and()
    f.if_()  # 0=if_ok, 1=if_as, 2=if_d0, 3=main_loop
    load_tk(J, T1)
    f.local_get(T1).i32_const(TK_FUNCTION).i32_eq().if_()  # 0=if_afn, 1=if_ok, 2=if_as, 3=if_d0, 4=main_loop
    f.local_get(I).i32_const(2).i32_add().local_set(J)
    f.local_get(J).i32_const(TOK_MAX_BOUND).i32_lt_u().if_()  # 0=if_jb, 1=if_afn, 2=if_ok, 3=if_as, 4=if_d0, 5=main_loop
    load_tk(J, T1)
    f.local_get(T1).i32_const(TK_STAR).i32_eq().if_()
    f.local_get(J).i32_const(1).i32_add().local_set(J)
    f.local_get(J).i32_const(TOK_MAX_BOUND).i32_lt_u().if_()
    load_tk(J, T1)
    f.else_()
    f.i32_const(TK_EOF).local_set(T1)
    f.end()
    f.end()
    f.local_get(T1).i32_const(TK_IDENT).i32_eq().if_()  # 0=if_id, 1=if_jb, 2=if_afn, 3=if_ok, 4=if_as, 5=if_d0, 6=main_loop
    bind_tok_aux(J)
    f.local_get(J).i32_const(1).i32_add().local_set(I)
    f.br(6)  # continue main_loop
    f.end()
    f.end()
    f.end()
    f.end()
    f.end()

    f.end()  # end if_d0

    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)  # continue main_loop
    f.end()  # end main_loop
    f.end()  # end main_block

    f.local_get(BOUND)
    return f
