"""Boxed RegExp Objects (`OP_NEW_REGEX`, `RegExp.prototype`, `lastIndex` descriptor,
`instanceof RegExp`) and Native `Error`/`RegExp` Builtin Constructors.

Standalone engine module. Does NOT modify any existing engine files.

Memory & ABI constants (locked in `scripts/engine/layout.py`):
  - `OBJ_RE_STR_BASE  = 0x1A000` (`u16[512]`: `0xFFFF` = not RegExp, `0..511` = pattern `str_id`)
  - `OBJ_PFLAGS_BASE  = 0x18000` (`u8[8192]`: inverted descriptor bits per obj slot:
                                  bit 0 = `!writable`, bit 1 = `!enumerable`, bit 2 = `!configurable`;
                                  `6` = `{writable: true, enumerable: false, configurable: false}`)
  - `ST_REGEXP_PROTO  = 0x45ED0` (`i32`, init `-1` in `build_eval()`)
  - `ST_REGEXP_CTOR   = 0x45ED4` (`i32`, init `-1` in `build_eval()`)
  - `ST_ERR_CTOR_BASE = 0x45EE0` (`i32[8]`, init `-1` in `build_eval()`)
  - `OP_NEW_REGEX     = 234`     (`+ u16 str_id`; `0xFFFF` = 1-arg dynamic box, `0xFFFE` = 2-arg dynamic box)
  - `FN_ALLOC_OBJ_GC  = 237`     (`(proto: i32) -> i32`)
  - `FN_NEW_REGEX_OBJ = 238`     (`(str_id: i32) -> i32`)

Error kind numbering (matches `stdlib_object.py`'s `build_stdlib_new_error` & `layout.py`):
  - `0` = `"Error"`
  - `1` = `"TypeError"`
  - `2` = `"RangeError"`
  - `3` = `"ReferenceError"`
  - `4` = `"SyntaxError"`
  - `5` = `"EvalError"`
  - `6` = `"URIError"`

Exports:
  1. `build_stdlib_new_regex_obj() -> WasmFunc` (`FN_NEW_REGEX_OBJ = 238`)
  2. `emit_vm_op_new_regex(f, L, read_u16, push_val, num_ops)`
  3. `emit_vm_regex_unbox(f, L, slot_local, out_local)`
  4. `emit_vm_regex_unbox_val(f, L, tag_local, val_f64_local, out_local)`
  5. `emit_vm_is_regex_val(f, L, tag_local, val_f64_local, str_id_local)`
  6. `emit_vm_regex_get_prop(f, L, br_dispatch)`
  7. `emit_vm_to_str_regex_err(f, L, br_dispatch)`
  8. `emit_expr_builtin_ctors(f, C, emit_u8, emit_u8_const, peek_tk, advance)`
  9. `emit_expr_new_error_ext(f, C, emit_u8, emit_u8_const, peek_tk, advance)`
 10. `emit_expr_regex_lit(f, C, emit_u8, emit_u8_const, advance)`
 11. `emit_expr_error_instanceof_v2(f, C, emit_u8, emit_u8_const, emit_u16_placeholder, patch_u16, peek_tk, advance)`
 12. `emit_is_builtin_ctor_sym(f, sym_local, tmp_off, tmp_len)` (helper for `TK_TYPEOF` so `typeof RegExp`/`typeof TypeError` -> `"function"`)
 13. `emit_eval_init_regex_box(f, i_local)` (reset helper for `build_eval()`)
"""

from .wasm_emit import WasmFunc, I32
from .layout import (
    # Memory layout
    OBJ_RE_STR_BASE,
    OBJ_PFLAGS_BASE,
    OBJ_LEN_BASE,
    OBJ_PKEY_BASE,
    OBJ_PTAG_BASE,
    OBJ_PVAL_BASE,
    ST_REGEXP_PROTO,
    ST_REGEXP_CTOR,
    ST_ERR_CTOR_BASE,
    ST_EVAL_DEPTH,
    ST_BC_LEN,
    BC_BASE,
    ST_FN_COUNT,
    ST_SYM_COUNT,
    ST_IN_FN,
    ST_NFE_SYM,
    FN_PROTO_BASE,
    FN_ARGC_BASE,
    FN_IS_GEN_BASE,
    FN_REST_BASE,
    FN_NAME_STR_BASE,
    SYM_OFF_BASE,
    SYM_LEN_BASE,
    STR_OFF_BASE,
    STR_LEN_BASE,
    STR_DATA_BASE,
    TAG_STACK_BASE,
    VAL_STACK_BASE,
    TOK_AUX_BASE,
    TOPRIM_SCRATCH,
    # Value tags
    TAG_UNDEF,
    TAG_BOOL,
    TAG_NUM,
    TAG_STR,
    TAG_OBJ,
    TAG_FN,
    # Tokens
    TK_IDENT,
    TK_REGEX,
    TK_LPAREN,
    TK_RPAREN,
    TK_COMMA,
    TK_ASSIGN,
    TK_PLUSEQ,
    TK_MINUSEQ,
    TK_STAREQ,
    TK_SLASHEQ,
    TK_MODEQ,
    TK_PLUSPLUS,
    TK_MINUSMINUS,
    TK_INSTOF,
    # Opcodes
    OP_PUSH_UNDEF,
    OP_PUSH_FALSE,
    OP_PUSH_STR,
    OP_SEQ,
    OP_JMP,
    OP_JMP_FALSE_POP,
    OP_POP,
    OP_RET,
    OP_GET_PROP,
    OP_LOAD_LOC,
    OP_PUSH_FN,
    OP_DUP,
    OP_INSTOF,
    OP_NEW_ERROR,
    OP_IS_ERROR,
    OP_NEW_REGEX,
    # Functions
    FN_LEAF_EMIT_U8,
    FN_LEAF_PATCH_U16,
    FN_LEAF_FIND_LOCAL,
    FN_LEAF_FIND_UPVAL,
    FN_LEAF_PROTO_LOOKUP,
    FN_LEAF_SET_FN_PC,
    FN_LEAF_TO_STRING,
    FN_INTERN_IDENT,
    FN_STR_ALLOC,
    FN_STR_CONCAT,
    FN_STDLIB_REGEX_PARSE_FLAGS,
    FN_STDLIB_REGEX_SET_FLAGS,
    FN_STDLIB_REGEX_SPLIT_FLAGS,
    FN_STDLIB_REGEX_FLAGS_STR,
    FN_STDLIB_IS_ERROR,
    FN_PARSE_EXPR,
    FN_LEX_RESOLVE_SYM,
    FN_ALLOC_OBJ_GC,
    FN_NEW_REGEX_OBJ,
)
from .vm_fn_props import (
    FN_PROP_MAX_FNS,
    FN_PROP_SHIFT,
    FN_PLEN_BASE,
    FN_PKEY_BASE,
    FN_PTAG_BASE,
    FN_PVAL_BASE,
)

# Sentinel u16 immediates for OP_NEW_REGEX runtime boxing (`new RegExp(...)` / `RegExp(...)`)
OP_NEW_REGEX_DYN1 = 0xFFFF  # pop pat -> box RegExp
OP_NEW_REGEX_DYN2 = 0xFFFE  # pop flags, pop pat -> copy & box RegExp with flags

# Descriptor bitmask for RegExp `lastIndex` (inverted bits: !W=0, !E=1, !C=1 -> 6)
REGEXP_LASTINDEX_PFLAGS = 6

# Error kind table (matches stdlib_object.py's build_stdlib_new_error & ST_ERR_CTOR_BASE slots 0..6)
ERR_KIND_ERROR = 0
ERR_KIND_TYPE = 1
ERR_KIND_RANGE = 2
ERR_KIND_REF = 3
ERR_KIND_SYNTAX = 4
ERR_KIND_EVAL = 5
ERR_KIND_URI = 6

ERROR_CTORS = (
    ("Error",          ERR_KIND_ERROR),
    ("TypeError",      ERR_KIND_TYPE),
    ("RangeError",     ERR_KIND_RANGE),
    ("ReferenceError", ERR_KIND_REF),
    ("SyntaxError",    ERR_KIND_SYNTAX),
    ("EvalError",      ERR_KIND_EVAL),
    ("URIError",       ERR_KIND_URI),
)

ERROR_SUBCLASSES_V2 = (
    "TypeError",
    "RangeError",
    "ReferenceError",
    "SyntaxError",
    "EvalError",
    "URIError",
)

# RegExp boolean flag getter table: (property_name, STR_REGEX_FLAGS bitmask)
_REGEX_BOOL_PROPS = (
    ("global",     2),   # REGEX_FLAG_G
    ("ignoreCase", 1),   # REGEX_FLAG_I
    ("multiline",  4),   # REGEX_FLAG_M
    ("dotAll",     8),   # REGEX_FLAG_S
    ("unicode",    16),  # REGEX_FLAG_U
    ("sticky",     32),  # REGEX_FLAG_Y
)


# ============================================================================
# Internal Helpers
# ============================================================================

def _intern_ascii_perm(
    f: WasmFunc,
    name: str,
    dst_sym: int,
    tmp_before: int,
    tmp_sid: int,
    scratch: int = TOPRIM_SCRATCH,
) -> None:
    """Intern an ASCII identifier permanently without leaking duplicate strings.

    Probes `FN_INTERN_IDENT(scratch, len)` first. If the identifier was NOT
    already interned (`ST_SYM_COUNT != tmp_before`), immediately copies the
    bytes into the permanent `STR_DATA_BASE` arena via `FN_STR_ALLOC` and
    repoints `SYM_OFF_BASE[dst_sym]` to `STR_DATA_BASE + STR_OFF_BASE[tmp_sid]`
    so `SYM_OFF_BASE` NEVER aliases transient scratch memory.
    """
    raw = name.encode("ascii")
    n = len(raw)
    f.i32_const(ST_SYM_COUNT).i32_load().local_set(tmp_before)
    for idx, ch in enumerate(raw):
        f.i32_const(scratch + idx).i32_const(ch).i32_store8()
    f.i32_const(scratch).i32_const(n).call(FN_INTERN_IDENT).local_set(dst_sym)
    f.i32_const(ST_SYM_COUNT).i32_load().local_get(tmp_before).i32_ne().if_()
    f.i32_const(scratch).i32_const(n).call(FN_STR_ALLOC).local_set(tmp_sid)
    f.i32_const(SYM_OFF_BASE).local_get(dst_sym).i32_const(2).i32_shl().i32_add()
    f.i32_const(STR_OFF_BASE).local_get(tmp_sid).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(STR_DATA_BASE).i32_add()
    f.i32_store()
    f.end()


def _match_mem_ascii(f: WasmFunc, off_local: int, len_local: int, text: str) -> None:
    """Push i32 `1` iff `mem[off_local : off_local + len_local] == text` (ASCII)."""
    raw = text.encode("ascii")
    f.local_get(len_local).i32_const(len(raw)).i32_eq()
    for idx, ch in enumerate(raw):
        f.local_get(off_local)
        if idx:
            f.i32_const(idx).i32_add()
        f.i32_load8_u().i32_const(ch).i32_eq().i32_and()


def _emit_u16_placeholder_local(f: WasmFunc, save_local: int, emit_u8_const) -> None:
    f.i32_const(ST_BC_LEN).i32_const(BC_BASE).i32_const(0).call(FN_LEAF_EMIT_U8).local_set(save_local)
    emit_u8_const(0)


def _patch_u16_local(f: WasmFunc, patch_local: int) -> None:
    f.local_get(patch_local).i32_const(BC_BASE).i32_const(ST_BC_LEN).i32_load().call(FN_LEAF_PATCH_U16).drop()


def _emit_alloc_regexp_proto(f: WasmFunc, tmp_proto: int) -> None:
    """Ensure `ST_REGEXP_PROTO >= 0`, lazily allocating it via `FN_ALLOC_OBJ_GC(-1)`."""
    f.i32_const(ST_REGEXP_PROTO).i32_load().local_tee(tmp_proto)
    f.i32_const(0).i32_lt_s().if_()
    f.i32_const(-1).call(FN_ALLOC_OBJ_GC).local_set(tmp_proto)
    f.local_get(tmp_proto).i32_const(512).i32_lt_u().if_()
    f.i32_const(OBJ_RE_STR_BASE).local_get(tmp_proto).i32_const(1).i32_shl().i32_add()
    f.i32_const(0xFFFF).i32_store16()
    f.end()
    f.i32_const(ST_REGEXP_PROTO).local_get(tmp_proto).i32_store()
    f.end()


def _emit_parse_error_args_and_new(
    f: WasmFunc,
    TK: int,
    kind_local: int,
    emit_u8,
    emit_u8_const,
    peek_tk,
    advance,
) -> None:
    """Parse `( [msg [, extra_args...]] )` and emit `OP_NEW_ERROR <kind_local>`.

    Assumes `TK == TK_LPAREN` (not yet consumed). Evaluates any extra arguments
    (e.g. `URIError("message", "fileName", "1")`) and discards them with `OP_POP`,
    keeping arg 0 (or `OP_PUSH_UNDEF` if 0 args) on top of the VM stack.
    """
    advance()  # consume '('
    peek_tk()
    f.local_get(TK).i32_const(TK_RPAREN).i32_eq().if_()
    advance()  # consume ')'
    emit_u8_const(OP_PUSH_UNDEF)
    f.else_()
    # Arg 0: message (stays on stack)
    f.i32_const(1).call(FN_PARSE_EXPR).if_().i32_const(-2).ret().end()
    # Optional extra args (evaluated for side effects, then popped)
    f.block().loop()
    peek_tk()
    f.local_get(TK).i32_const(TK_COMMA).i32_ne().br_if(1)
    advance()  # consume ','
    peek_tk()
    f.local_get(TK).i32_const(TK_RPAREN).i32_eq().br_if(1)  # trailing comma
    f.i32_const(1).call(FN_PARSE_EXPR).if_().i32_const(-2).ret().end()
    emit_u8_const(OP_POP)
    f.br(0)
    f.end().end()
    peek_tk()
    f.local_get(TK).i32_const(TK_RPAREN).i32_ne().if_().i32_const(-2).ret().end()
    advance()  # consume ')'
    f.end()
    emit_u8_const(OP_NEW_ERROR)
    emit_u8(lambda: f.local_get(kind_local))


def _emit_parse_regexp_args_and_new(
    f: WasmFunc,
    TK: int,
    emit_u8_const,
    peek_tk,
    advance,
) -> None:
    """Parse `( [pat [, flags [, extra...]]] )` and emit `OP_NEW_REGEX 0xFFFF` or `0xFFFE`.

    Assumes `TK == TK_LPAREN` (not yet consumed).
    """
    advance()  # consume '('
    peek_tk()
    f.local_get(TK).i32_const(TK_RPAREN).i32_eq().if_()
    advance()  # consume ')'
    emit_u8_const(OP_PUSH_UNDEF)
    emit_u8_const(OP_NEW_REGEX)
    emit_u8_const(OP_NEW_REGEX_DYN1 & 0xFF)
    emit_u8_const((OP_NEW_REGEX_DYN1 >> 8) & 0xFF)
    f.else_()
    # Arg 0: pattern
    f.i32_const(1).call(FN_PARSE_EXPR).if_().i32_const(-2).ret().end()
    peek_tk()
    f.local_get(TK).i32_const(TK_COMMA).i32_eq().if_()
    advance()  # consume ','
    peek_tk()
    f.local_get(TK).i32_const(TK_RPAREN).i32_eq().if_()
    # Trailing comma after 1st arg: RegExp("a",)
    advance()
    emit_u8_const(OP_NEW_REGEX)
    emit_u8_const(OP_NEW_REGEX_DYN1 & 0xFF)
    emit_u8_const((OP_NEW_REGEX_DYN1 >> 8) & 0xFF)
    f.else_()
    # Arg 1: flags
    f.i32_const(1).call(FN_PARSE_EXPR).if_().i32_const(-2).ret().end()
    # Discard any 3rd+ comma-separated args
    f.block().loop()
    peek_tk()
    f.local_get(TK).i32_const(TK_COMMA).i32_ne().br_if(1)
    advance()
    peek_tk()
    f.local_get(TK).i32_const(TK_RPAREN).i32_eq().br_if(1)
    f.i32_const(1).call(FN_PARSE_EXPR).if_().i32_const(-2).ret().end()
    emit_u8_const(OP_POP)
    f.br(0)
    f.end().end()
    peek_tk()
    f.local_get(TK).i32_const(TK_RPAREN).i32_ne().if_().i32_const(-2).ret().end()
    advance()  # consume ')'
    emit_u8_const(OP_NEW_REGEX)
    emit_u8_const(OP_NEW_REGEX_DYN2 & 0xFF)
    emit_u8_const((OP_NEW_REGEX_DYN2 >> 8) & 0xFF)
    f.end()
    f.else_()
    f.local_get(TK).i32_const(TK_RPAREN).i32_ne().if_().i32_const(-2).ret().end()
    advance()  # consume ')'
    emit_u8_const(OP_NEW_REGEX)
    emit_u8_const(OP_NEW_REGEX_DYN1 & 0xFF)
    emit_u8_const((OP_NEW_REGEX_DYN1 >> 8) & 0xFF)
    f.end()
    f.end()


# ============================================================================
# 1. `build_stdlib_new_regex_obj()` (`FN_NEW_REGEX_OBJ = 238`)
# ============================================================================

def build_stdlib_new_regex_obj() -> WasmFunc:
    """stdlib_new_regex_obj(str_id: i32) -> i32 (obj_id).

    Allocates a fresh boxed RegExp `TAG_OBJ` for every evaluation:
      - Lazily initializes `ST_REGEXP_PROTO` via `FN_ALLOC_OBJ_GC(-1)` if `< 0`.
      - Allocates a distinct `obj = FN_ALLOC_OBJ_GC(ST_REGEXP_PROTO)` so
        `/(?:)/ !== /(?:)/` and `OBJ_PROTO_BASE[obj] == ST_REGEXP_PROTO`.
      - Records `u16[OBJ_RE_STR_BASE + (obj << 1)] = str_id`.
      - Populates own property slot 0 `"lastIndex"` = `(TAG_NUM, 0.0)` with
        `OBJ_PFLAGS_BASE[obj << 4] = 6` (`{writable: true, enumerable: false,
        configurable: false}`) and `OBJ_LEN_BASE[obj] = 1`.
    """
    # params: 0=STR_ID
    # locals: 1=PROTO, 2=OBJ, 3=BASE, 4=SYM, 5=BEFORE, 6=SID
    f = WasmFunc([I32], [I32], [(6, I32)])
    STR_ID, PROTO, OBJ, BASE, SYM, BEFORE, SID = range(7)

    # 1. Lazily allocate RegExp.prototype
    _emit_alloc_regexp_proto(f, PROTO)

    # 2. Allocate fresh boxed RegExp instance inheriting from ST_REGEXP_PROTO
    f.local_get(PROTO).call(FN_ALLOC_OBJ_GC).local_set(OBJ)

    # 3. Record pattern str_id in OBJ_RE_STR_BASE[obj]
    f.local_get(OBJ).i32_const(512).i32_lt_u().if_()
    f.i32_const(OBJ_RE_STR_BASE).local_get(OBJ).i32_const(1).i32_shl().i32_add()
    f.local_get(STR_ID).i32_store16()
    f.end()

    # 4. Permanently intern "lastIndex" (zero string allocation once interned)
    _intern_ascii_perm(f, "lastIndex", SYM, BEFORE, SID)

    # 5. Populate slot 0: "lastIndex" = (TAG_NUM, 0.0), pflags = 6 (W=true, E=false, C=false)
    f.local_get(OBJ).i32_const(4).i32_shl().local_set(BASE)
    f.i32_const(OBJ_PKEY_BASE).local_get(BASE).i32_add().local_get(SYM).i32_store8()
    f.i32_const(OBJ_PTAG_BASE).local_get(BASE).i32_add().i32_const(TAG_NUM).i32_store8()
    f.i32_const(OBJ_PVAL_BASE).local_get(BASE).i32_const(3).i32_shl().i32_add().f64_const(0.0).f64_store()
    f.i32_const(OBJ_PFLAGS_BASE).local_get(BASE).i32_add().i32_const(REGEXP_LASTINDEX_PFLAGS).i32_store8()
    f.i32_const(OBJ_LEN_BASE).local_get(OBJ).i32_const(2).i32_shl().i32_add().i32_const(1).i32_store()

    f.local_get(OBJ)
    return f


# ============================================================================
# 2. `emit_vm_op_new_regex(f, L, read_u16, push_val, num_ops)` (Opcode 234)
# ============================================================================

def emit_vm_op_new_regex(
    f: WasmFunc,
    L: dict,
    read_u16,
    push_val,
    num_ops: int,
) -> None:
    """VM handler for opcode 234 `OP_NEW_REGEX <u16 str_id>`.

    Supports three modes via the u16 operand (`IDX`):
      - `IDX < 0xFFFE`: static regex literal `str_id` -> calls `FN_NEW_REGEX_OBJ(IDX)`,
        pushes `(TAG_OBJ, f64(K))`, branches to `$dispatch`.
      - `IDX == 0xFFFF` (`OP_NEW_REGEX_DYN1`): pops 1 runtime `pat` argument
        (supports boxed RegExp, `TAG_STR`, `TAG_UNDEF` -> `""`, or `ToString`),
        calls `FN_NEW_REGEX_OBJ(str_id)`, pushes `(TAG_OBJ, f64(K))`.
      - `IDX == 0xFFFE` (`OP_NEW_REGEX_DYN2`): pops `flags` then `pat`, copies
        pattern into a fresh `str_id` when flags are provided, parses flags via
        `FN_STDLIB_REGEX_PARSE_FLAGS` + `FN_STDLIB_REGEX_SET_FLAGS`, calls
        `FN_NEW_REGEX_OBJ(str_id)`, pushes `(TAG_OBJ, f64(K))`.
    """
    SP = L["SP"]
    IDX = L["IDX"]
    TA = L["TA"]
    TB = L["TB"]
    VA = L["VA"]
    VB = L["VB"]
    ARGC = L["ARGC"]
    K = L["K"]
    RESI = L["RESI"]

    f.end()
    read_u16()  # IDX = str_id (or sentinel 0xFFFF / 0xFFFE)

    # Fast path: static regex literal (0 <= IDX < 0xFFFE)
    f.local_get(IDX).i32_const(OP_NEW_REGEX_DYN2).i32_lt_u().if_()
    f.local_get(IDX).call(FN_NEW_REGEX_OBJ).local_set(K)
    push_val(lambda: f.i32_const(TAG_OBJ), lambda: f.local_get(K).f64_convert_i32_s())

    f.else_()
    # Runtime boxing for `new RegExp(pat[, flags])` / `RegExp(pat[, flags])`
    f.local_get(IDX).i32_const(OP_NEW_REGEX_DYN2).i32_eq().if_()
    # Pop flags into (TB, VB)
    f.local_get(SP).i32_const(1).i32_sub().local_tee(SP)
    f.i32_const(TAG_STACK_BASE).i32_add().i32_load8_u().local_set(TB)
    f.i32_const(VAL_STACK_BASE).local_get(SP).i32_const(3).i32_shl().i32_add().f64_load().local_set(VB)
    f.else_()
    f.i32_const(TAG_UNDEF).local_set(TB)
    f.f64_const(0.0).local_set(VB)
    f.end()

    # Pop pat into (TA, VA)
    f.local_get(SP).i32_const(1).i32_sub().local_tee(SP)
    f.i32_const(TAG_STACK_BASE).i32_add().i32_load8_u().local_set(TA)
    f.i32_const(VAL_STACK_BASE).local_get(SP).i32_const(3).i32_shl().i32_add().f64_load().local_set(VA)

    # Resolve pattern str_id into ARGC (unboxing if pat is already a boxed RegExp)
    f.local_get(TA).i32_const(TAG_OBJ).i32_eq().if_(I32)
    f.local_get(VA).i32_trunc_f64_s().local_tee(ARGC).i32_const(512).i32_lt_u().if_(I32)
    f.i32_const(OBJ_RE_STR_BASE).local_get(ARGC).i32_const(1).i32_shl().i32_add()
    f.i32_load16_u().local_tee(K).i32_const(0xFFFF).i32_ne()
    f.else_()
    f.i32_const(0)
    f.end()
    f.else_()
    f.i32_const(0)
    f.end().if_()
    f.local_get(K).local_set(ARGC)
    f.else_()
    f.local_get(TA).i32_const(TAG_STR).i32_eq().if_()
    f.local_get(VA).i32_trunc_f64_s().local_set(ARGC)
    f.else_()
    f.local_get(TA).i32_const(TAG_UNDEF).i32_eq().if_()
    f.i32_const(TOPRIM_SCRATCH).i32_const(0).call(FN_STR_ALLOC).local_set(ARGC)
    f.else_()
    f.local_get(TA).local_get(VA).call(FN_LEAF_TO_STRING).local_set(ARGC)
    f.end().end().end()

    # If explicit flags argument was provided (TB != TAG_UNDEF): copy pattern & apply flags
    f.local_get(TB).i32_const(TAG_UNDEF).i32_ne().if_()
    f.i32_const(STR_OFF_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(STR_DATA_BASE).i32_add()
    f.i32_const(STR_LEN_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load()
    f.call(FN_STR_ALLOC).local_set(ARGC)

    f.local_get(TB).i32_const(TAG_STR).i32_eq().if_(I32)
    f.local_get(VB).i32_trunc_f64_s()
    f.else_()
    f.local_get(TB).local_get(VB).call(FN_LEAF_TO_STRING)
    f.end().local_set(K)

    f.i32_const(STR_OFF_BASE).local_get(K).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(STR_DATA_BASE).i32_add().local_set(RESI)
    f.local_get(ARGC)
    f.local_get(RESI)
    f.local_get(RESI).i32_const(STR_LEN_BASE).local_get(K).i32_const(2).i32_shl().i32_add().i32_load().i32_add()
    f.call(FN_STDLIB_REGEX_PARSE_FLAGS)
    f.call(FN_STDLIB_REGEX_SET_FLAGS).drop()
    f.end()

    f.local_get(ARGC).call(FN_NEW_REGEX_OBJ).local_set(K)
    push_val(lambda: f.i32_const(TAG_OBJ), lambda: f.local_get(K).f64_convert_i32_s())
    f.end()

    f.br(num_ops - OP_NEW_REGEX)


# ============================================================================
# 3. `emit_vm_regex_unbox` / `emit_vm_regex_unbox_val` / `emit_vm_is_regex_val`
# ============================================================================

def emit_vm_regex_unbox(
    f: WasmFunc,
    L: dict,
    slot_local: int,
    out_local: int,
) -> None:
    """Load `str_id` from VM stack slot `slot_local` into `out_local`, unboxing boxed RegExp.

    Works seamlessly for both boxed RegExp `TAG_OBJ` (`OBJ_RE_STR_BASE[obj] != 0xFFFF`)
    and plain `TAG_STR` patterns. Clobbers ONLY `out_local` (even when `slot_local == out_local`).
    """
    f.i32_const(TAG_STACK_BASE).local_get(slot_local).i32_add().i32_load8_u()
    f.i32_const(TAG_OBJ).i32_eq()
    f.i32_const(VAL_STACK_BASE).local_get(slot_local).i32_const(3).i32_shl().i32_add()
    f.f64_load().i32_trunc_f64_s().local_set(out_local)
    f.if_()
    f.local_get(out_local).i32_const(512).i32_lt_u().if_()
    f.i32_const(OBJ_RE_STR_BASE).local_get(out_local).i32_const(1).i32_shl().i32_add()
    f.i32_load16_u().i32_const(0xFFFF).i32_ne().if_()
    f.i32_const(OBJ_RE_STR_BASE).local_get(out_local).i32_const(1).i32_shl().i32_add()
    f.i32_load16_u().local_set(out_local)
    f.end().end().end()


def emit_vm_regex_unbox_val(
    f: WasmFunc,
    L: dict,
    tag_local: int,
    val_f64_local: int,
    out_local: int,
) -> None:
    """Load `str_id` from popped `(tag_local, val_f64_local)` into `out_local`, unboxing boxed RegExp.

    Works seamlessly for both boxed RegExp `TAG_OBJ` (`OBJ_RE_STR_BASE[obj] != 0xFFFF`)
    and plain `TAG_STR` patterns. Clobbers ONLY `out_local` (even when `tag_local == out_local`).
    """
    f.local_get(tag_local).i32_const(TAG_OBJ).i32_eq()
    f.local_get(val_f64_local).i32_trunc_f64_s().local_set(out_local)
    f.if_()
    f.local_get(out_local).i32_const(512).i32_lt_u().if_()
    f.i32_const(OBJ_RE_STR_BASE).local_get(out_local).i32_const(1).i32_shl().i32_add()
    f.i32_load16_u().i32_const(0xFFFF).i32_ne().if_()
    f.i32_const(OBJ_RE_STR_BASE).local_get(out_local).i32_const(1).i32_shl().i32_add()
    f.i32_load16_u().local_set(out_local)
    f.end().end().end()


def emit_vm_is_regex_val(
    f: WasmFunc,
    L: dict,
    tag_local: int,
    val_f64_local: int,
    str_id_local: int,
) -> None:
    """Push i32 `1` if `(tag_local, val_f64_local)` is a boxed RegExp OR has regex flags.

    Use in `OP_STR_SPLIT` (90) and `OP_STR_REPLACE` (101) after `emit_vm_regex_unbox_val`
    so flagless boxed RegExps (e.g. `/[0-9]/`) dispatch to `FN_STDLIB_STR_SPLIT_RE` /
    `FN_STDLIB_STR_REPLACE_RE` just like flagged ones (`/foo/g`).
    Clobbers NO locals.
    """
    f.local_get(tag_local).i32_const(TAG_OBJ).i32_eq().if_(I32)
    f.local_get(val_f64_local).i32_trunc_f64_s().i32_const(512).i32_lt_u().if_(I32)
    f.i32_const(OBJ_RE_STR_BASE)
    f.local_get(val_f64_local).i32_trunc_f64_s().i32_const(1).i32_shl().i32_add()
    f.i32_load16_u().i32_const(0xFFFF).i32_ne()
    f.else_()
    f.i32_const(0)
    f.end()
    f.else_()
    f.local_get(str_id_local).call(FN_STDLIB_REGEX_SPLIT_FLAGS).i32_const(0).i32_ne()
    f.end()


# ============================================================================
# 4. `emit_vm_regex_get_prop(f, L, br_dispatch)` (Hook for `OP_GET_PROP` op 36)
# ============================================================================

def emit_vm_regex_get_prop(f: WasmFunc, L: dict, br_dispatch) -> None:
    """Hook for `OP_GET_PROP` (op 36) supporting RegExp getters on boxed `TAG_OBJ`.

    Expects on entry (matches `OP_GET_PROP` in `vm.py`):
      - `IDX`:  property `sym_id`
      - `RESI`: `SP - 1` (receiver slot, overwritten with result)
      - `TA`:   receiver tag (`TAG_STACK_BASE[RESI]`)
      - `ARGC`: receiver `obj_id` (`i32(VAL_STACK_BASE[RESI])`)

    Handles `.source`, `.flags`, `.global`, `.ignoreCase`, `.multiline`,
    `.dotAll`, `.unicode`, `.sticky` using exact property name matching.
    Falls through cleanly (preserving `IDX`, `RESI`, `TA`, `ARGC`) for any
    other property (e.g. `.lastIndex`, which reads own slot 0 = `0` via
    normal `TAG_OBJ` lookup) and for all non-RegExp objects.

    Nesting depth at `br_dispatch()`:
      **+2** relative to the call site (outer `if_` is-boxed-RegExp + inner `if_` matched-getter):
        - If placed at top level of `OP_GET_PROP` (right after `emit_vm_fn_get_prop`):
            `emit_vm_regex_get_prop(f, L, lambda: f.br(NUM_OPS - 36 + 2))`
        - If placed inside `if (TA == TAG_OBJ)` (depth +1):
            `emit_vm_regex_get_prop(f, L, lambda: f.br(NUM_OPS - 36 + 3))`
    """
    IDX = L["IDX"]
    RESI = L["RESI"]
    TA = L["TA"]
    TB = L["TB"]
    ARGC = L["ARGC"]
    K = L["K"]
    PSYM = L["PSYM"]

    # Single outer guard (depth +1): TA == TAG_OBJ && ARGC <u 512 && (TB = OBJ_RE_STR_BASE[ARGC]) != 0xFFFF
    f.local_get(TA).i32_const(TAG_OBJ).i32_eq()
    f.local_get(ARGC).i32_const(512).i32_lt_u().i32_and().if_(I32)
    f.i32_const(OBJ_RE_STR_BASE).local_get(ARGC).i32_const(1).i32_shl().i32_add()
    f.i32_load16_u().local_tee(TB).i32_const(0xFFFF).i32_ne()
    f.else_()
    f.i32_const(0)
    f.end()
    f.if_()  # depth +1: TB = pattern str_id

    # Load property name bytes: K = len, PSYM = off (preserves IDX, RESI, TA, ARGC)
    f.i32_const(SYM_LEN_BASE).local_get(IDX).i32_const(2).i32_shl().i32_add().i32_load().local_set(K)
    f.i32_const(SYM_OFF_BASE).local_get(IDX).i32_const(2).i32_shl().i32_add().i32_load().local_set(PSYM)

    # .source -> (TAG_STR, str_id) [depth +2]
    _match_mem_ascii(f, PSYM, K, "source")
    f.if_()
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_STR).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add()
    f.local_get(TB).f64_convert_i32_s().f64_store()
    br_dispatch()
    f.end()

    # .flags -> (TAG_STR, FN_STDLIB_REGEX_FLAGS_STR(str_id)) [depth +2]
    _match_mem_ascii(f, PSYM, K, "flags")
    f.if_()
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_STR).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add()
    f.local_get(TB).call(FN_STDLIB_REGEX_FLAGS_STR).f64_convert_i32_s().f64_store()
    br_dispatch()
    f.end()

    # Boolean flag getters: global(2), ignoreCase(1), multiline(4), dotAll(8), unicode(16), sticky(32)
    # Accumulate mask onto Wasm stack so ARGC/IDX/RESI/TA remain untouched on fallthrough
    f.i32_const(0)
    for prop_name, fl_mask in _REGEX_BOOL_PROPS:
        _match_mem_ascii(f, PSYM, K, prop_name)
        f.i32_const(fl_mask).i32_mul().i32_or()
    f.local_tee(PSYM)
    f.if_()  # depth +2
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_BOOL).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add()
    f.local_get(TB).call(FN_STDLIB_REGEX_SPLIT_FLAGS).local_get(PSYM).i32_and()
    f.i32_const(0).i32_ne().f64_convert_i32_s().f64_store()
    br_dispatch()
    f.end()

    f.end()  # end outer if_ (boxed RegExp)


# ============================================================================
# 5. `emit_vm_to_str_regex_err(f, L, br_dispatch)` (Hook for `OP_TO_STR` op 71)
# ============================================================================

def emit_vm_to_str_regex_err(f: WasmFunc, L: dict, br_dispatch) -> None:
    """Hook for `OP_TO_STR` (op 71) on `TAG_OBJ`, called BEFORE `emit_vm_to_str_obj`.

    Expects on entry:
      - `RESI = SP - 1`
      - `TA = TAG_STACK_BASE[RESI]`
      - `VA = VAL_STACK_BASE[RESI]`

    Branches:
      - **Branch A (Boxed RegExp):** if `OBJ_RE_STR_BASE[obj] != 0xFFFF`, formats
        `"/" + source + "/" + flags` (using `"(?:)"` if `source` is empty), stores
        `(TAG_STR, res)` at `RESI`, and calls `br_dispatch()`.
      - **Branch B (Error object):** if `FN_STDLIB_IS_ERROR(TA, obj) != 0`, reads
        `"name"` and `"message"` (with fallback to slots 0 and 1 created by
        `FN_STDLIB_NEW_ERROR`), formats `name + ": " + message` (or `name` if
        `message` is empty, or `message` if `name` is empty), stores `(TAG_STR, res)`
        at `RESI`, and calls `br_dispatch()`.

    Falls through cleanly (preserving `RESI`, `TA`, `VA`, `SP`) for all other values.

    Nesting depth at `br_dispatch()`:
      **+2** relative to the call site (outer `if (TA == TAG_OBJ)` + inner Branch A/B `if_`):
        In `OP_TO_STR` (op 71) right before `emit_vm_to_str_obj`:
          `emit_vm_to_str_regex_err(f, L, lambda: f.br(NUM_OPS - 71 + 2))`
    """
    RESI = L["RESI"]
    TA = L["TA"]
    TB = L["TB"]
    VA = L["VA"]
    ARGC = L["ARGC"]
    K = L["K"]
    IDX = L["IDX"]
    PSYM = L["PSYM"]

    # Outer if_ (depth +1): TA == TAG_OBJ
    f.local_get(TA).i32_const(TAG_OBJ).i32_eq().if_()
    f.local_get(VA).i32_trunc_f64_s().local_set(ARGC)

    # Branch A (depth +2): Boxed RegExp -> "/" + source + "/" + flags
    f.local_get(ARGC).i32_const(512).i32_lt_u().if_(I32)
    f.i32_const(OBJ_RE_STR_BASE).local_get(ARGC).i32_const(1).i32_shl().i32_add()
    f.i32_load16_u().local_tee(K).i32_const(0xFFFF).i32_ne()
    f.else_()
    f.i32_const(0)
    f.end()
    f.if_()
    # Allocate "/" into TB
    f.i32_const(TOPRIM_SCRATCH).i32_const(47).i32_store8()  # '/'
    f.i32_const(TOPRIM_SCRATCH).i32_const(1).call(FN_STR_ALLOC).local_set(TB)
    # Allocate canonical flags string into IDX
    f.local_get(K).call(FN_STDLIB_REGEX_FLAGS_STR).local_set(IDX)
    # If empty pattern (e.g. new RegExp("")), use "(?:)" per ECMA-262
    f.i32_const(STR_LEN_BASE).local_get(K).i32_const(2).i32_shl().i32_add().i32_load().i32_eqz().if_()
    for off_c, ch_c in enumerate(b"(?:)"):
        f.i32_const(TOPRIM_SCRATCH + off_c).i32_const(ch_c).i32_store8()
    f.i32_const(TOPRIM_SCRATCH).i32_const(4).call(FN_STR_ALLOC).local_set(K)
    f.end()
    # res = "/" + source + "/" + flags
    f.local_get(TB).local_get(K).call(FN_STR_CONCAT)
    f.local_get(TB).call(FN_STR_CONCAT)
    f.local_get(IDX).call(FN_STR_CONCAT).local_set(PSYM)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_STR).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add()
    f.local_get(PSYM).f64_convert_i32_s().f64_store()
    br_dispatch()
    f.end()

    # Branch B (depth +2): Error object -> name + ": " + message (or name / message)
    f.local_get(TA).local_get(ARGC).call(FN_STDLIB_IS_ERROR).if_()
    # Look up "name" via proto lookup (fallback to slot 0 = ARGC << 4)
    _intern_ascii_perm(f, "name", K, TB, IDX)
    f.local_get(ARGC).local_get(K).call(FN_LEAF_PROTO_LOOKUP).local_tee(PSYM)
    f.i32_const(0).i32_lt_s().if_()
    f.local_get(ARGC).i32_const(4).i32_shl().local_set(PSYM)
    f.end()
    f.i32_const(OBJ_PTAG_BASE).local_get(PSYM).i32_add().i32_load8_u()
    f.i32_const(OBJ_PVAL_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add().f64_load()
    f.call(FN_LEAF_TO_STRING).local_set(TB)  # TB = name_sid

    # Look up "message" via proto lookup (fallback to slot 1 = (ARGC << 4) + 1)
    _intern_ascii_perm(f, "message", K, IDX, PSYM)
    f.local_get(ARGC).local_get(K).call(FN_LEAF_PROTO_LOOKUP).local_tee(PSYM)
    f.i32_const(0).i32_lt_s().if_()
    f.local_get(ARGC).i32_const(4).i32_shl().i32_const(1).i32_add().local_set(PSYM)
    f.end()
    f.i32_const(OBJ_PTAG_BASE).local_get(PSYM).i32_add().i32_load8_u()
    f.i32_const(OBJ_PVAL_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add().f64_load()
    f.call(FN_LEAF_TO_STRING).local_set(IDX)  # IDX = msg_sid

    # Format per ECMA-262 Error.prototype.toString:
    #   name == "" -> message; message == "" -> name; else name + ": " + message
    f.i32_const(STR_LEN_BASE).local_get(TB).i32_const(2).i32_shl().i32_add().i32_load().i32_eqz().if_()
    f.local_get(IDX).local_set(PSYM)
    f.else_()
    f.i32_const(STR_LEN_BASE).local_get(IDX).i32_const(2).i32_shl().i32_add().i32_load().i32_eqz().if_()
    f.local_get(TB).local_set(PSYM)
    f.else_()
    f.i32_const(TOPRIM_SCRATCH).i32_const(58).i32_store8()      # ':'
    f.i32_const(TOPRIM_SCRATCH + 1).i32_const(32).i32_store8()  # ' '
    f.i32_const(TOPRIM_SCRATCH).i32_const(2).call(FN_STR_ALLOC).local_set(K)
    f.local_get(TB).local_get(K).call(FN_STR_CONCAT)
    f.local_get(IDX).call(FN_STR_CONCAT).local_set(PSYM)
    f.end().end()

    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_STR).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add()
    f.local_get(PSYM).f64_convert_i32_s().f64_store()
    br_dispatch()
    f.end()

    f.end()  # end outer if_ (TA == TAG_OBJ)


# ============================================================================
# 6. `emit_expr_builtin_ctors(f, C, emit_u8, emit_u8_const, peek_tk, advance)`
# ============================================================================

def emit_expr_builtin_ctors(
    f: WasmFunc,
    C: dict,
    emit_u8,
    emit_u8_const,
    peek_tk,
    advance,
) -> None:
    """Compiler helper for `TK_IDENT` handling native `RegExp` & `Error` constructors.

    Placement in `scripts/engine/compiler_expr.py`:
      Inside `build_parse_expr()`'s `if (TK == TK_IDENT || TK == TK_LET)` block,
      right after `arguments` (and BEFORE postfix `++`/`--`, compound assignment,
      `=` assignment, and `emit_var_op`).
      (Also remove the legacy `len==6 && 'R' -> OP_TO_STR` line in the `TK_LPAREN`
      builtin block so `RegExp(pat[, flags])` routes here cleanly.)

    Handles (when NOT shadowed by a local/upval/lexical block binding/NFE and NOT
    followed by an assignment or `++`/`--` operator):
      - **Case 1 (followed by `(`):**
        * `Error`/`TypeError`/`RangeError`/`ReferenceError`/`SyntaxError`/`URIError`/`EvalError(msg, ...)`:
          evaluates arg 0 (or `undefined` if 0 args) + pops any extra args -> `OP_NEW_ERROR <kind>`.
        * `RegExp([pat[, flags]])`: emits `OP_NEW_REGEX 0xFFFF` / `0xFFFE` (real boxed RegExp `TAG_OBJ`).
      - **Case 2 (bare identifier NOT followed by `(`):**
        * `RegExp`: lazily allocates `ST_REGEXP_PROTO` & stub `fn_id` in `ST_REGEXP_CTOR` with
          `FN_PROTO_BASE[fn_id] = ST_REGEXP_PROTO` and own `"prototype"` property in `FN_P*`,
          then emits `OP_PUSH_FN <fn_id>`. Supports `re instanceof RegExp`, `RegExp.prototype`,
          `typeof RegExp === "function"`, and dynamic `let R = RegExp; R("a", "i")`.
        * `Error`..`EvalError`: lazily allocates callable stub `fn_id` in `ST_ERR_CTOR_BASE[kind]`
          whose body runs `OP_LOAD_LOC 0; OP_NEW_ERROR <kind>; OP_RET`, then emits `OP_PUSH_FN <fn_id>`.
          Supports `assert.throws(TypeError, fn)`, `typeof SyntaxError === "function"`, and
          dynamic `let E = RangeError; E("msg")`.

    On match, exits `TK_IDENT` + primary-expression `f.block()` via `f.br(3)`.
    On non-match, preserves `SYM`, `TK`, `CUR`, `MINP` untouched.
    """
    TK = C["TK"]
    OP = C["OP"]
    P1 = C["P1"]
    P2 = C["P2"]
    BC = C["BC"]
    CIDX = C["CIDX"]
    SYM = C["SYM"]

    # Inspect identifier bytes: BC = off, OP = len
    f.i32_const(SYM_OFF_BASE).local_get(SYM).i32_const(2).i32_shl().i32_add().i32_load().local_set(BC)
    f.i32_const(SYM_LEN_BASE).local_get(SYM).i32_const(2).i32_shl().i32_add().i32_load().local_set(OP)

    # P2 = -1 (unmatched), 0..6 (Error kind), 7 (RegExp)
    f.i32_const(-1).local_set(P2)
    for ctor_name, ctor_kind in ERROR_CTORS:
        _match_mem_ascii(f, BC, OP, ctor_name)
        f.if_().i32_const(ctor_kind).local_set(P2).end()
    _match_mem_ascii(f, BC, OP, "RegExp")
    f.if_().i32_const(7).local_set(P2).end()

    # Outer if_ (depth +1 inside TK_IDENT, depth +2 inside primary f.block())
    f.local_get(P2).i32_const(0).i32_ge_s().if_()

    # Guard: NOT shadowed by local / upval / lexical block binding / NFE, and NOT LHS of assign/update
    f.local_get(SYM).call(FN_LEAF_FIND_LOCAL).i32_const(0).i32_lt_s()
    f.local_get(SYM).call(FN_LEAF_FIND_UPVAL).i32_const(0).i32_lt_s().i32_and()
    f.local_get(SYM).call(FN_LEX_RESOLVE_SYM).local_get(SYM).i32_eq().i32_and()
    f.i32_const(ST_IN_FN).i32_load().local_get(SYM).i32_const(ST_NFE_SYM).i32_load().i32_eq().i32_and().i32_eqz().i32_and()
    for blocked_tk in (
        TK_ASSIGN, TK_PLUSEQ, TK_MINUSEQ, TK_STAREQ, TK_SLASHEQ, TK_MODEQ,
        TK_PLUSPLUS, TK_MINUSMINUS,
    ):
        f.local_get(TK).i32_const(blocked_tk).i32_ne().i32_and()

    # Inner if_ (depth +2 inside TK_IDENT, depth +3 inside primary f.block())
    f.if_()

    # Case 1: Direct call without `new`: Error(...) / RegExp(...)
    f.local_get(TK).i32_const(TK_LPAREN).i32_eq().if_()
    f.local_get(P2).i32_const(7).i32_eq().if_()
    _emit_parse_regexp_args_and_new(f, TK, emit_u8_const, peek_tk, advance)
    f.else_()
    _emit_parse_error_args_and_new(f, TK, P2, emit_u8, emit_u8_const, peek_tk, advance)
    f.end()

    # Case 2: Bare identifier value (e.g. `re instanceof RegExp`, `assert.throws(TypeError, fn)`)
    f.else_()
    f.local_get(P2).i32_const(7).i32_eq().if_()
    # --- Bare `RegExp` ---
    _emit_alloc_regexp_proto(f, BC)  # BC = ST_REGEXP_PROTO (>= 0)

    # Check if cached ST_REGEXP_CTOR is still live and bound to ST_REGEXP_PROTO
    f.i32_const(ST_REGEXP_CTOR).i32_load().local_tee(CIDX)
    f.i32_const(0).i32_ge_s()
    f.local_get(CIDX).i32_const(ST_FN_COUNT).i32_load().i32_lt_s().i32_and()
    f.if_(I32)
    f.local_get(CIDX).i32_const(64).i32_lt_u().if_(I32)
    f.i32_const(FN_PROTO_BASE).local_get(CIDX).i32_const(2).i32_shl().i32_add().i32_load()
    f.local_get(BC).i32_eq()
    f.else_()
    f.i32_const(1)
    f.end()
    f.else_()
    f.i32_const(0)
    f.end().i32_eqz().if_()
    # Allocate fresh stub fn_id for RegExp
    f.i32_const(ST_FN_COUNT).i32_load().local_set(CIDX)
    f.i32_const(ST_FN_COUNT).local_get(CIDX).i32_const(1).i32_add().i32_store()
    f.i32_const(FN_ARGC_BASE).local_get(CIDX).i32_add().i32_const(2).i32_store8()
    f.local_get(CIDX).i32_const(64).i32_lt_u().if_()
    f.i32_const(FN_IS_GEN_BASE).local_get(CIDX).i32_add().i32_const(0).i32_store8()
    f.i32_const(FN_REST_BASE).local_get(CIDX).i32_add().i32_const(0).i32_store8()
    f.i32_const(FN_PROTO_BASE).local_get(CIDX).i32_const(2).i32_shl().i32_add().local_get(BC).i32_store()
    f.end()
    # Set fn.name = "RegExp"
    f.i32_const(FN_NAME_STR_BASE).local_get(CIDX).i32_const(2).i32_shl().i32_add()
    f.i32_const(SYM_OFF_BASE).local_get(SYM).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(SYM_LEN_BASE).local_get(SYM).i32_const(2).i32_shl().i32_add().i32_load()
    f.call(FN_STR_ALLOC).i32_store()
    # Attach own property "prototype" = ST_REGEXP_PROTO on FN_P* so RegExp.prototype works
    _intern_ascii_perm(f, "prototype", P1, OP, BC)
    f.local_get(CIDX).i32_const(FN_PROP_MAX_FNS).i32_lt_u().if_()
    f.local_get(CIDX).i32_const(FN_PROP_SHIFT).i32_shl().local_set(BC)
    f.i32_const(FN_PKEY_BASE).local_get(BC).i32_add().local_get(P1).i32_store8()
    f.i32_const(FN_PTAG_BASE).local_get(BC).i32_add().i32_const(TAG_OBJ).i32_store8()
    f.i32_const(FN_PVAL_BASE).local_get(BC).i32_const(3).i32_shl().i32_add()
    f.i32_const(ST_REGEXP_PROTO).i32_load().f64_convert_i32_s().f64_store()
    f.i32_const(FN_PLEN_BASE).local_get(CIDX).i32_add().i32_const(1).i32_store8()
    f.end()
    # Emit callable stub body: (pat, flags) => OP_NEW_REGEX 0xFFFE
    emit_u8_const(OP_JMP)
    _emit_u16_placeholder_local(f, P1, emit_u8_const)
    f.local_get(CIDX).i32_const(ST_BC_LEN).i32_load().call(FN_LEAF_SET_FN_PC).drop()
    emit_u8_const(OP_LOAD_LOC)
    emit_u8_const(0)
    emit_u8_const(OP_LOAD_LOC)
    emit_u8_const(1)
    emit_u8_const(OP_NEW_REGEX)
    emit_u8_const(OP_NEW_REGEX_DYN2 & 0xFF)
    emit_u8_const((OP_NEW_REGEX_DYN2 >> 8) & 0xFF)
    emit_u8_const(OP_RET)
    _patch_u16_local(f, P1)
    # Persist in ST_REGEXP_CTOR when compiling at top-level (ST_EVAL_DEPTH == 0)
    f.i32_const(ST_EVAL_DEPTH).i32_load().i32_eqz().if_()
    f.i32_const(ST_REGEXP_CTOR).local_get(CIDX).i32_store()
    f.end()
    f.end()  # end lazy alloc RegExp ctor

    emit_u8_const(OP_PUSH_FN)
    emit_u8(lambda: f.local_get(CIDX))

    f.else_()
    # --- Bare Error / TypeError / RangeError / ReferenceError / SyntaxError / URIError / EvalError ---
    f.i32_const(ST_ERR_CTOR_BASE).local_get(P2).i32_const(2).i32_shl().i32_add().i32_load().local_tee(CIDX)
    f.i32_const(0).i32_ge_s()
    f.local_get(CIDX).i32_const(ST_FN_COUNT).i32_load().i32_lt_s().i32_and()
    f.i32_eqz().if_()
    # Allocate fresh stub fn_id for Error kind P2
    f.i32_const(ST_FN_COUNT).i32_load().local_set(CIDX)
    f.i32_const(ST_FN_COUNT).local_get(CIDX).i32_const(1).i32_add().i32_store()
    f.i32_const(FN_ARGC_BASE).local_get(CIDX).i32_add().i32_const(1).i32_store8()
    f.local_get(CIDX).i32_const(64).i32_lt_u().if_()
    f.i32_const(FN_IS_GEN_BASE).local_get(CIDX).i32_add().i32_const(0).i32_store8()
    f.i32_const(FN_REST_BASE).local_get(CIDX).i32_add().i32_const(0).i32_store8()
    f.end()
    # Set fn.name = "<ErrorName>"
    f.i32_const(FN_NAME_STR_BASE).local_get(CIDX).i32_const(2).i32_shl().i32_add()
    f.i32_const(SYM_OFF_BASE).local_get(SYM).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(SYM_LEN_BASE).local_get(SYM).i32_const(2).i32_shl().i32_add().i32_load()
    f.call(FN_STR_ALLOC).i32_store()
    # Emit callable stub body: (msg) => OP_NEW_ERROR <P2>
    emit_u8_const(OP_JMP)
    _emit_u16_placeholder_local(f, P1, emit_u8_const)
    f.local_get(CIDX).i32_const(ST_BC_LEN).i32_load().call(FN_LEAF_SET_FN_PC).drop()
    emit_u8_const(OP_LOAD_LOC)
    emit_u8_const(0)
    emit_u8_const(OP_NEW_ERROR)
    emit_u8(lambda: f.local_get(P2))
    emit_u8_const(OP_RET)
    _patch_u16_local(f, P1)
    # Persist in ST_ERR_CTOR_BASE[P2] when compiling at top-level (ST_EVAL_DEPTH == 0)
    f.i32_const(ST_EVAL_DEPTH).i32_load().i32_eqz().if_()
    f.i32_const(ST_ERR_CTOR_BASE).local_get(P2).i32_const(2).i32_shl().i32_add()
    f.local_get(CIDX).i32_store()
    f.end()
    f.end()  # end lazy alloc Error ctor

    emit_u8_const(OP_PUSH_FN)
    emit_u8(lambda: f.local_get(CIDX))
    f.end()  # end P2 == 7 else Error
    f.end()  # end TK == TK_LPAREN else bare

    f.br(3)  # exit inner if_, outer if_, TK_IDENT if_, primary f.block()
    f.end()  # end not-shadowed / not-assign if_
    f.end()  # end P2 >= 0 if_


# ============================================================================
# 7. `emit_expr_new_error_ext(...)` (Hook for `TK_NEW` in `compiler_expr.py`)
# ============================================================================

def emit_expr_new_error_ext(
    f: WasmFunc,
    C: dict,
    emit_u8,
    emit_u8_const,
    peek_tk,
    advance,
) -> None:
    """Compile `new RegExp([pat[, flags]])` and `new *Error([msg, ...])` inside `TK_NEW`.

    Expects on entry (inside `compiler_expr.py`'s `TK_NEW` handler, right after
    `emit_expr_new_date(...)`):
      - `BC` holds `SYM_OFF_BASE[ctor_sym]`
      - `OP` holds `SYM_LEN_BASE[ctor_sym]`
      - Constructor identifier has already been consumed; `(` has NOT been consumed.

    Handles exact ASCII matches for:
      - `new RegExp` / `new RegExp()` / `new RegExp(pat)` / `new RegExp(pat, flags)`
        -> real boxed RegExp `TAG_OBJ` via `OP_NEW_REGEX 0xFFFF` / `0xFFFE`.
      - `new Error` / `new TypeError` / `new RangeError` / `new ReferenceError` /
        `new SyntaxError` / `new URIError` / `new EvalError` (0, 1, or multiple args,
        or omitted parens like `new Error`) -> `OP_NEW_ERROR <kind>` (`0..6`).

    On match, exits `TK_NEW` + primary-expression `f.block()` via `f.br(2)`.
    On non-match, complete no-op (preserves `BC`, `OP`, `SYM`, `CIDX`).
    """
    TK = C["TK"]
    OP = C["OP"]
    P1 = C["P1"]
    BC = C["BC"]

    # 1. new RegExp([pat[, flags]])
    _match_mem_ascii(f, BC, OP, "RegExp")
    f.if_()
    peek_tk()
    f.local_get(TK).i32_const(TK_LPAREN).i32_eq().if_()
    _emit_parse_regexp_args_and_new(f, TK, emit_u8_const, peek_tk, advance)
    f.else_()
    # Bare `new RegExp` without parens
    emit_u8_const(OP_PUSH_UNDEF)
    emit_u8_const(OP_NEW_REGEX)
    emit_u8_const(OP_NEW_REGEX_DYN1 & 0xFF)
    emit_u8_const((OP_NEW_REGEX_DYN1 >> 8) & 0xFF)
    f.end()
    f.br(2)
    f.end()

    # 2. new Error(0) / TypeError(1) / RangeError(2) / ReferenceError(3) /
    #    SyntaxError(4) / EvalError(5) / URIError(6)
    f.i32_const(-1).local_set(P1)
    for ctor_name, ctor_kind in ERROR_CTORS:
        _match_mem_ascii(f, BC, OP, ctor_name)
        f.if_().i32_const(ctor_kind).local_set(P1).end()

    f.local_get(P1).i32_const(0).i32_ge_s().if_()
    peek_tk()
    f.local_get(TK).i32_const(TK_LPAREN).i32_eq().if_()
    _emit_parse_error_args_and_new(f, TK, P1, emit_u8, emit_u8_const, peek_tk, advance)
    f.else_()
    # Bare `new Error` without parens
    emit_u8_const(OP_PUSH_UNDEF)
    emit_u8_const(OP_NEW_ERROR)
    emit_u8(lambda: f.local_get(P1))
    f.end()
    f.br(2)
    f.end()


# ============================================================================
# 8. `emit_expr_regex_lit(...)` (Hook for `TK_REGEX` in `compiler_expr.py`)
# ============================================================================

def emit_expr_regex_lit(
    f: WasmFunc,
    C: dict,
    emit_u8,
    emit_u8_const,
    advance,
) -> None:
    """Compile `TK_REGEX` primary literal into `OP_NEW_REGEX <u16 str_id>`.

    Place right next to `TK_STR` in `compiler_expr.py`'s primary expression block.
    """
    TK, CUR, CIDX = C["TK"], C["CUR"], C["CIDX"]
    f.local_get(TK).i32_const(TK_REGEX).i32_eq().if_()
    f.i32_const(TOK_AUX_BASE).local_get(CUR).i32_const(2).i32_shl().i32_add().i32_load().local_set(CIDX)
    emit_u8_const(OP_NEW_REGEX)
    emit_u8(lambda: f.local_get(CIDX).i32_const(0xFF).i32_and())
    emit_u8(lambda: f.local_get(CIDX).i32_const(8).i32_shr_u().i32_const(0xFF).i32_and())
    advance()
    f.br(1)
    f.end()


# ============================================================================
# 9. `emit_expr_error_instanceof_v2(...)` (Adds EvalError + permanent intern)
# ============================================================================

def emit_expr_error_instanceof_v2(
    f: WasmFunc,
    C: dict,
    emit_u8,
    emit_u8_const,
    emit_u16_placeholder,
    patch_u16,
    peek_tk,
    advance,
) -> None:
    """Drop-in replacement for `emit_expr_error_instanceof` in `compiler_expr.py`.

    Improvements over `expr_error_instanceof.py`:
      - Adds `EvalError` alongside `TypeError`, `RangeError`, `ReferenceError`,
        `SyntaxError`, and `URIError`.
      - Permanently interns `"name"` via `_intern_ascii_perm` instead of passing
        transient `ERR_SCRATCH` directly to `FN_INTERN_IDENT`.
      - Routes `lhs instanceof RegExp` (and all other constructors) through the
        standard `FN_PARSE_EXPR(PREC + 1)` + `OP_INSTOF` path, where bare `RegExp`
        emits `OP_PUSH_FN <ST_REGEXP_CTOR>` with `FN_PROTO_BASE == ST_REGEXP_PROTO`.
    """
    TK, CUR, PREC = C["TK"], C["CUR"], C["PREC"]
    OP, P1, P2, BC, CIDX, SYM = C["OP"], C["P1"], C["P2"], C["BC"], C["CIDX"], C["SYM"]

    f.local_get(TK).i32_const(TK_INSTOF).i32_eq().if_()
    advance()  # consume `instanceof`
    peek_tk()

    # BC = 0 (generic, including RegExp), 1 (Error), 2 (Error subclass)
    f.i32_const(0).local_set(BC)
    f.local_get(TK).i32_const(TK_IDENT).i32_eq().if_()
    f.i32_const(TOK_AUX_BASE).local_get(CUR).i32_const(2).i32_shl().i32_add().i32_load().local_set(SYM)
    f.i32_const(SYM_LEN_BASE).local_get(SYM).i32_const(2).i32_shl().i32_add().i32_load().local_set(OP)
    f.i32_const(SYM_OFF_BASE).local_get(SYM).i32_const(2).i32_shl().i32_add().i32_load().local_set(CIDX)

    _match_mem_ascii(f, CIDX, OP, "Error")
    f.if_().i32_const(1).local_set(BC).end()

    for sub in ERROR_SUBCLASSES_V2:
        _match_mem_ascii(f, CIDX, OP, sub)
        f.if_().i32_const(2).local_set(BC).end()
    f.end()

    # Branch 1: `lhs instanceof Error` -> OP_IS_ERROR
    f.local_get(BC).i32_const(1).i32_eq().if_()
    advance()
    emit_u8_const(OP_IS_ERROR)

    # Branch 2: `lhs instanceof <SubError>` -> OP_IS_ERROR(lhs) && lhs.name === "<SubError>"
    f.else_()
    f.local_get(BC).i32_const(2).i32_eq().if_()
    advance()
    emit_u8_const(OP_DUP)
    emit_u8_const(OP_IS_ERROR)
    emit_u8_const(OP_JMP_FALSE_POP)
    emit_u16_placeholder(P1)

    # Permanently intern "name" into CIDX (using OP, BC as scratch)
    _intern_ascii_perm(f, "name", CIDX, OP, BC)
    emit_u8_const(OP_GET_PROP)
    emit_u8(lambda: f.local_get(CIDX))

    # Allocate "<SubError>" string literal from source bytes
    f.i32_const(SYM_OFF_BASE).local_get(SYM).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(SYM_LEN_BASE).local_get(SYM).i32_const(2).i32_shl().i32_add().i32_load()
    f.call(FN_STR_ALLOC).local_set(CIDX)
    emit_u8_const(OP_PUSH_STR)
    emit_u8(lambda: f.local_get(CIDX).i32_const(0xFF).i32_and())
    emit_u8(lambda: f.local_get(CIDX).i32_const(8).i32_shr_u().i32_const(0xFF).i32_and())
    emit_u8_const(OP_SEQ)
    emit_u8_const(OP_JMP)
    emit_u16_placeholder(P2)

    patch_u16(P1)
    emit_u8_const(OP_POP)
    emit_u8_const(OP_PUSH_FALSE)
    patch_u16(P2)

    # Branch 3: generic `lhs instanceof rhs` (including `lhs instanceof RegExp`) -> OP_INSTOF
    f.else_()
    f.local_get(PREC).i32_const(1).i32_add().call(FN_PARSE_EXPR).if_().i32_const(-2).ret().end()
    emit_u8_const(OP_INSTOF)
    f.end()
    f.end()

    f.br(1)
    f.end()


# ============================================================================
# 10. `emit_is_builtin_ctor_sym(...)` (Helper for `TK_TYPEOF` in `compiler_expr.py`)
# ============================================================================

def emit_is_builtin_ctor_sym(
    f: WasmFunc,
    sym_local: int,
    tmp_off: int,
    tmp_len: int,
) -> None:
    """Push i32 `1` iff `sym_local` is one of the 8 native constructors
    (`RegExp`, `Error`, `TypeError`, `RangeError`, `ReferenceError`,
    `SyntaxError`, `EvalError`, `URIError`), else `0`.

    Use in `compiler_expr.py`'s `TK_TYPEOF` `OP_TYPEOF_VAR` fast-path guard
    (`... .i32_and()` with `emit_is_builtin_ctor_sym(...).i32_eqz()`) so
    `typeof RegExp` and `typeof TypeError` fall through to `FN_PARSE_EXPR(14)`
    + `OP_TYPEOF` and evaluate to `"function"` instead of `"undefined"`.
    """
    f.i32_const(SYM_OFF_BASE).local_get(sym_local).i32_const(2).i32_shl().i32_add().i32_load().local_set(tmp_off)
    f.i32_const(SYM_LEN_BASE).local_get(sym_local).i32_const(2).i32_shl().i32_add().i32_load().local_set(tmp_len)
    _match_mem_ascii(f, tmp_off, tmp_len, "RegExp")
    for ctor_name, _ in ERROR_CTORS:
        _match_mem_ascii(f, tmp_off, tmp_len, ctor_name)
        f.i32_or()


# ============================================================================
# 11. `emit_eval_init_regex_box(f, i_local)` (Reset helper for `build_eval()`)
# ============================================================================

def emit_eval_init_regex_box(f: WasmFunc, i_local: int) -> None:
    """Initialize RegExp / Error ctor state & per-object sidecar tables in `build_eval()`.

    Resets:
      - `ST_REGEXP_PROTO = -1`, `ST_REGEXP_CTOR = -1`
      - `ST_ERR_CTOR_BASE[0..7] = -1`
      - `OBJ_RE_STR_BASE[0..511] = 0xFFFF` (256 i32 stores of `-1`)
      - `OBJ_PFLAGS_BASE[0..8191] = 0` (2048 i32 stores of `0`)
    Prevents cross-eval state leaks when reusing one WASM instance across tests.
    """
    f.i32_const(ST_REGEXP_PROTO).i32_const(-1).i32_store()
    f.i32_const(ST_REGEXP_CTOR).i32_const(-1).i32_store()

    # Clear ST_ERR_CTOR_BASE[0..7] = -1
    f.i32_const(0).local_set(i_local)
    f.block().loop()
    f.local_get(i_local).i32_const(8).i32_ge_s().br_if(1)
    f.i32_const(ST_ERR_CTOR_BASE).local_get(i_local).i32_const(2).i32_shl().i32_add()
    f.i32_const(-1).i32_store()
    f.local_get(i_local).i32_const(1).i32_add().local_set(i_local)
    f.br(0)
    f.end().end()

    # Fill OBJ_RE_STR_BASE[0..511] = 0xFFFF (256 u32 words = 0xFFFFFFFF)
    f.i32_const(0).local_set(i_local)
    f.block().loop()
    f.local_get(i_local).i32_const(256).i32_ge_s().br_if(1)
    f.i32_const(OBJ_RE_STR_BASE).local_get(i_local).i32_const(2).i32_shl().i32_add()
    f.i32_const(-1).i32_store()
    f.local_get(i_local).i32_const(1).i32_add().local_set(i_local)
    f.br(0)
    f.end().end()

    # Zero OBJ_PFLAGS_BASE[0..8191] (2048 u32 words = 0)
    f.i32_const(0).local_set(i_local)
    f.block().loop()
    f.local_get(i_local).i32_const(2048).i32_ge_s().br_if(1)
    f.i32_const(OBJ_PFLAGS_BASE).local_get(i_local).i32_const(2).i32_shl().i32_add()
    f.i32_const(0).i32_store()
    f.local_get(i_local).i32_const(1).i32_add().local_set(i_local)
    f.br(0)
    f.end().end()
