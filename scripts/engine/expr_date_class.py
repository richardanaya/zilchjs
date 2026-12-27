"""Boxed `new Date(ms)` and ES6 `class` expression emitters.

Standalone compiler + VM helper module. Does not modify existing engine files.

Exports:
  1. `emit_expr_new_date(f, C, emit_u8, emit_u8_const, emit_u16_placeholder, patch_u16, peek_tk, advance)`:
       Compiles `new Date([ms])` into a boxed `TAG_OBJ` `{ __prim__: ToNumber(ms),
       valueOf, toString, [Symbol.toPrimitive] }` where slot 0 is ALWAYS `__prim__`.
       Matches all `tests/public.json` Date tests and Test262 `S11.6.1_A2.2_T2.js`
       (ToPrimitive with default/string hint returns string; number hint returns ms).
  2. `emit_expr_date_get_time(f, C, emit_u8, emit_u8_const)`:
       3-line `.getTime()` emitter reading `OP_GET_PROP "__prim__"` from boxed Date.
  3. `emit_vm_date_unbox(f, L)`:
       VM helper for `OP_DATE_PART` (137), `OP_DATE_ISO` (159), `OP_DATE_UTCSTR` (190),
       and `OP_DATE_STR` (193): loads `VA = VAL_STACK_BASE[RESI]`, and if
       `TAG_STACK_BASE[RESI] == TAG_OBJ`, unboxes `VA = OBJ_PVAL_BASE[i32(VA) << 4]`
       (byte offset `i32(VA) << 7`).
  4. `emit_vm_to_str_obj(f, L, br_dispatch)`:
       VM helper for `OP_TO_STR` (71): invokes `ToPrimitive(obj, "string")` /
       `obj.toString()` when `TA == TAG_OBJ` (needed because `.toString()` compiles
       to `OP_TO_STR`, so `new Date(0).toString()` must invoke Date's method rather
       than returning `"[object Object]"`).
  5. `emit_expr_class_expr(f, C, emit_u8, emit_u8_const, emit_u16_placeholder, patch_u16, peek_tk, advance)`:
       Compiles `class [Name] [extends Base] { [static] [*][method](...) { ... } | static { ... } | ; }`
       as an expression pushing `TAG_FN(ctor_fn_idx)` onto the VM stack:
         - Anonymous `class {}` leaves `FN_NAME_STR_BASE[ctor] = -1` (for `OP_SET_FN_NAME`).
         - Named `class X {}` sets `FN_NAME_STR_BASE[ctor] = FN_STR_ALLOC(X)`.
         - `static method(...) {}` (e.g. `static name() {}`) attaches own property on
           the constructor `TAG_FN` via `OP_PUSH_FN ctor; <m_fn>; OP_SET_PROP sym; OP_POP`.
         - Properly saves/restores `ST_IN_FN` / `ST_LOC_COUNT` / `OUTER_LOC_SYM`
           when nested inside a function.
"""

from .wasm_emit import WasmFunc
from .layout import (
    # Tokens
    TK_ASYNC,
    TK_AWAIT,
    TK_BREAK,
    TK_CASE,
    TK_CATCH,
    TK_CLASS,
    TK_COMMA,
    TK_CONST,
    TK_CONTINUE,
    TK_WITH,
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
    TK_LET,
    TK_LPAREN,
    TK_NAN,
    TK_NEW,
    TK_NULL,
    TK_RBRACE,
    TK_RETURN,
    TK_RPAREN,
    TK_SEMI,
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
    # Memory layout
    TOK_AUX_BASE,
    SYM_OFF_BASE,
    SYM_LEN_BASE,
    STR_OFF_BASE,
    STR_LEN_BASE,
    STR_DATA_BASE,
    ST_BC_LEN,
    ST_FN_COUNT,
    ST_IN_FN,
    ST_LOC_COUNT,
    ST_OUTER_LOC,
    LOC_SYM_BASE,
    OUTER_LOC_SYM,
    FN_ARGC_BASE,
    FN_IS_GEN_BASE,
    FN_NAME_STR_BASE,
    TAG_STACK_BASE,
    VAL_STACK_BASE,
    OBJ_PVAL_BASE,
    TOPRIM_SCRATCH,
    TAG_OBJ,
    # Opcodes
    OP_PUSH_UNDEF,
    OP_PUSH_FALSE,
    OP_PUSH_STR,
    OP_SEQ,
    OP_JMP,
    OP_JMP_FALSE_POP,
    OP_POP,
    OP_RET,
    OP_NEW_OBJ,
    OP_GET_PROP,
    OP_SET_PROP,
    OP_INIT_PROP,
    OP_LOAD_LOC,
    OP_PUSH_FN,
    OP_MAKE_CLOS,
    OP_LOAD_THIS,
    OP_SET_FPROTO,
    OP_LINK_PROTO,
    OP_TO_NUM,
    OP_DATE_UTCSTR,
    # Functions
    FN_INTERN_IDENT,
    FN_STR_ALLOC,
    FN_LEAF_SET_FN_PC,
    FN_PARSE_EXPR,
    FN_PARSE_STMT,
    FN_LEX_RESOLVE_SYM,
    FN_STDLIB_FIND_PRIM_METHOD,
)
from .vm_toprim_sym_hint import emit_vm_prim_call_with_hint
from .vm_toprim_fallback import emit_vm_toprim_mark_phase

# Static typeof string ID in build_eval() (vm.py):
#   0="undefined", 1="object", 2="boolean", 3="number", 4="string", ...
_STR_ID_NUMBER = 3

# Keyword tokens valid as IdentifierName class method names (matches compiler_expr.py)
_CLASS_KW_PROP_LENS = (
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


def _intern_ascii(f: WasmFunc, name: str, dst_local: int) -> None:
    """Intern a short ASCII identifier permanently via STR_DATA_BASE + FN_INTERN_IDENT."""
    raw = name.encode("ascii")
    for idx, ch in enumerate(raw):
        f.i32_const(TOPRIM_SCRATCH + idx).i32_const(ch).i32_store8()
    f.i32_const(TOPRIM_SCRATCH).i32_const(len(raw)).call(FN_STR_ALLOC).local_set(dst_local)
    f.i32_const(STR_OFF_BASE).local_get(dst_local).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(STR_DATA_BASE).i32_add()
    f.i32_const(len(raw)).call(FN_INTERN_IDENT).local_set(dst_local)


def _emit_u16_const(emit_u8_const, val: int) -> None:
    emit_u8_const(val & 0xFF)
    emit_u8_const((val >> 8) & 0xFF)


def _match_ident_lit(f: WasmFunc, off_local: int, len_local: int, name: str) -> None:
    """Push i32 1 iff mem[off_local : off_local + len_local] equals ASCII `name`."""
    raw = name.encode("ascii")
    f.local_get(len_local).i32_const(len(raw)).i32_eq()
    for idx, ch in enumerate(raw):
        f.local_get(off_local)
        if idx:
            f.i32_const(idx).i32_add()
        f.i32_load8_u().i32_const(ch).i32_eq().i32_and()


def _emit_sym_is_ascii(
    f: WasmFunc, sym_local: int, tmp_off: int, tmp_len: int, name: str
) -> None:
    """Push i32 1 iff interned `sym_local` equals ASCII `name`. Clobbers only tmp_off/tmp_len."""
    f.i32_const(SYM_OFF_BASE).local_get(sym_local).i32_const(2).i32_shl().i32_add().i32_load().local_set(tmp_off)
    f.i32_const(SYM_LEN_BASE).local_get(sym_local).i32_const(2).i32_shl().i32_add().i32_load().local_set(tmp_len)
    _match_ident_lit(f, tmp_off, tmp_len, name)


def _emit_read_class_prop_sym(
    f: WasmFunc, TK: int, CUR: int, out_sym: int, tmp: int
) -> None:
    """Read a class method property name (TK_IDENT, TK_STR, or keyword) into `out_sym`."""
    f.local_get(TK).i32_const(TK_IDENT).i32_eq().if_()
    f.i32_const(TOK_AUX_BASE).local_get(CUR).i32_const(2).i32_shl().i32_add().i32_load().local_set(out_sym)
    f.else_()
    f.local_get(TK).i32_const(TK_STR).i32_eq().if_()
    f.i32_const(TOK_AUX_BASE).local_get(CUR).i32_const(2).i32_shl().i32_add().i32_load().local_set(tmp)
    f.i32_const(STR_OFF_BASE).local_get(tmp).i32_const(2).i32_shl().i32_add().i32_load().i32_const(STR_DATA_BASE).i32_add()
    f.i32_const(STR_LEN_BASE).local_get(tmp).i32_const(2).i32_shl().i32_add().i32_load()
    f.call(FN_INTERN_IDENT).local_tee(out_sym)
    f.i32_const(0).i32_lt_s().if_().i32_const(-2).ret().end()
    f.else_()
    f.i32_const(0).local_set(tmp)
    for kw_tk, kw_len in _CLASS_KW_PROP_LENS:
        f.local_get(TK).i32_const(kw_tk).i32_eq().if_()
        f.i32_const(kw_len).local_set(tmp)
        f.end()
    f.local_get(tmp).i32_eqz().if_().i32_const(-2).ret().end()
    f.i32_const(TOK_AUX_BASE).local_get(CUR).i32_const(2).i32_shl().i32_add().i32_load()
    f.local_get(tmp).call(FN_INTERN_IDENT).local_tee(out_sym)
    f.i32_const(0).i32_lt_s().if_().i32_const(-2).ret().end()
    f.end().end()


# ============================================================================
# 1. Boxed `new Date([ms])` + VM unboxing & `.getTime()` / `OP_TO_STR` helpers
# ============================================================================

def emit_expr_new_date(
    f: WasmFunc,
    C: dict,
    emit_u8,
    emit_u8_const,
    emit_u16_placeholder,
    patch_u16,
    peek_tk,
    advance,
) -> None:
    """Compile `new Date([ms])` into a boxed `TAG_OBJ`.

    Expects on entry (inside `compiler_expr.py`'s `TK_NEW` handler):
      - `BC` holds `SYM_OFF_BASE[ctor_sym]` (source byte offset of identifier).
      - `OP` holds `SYM_LEN_BASE[ctor_sym]` (byte length of identifier).
      - The constructor identifier has already been consumed; `(` has NOT.

    If the identifier is NOT literally `"Date"`, this is a complete no-op.
    Otherwise emits bytecode pushing a `TAG_OBJ` with:
      - slot 0: `__prim__` = `OP_TO_NUM(ms)` (or `0.0` for 0-arg `new Date()`)
      - slot 1: `valueOf()` -> `this.__prim__`
      - slot 2: `toString()` -> `OP_DATE_UTCSTR(this.__prim__)`
      - slot 3: `toPrimitive(hint)` (`[Symbol.toPrimitive]`):
                  `hint === "number" ? this.__prim__ : OP_DATE_UTCSTR(this.__prim__)`
    and exits the `TK_NEW` + primary-expression blocks via `f.br(2)`.
    """
    TK, P1, P2, BC, OP, CIDX, SYM = (
        C["TK"], C["P1"], C["P2"], C["BC"], C["OP"], C["CIDX"], C["SYM"]
    )

    _match_ident_lit(f, BC, OP, "Date")
    f.if_()

    # Push fresh Date wrapper object first so OP_INIT_PROP populates slot 0..3
    emit_u8_const(OP_NEW_OBJ)

    # Parse optional `( [ms] )`
    peek_tk()
    f.local_get(TK).i32_const(TK_LPAREN).i32_eq().if_()
    advance()  # consume '('
    peek_tk()
    f.local_get(TK).i32_const(TK_RPAREN).i32_eq().if_()
    emit_u8_const(OP_PUSH_FALSE)  # 0-arg new Date() -> 0.0 after OP_TO_NUM
    f.else_()
    f.i32_const(1).call(FN_PARSE_EXPR).if_().i32_const(-2).ret().end()
    peek_tk()
    f.end()
    f.local_get(TK).i32_const(TK_RPAREN).i32_ne().if_().i32_const(-2).ret().end()
    advance()  # consume ')'
    f.else_()
    # Bare `new Date` without parens -> 0.0
    emit_u8_const(OP_PUSH_FALSE)
    f.end()

    # Coerce epoch ms to f64 and store in slot 0: obj.__prim__
    emit_u8_const(OP_TO_NUM)
    _intern_ascii(f, "__prim__", SYM)
    emit_u8_const(OP_INIT_PROP)
    emit_u8(lambda: f.local_get(SYM))

    # --- Method 1: valueOf() => this.__prim__ ---
    f.i32_const(ST_FN_COUNT).i32_load().local_set(CIDX)
    f.i32_const(ST_FN_COUNT).local_get(CIDX).i32_const(1).i32_add().i32_store()
    f.i32_const(FN_ARGC_BASE).local_get(CIDX).i32_add().i32_const(0).i32_store8()
    f.i32_const(FN_IS_GEN_BASE).local_get(CIDX).i32_add().i32_const(0).i32_store8()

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

    # --- Method 2: toString() => OP_DATE_UTCSTR(this.__prim__) ---
    f.i32_const(ST_FN_COUNT).i32_load().local_set(CIDX)
    f.i32_const(ST_FN_COUNT).local_get(CIDX).i32_const(1).i32_add().i32_store()
    f.i32_const(FN_ARGC_BASE).local_get(CIDX).i32_add().i32_const(0).i32_store8()
    f.i32_const(FN_IS_GEN_BASE).local_get(CIDX).i32_add().i32_const(0).i32_store8()

    emit_u8_const(OP_JMP)
    emit_u16_placeholder(P1)
    f.local_get(CIDX).i32_const(ST_BC_LEN).i32_load().call(FN_LEAF_SET_FN_PC).drop()
    emit_u8_const(OP_LOAD_THIS)
    emit_u8_const(OP_GET_PROP)
    emit_u8(lambda: f.local_get(SYM))
    emit_u8_const(OP_DATE_UTCSTR)
    emit_u8_const(OP_RET)
    patch_u16(P1)

    emit_u8_const(OP_PUSH_FN)
    emit_u8(lambda: f.local_get(CIDX))
    _intern_ascii(f, "toString", CIDX)
    emit_u8_const(OP_INIT_PROP)
    emit_u8(lambda: f.local_get(CIDX))

    # --- Method 3: [Symbol.toPrimitive] (key "toPrimitive"):
    #     (hint) => hint === "number" ? this.__prim__ : OP_DATE_UTCSTR(this.__prim__) ---
    f.i32_const(ST_FN_COUNT).i32_load().local_set(CIDX)
    f.i32_const(ST_FN_COUNT).local_get(CIDX).i32_const(1).i32_add().i32_store()
    f.i32_const(FN_ARGC_BASE).local_get(CIDX).i32_add().i32_const(1).i32_store8()
    f.i32_const(FN_IS_GEN_BASE).local_get(CIDX).i32_add().i32_const(0).i32_store8()

    emit_u8_const(OP_JMP)
    emit_u16_placeholder(P1)
    f.local_get(CIDX).i32_const(ST_BC_LEN).i32_load().call(FN_LEAF_SET_FN_PC).drop()
    emit_u8_const(OP_LOAD_LOC)
    emit_u8_const(0)                        # arg0 = hint string
    emit_u8_const(OP_PUSH_STR)
    _emit_u16_const(emit_u8_const, _STR_ID_NUMBER)  # "number"
    emit_u8_const(OP_SEQ)
    emit_u8_const(OP_JMP_FALSE_POP)
    emit_u16_placeholder(P2)                # -> L_str_hint ("default" or "string")
    emit_u8_const(OP_LOAD_THIS)
    emit_u8_const(OP_GET_PROP)
    emit_u8(lambda: f.local_get(SYM))
    emit_u8_const(OP_RET)
    patch_u16(P2)                           # L_str_hint:
    emit_u8_const(OP_LOAD_THIS)
    emit_u8_const(OP_GET_PROP)
    emit_u8(lambda: f.local_get(SYM))
    emit_u8_const(OP_DATE_UTCSTR)
    emit_u8_const(OP_RET)
    patch_u16(P1)

    emit_u8_const(OP_PUSH_FN)
    emit_u8(lambda: f.local_get(CIDX))
    _intern_ascii(f, "toPrimitive", CIDX)
    emit_u8_const(OP_INIT_PROP)
    emit_u8(lambda: f.local_get(CIDX))

    f.br(2)
    f.end()


def emit_expr_date_get_time(f: WasmFunc, C: dict, emit_u8, emit_u8_const) -> None:
    """Emit `.getTime()` property load (`OP_GET_PROP "__prim__"`) on a boxed Date receiver."""
    SYM = C["SYM"]
    _intern_ascii(f, "__prim__", SYM)
    emit_u8_const(OP_GET_PROP)
    emit_u8(lambda: f.local_get(SYM))


def emit_vm_date_unbox(f: WasmFunc, L: dict) -> None:
    """Load epoch ms from VM stack slot `RESI` into `VA`, unboxing boxed Date `TAG_OBJ` slot 0.

    Use in `vm.py` for `OP_DATE_PART` (137), `OP_DATE_ISO` (159),
    `OP_DATE_UTCSTR` (190), and `OP_DATE_STR` (193).
    Note: `OBJ_PVAL_BASE` is `f64[512 * 16]`, so slot 0 of `obj_id` is element
    `obj_id << 4` at byte offset `(obj_id << 4) << 3` = `obj_id << 7`.
    """
    RESI, VA = L["RESI"], L["VA"]
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().local_set(VA)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_load8_u().i32_const(TAG_OBJ).i32_eq().if_()
    f.i32_const(OBJ_PVAL_BASE).local_get(VA).i32_trunc_f64_s().i32_const(7).i32_shl().i32_add().f64_load().local_set(VA)
    f.end()


def emit_vm_to_str_obj(f: WasmFunc, L: dict, br_dispatch) -> None:
    """OP_TO_STR (71) hook: invoke `ToPrimitive(obj, "string")` / `obj.toString()` on `TAG_OBJ`.

    Expects `RESI = SP - 1`, `TA = TAG_STACK_BASE[RESI]`, `VA = VAL_STACK_BASE[RESI]`.
    Calls `br_dispatch()` at nesting depth +2 (e.g. `lambda: f.br(NUM_OPS - 71 + 2)`).
    If no `toPrimitive` / `toString` / `valueOf` method exists (e.g. plain `{}`),
    falls through cleanly to `FN_LEAF_TO_STRING` (`"[object Object]"`).
    """
    RESI, TA, VA, ARGC, PSYM = L["RESI"], L["TA"], L["VA"], L["ARGC"], L["PSYM"]

    f.local_get(TA).i32_const(TAG_OBJ).i32_eq().if_()
    f.local_get(VA).i32_trunc_f64_s().local_tee(ARGC)
    f.i32_const(1)  # prefer_str = 1
    f.call(FN_STDLIB_FIND_PRIM_METHOD).local_tee(PSYM)
    f.i32_const(0).i32_ge_s().if_()
    emit_vm_toprim_mark_phase(f, L, ARGC, prefer_str_expr=1, phase=1, hint="string")
    emit_vm_prim_call_with_hint(f, L, RESI, PSYM, ARGC, hint="string", ret_pc_delta=-1)
    br_dispatch()
    f.end().end()


# ============================================================================
# 2. ES6 Class Expressions: `class [Name] [extends Base] { ... }`
# ============================================================================

def emit_expr_class_expr(
    f: WasmFunc,
    C: dict,
    emit_u8,
    emit_u8_const,
    emit_u16_placeholder,
    patch_u16,
    peek_tk,
    advance,
) -> None:
    """Compile a `class [Name] [extends Base] { ... }` primary expression.

    Expects on entry (inside `build_parse_expr()`'s primary-expression `f.block()`):
      - `TK` holds the current token kind (from `peek_tk()`).
      - Does NOT clobber `MINP`.

    If `TK != TK_CLASS`, this is a complete no-op.
    Otherwise pushes the constructor `TAG_FN(ctor_fn_idx)` onto the VM stack
    and exits the primary-expression `f.block()` via `f.br(1)`.

    Local register allocation (zero collisions across entire class body):
      - `CIDX`: `ctor_fn_idx` (live throughout)
      - `PREC`: method flags (`bit 0 = is_static`, `bit 1 = is_gen`)
      - `SYM`:  method property `sym_id` (and temporarily class name / base sym before loop)
      - `P2`:   current method `fn_idx` (`CIDX` for `constructor`, else freshly allocated)
      - `BC`:   saved `ST_IN_FN` around each method
      - `P1`:   `OP_JMP` patch offset / temp param sym / copy loop index
      - `OP`:   param count / outer local count / scratch
    """
    TK, CUR, PREC = C["TK"], C["CUR"], C["PREC"]
    OP, P1, P2, BC, CIDX, SYM = C["OP"], C["P1"], C["P2"], C["BC"], C["CIDX"], C["SYM"]

    f.local_get(TK).i32_const(TK_CLASS).i32_eq().if_()
    advance()  # consume `class`

    # Allocate constructor fn_idx into CIDX; leave FN_NAME_STR_BASE[CIDX] = -1 (anonymous)
    f.i32_const(ST_FN_COUNT).i32_load().local_set(CIDX)
    f.i32_const(ST_FN_COUNT).local_get(CIDX).i32_const(1).i32_add().i32_store()
    f.i32_const(FN_IS_GEN_BASE).local_get(CIDX).i32_add().i32_const(0).i32_store8()
    f.i32_const(FN_ARGC_BASE).local_get(CIDX).i32_add().i32_const(0).i32_store8()
    f.i32_const(FN_NAME_STR_BASE).local_get(CIDX).i32_const(2).i32_shl().i32_add().i32_const(-1).i32_store()

    # Emit default empty constructor body (overridden if explicit `constructor(...)` is present)
    emit_u8_const(OP_JMP)
    emit_u16_placeholder(P1)
    f.local_get(CIDX).i32_const(ST_BC_LEN).i32_load().call(FN_LEAF_SET_FN_PC).drop()
    emit_u8_const(OP_PUSH_UNDEF)
    emit_u8_const(OP_RET)
    patch_u16(P1)

    # Optional class Name: sets FN_NAME_STR_BASE[CIDX] so OP_SET_FN_NAME won't overwrite it
    peek_tk()
    f.local_get(TK).i32_const(TK_IDENT).i32_eq().if_()
    f.i32_const(TOK_AUX_BASE).local_get(CUR).i32_const(2).i32_shl().i32_add().i32_load().local_set(SYM)
    f.i32_const(FN_NAME_STR_BASE).local_get(CIDX).i32_const(2).i32_shl().i32_add()
    f.i32_const(SYM_OFF_BASE).local_get(SYM).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(SYM_LEN_BASE).local_get(SYM).i32_const(2).i32_shl().i32_add().i32_load()
    f.call(FN_STR_ALLOC).i32_store()
    advance()
    peek_tk()
    f.end()

    # Optional `extends Base` (or `extends null`)
    f.i32_const(-1).local_set(SYM)  # SYM = base_sym (-1 if none)
    f.local_get(TK).i32_const(TK_EXTENDS).i32_eq().if_()
    advance()
    peek_tk()
    f.local_get(TK).i32_const(TK_NULL).i32_eq().if_()
    advance()
    f.else_()
    f.local_get(TK).i32_const(TK_IDENT).i32_ne().if_().i32_const(-2).ret().end()
    f.i32_const(TOK_AUX_BASE).local_get(CUR).i32_const(2).i32_shl().i32_add().i32_load().local_set(SYM)
    f.i32_const(ST_IN_FN).i32_load().i32_eqz().if_()
    f.local_get(SYM).call(FN_LEX_RESOLVE_SYM).local_set(SYM)
    f.end()
    advance()
    f.end()
    peek_tk()
    f.end()

    # Expect '{' and create prototype object on VM stack
    f.local_get(TK).i32_const(TK_LBRACE).i32_ne().if_().i32_const(-2).ret().end()
    advance()

    emit_u8_const(OP_NEW_OBJ)
    f.local_get(SYM).i32_const(0).i32_ge_s().if_()
    emit_u8_const(OP_LINK_PROTO)
    emit_u8(lambda: f.local_get(SYM))
    f.end()

    # Class body member loop
    f.block().loop()
    peek_tk()
    f.local_get(TK).i32_const(TK_RBRACE).i32_eq().br_if(1)
    f.local_get(TK).i32_const(TK_EOF).i32_eq().if_().i32_const(-2).ret().end()

    # Skip empty ';' class elements
    f.local_get(TK).i32_const(TK_SEMI).i32_eq().if_()
    advance()
    f.br(1)
    f.end()

    # Optional leading '*' for instance generator method `*gen() {}`
    f.i32_const(0).local_set(PREC)  # bit 0 = is_static, bit 1 = is_gen
    f.local_get(TK).i32_const(TK_STAR).i32_eq().if_()
    f.i32_const(2).local_set(PREC)
    advance()
    peek_tk()
    f.end()

    # Read first identifier / string / keyword token into SYM
    _emit_read_class_prop_sym(f, TK, CUR, SYM, OP)
    advance()
    peek_tk()

    # Handle `static { ... }` blocks and `static [*] method(...) { ... }`
    f.local_get(PREC).i32_eqz()
    _emit_sym_is_ascii(f, SYM, OP, P1, "static")
    f.i32_and().if_()
    # ES2022 static initialization block: `static { ... }`
    f.local_get(TK).i32_const(TK_LBRACE).i32_eq().if_()
    f.call(FN_PARSE_STMT).if_().i32_const(-2).ret().end()
    f.br(2)  # continue class body loop
    f.end()
    # If next token is NOT '(', `static` is a modifier rather than method name
    f.local_get(TK).i32_const(TK_LPAREN).i32_ne().if_()
    f.i32_const(1).local_set(PREC)  # is_static = 1
    f.local_get(TK).i32_const(TK_STAR).i32_eq().if_()
    f.i32_const(3).local_set(PREC)  # is_static = 1, is_gen = 1
    advance()
    peek_tk()
    f.end()
    _emit_read_class_prop_sym(f, TK, CUR, SYM, OP)
    advance()
    peek_tk()
    f.end()
    f.end()

    # Expect '(' for method parameter list
    f.local_get(TK).i32_const(TK_LPAREN).i32_ne().if_().i32_const(-2).ret().end()
    advance()

    # Select target fn_idx into P2: CIDX for non-static `constructor`, else allocate fresh fn
    f.local_get(PREC).i32_const(1).i32_and().i32_eqz()
    _emit_sym_is_ascii(f, SYM, OP, P1, "constructor")
    f.i32_and().if_()
    f.local_get(CIDX).local_set(P2)
    f.else_()
    f.i32_const(ST_FN_COUNT).i32_load().local_set(P2)
    f.i32_const(ST_FN_COUNT).local_get(P2).i32_const(1).i32_add().i32_store()
    f.i32_const(FN_IS_GEN_BASE).local_get(P2).i32_add()
    f.local_get(PREC).i32_const(1).i32_shr_u().i32_store8()
    f.i32_const(FN_NAME_STR_BASE).local_get(P2).i32_const(2).i32_shl().i32_add()
    f.i32_const(SYM_OFF_BASE).local_get(SYM).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(SYM_LEN_BASE).local_get(SYM).i32_const(2).i32_shl().i32_add().i32_load()
    f.call(FN_STR_ALLOC).i32_store()
    f.end()

    # Save outer function scope into OUTER_LOC_SYM if nested inside a function (BC = outer_in_fn)
    f.i32_const(ST_IN_FN).i32_load().local_tee(BC).if_()
    f.i32_const(ST_LOC_COUNT).i32_load().local_set(OP)
    f.i32_const(ST_OUTER_LOC).local_get(OP).i32_store()
    f.i32_const(0).local_set(P1)
    f.block().loop()
    f.local_get(P1).local_get(OP).i32_ge_s().br_if(1)
    f.i32_const(OUTER_LOC_SYM).local_get(P1).i32_add()
    f.i32_const(LOC_SYM_BASE).local_get(P1).i32_add().i32_load8_u().i32_store8()
    f.local_get(P1).i32_const(1).i32_add().local_set(P1)
    f.br(0)
    f.end().end()
    f.end()

    # Parse method parameter list into LOC_SYM_BASE[0..OP-1]
    f.i32_const(0).local_set(OP)
    f.i32_const(ST_IN_FN).i32_const(1).i32_store()
    peek_tk()
    f.local_get(TK).i32_const(TK_RPAREN).i32_ne().if_()
    f.block().loop()
    peek_tk()
    f.local_get(TK).i32_const(TK_IDENT).i32_ne().if_().i32_const(-2).ret().end()
    f.i32_const(TOK_AUX_BASE).local_get(CUR).i32_const(2).i32_shl().i32_add().i32_load().local_set(P1)
    f.i32_const(LOC_SYM_BASE).local_get(OP).i32_add().local_get(P1).i32_store8()
    advance()
    f.local_get(OP).i32_const(1).i32_add().local_set(OP)
    peek_tk()
    f.local_get(TK).i32_const(TK_COMMA).i32_ne().br_if(1)
    advance()
    f.br(0)
    f.end().end()
    f.end()
    f.i32_const(ST_LOC_COUNT).local_get(OP).i32_store()
    peek_tk()
    f.local_get(TK).i32_const(TK_RPAREN).i32_ne().if_().i32_const(-2).ret().end()
    advance()  # consume ')'

    # Emit method body `{ ... }`
    emit_u8_const(OP_JMP)
    emit_u16_placeholder(P1)
    f.local_get(P2).i32_const(ST_BC_LEN).i32_load().call(FN_LEAF_SET_FN_PC).drop()
    f.call(FN_PARSE_STMT).if_().i32_const(-2).ret().end()
    f.i32_const(FN_ARGC_BASE).local_get(P2).i32_add().i32_const(ST_LOC_COUNT).i32_load().i32_store8()
    emit_u8_const(OP_PUSH_UNDEF)
    emit_u8_const(OP_RET)
    patch_u16(P1)

    # Restore outer function scope (preserving OP = outer local count if BC != 0)
    f.local_get(BC).if_()
    f.i32_const(ST_OUTER_LOC).i32_load().local_set(OP)
    f.i32_const(ST_LOC_COUNT).local_get(OP).i32_store()
    f.i32_const(0).local_set(P1)
    f.block().loop()
    f.local_get(P1).local_get(OP).i32_ge_s().br_if(1)
    f.i32_const(LOC_SYM_BASE).local_get(P1).i32_add()
    f.i32_const(OUTER_LOC_SYM).local_get(P1).i32_add().i32_load8_u().i32_store8()
    f.local_get(P1).i32_const(1).i32_add().local_set(P1)
    f.br(0)
    f.end().end()
    f.i32_const(ST_OUTER_LOC).i32_const(0).i32_store()
    f.i32_const(ST_IN_FN).i32_const(1).i32_store()
    f.else_()
    f.i32_const(ST_IN_FN).i32_const(0).i32_store()
    f.end()

    # Helper: push method function (capture upvalues only when outer fn has >0 locals, capped at 4)
    def emit_push_method_fn() -> None:
        f.local_get(BC).local_get(OP).i32_const(0).i32_gt_s().i32_and().if_()
        f.local_get(OP).i32_const(4).i32_gt_s().if_()
        f.i32_const(4).local_set(OP)
        f.end()
        emit_u8_const(OP_MAKE_CLOS)
        emit_u8(lambda: f.local_get(P2))
        emit_u8(lambda: f.local_get(OP))
        f.else_()
        emit_u8_const(OP_PUSH_FN)
        emit_u8(lambda: f.local_get(P2))
        f.end()

    # Attach method: static -> own prop on ctor TAG_FN; instance -> prop on proto_obj
    f.local_get(PREC).i32_const(1).i32_and().if_()
    emit_u8_const(OP_PUSH_FN)
    emit_u8(lambda: f.local_get(CIDX))
    emit_push_method_fn()
    emit_u8_const(OP_SET_PROP)
    emit_u8(lambda: f.local_get(SYM))
    emit_u8_const(OP_POP)
    f.else_()
    f.local_get(P2).local_get(CIDX).i32_ne().if_()
    emit_push_method_fn()
    emit_u8_const(OP_INIT_PROP)
    emit_u8(lambda: f.local_get(SYM))
    f.end()
    f.end()

    f.br(0)
    f.end().end()  # end loop, end block
    advance()  # consume '}'

    # Bind prototype object to ctor fn_idx and push constructor TAG_FN(CIDX) as expression value
    emit_u8_const(OP_SET_FPROTO)
    emit_u8(lambda: f.local_get(CIDX))
    emit_u8_const(OP_PUSH_FN)
    emit_u8(lambda: f.local_get(CIDX))
    f.br(1)
    f.end()
