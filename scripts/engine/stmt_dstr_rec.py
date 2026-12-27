"""Unified recursive destructuring pattern compiler & Object rest stdlib helper.

Exports:
  - `build_stdlib_obj_rest() -> WasmFunc` (`FN_STDLIB_OBJ_REST`, `([I32, I32], [I32])`)
  - `build_parse_dstr_pattern() -> WasmFunc` (`FN_PARSE_DSTR_PAT`, `([I32], [I32])`)

Zero shared mutable RAM scratch: all recursive state lives in Wasm locals on the
Wasm call stack, supporting arbitrarily nested ArrayPattern `[...]` and
ObjectPattern `{...}` with defaults, elisions, rest elements/properties,
computed keys, numeric keys, string keys, keyword keys, and lexical scoping.
"""

from .wasm_emit import WasmFunc, I32, F64
from .layout import (
    ARR_ETAG_BASE,
    ARR_EVAL_BASE,
    ARR_LEN_BASE,
    ARR_OFF_BASE,
    BC_BASE,
    CONST_BASE,
    FN_INTERN_IDENT,
    FN_LEAF_ALLOC_OBJ,
    FN_LEAF_EMIT_U8,
    FN_LEAF_FIND_LOCAL,
    FN_LEAF_PATCH_U16,
    FN_LEAF_TO_STRING,
    FN_LEX_BIND_SYM,
    FN_LEX_RESOLVE_SYM,
    FN_PARSE_DSTR_PAT,
    FN_PARSE_EXPR,
    FN_STDLIB_SYM_KEY_FOR,
    LOC_SYM_BASE,
    OBJ_LEN_BASE,
    OBJ_PKEY_BASE,
    OBJ_PTAG_BASE,
    OBJ_PVAL_BASE,
    OP_CHK_COERCIBLE,
    OP_DUP,
    OP_GET_ELEM,
    OP_GET_PROP,
    OP_ITER_CLOSE,
    OP_ITER_INIT,
    OP_ITER_REST,
    OP_ITER_STEP,
    OP_JMP_FALSE_POP,
    OP_NEW_ARR,
    OP_OBJ_REST,
    OP_POP,
    OP_PUSH_NUM,
    OP_PUSH_STR,
    OP_PUSH_UNDEF,
    OP_SEQ,
    OP_SET_FN_NAME,
    OP_STORE_LOC,
    OP_STORE_VAR,
    ST_BC_LEN,
    ST_CONST_COUNT,
    ST_CUR_TOK,
    ST_IN_FN,
    ST_LEX_DEPTH,
    ST_LOC_COUNT,
    STR_DATA_BASE,
    STR_LEN_BASE,
    STR_OFF_BASE,
    TAG_NUM,
    TK_WITH,
    TAG_STR,
    TAG_SYM,
    TK_ARROW,
    TK_ASSIGN,
    TK_ASYNC,
    TK_AWAIT,
    TK_BREAK,
    TK_CASE,
    TK_CATCH,
    TK_CLASS,
    TK_COLON,
    TK_COMMA,
    TK_CONST,
    TK_CONTINUE,
    TK_DEFAULT,
    TK_DELETE,
    TK_DO,
    TK_ELSE,
    TK_EOF,
    TK_EXPORT,
    TK_EXTENDS,
    TK_FALSE,
    TK_FINALLY,
    TK_FOR,
    TK_FUNCTION,
    TK_IDENT,
    TK_IF,
    TK_IMPORT,
    TK_IN,
    TK_INF,
    TK_INSTOF,
    TK_LBRACE,
    TK_LBRACKET,
    TK_LET,
    TK_LPAREN,
    TK_NAN,
    TK_NEW,
    TK_NULL,
    TK_NUM,
    TK_RBRACE,
    TK_RBRACKET,
    TK_RETURN,
    TK_RPAREN,
    TK_SEMI,
    TK_SPREAD,
    TK_STAR,
    TK_STR,
    TK_SWITCH,
    TK_THIS,
    TK_THROW,
    TK_TRUE,
    TK_TRY,
    TK_TYPEOF,
    TK_UNDEF,
    TK_VAR,
    TK_VOID,
    TK_WHILE,
    TK_YIELD,
    TOK_AUX_BASE,
    TOK_KIND_BASE,
    TOK_NUM_BASE,
)

# Contextual keywords allowed as BindingIdentifiers (in non-strict / catch / pattern positions)
_CONTEXTUAL_BIND_KW = (
    (TK_LET, 3),
    (TK_ASYNC, 5),
    (TK_AWAIT, 5),
    (TK_YIELD, 5),
)
_CONTEXTUAL_BIND_TKS = frozenset(tk for tk, _ in _CONTEXTUAL_BIND_KW)

# All keyword tokens valid as ObjectPattern property names (IdentifierName)
_KW_PROP_LENS = (
    (TK_TRUE, 4), (TK_FALSE, 5), (TK_NULL, 4), (TK_UNDEF, 9),
    (TK_LET, 3), (TK_VAR, 3), (TK_IF, 2), (TK_ELSE, 4),
    (TK_WHILE, 5), (TK_RETURN, 6), (TK_FUNCTION, 8), (TK_FOR, 3),
    (TK_TRY, 3), (TK_CATCH, 5), (TK_THROW, 5), (TK_TYPEOF, 6),
    (TK_BREAK, 5), (TK_CONTINUE, 8), (TK_NAN, 3), (TK_INF, 8),
    (TK_THIS, 4), (TK_NEW, 3), (TK_VOID, 4), (TK_CLASS, 5),
    (TK_EXTENDS, 7), (TK_ASYNC, 5), (TK_AWAIT, 5), (TK_YIELD, 5),
    (TK_DO, 2), (TK_FINALLY, 7), (TK_CONST, 5), (TK_SWITCH, 6),
    (TK_CASE, 4), (TK_DEFAULT, 7), (TK_INSTOF, 10), (TK_IN, 2),
    (TK_EXPORT, 6), (TK_IMPORT, 6), (TK_DELETE, 6), (TK_WITH, 4),
)


def build_stdlib_obj_rest() -> WasmFunc:
    """stdlib_obj_rest(src_obj_id: i32, excl_arr_id: i32) -> new_obj_id: i32.

    Allocates a fresh object via `FN_LEAF_ALLOC_OBJ(-1)` and copies all own
    properties from `src_obj_id` whose sym_id is NOT listed in `excl_arr_id`.
    Elements of `excl_arr_id` may be:
      - `TAG_NUM`: direct interned sym_id (emitted by `FN_PARSE_DSTR_PAT`)
      - `TAG_STR`: string id (interned via `FN_INTERN_IDENT`)
      - `TAG_SYM`: symbol id (resolved via `FN_STDLIB_SYM_KEY_FOR` + interned)
    """
    # params: 0=SRC, 1=EXCL
    # i32 locals: 2=DST, 3=SLEN, 4=DLEN, 5=ELEN, 6=EOFF, 7=K, 8=J,
    #             9=KEY, 10=SKIP, 11=ETAG, 12=ESYM, 13=SBASE, 14=DBASE
    # f64 locals: 15=PVAL
    f = WasmFunc([I32, I32], [I32], [(13, I32), (1, F64)])
    SRC, EXCL, DST, SLEN, DLEN, ELEN, EOFF, K, J, KEY, SKIP, ETAG, ESYM, SBASE, DBASE, PVAL = range(16)

    # Allocate fresh target object with null/default proto (-1)
    f.i32_const(-1).call(FN_LEAF_ALLOC_OBJ).local_set(DST)

    # Guard invalid source object id
    f.local_get(SRC).i32_const(0).i32_lt_s().if_()
    f.local_get(DST).ret()
    f.end()

    # Load source length and excluded array metadata
    f.i32_const(OBJ_LEN_BASE).local_get(SRC).i32_const(2).i32_shl().i32_add().i32_load().local_set(SLEN)
    f.local_get(EXCL).i32_const(0).i32_ge_s().if_()
    f.i32_const(ARR_LEN_BASE).local_get(EXCL).i32_const(2).i32_shl().i32_add().i32_load().local_set(ELEN)
    f.i32_const(ARR_OFF_BASE).local_get(EXCL).i32_const(2).i32_shl().i32_add().i32_load().local_set(EOFF)
    f.else_()
    f.i32_const(0).local_set(ELEN)
    f.i32_const(0).local_set(EOFF)
    f.end()

    f.local_get(SRC).i32_const(4).i32_shl().local_set(SBASE)
    f.local_get(DST).i32_const(4).i32_shl().local_set(DBASE)
    f.i32_const(0).local_set(DLEN)
    f.i32_const(0).local_set(K)

    # Loop k = 0 .. SLEN - 1
    f.block().loop()
    f.local_get(K).local_get(SLEN).i32_ge_s().br_if(1)
    f.local_get(DLEN).i32_const(16).i32_ge_s().br_if(1)

    f.i32_const(OBJ_PKEY_BASE).local_get(SBASE).local_get(K).i32_add().i32_add().i32_load8_u().local_set(KEY)
    f.i32_const(0).local_set(SKIP)
    f.i32_const(0).local_set(J)

    # Check if KEY is present in excl_arr_id
    f.block().loop()
    f.local_get(J).local_get(ELEN).i32_ge_s().br_if(1)
    f.i32_const(-1).local_set(ESYM)
    f.i32_const(ARR_ETAG_BASE).local_get(EOFF).local_get(J).i32_add().i32_add().i32_load8_u().local_set(ETAG)

    # TAG_NUM -> direct sym_id
    f.local_get(ETAG).i32_const(TAG_NUM).i32_eq().if_()
    f.i32_const(ARR_EVAL_BASE).local_get(EOFF).local_get(J).i32_add().i32_const(3).i32_shl().i32_add()
    f.f64_load().i32_trunc_f64_s().local_set(ESYM)
    f.else_()
    # TAG_STR -> intern string bytes to sym_id
    f.local_get(ETAG).i32_const(TAG_STR).i32_eq().if_()
    f.i32_const(ARR_EVAL_BASE).local_get(EOFF).local_get(J).i32_add().i32_const(3).i32_shl().i32_add()
    f.f64_load().i32_trunc_f64_s().local_set(ESYM)
    f.i32_const(STR_OFF_BASE).local_get(ESYM).i32_const(2).i32_shl().i32_add().i32_load().i32_const(STR_DATA_BASE).i32_add()
    f.i32_const(STR_LEN_BASE).local_get(ESYM).i32_const(2).i32_shl().i32_add().i32_load()
    f.call(FN_INTERN_IDENT).local_set(ESYM)
    f.else_()
    # TAG_SYM -> lookup key string via Symbol.keyFor and intern
    f.local_get(ETAG).i32_const(TAG_SYM).i32_eq().if_()
    f.i32_const(ARR_EVAL_BASE).local_get(EOFF).local_get(J).i32_add().i32_const(3).i32_shl().i32_add()
    f.f64_load().i32_trunc_f64_s().call(FN_STDLIB_SYM_KEY_FOR).local_tee(ESYM)
    f.i32_const(0).i32_ge_s().if_()
    f.i32_const(STR_OFF_BASE).local_get(ESYM).i32_const(2).i32_shl().i32_add().i32_load().i32_const(STR_DATA_BASE).i32_add()
    f.i32_const(STR_LEN_BASE).local_get(ESYM).i32_const(2).i32_shl().i32_add().i32_load()
    f.call(FN_INTERN_IDENT).local_set(ESYM)
    f.end()
    f.end().end().end()

    f.local_get(ESYM).local_get(KEY).i32_eq().if_()
    f.i32_const(1).local_set(SKIP)
    f.br(2)
    f.end()

    f.local_get(J).i32_const(1).i32_add().local_set(J)
    f.br(0)
    f.end().end()

    # Copy property into DST if not excluded
    f.local_get(SKIP).i32_eqz().if_()
    f.i32_const(OBJ_PTAG_BASE).local_get(SBASE).local_get(K).i32_add().i32_add().i32_load8_u().local_set(ETAG)
    f.i32_const(OBJ_PVAL_BASE).local_get(SBASE).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_load().local_set(PVAL)
    f.i32_const(OBJ_PKEY_BASE).local_get(DBASE).local_get(DLEN).i32_add().i32_add().local_get(KEY).i32_store8()
    f.i32_const(OBJ_PTAG_BASE).local_get(DBASE).local_get(DLEN).i32_add().i32_add().local_get(ETAG).i32_store8()
    f.i32_const(OBJ_PVAL_BASE).local_get(DBASE).local_get(DLEN).i32_add().i32_const(3).i32_shl().i32_add().local_get(PVAL).f64_store()
    f.local_get(DLEN).i32_const(1).i32_add().local_set(DLEN)
    f.end()

    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()

    # Store final length on DST and return DST
    f.i32_const(OBJ_LEN_BASE).local_get(DST).i32_const(2).i32_shl().i32_add().local_get(DLEN).i32_store()
    f.local_get(DST)
    return f


def build_parse_dstr_pattern() -> WasmFunc:
    """parse_dstr_pattern(mode: i32) -> rc: i32.

    Compiles a `[...]` ArrayPattern or `{...}` ObjectPattern recursively.

    Runtime stack contract:
      - Precondition: value to destructure is on top of the VM stack.
      - Postcondition: value to destructure has been consumed (popped).

    `mode`:
      - 0: normal `var` / assignment destructuring (`FN_LEX_RESOLVE_SYM` if global, local if in fn)
      - 1: `catch` parameter destructuring (`FN_LEX_BIND_SYM` if global, local if in fn)
      - 2: `let`/`const` destructuring (`FN_LEX_BIND_SYM` if `ST_LEX_DEPTH > 0` and global, else raw sym / local)
    """
    # params: 0=MODE
    # locals: 1=TK, 2=CUR, 3=SYM, 4=TGT, 5=IDX, 6=START, 7=P1, 8=P2,
    #         9=CIDX, 10=POS, 11=DEPTH, 12=NEST_START, 13=IS_ANON, 14=SCAN_TK
    f = WasmFunc([I32], [I32], [(14, I32)])
    MODE, TK, CUR, SYM, TGT, IDX, START, P1, P2, CIDX, POS, DEPTH, NEST_START, IS_ANON, SCAN_TK = range(15)

    def emit_u8(val_code_fn):
        f.i32_const(ST_BC_LEN).i32_const(BC_BASE)
        val_code_fn()
        f.call(FN_LEAF_EMIT_U8).drop()

    def emit_u8_const(v: int):
        emit_u8(lambda: f.i32_const(v))

    def emit_u16_placeholder(save_local: int):
        f.i32_const(ST_BC_LEN).i32_const(BC_BASE).i32_const(0).call(FN_LEAF_EMIT_U8).local_set(save_local)
        emit_u8_const(0)

    def patch_u16(patch_local: int):
        f.local_get(patch_local).i32_const(BC_BASE).i32_const(ST_BC_LEN).i32_load().call(FN_LEAF_PATCH_U16).drop()

    def peek_tk():
        f.i32_const(ST_CUR_TOK).i32_load().local_tee(CUR)
        f.i32_const(TOK_KIND_BASE).i32_add().i32_load8_u().local_set(TK)

    def advance():
        f.i32_const(ST_CUR_TOK).local_get(CUR).i32_const(1).i32_add().i32_store()

    def emit_push_f64(push_f64_fn):
        """Append an f64 value to CONST_BASE and emit OP_PUSH_NUM <u16 cidx>."""
        f.i32_const(ST_CONST_COUNT).i32_load().local_set(CIDX)
        f.i32_const(CONST_BASE).local_get(CIDX).i32_const(3).i32_shl().i32_add()
        push_f64_fn()
        f.f64_store()
        f.i32_const(ST_CONST_COUNT).local_get(CIDX).i32_const(1).i32_add().i32_store()
        emit_u8_const(OP_PUSH_NUM)
        emit_u8(lambda: f.local_get(CIDX).i32_const(0xFF).i32_and())
        emit_u8(lambda: f.local_get(CIDX).i32_const(8).i32_shr_u().i32_const(0xFF).i32_and())

    def emit_push_str_id(str_id_local: int):
        """Emit OP_PUSH_STR <u16 str_id>."""
        emit_u8_const(OP_PUSH_STR)
        emit_u8(lambda: f.local_get(str_id_local).i32_const(0xFF).i32_and())
        emit_u8(lambda: f.local_get(str_id_local).i32_const(8).i32_shr_u().i32_const(0xFF).i32_and())

    def emit_read_binding_ident(sym_local: int):
        """Parse a BindingIdentifier (TK_IDENT or contextual let/async/await/yield) into `sym_local`."""
        f.local_get(TK).i32_const(TK_IDENT).i32_eq().if_()
        f.i32_const(TOK_AUX_BASE).local_get(CUR).i32_const(2).i32_shl().i32_add().i32_load().local_set(sym_local)
        f.else_()
        f.i32_const(0).local_set(TGT)
        for kw_tk, kw_len in _CONTEXTUAL_BIND_KW:
            f.local_get(TK).i32_const(kw_tk).i32_eq().if_()
            f.i32_const(kw_len).local_set(TGT)
            f.end()
        f.local_get(TGT).i32_eqz().if_().i32_const(-2).ret().end()
        f.i32_const(TOK_AUX_BASE).local_get(CUR).i32_const(2).i32_shl().i32_add().i32_load()
        f.local_get(TGT).call(FN_INTERN_IDENT).local_tee(sym_local)
        f.i32_const(0).i32_lt_s().if_().i32_const(-2).ret().end()
        f.end()

    def emit_read_prop_key_sym(pos_local: int, tk_local: int, out_sym: int, tmp_len: int, out_bindable=None):
        """Read an IdentifierName property key at `pos_local` (with kind in `tk_local`) into `out_sym` (-1 if invalid)."""
        f.local_get(tk_local).i32_const(TK_IDENT).i32_eq().if_()
        f.i32_const(TOK_AUX_BASE).local_get(pos_local).i32_const(2).i32_shl().i32_add().i32_load().local_set(out_sym)
        if out_bindable is not None:
            f.i32_const(1).local_set(out_bindable)
        f.else_()
        f.i32_const(0).local_set(tmp_len)
        if out_bindable is not None:
            f.i32_const(0).local_set(out_bindable)
        for kw_tk, kw_len in _KW_PROP_LENS:
            f.local_get(tk_local).i32_const(kw_tk).i32_eq().if_()
            f.i32_const(kw_len).local_set(tmp_len)
            if out_bindable is not None and kw_tk in _CONTEXTUAL_BIND_TKS:
                f.i32_const(1).local_set(out_bindable)
            f.end()
        f.local_get(tmp_len).i32_eqz().if_()
        f.i32_const(-1).local_set(out_sym)
        f.else_()
        f.i32_const(TOK_AUX_BASE).local_get(pos_local).i32_const(2).i32_shl().i32_add().i32_load()
        f.local_get(tmp_len).call(FN_INTERN_IDENT).local_set(out_sym)
        f.end()
        f.end()

    def emit_bind_target_slot(sym_local: int, slot_local: int):
        """Resolve or bind `sym_local` according to ST_IN_FN and MODE, storing slot/sym in `slot_local`."""
        f.i32_const(ST_IN_FN).i32_load().if_()
        f.local_get(sym_local).call(FN_LEAF_FIND_LOCAL).local_tee(slot_local).i32_const(0).i32_lt_s().if_()
        f.i32_const(ST_LOC_COUNT).i32_load().local_tee(slot_local)
        f.i32_const(LOC_SYM_BASE).i32_add().local_get(sym_local).i32_store8()
        f.i32_const(ST_LOC_COUNT).local_get(slot_local).i32_const(1).i32_add().i32_store()
        f.end()
        f.else_()
        # mode == 1 (catch) -> FN_LEX_BIND_SYM
        f.local_get(MODE).i32_const(1).i32_eq().if_()
        f.local_get(sym_local).call(FN_LEX_BIND_SYM).local_set(slot_local)
        f.else_()
        # mode == 2 (let/const) -> FN_LEX_BIND_SYM if ST_LEX_DEPTH > 0, else raw sym
        f.local_get(MODE).i32_const(2).i32_eq().if_()
        f.i32_const(ST_LEX_DEPTH).i32_load().i32_const(0).i32_gt_s().if_()
        f.local_get(sym_local).call(FN_LEX_BIND_SYM).local_set(slot_local)
        f.else_()
        f.local_get(sym_local).local_set(slot_local)
        f.end()
        f.else_()
        # mode == 0 (var / assignment) -> FN_LEX_RESOLVE_SYM
        f.local_get(sym_local).call(FN_LEX_RESOLVE_SYM).local_set(slot_local)
        f.end().end()
        f.end()

    def emit_store_slot_and_pop(slot_local: int):
        """Emit OP_STORE_LOC or OP_STORE_VAR for `slot_local`, then OP_POP."""
        f.i32_const(ST_IN_FN).i32_load().if_()
        emit_u8_const(OP_STORE_LOC)
        emit_u8(lambda: f.local_get(slot_local))
        f.else_()
        emit_u8_const(OP_STORE_VAR)
        emit_u8(lambda: f.local_get(slot_local))
        f.end()
        emit_u8_const(OP_POP)

    def emit_is_expr_term(tk_local: int):
        """Push i32 (1 if `tk_local` terminates an AssignmentExpression in a pattern)."""
        f.local_get(tk_local).i32_const(TK_COMMA).i32_eq()
        f.local_get(tk_local).i32_const(TK_RBRACKET).i32_eq().i32_or()
        f.local_get(tk_local).i32_const(TK_RBRACE).i32_eq().i32_or()
        f.local_get(tk_local).i32_const(TK_SEMI).i32_eq().i32_or()
        f.local_get(tk_local).i32_const(TK_RPAREN).i32_eq().i32_or()
        f.local_get(tk_local).i32_const(TK_EOF).i32_eq().i32_or()

    def emit_skip_balanced(cursor_local: int, depth_local: int, tmp_tk_local: int,
                           eof_br_depth: int, track_comma_d1_local=None):
        """Advance `cursor_local` across balanced `()`/`[]`/`{}` starting at an opener.

        Breaks out by `eof_br_depth + 2` if `TK_EOF` is encountered.
        When `track_comma_d1_local` is provided, sets it to 1 if `,` appears at depth 1.
        """
        f.i32_const(0).local_set(depth_local)
        if track_comma_d1_local is not None:
            f.i32_const(0).local_set(track_comma_d1_local)
        f.block().loop()
        f.i32_const(TOK_KIND_BASE).local_get(cursor_local).i32_add().i32_load8_u().local_tee(tmp_tk_local)
        f.i32_const(TK_EOF).i32_eq().br_if(eof_br_depth + 2)
        f.local_get(tmp_tk_local).i32_const(TK_LPAREN).i32_eq()
        f.local_get(tmp_tk_local).i32_const(TK_LBRACKET).i32_eq().i32_or()
        f.local_get(tmp_tk_local).i32_const(TK_LBRACE).i32_eq().i32_or().if_()
        f.local_get(depth_local).i32_const(1).i32_add().local_set(depth_local)
        f.else_()
        f.local_get(tmp_tk_local).i32_const(TK_RPAREN).i32_eq()
        f.local_get(tmp_tk_local).i32_const(TK_RBRACKET).i32_eq().i32_or()
        f.local_get(tmp_tk_local).i32_const(TK_RBRACE).i32_eq().i32_or().if_()
        f.local_get(depth_local).i32_const(1).i32_sub().local_set(depth_local)
        if track_comma_d1_local is not None:
            f.else_()
            f.local_get(depth_local).i32_const(1).i32_eq()
            f.local_get(tmp_tk_local).i32_const(TK_COMMA).i32_eq().i32_and().if_()
            f.i32_const(1).local_set(track_comma_d1_local)
            f.end()
        f.end().end()
        f.local_get(cursor_local).i32_const(1).i32_add().local_set(cursor_local)
        f.local_get(depth_local).i32_eqz().br_if(1)
        f.br(0)
        f.end().end()

    def emit_check_anon_fn_def():
        """Set `IS_ANON` to 1 iff the AssignmentExpression at `ST_CUR_TOK` is an
        anonymous function, generator, arrow, or class definition (including through
        parenthesized cover grammar like `(function(){})` or `(() => {})`, while
        excluding comma expressions like `(0, function(){})` and calls like
        `(function(){})()`). Does not mutate `ST_CUR_TOK`, `SYM`, `TGT`, `MODE`, or `START`.
        """
        f.i32_const(0).local_set(IS_ANON)
        f.i32_const(ST_CUR_TOK).i32_load().local_set(POS)
        f.block()  # $anon_done (target 1 from $unwrap)
        f.loop()   # $unwrap    (target 0 from $unwrap)
        f.i32_const(TOK_KIND_BASE).local_get(POS).i32_add().i32_load8_u().local_tee(SCAN_TK)
        f.i32_const(TK_EOF).i32_eq().br_if(1)

        # Case 1: `(` -> either arrow `(params) =>` or parenthesized cover `(expr)`
        f.local_get(SCAN_TK).i32_const(TK_LPAREN).i32_eq().if_()  # d=1 ($unwrap=1, $done=2)
        f.local_get(POS).local_set(P2)
        emit_skip_balanced(P2, DEPTH, SCAN_TK, eof_br_depth=2, track_comma_d1_local=CIDX)
        f.i32_const(TOK_KIND_BASE).local_get(P2).i32_add().i32_load8_u().local_set(SCAN_TK)
        # 1a: `(params) => ...` -> anonymous arrow function
        f.local_get(SCAN_TK).i32_const(TK_ARROW).i32_eq().if_()  # d=2
        f.i32_const(1).local_set(IS_ANON)
        f.br(3)  # -> $anon_done
        f.end()
        # 1b: Cover parenthesized expression `(inner)` with no depth-1 comma and terminator after `)`
        f.local_get(CIDX).i32_eqz()
        emit_is_expr_term(SCAN_TK)
        f.i32_and().if_()  # d=2
        f.local_get(POS).i32_const(1).i32_add().local_set(POS)
        f.br(2)  # -> $unwrap (unwrap one paren layer)
        f.end()
        f.br(2)  # -> $anon_done
        f.end()

        # Case 2: `async` -> `async =>`, `async x =>`, `async (p) =>`, `async function ...`
        f.local_get(SCAN_TK).i32_const(TK_ASYNC).i32_eq().if_()  # d=1 ($unwrap=1, $done=2)
        f.i32_const(TOK_KIND_BASE).local_get(POS).i32_const(1).i32_add().i32_add().i32_load8_u().local_set(CIDX)
        f.local_get(CIDX).i32_const(TK_ARROW).i32_eq().if_()
        f.i32_const(1).local_set(IS_ANON)
        f.br(3)  # -> $anon_done
        f.end()
        f.local_get(CIDX).i32_const(TK_FUNCTION).i32_eq().if_()
        f.local_get(POS).i32_const(1).i32_add().local_set(POS)
        f.br(2)  # -> $unwrap
        f.end()
        f.local_get(CIDX).i32_const(TK_IDENT).i32_eq().if_()
        f.i32_const(TOK_KIND_BASE).local_get(POS).i32_const(2).i32_add().i32_add().i32_load8_u()
        f.i32_const(TK_ARROW).i32_eq().if_()
        f.i32_const(1).local_set(IS_ANON)
        f.end()
        f.br(3)  # -> $anon_done
        f.end()
        f.local_get(CIDX).i32_const(TK_LPAREN).i32_eq().if_()  # d=2 ($done=3)
        f.local_get(POS).i32_const(1).i32_add().local_set(P2)
        emit_skip_balanced(P2, DEPTH, SCAN_TK, eof_br_depth=3)
        f.i32_const(TOK_KIND_BASE).local_get(P2).i32_add().i32_load8_u().i32_const(TK_ARROW).i32_eq().if_()
        f.i32_const(1).local_set(IS_ANON)
        f.end()
        f.br(3)  # -> $anon_done
        f.end()
        f.br(2)  # -> $anon_done
        f.end()

        # Case 3: `function` / `function*` (anonymous iff not followed by TK_IDENT and not immediately invoked)
        f.local_get(SCAN_TK).i32_const(TK_FUNCTION).i32_eq().if_()  # d=1 ($done=2)
        f.local_get(POS).i32_const(1).i32_add().local_set(P2)
        f.i32_const(TOK_KIND_BASE).local_get(P2).i32_add().i32_load8_u().i32_const(TK_STAR).i32_eq().if_()
        f.local_get(P2).i32_const(1).i32_add().local_set(P2)
        f.end()
        f.i32_const(TOK_KIND_BASE).local_get(P2).i32_add().i32_load8_u().i32_const(TK_LPAREN).i32_eq().if_()  # d=2 ($done=3)
        emit_skip_balanced(P2, DEPTH, SCAN_TK, eof_br_depth=3)
        f.i32_const(TOK_KIND_BASE).local_get(P2).i32_add().i32_load8_u().i32_const(TK_LBRACE).i32_eq().if_()  # d=3 ($done=4)
        emit_skip_balanced(P2, DEPTH, SCAN_TK, eof_br_depth=4)
        f.i32_const(TOK_KIND_BASE).local_get(P2).i32_add().i32_load8_u().local_set(SCAN_TK)
        emit_is_expr_term(SCAN_TK)
        f.if_()
        f.i32_const(1).local_set(IS_ANON)
        f.end()
        f.end()
        f.end()
        f.br(2)  # -> $anon_done
        f.end()

        # Case 4: `class` (anonymous iff next token is not TK_IDENT)
        f.local_get(SCAN_TK).i32_const(TK_CLASS).i32_eq().if_()  # d=1 ($done=2)
        f.i32_const(TOK_KIND_BASE).local_get(POS).i32_const(1).i32_add().i32_add().i32_load8_u()
        f.i32_const(TK_IDENT).i32_ne().if_()
        f.i32_const(1).local_set(IS_ANON)
        f.end()
        f.br(2)  # -> $anon_done
        f.end()

        # Case 5: Single-identifier arrow `ident => ...` (incl. contextual let/await/yield)
        f.local_get(SCAN_TK).i32_const(TK_IDENT).i32_eq()
        f.local_get(SCAN_TK).i32_const(TK_LET).i32_eq().i32_or()
        f.local_get(SCAN_TK).i32_const(TK_AWAIT).i32_eq().i32_or()
        f.local_get(SCAN_TK).i32_const(TK_YIELD).i32_eq().i32_or().if_()  # d=1 ($done=2)
        f.i32_const(TOK_KIND_BASE).local_get(POS).i32_const(1).i32_add().i32_add().i32_load8_u()
        f.i32_const(TK_ARROW).i32_eq().if_()
        f.i32_const(1).local_set(IS_ANON)
        f.end()
        f.br(2)  # -> $anon_done
        f.end()

        f.br(1)  # -> $anon_done
        f.end().end()

    def emit_default_check(name_sym_local=None):
        """Emit undefined-check default evaluation when `=` has just been consumed:
        OP_DUP; OP_PUSH_UNDEF; OP_SEQ; OP_JMP_FALSE_POP <skip>; OP_POP; <expr>; [OP_SET_FN_NAME <sym>;] <skip>:
        """
        if name_sym_local is not None:
            emit_check_anon_fn_def()
        emit_u8_const(OP_DUP)
        emit_u8_const(OP_PUSH_UNDEF)
        emit_u8_const(OP_SEQ)
        emit_u8_const(OP_JMP_FALSE_POP)
        emit_u16_placeholder(P1)
        emit_u8_const(OP_POP)
        f.i32_const(1).call(FN_PARSE_EXPR).if_().i32_const(-2).ret().end()
        if name_sym_local is not None:
            f.local_get(IS_ANON).if_()
            emit_u8_const(OP_SET_FN_NAME)
            emit_u8(lambda: f.local_get(name_sym_local))
            f.end()
        patch_u16(P1)

    def emit_parse_target():
        """Bind top-of-stack value into a nested pattern (`[...]`/`{...}` [= def]) or ident ([= def]).
        Consumes top-of-stack value. Does NOT clobber IDX, START, or MODE.
        """
        peek_tk()
        f.local_get(TK).i32_const(TK_LBRACKET).i32_eq()
        f.local_get(TK).i32_const(TK_LBRACE).i32_eq().i32_or().if_()
        # Nested pattern: save start, skip balanced brackets/braces to check for `= defaultExpr`
        f.local_get(CUR).local_set(NEST_START)
        f.i32_const(0).local_set(DEPTH)
        f.block().loop()
        peek_tk()
        f.local_get(TK).i32_const(TK_EOF).i32_eq().if_().i32_const(-2).ret().end()
        f.local_get(TK).i32_const(TK_LBRACKET).i32_eq()
        f.local_get(TK).i32_const(TK_LBRACE).i32_eq().i32_or()
        f.local_get(TK).i32_const(TK_LPAREN).i32_eq().i32_or().if_()
        f.local_get(DEPTH).i32_const(1).i32_add().local_set(DEPTH)
        f.else_()
        f.local_get(TK).i32_const(TK_RBRACKET).i32_eq()
        f.local_get(TK).i32_const(TK_RBRACE).i32_eq().i32_or()
        f.local_get(TK).i32_const(TK_RPAREN).i32_eq().i32_or().if_()
        f.local_get(DEPTH).i32_const(1).i32_sub().local_set(DEPTH)
        f.end().end()
        advance()
        f.local_get(DEPTH).i32_eqz().br_if(1)
        f.br(0)
        f.end().end()
        # Check if followed by `= defaultExpr`
        peek_tk()
        f.local_get(TK).i32_const(TK_ASSIGN).i32_eq().if_()
        advance()
        emit_default_check()
        f.i32_const(ST_CUR_TOK).i32_load().local_set(P2)  # AFTER_DEF
        f.i32_const(ST_CUR_TOK).local_get(NEST_START).i32_store()
        f.local_get(MODE).call(FN_PARSE_DSTR_PAT).if_().i32_const(-2).ret().end()
        f.i32_const(ST_CUR_TOK).local_get(P2).i32_store()
        f.else_()
        f.i32_const(ST_CUR_TOK).local_get(NEST_START).i32_store()
        f.local_get(MODE).call(FN_PARSE_DSTR_PAT).if_().i32_const(-2).ret().end()
        f.end()
        f.else_()
        # SingleNameBinding: ident [= defaultExpr]
        emit_read_binding_ident(SYM)
        advance()
        emit_bind_target_slot(SYM, TGT)
        peek_tk()
        f.local_get(TK).i32_const(TK_ASSIGN).i32_eq().if_()
        advance()
        emit_default_check(SYM)
        f.end()
        emit_store_slot_and_pop(TGT)
        f.end()

    peek_tk()

    # ==================================================================
    # 1. ArrayPattern: `[ ... ]` (ES6 Iterator Protocol)
    # ==================================================================
    f.local_get(TK).i32_const(TK_LBRACKET).i32_eq().if_()
    advance()
    emit_u8_const(OP_ITER_INIT)

    f.block().loop()
    peek_tk()
    f.local_get(TK).i32_const(TK_RBRACKET).i32_eq().br_if(1)
    f.local_get(TK).i32_const(TK_EOF).i32_eq().if_().i32_const(-2).ret().end()

    # Elision: `,` -> advance iterator and discard value
    f.local_get(TK).i32_const(TK_COMMA).i32_eq().if_()
    advance()
    emit_u8_const(OP_ITER_STEP)
    emit_u8_const(OP_POP)
    f.br(1)  # continue loop
    f.end()

    # Rest element: `...target` (must be final — no trailing comma or initializer)
    f.local_get(TK).i32_const(TK_SPREAD).i32_eq().if_()
    advance()
    emit_u8_const(OP_ITER_REST)
    peek_tk()
    f.local_get(TK).i32_const(TK_LBRACKET).i32_eq()
    f.local_get(TK).i32_const(TK_LBRACE).i32_eq().i32_or().if_()
    f.local_get(MODE).call(FN_PARSE_DSTR_PAT).if_().i32_const(-2).ret().end()
    f.else_()
    emit_read_binding_ident(SYM)
    advance()
    emit_bind_target_slot(SYM, TGT)
    emit_store_slot_and_pop(TGT)
    f.end()
    f.br(2)  # exit loop; next token MUST be TK_RBRACKET
    f.end()

    # Normal element: step iterator -> parse target
    emit_u8_const(OP_ITER_STEP)
    emit_parse_target()

    peek_tk()
    f.local_get(TK).i32_const(TK_COMMA).i32_ne().br_if(1)
    advance()
    f.br(0)
    f.end().end()

    peek_tk()
    f.local_get(TK).i32_const(TK_RBRACKET).i32_ne().if_().i32_const(-2).ret().end()
    advance()
    emit_u8_const(OP_ITER_CLOSE)  # pop & close iterator slot
    f.i32_const(0).ret()
    f.end()

    # ==================================================================
    # 2. ObjectPattern: `{ ... }`
    # ==================================================================
    f.local_get(TK).i32_const(TK_LBRACE).i32_eq().if_()
    advance()
    emit_u8_const(OP_CHK_COERCIBLE)
    f.i32_const(ST_CUR_TOK).i32_load().local_set(START)  # OBJ_START for `...rest` rescan

    f.block().loop()
    peek_tk()
    f.local_get(TK).i32_const(TK_RBRACE).i32_eq().br_if(1)
    f.local_get(TK).i32_const(TK_EOF).i32_eq().if_().i32_const(-2).ret().end()

    # Rest property: `...ident` (must be final — no trailing comma or initializer)
    f.local_get(TK).i32_const(TK_SPREAD).i32_eq().if_()
    f.local_get(CUR).local_set(P1)  # SPREAD_TOK
    advance()
    peek_tk()
    emit_read_binding_ident(SYM)    # SYM = rest target ident (preserved across rescan!)
    advance()
    f.i32_const(ST_CUR_TOK).i32_load().local_set(P2)  # AFTER_REST

    # Emit: OP_DUP, push each excluded top-level key sym_id from [START .. P1), OP_NEW_ARR <IDX>, OP_OBJ_REST
    emit_u8_const(OP_DUP)
    f.local_get(START).local_set(POS)
    f.i32_const(0).local_set(IDX)  # count of excluded keys pushed

    f.block().loop()
    f.local_get(POS).local_get(P1).i32_ge_s().br_if(1)
    f.i32_const(TOK_KIND_BASE).local_get(POS).i32_add().i32_load8_u().local_set(TK)

    f.local_get(TK).i32_const(TK_COMMA).i32_eq().if_()
    f.local_get(POS).i32_const(1).i32_add().local_set(POS)
    f.br(1)
    f.end()

    # Determine key at POS -> intern to sym_id in NEST_START (or -1 to skip)
    f.i32_const(-1).local_set(NEST_START)
    f.local_get(TK).i32_const(TK_LBRACKET).i32_eq().if_()
    # Computed key `[expr]: ...` — only exclude static 1-token `[STR]` or `[NUM]` (no side-effect re-eval)
    f.local_get(POS).i32_const(2).i32_add().local_get(P1).i32_lt_s().if_()
    f.i32_const(TOK_KIND_BASE).local_get(POS).i32_const(2).i32_add().i32_add().i32_load8_u()
    f.i32_const(TK_RBRACKET).i32_eq().if_()
    f.i32_const(TOK_KIND_BASE).local_get(POS).i32_const(1).i32_add().i32_add().i32_load8_u().local_set(TGT)
    f.local_get(TGT).i32_const(TK_STR).i32_eq().if_()
    f.i32_const(TOK_AUX_BASE).local_get(POS).i32_const(1).i32_add().i32_const(2).i32_shl().i32_add().i32_load().local_set(CIDX)
    f.i32_const(STR_OFF_BASE).local_get(CIDX).i32_const(2).i32_shl().i32_add().i32_load().i32_const(STR_DATA_BASE).i32_add()
    f.i32_const(STR_LEN_BASE).local_get(CIDX).i32_const(2).i32_shl().i32_add().i32_load()
    f.call(FN_INTERN_IDENT).local_set(NEST_START)
    f.else_()
    f.local_get(TGT).i32_const(TK_NUM).i32_eq().if_()
    f.i32_const(TAG_NUM)
    f.i32_const(TOK_NUM_BASE).local_get(POS).i32_const(1).i32_add().i32_const(3).i32_shl().i32_add().f64_load()
    f.call(FN_LEAF_TO_STRING).local_set(CIDX)
    f.i32_const(STR_OFF_BASE).local_get(CIDX).i32_const(2).i32_shl().i32_add().i32_load().i32_const(STR_DATA_BASE).i32_add()
    f.i32_const(STR_LEN_BASE).local_get(CIDX).i32_const(2).i32_shl().i32_add().i32_load()
    f.call(FN_INTERN_IDENT).local_set(NEST_START)
    f.end().end()
    f.end().end()
    f.else_()
    f.local_get(TK).i32_const(TK_STR).i32_eq().if_()
    f.i32_const(TOK_AUX_BASE).local_get(POS).i32_const(2).i32_shl().i32_add().i32_load().local_set(CIDX)
    f.i32_const(STR_OFF_BASE).local_get(CIDX).i32_const(2).i32_shl().i32_add().i32_load().i32_const(STR_DATA_BASE).i32_add()
    f.i32_const(STR_LEN_BASE).local_get(CIDX).i32_const(2).i32_shl().i32_add().i32_load()
    f.call(FN_INTERN_IDENT).local_set(NEST_START)
    f.local_get(POS).i32_const(1).i32_add().local_set(POS)
    f.else_()
    f.local_get(TK).i32_const(TK_NUM).i32_eq().if_()
    f.i32_const(TAG_NUM)
    f.i32_const(TOK_NUM_BASE).local_get(POS).i32_const(3).i32_shl().i32_add().f64_load()
    f.call(FN_LEAF_TO_STRING).local_set(CIDX)
    f.i32_const(STR_OFF_BASE).local_get(CIDX).i32_const(2).i32_shl().i32_add().i32_load().i32_const(STR_DATA_BASE).i32_add()
    f.i32_const(STR_LEN_BASE).local_get(CIDX).i32_const(2).i32_shl().i32_add().i32_load()
    f.call(FN_INTERN_IDENT).local_set(NEST_START)
    f.local_get(POS).i32_const(1).i32_add().local_set(POS)
    f.else_()
    emit_read_prop_key_sym(POS, TK, NEST_START, TGT)
    f.local_get(POS).i32_const(1).i32_add().local_set(POS)
    f.end().end().end()

    # Emit excluded key sym_id if valid
    f.local_get(NEST_START).i32_const(0).i32_ge_s().if_()
    emit_push_f64(lambda: f.local_get(NEST_START).f64_convert_i32_s())
    f.local_get(IDX).i32_const(1).i32_add().local_set(IDX)
    f.end()

    # Skip remainder of this top-level property entry up to next top-level `,` or P1
    f.i32_const(0).local_set(DEPTH)
    f.block().loop()
    f.local_get(POS).local_get(P1).i32_ge_s().br_if(1)
    f.i32_const(TOK_KIND_BASE).local_get(POS).i32_add().i32_load8_u().local_set(TK)
    f.local_get(DEPTH).i32_eqz().local_get(TK).i32_const(TK_COMMA).i32_eq().i32_and().if_()
    f.local_get(POS).i32_const(1).i32_add().local_set(POS)
    f.br(2)
    f.end()
    f.local_get(TK).i32_const(TK_LPAREN).i32_eq()
    f.local_get(TK).i32_const(TK_LBRACKET).i32_eq().i32_or()
    f.local_get(TK).i32_const(TK_LBRACE).i32_eq().i32_or().if_()
    f.local_get(DEPTH).i32_const(1).i32_add().local_set(DEPTH)
    f.else_()
    f.local_get(TK).i32_const(TK_RPAREN).i32_eq()
    f.local_get(TK).i32_const(TK_RBRACKET).i32_eq().i32_or()
    f.local_get(TK).i32_const(TK_RBRACE).i32_eq().i32_or().if_()
    f.local_get(DEPTH).i32_const(1).i32_sub().local_set(DEPTH)
    f.end().end()
    f.local_get(POS).i32_const(1).i32_add().local_set(POS)
    f.br(0)
    f.end().end()

    f.br(0)
    f.end().end()

    emit_u8_const(OP_NEW_ARR)
    emit_u8(lambda: f.local_get(IDX))
    emit_u8_const(OP_OBJ_REST)
    emit_bind_target_slot(SYM, TGT)
    emit_store_slot_and_pop(TGT)
    f.i32_const(ST_CUR_TOK).local_get(P2).i32_store()
    f.br(2)  # exit loop; next token MUST be TK_RBRACE
    f.end()

    # Key kind 1: Computed key `[expr]: target`
    f.local_get(TK).i32_const(TK_LBRACKET).i32_eq().if_()
    advance()
    emit_u8_const(OP_DUP)
    f.i32_const(1).call(FN_PARSE_EXPR).if_().i32_const(-2).ret().end()
    peek_tk()
    f.local_get(TK).i32_const(TK_RBRACKET).i32_ne().if_().i32_const(-2).ret().end()
    advance()
    peek_tk()
    f.local_get(TK).i32_const(TK_COLON).i32_ne().if_().i32_const(-2).ret().end()
    advance()
    emit_u8_const(OP_GET_ELEM)
    emit_parse_target()
    f.else_()

    # Key kind 2: Numeric key `0: target`
    f.local_get(TK).i32_const(TK_NUM).i32_eq().if_()
    emit_u8_const(OP_DUP)
    emit_push_f64(lambda: f.i32_const(TOK_NUM_BASE).local_get(CUR).i32_const(3).i32_shl().i32_add().f64_load())
    advance()
    peek_tk()
    f.local_get(TK).i32_const(TK_COLON).i32_ne().if_().i32_const(-2).ret().end()
    advance()
    emit_u8_const(OP_GET_ELEM)
    emit_parse_target()
    f.else_()

    # Key kind 3: String key `"a": target`
    f.local_get(TK).i32_const(TK_STR).i32_eq().if_()
    emit_u8_const(OP_DUP)
    f.i32_const(TOK_AUX_BASE).local_get(CUR).i32_const(2).i32_shl().i32_add().i32_load().local_set(CIDX)
    emit_push_str_id(CIDX)
    advance()
    peek_tk()
    f.local_get(TK).i32_const(TK_COLON).i32_ne().if_().i32_const(-2).ret().end()
    advance()
    emit_u8_const(OP_GET_ELEM)
    emit_parse_target()
    f.else_()

    # Key kind 4: Identifier / keyword key (`k: target`, `k`, `k = default`)
    emit_read_prop_key_sym(CUR, TK, SYM, TGT, out_bindable=CIDX)
    f.local_get(SYM).i32_const(0).i32_lt_s().if_().i32_const(-2).ret().end()
    advance()
    emit_u8_const(OP_DUP)
    emit_u8_const(OP_GET_PROP)
    emit_u8(lambda: f.local_get(SYM))
    peek_tk()
    f.local_get(TK).i32_const(TK_COLON).i32_eq().if_()
    advance()
    emit_parse_target()
    f.else_()
    # Shorthand `{ k }` or `{ k = default }`: key must be a valid BindingIdentifier
    f.local_get(CIDX).i32_eqz().if_().i32_const(-2).ret().end()
    emit_bind_target_slot(SYM, TGT)
    f.local_get(TK).i32_const(TK_ASSIGN).i32_eq().if_()
    advance()
    emit_default_check(SYM)
    f.end()
    emit_store_slot_and_pop(TGT)
    f.end()
    f.end().end().end()

    peek_tk()
    f.local_get(TK).i32_const(TK_COMMA).i32_ne().br_if(1)
    advance()
    f.br(0)
    f.end().end()

    peek_tk()
    f.local_get(TK).i32_const(TK_RBRACE).i32_ne().if_().i32_const(-2).ret().end()
    advance()
    emit_u8_const(OP_POP)  # consume source object
    f.i32_const(0).ret()
    f.end()

    # Unexpected token (neither `[` nor `{`)
    f.i32_const(-2)
    return f
