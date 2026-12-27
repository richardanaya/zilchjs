"""Strict mode (`"use strict"`, `catch(eval/arguments)`), `with (obj) stmt`,
and ES6 per-iteration `for (let)` closure cells for zerolang-js-wasm.

Standalone compiler + VM emitter module. All DOD memory addresses and opcodes
are imported from `scripts/engine/layout.py`:
  - `ST_STRICT_MODE   = 0x45EA8` (i32: 0 sloppy, 1 strict)
  - `ST_WITH_SP       = 0x45EAC` (i32: 0..4)
  - `WITH_OBJ_BASE    = 0x45EB0` (i32[4])
  - `EXC_WITH_BASE    = 0x45EC0` (u8[16], saved ST_WITH_SP per try frame)
  - `ST_CELL_COUNT    = 0x45F00` (i32: 0..63)
  - `ST_FOR_LET_N     = 0x45F04` (i32: 0..4)
  - `FOR_LET_SYM_BASE = 0x45F08` (u8[4]: renamed sym_ids)
  - `FOR_LET_BOX_BASE = 0x45F0C` (u8[4]: box variable sym_ids)
  - `CELL_TAG_BASE    = 0x1A400` (u8[64])
  - `CELL_VAL_BASE    = 0x1A480` (f64[64])
  - `OP_WITH_PUSH     = 235`
  - `OP_WITH_POP      = 236`
  - `OP_CELL_NEW      = 237`
  - `OP_CELL_GET      = 238`
  - `OP_CELL_SET      = 239`

Exports:
  1. Strict mode:
       - `emit_detect_use_strict(f, C)`
       - `emit_check_strict_catch_param(f, sym_local, tmp1, tmp2)`
  2. `with (expr) stmt`:
       - `emit_stmt_with(f, C, emit_u8_const, peek_tk, advance)`
       - `emit_vm_with_ops(f, L, pop_a, num_ops)`
       - `emit_vm_with_load_hook(f, L, push_val, br_dispatch)`
       - `emit_vm_with_store_hook(f, L, br_dispatch)`
       - `emit_vm_with_try_push(f, L)`
       - `emit_vm_with_try_unwind(f, L)`
       - `emit_vm_wave3_init(f)`
  3. Per-iteration `for (let)` closure cells:
       - `emit_vm_cell_ops(f, L, pop_a, push_val, num_ops)`
       - `emit_vm_make_clos_body(f, L, read_u8, push_val, br_dispatch)`
       - `emit_for_let_init(f, C, emit_u8, emit_u8_const, peek_tk, advance, old_n_local)`
       - `emit_for_let_copy_cells(f, old_n_local, tmp_local, emit_u8, emit_u8_const)`
       - `emit_for_let_exit(f, old_n_local)`
       - `emit_for_let_find(f, sym_local, out_idx_local, tmp1_local, tmp2_local)`
       - `emit_for_let_lookup` (alias for `emit_for_let_find`)
       - `emit_for_let_get(f, idx_local, emit_u8, emit_u8_const)`
       - `emit_for_let_assign(f, idx_local, emit_u8, emit_u8_const)`
       - `emit_for_let_compound(f, idx_local, cmp_op, emit_u8, emit_u8_const)`
       - `emit_for_let_update(f, idx_local, adj_op, is_prefix, tmp_cidx, emit_u8, emit_u8_const)`
       - `emit_for_let_make_clos(f, fn_idx_local, tmp_n, tmp_k, emit_u8, emit_u8_const)`
"""

from .wasm_emit import WasmFunc, I32
from .stmt_for_dstr import emit_dstr_var_decl
from .layout import (
    # Memory & DOD state
    BC_BASE,
    CELL_TAG_BASE,
    CELL_VAL_BASE,
    CLOS_ETAG_BASE,
    CLOS_EVAL_BASE,
    CLOS_FN_BASE,
    CONST_BASE,
    EXC_WITH_BASE,
    FOR_LET_BOX_BASE,
    FOR_LET_SYM_BASE,
    OBJ_PTAG_BASE,
    OBJ_PVAL_BASE,
    ST_CELL_COUNT,
    ST_CONST_COUNT,
    ST_FOR_LET_N,
    ST_IN_FN,
    ST_LEX_NEXT_SYM,
    ST_OUTER_LOC,
    ST_STRICT_MODE,
    ST_SYM_COUNT,
    ST_TOK_COUNT,
    ST_WITH_SP,
    STR_DATA_BASE,
    STR_LEN_BASE,
    STR_OFF_BASE,
    SYM_LEN_BASE,
    SYM_OFF_BASE,
    TAG_STACK_BASE,
    TOK_AUX_BASE,
    TOK_KIND_BASE,
    VAL_STACK_BASE,
    VAR_TAG_BASE,
    WITH_OBJ_BASE,
    ST_CLOS_COUNT,
    # Tags
    TAG_FN,
    TAG_NUM,
    TAG_OBJ,
    TAG_UNDEF,
    # Tokens
    TK_ARROW,
    TK_ASSIGN,
    TK_ASYNC,
    TK_CATCH,
    TK_CLASS,
    TK_COMMA,
    TK_CONST,
    TK_DO,
    TK_ELSE,
    TK_EOF,
    TK_EXPORT,
    TK_FINALLY,
    TK_FOR,
    TK_FUNCTION,
    TK_IDENT,
    TK_IF,
    TK_IMPORT,
    TK_LBRACE,
    TK_LBRACKET,
    TK_LET,
    TK_LPAREN,
    TK_RBRACE,
    TK_RBRACKET,
    TK_RETURN,
    TK_RPAREN,
    TK_SEMI,
    TK_STR,
    TK_SWITCH,
    TK_THROW,
    TK_TRY,
    TK_VAR,
    TK_WHILE,
    TK_WITH,
    # Opcodes
    OP_CELL_GET,
    OP_CELL_NEW,
    OP_CELL_SET,
    OP_DUP,
    OP_LOAD_UPV,
    OP_LOAD_VAR,
    OP_MAKE_CLOS,
    OP_POP,
    OP_PUSH_FN,
    OP_PUSH_NUM,
    OP_PUSH_UNDEF,
    OP_SET_RES,
    OP_STORE_VAR,
    OP_TO_NUM,
    OP_WITH_POP,
    OP_WITH_PUSH,
    # Function indices
    FN_LEAF_FIND_LOCAL,
    FN_LEAF_PROTO_LOOKUP,
    FN_LEX_BIND_SYM,
    FN_LEX_PUSH_SCOPE,
    FN_LEX_RESOLVE_SYM,
    FN_PARSE_EXPR,
    FN_PARSE_STMT,
)

# Max simultaneous boxed `for (let)` bindings (matches FOR_LET_*_BASE u8[4] & CLOS 4 upvals)
FOR_LET_MAX_VARS = 4
# Max closure slots fitting inside CLOS_EVAL_BASE (0x1FCA0..0x1FFFF = 864 B = 27 * 4 * f64)
CLOS_POOL_MAX = 27
# Max `with` nesting depth (matches WITH_OBJ_BASE i32[4])
WITH_MAX_DEPTH = 4

# Tokens that can validly follow a `"use strict"` directive statement (with `;` or ASI)
_USE_STRICT_FOLLOW_TOKS = (
    TK_SEMI, TK_EOF, TK_RBRACE, TK_LBRACE,
    TK_IDENT, TK_STR, TK_LET, TK_VAR, TK_CONST,
    TK_FUNCTION, TK_CLASS, TK_ASYNC,
    TK_IF, TK_FOR, TK_WHILE, TK_DO, TK_SWITCH,
    TK_TRY, TK_THROW, TK_RETURN, TK_WITH,
    TK_EXPORT, TK_IMPORT,
)


def _match_mem_ascii(f: WasmFunc, ptr_local: int, word: bytes) -> None:
    """Push i32 1 iff linear memory bytes at `ptr_local` equal ASCII `word`."""
    for idx, b in enumerate(word):
        f.local_get(ptr_local)
        if idx:
            f.i32_const(idx).i32_add()
        f.i32_load8_u().i32_const(b).i32_eq()
        if idx > 0:
            f.i32_and()


# ============================================================================
# 1. Strict Mode Helpers
# ============================================================================

def emit_detect_use_strict(f: WasmFunc, C: dict) -> None:
    """Detect a `"use strict"` / `'use strict'` directive statement in `parse_stmt`.

    Call at statement start right after `peek_tk()` (with `TK` and `CUR` populated).
    Uses scratch locals `C["P1"]` and `C["P2"]`; leaves `TK`, `CUR`, and `ST_CUR_TOK`
    untouched so the statement still compiles as a normal expression statement
    (preserving completion value `"use strict"` and consuming optional `;`).
    """
    TK = C["TK"]
    CUR = C["CUR"]
    P1 = C["P1"]
    P2 = C["P2"]

    f.local_get(TK).i32_const(TK_STR).i32_eq().if_()
    # Verify next token is `;`, EOF, `}`, or a statement-starting token (ASI)
    f.i32_const(TOK_KIND_BASE).local_get(CUR).i32_const(1).i32_add().i32_add().i32_load8_u().local_set(P1)
    for idx, ftk in enumerate(_USE_STRICT_FOLLOW_TOKS):
        f.local_get(P1).i32_const(ftk).i32_eq()
        if idx > 0:
            f.i32_or()
    f.if_()
    # Load str_id into P1 and check STR_LEN_BASE[str_id] == 10
    f.i32_const(TOK_AUX_BASE).local_get(CUR).i32_const(2).i32_shl().i32_add().i32_load().local_set(P1)
    f.i32_const(STR_LEN_BASE).local_get(P1).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(10).i32_eq().if_()
    # Load string bytes ptr into P2 and compare with b"use strict"
    f.i32_const(STR_OFF_BASE).local_get(P1).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(STR_DATA_BASE).i32_add().local_set(P2)
    _match_mem_ascii(f, P2, b"use strict")
    f.if_()
    f.i32_const(ST_STRICT_MODE).i32_const(1).i32_store()
    f.end()
    f.end()
    f.end()
    f.end()


def emit_check_strict_catch_param(
    f: WasmFunc,
    sym_local: int,
    tmp1: int,
    tmp2: int,
) -> None:
    """Reject `catch (eval)` and `catch (arguments)` in strict mode (ES 13.15.1).

    Preconditions:
      - `sym_local` holds the raw (pre-`FN_LEX_BIND_SYM`) interned `sym_id`.
      - `tmp1`, `tmp2` are free scratch `i32` locals.
    If `ST_STRICT_MODE != 0` and `sym_local` is `"eval"` or `"arguments"`,
    immediately returns `-2` (parse error -> catchable `SyntaxError` in `eval()`).
    """
    f.i32_const(ST_STRICT_MODE).i32_load().if_()
    f.i32_const(SYM_LEN_BASE).local_get(sym_local).i32_const(2).i32_shl().i32_add().i32_load().local_set(tmp1)
    f.i32_const(SYM_OFF_BASE).local_get(sym_local).i32_const(2).i32_shl().i32_add().i32_load().local_set(tmp2)
    # Reject "eval" (len == 4)
    f.local_get(tmp1).i32_const(4).i32_eq().if_()
    _match_mem_ascii(f, tmp2, b"eval")
    f.if_()
    f.i32_const(-2).ret()
    f.end()
    f.end()
    # Reject "arguments" (len == 9)
    f.local_get(tmp1).i32_const(9).i32_eq().if_()
    _match_mem_ascii(f, tmp2, b"arguments")
    f.if_()
    f.i32_const(-2).ret()
    f.end()
    f.end()
    f.end()


# ============================================================================
# 2. `with (expr) stmt` Compiler & VM Helpers
# ============================================================================

def emit_stmt_with(
    f: WasmFunc,
    C: dict,
    emit_u8_const,
    peek_tk,
    advance,
) -> None:
    """Compile `with (expr) stmt` inside `build_parse_stmt()`.

    Emits: `<expr>; OP_WITH_PUSH; [OP_PUSH_UNDEF; OP_SET_RES;] <stmt>; OP_WITH_POP`.
    In strict mode (`ST_STRICT_MODE != 0`), rejects `with` with `-2` (SyntaxError).
    """
    TK = C["TK"]

    f.local_get(TK).i32_const(TK_WITH).i32_eq().if_()
    # Strict mode forbids `with` statements (ES5/ES6 13.11.1)
    f.i32_const(ST_STRICT_MODE).i32_load().if_()
    f.i32_const(-2).ret()
    f.end()
    advance()  # consume `with`
    peek_tk()
    f.local_get(TK).i32_const(TK_LPAREN).i32_ne().if_().i32_const(-2).ret().end()
    advance()  # consume `(`
    f.i32_const(0).call(FN_PARSE_EXPR).if_().i32_const(-2).ret().end()
    peek_tk()
    f.local_get(TK).i32_const(TK_RPAREN).i32_ne().if_().i32_const(-2).ret().end()
    advance()  # consume `)`
    emit_u8_const(OP_WITH_PUSH)
    f.i32_const(ST_IN_FN).i32_load().i32_eqz().if_()
    emit_u8_const(OP_PUSH_UNDEF)
    emit_u8_const(OP_SET_RES)
    f.end()
    f.call(FN_PARSE_STMT).if_().i32_const(-2).ret().end()
    emit_u8_const(OP_WITH_POP)
    f.i32_const(0).ret()
    f.end()


def emit_vm_wave3_init(f: WasmFunc) -> None:
    """Reset Wave 3 state slots at top-level `build_eval()` entry."""
    f.i32_const(ST_STRICT_MODE).i32_const(0).i32_store()
    f.i32_const(ST_WITH_SP).i32_const(0).i32_store()
    f.i32_const(ST_CELL_COUNT).i32_const(0).i32_store()
    f.i32_const(ST_FOR_LET_N).i32_const(0).i32_store()


def emit_vm_with_try_push(f: WasmFunc, L: dict) -> None:
    """Save `ST_WITH_SP` into `EXC_WITH_BASE[ESP]` inside `OP_TRY_PUSH` (before `ESP += 1`)."""
    ESP = L["ESP"]
    f.i32_const(EXC_WITH_BASE).local_get(ESP).i32_add()
    f.i32_const(ST_WITH_SP).i32_load().i32_store8()


def emit_vm_with_try_unwind(f: WasmFunc, L: dict) -> None:
    """Restore `ST_WITH_SP` from `EXC_WITH_BASE[ESP]` inside `OP_THROW` / `OP_FIN_END` (after `ESP -= 1`)."""
    ESP = L["ESP"]
    f.i32_const(ST_WITH_SP)
    f.i32_const(EXC_WITH_BASE).local_get(ESP).i32_add().i32_load8_u()
    f.i32_store()


def emit_vm_with_ops(f: WasmFunc, L: dict, pop_a, num_ops: int) -> None:
    """Emit VM opcode handlers for `235 OP_WITH_PUSH` and `236 OP_WITH_POP`."""
    TA, VA, IDX = L["TA"], L["VA"], L["IDX"]

    # 235: OP_WITH_PUSH (pops obj -> pushes onto WITH_OBJ_BASE)
    f.end()
    pop_a()
    f.i32_const(ST_WITH_SP).i32_load().local_tee(IDX)
    f.i32_const(WITH_MAX_DEPTH).i32_lt_s().if_()
    f.i32_const(WITH_OBJ_BASE).local_get(IDX).i32_const(2).i32_shl().i32_add()
    f.local_get(TA).i32_const(TAG_OBJ).i32_eq().if_(I32)
    f.local_get(VA).i32_trunc_f64_s()
    f.else_()
    f.i32_const(-1)
    f.end()
    f.i32_store()
    f.i32_const(ST_WITH_SP).local_get(IDX).i32_const(1).i32_add().i32_store()
    f.end()
    f.br(num_ops - OP_WITH_PUSH)

    # 236: OP_WITH_POP (pops WITH_OBJ_BASE)
    f.end()
    f.i32_const(ST_WITH_SP).i32_load().local_tee(IDX)
    f.i32_const(0).i32_gt_s().if_()
    f.i32_const(ST_WITH_SP).local_get(IDX).i32_const(1).i32_sub().i32_store()
    f.end()
    f.br(num_ops - OP_WITH_POP)


def _emit_with_lookup_slot(f: WasmFunc, L: dict) -> None:
    """Search `WITH_OBJ_BASE[K-1 .. 0]` for property `IDX`, storing slot or -1 in `PSYM`.

    Expects `K = ST_WITH_SP` (> 0) and `IDX = sym_id`. Preserves `IDX`.
    Clobbers `K`, `ARGC`, `PSYM`.
    """
    IDX, K, ARGC, PSYM = L["IDX"], L["K"], L["ARGC"], L["PSYM"]

    f.i32_const(-1).local_set(PSYM)
    f.block()
    f.loop()
    f.local_get(K).i32_const(1).i32_sub().local_tee(K)
    f.i32_const(0).i32_lt_s().br_if(1)
    f.i32_const(WITH_OBJ_BASE).local_get(K).i32_const(2).i32_shl().i32_add().i32_load().local_tee(ARGC)
    f.i32_const(0).i32_ge_s().if_()
    f.local_get(ARGC).local_get(IDX).call(FN_LEAF_PROTO_LOOKUP).local_tee(PSYM)
    f.i32_const(0).i32_ge_s().br_if(2)  # break outer block (0=if, 1=loop, 2=block)
    f.end()
    f.br(0)
    f.end()
    f.end()


def emit_vm_with_load_hook(f: WasmFunc, L: dict, push_val, br_dispatch) -> None:
    """1-instruction fast-path hook for `OP_LOAD_VAR` (op 26) when `ST_WITH_SP != 0`.

    Insert right after `read_u8()` (with `IDX = sym_id`).
    Searches `WITH_OBJ_BASE[sp-1 .. 0]` via `FN_LEAF_PROTO_LOOKUP(obj, IDX)`.
    If found, pushes `(OBJ_PTAG[slot], OBJ_PVAL[slot])` and calls `br_dispatch()`
    at nesting depth +2 (caller passes `lambda: f.br(NUM_OPS - 26 + 2)`).
    If not found, falls through with `IDX` untouched.
    """
    K, PSYM = L["K"], L["PSYM"]

    f.i32_const(ST_WITH_SP).i32_load().local_tee(K).if_()
    _emit_with_lookup_slot(f, L)
    f.local_get(PSYM).i32_const(0).i32_ge_s().if_()
    push_val(
        lambda: f.i32_const(OBJ_PTAG_BASE).local_get(PSYM).i32_add().i32_load8_u(),
        lambda: f.i32_const(OBJ_PVAL_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add().f64_load(),
    )
    br_dispatch()
    f.end()
    f.end()


def emit_vm_with_store_hook(f: WasmFunc, L: dict, br_dispatch) -> None:
    """1-instruction fast-path hook for `OP_STORE_VAR` (op 27) when `ST_WITH_SP != 0`.

    Insert right after `read_u8()` (with `IDX = sym_id`).
    Peeks top of operand stack (`RESI = SP - 1`), searches `WITH_OBJ_BASE[sp-1 .. 0]`
    via `FN_LEAF_PROTO_LOOKUP(obj, IDX)`, updates `OBJ_PTAG/PVAL[slot]` in-place
    (leaving value on stack, matching `OP_STORE_VAR`), and calls `br_dispatch()`
    at nesting depth +2 (caller passes `lambda: f.br(NUM_OPS - 27 + 2)`).
    If not found, falls through with `IDX` untouched.
    """
    SP, RESI, K, PSYM = L["SP"], L["RESI"], L["K"], L["PSYM"]

    f.i32_const(ST_WITH_SP).i32_load().local_tee(K).if_()
    _emit_with_lookup_slot(f, L)
    f.local_get(PSYM).i32_const(0).i32_ge_s().if_()
    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
    f.i32_const(OBJ_PTAG_BASE).local_get(PSYM).i32_add()
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_load8_u().i32_store8()
    f.i32_const(OBJ_PVAL_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    br_dispatch()
    f.end()
    f.end()


# ============================================================================
# 3. ES6 Per-Iteration `for (let)` Closure Cells (VM + Compiler)
# ============================================================================

def emit_vm_cell_ops(f: WasmFunc, L: dict, pop_a, push_val, num_ops: int) -> None:
    """Emit VM opcode handlers for `237 OP_CELL_NEW`, `238 OP_CELL_GET`, `239 OP_CELL_SET`."""
    SP, IDX, TA, VA, RESI = L["SP"], L["IDX"], L["TA"], L["VA"], L["RESI"]

    # 237: OP_CELL_NEW (pops val -> allocates cell c, stores val, pushes (TAG_NUM, c))
    f.end()
    pop_a()
    f.i32_const(ST_CELL_COUNT).i32_load().i32_const(63).i32_and().local_set(IDX)
    f.i32_const(ST_CELL_COUNT).local_get(IDX).i32_const(1).i32_add().i32_const(63).i32_and().i32_store()
    f.i32_const(CELL_TAG_BASE).local_get(IDX).i32_add().local_get(TA).i32_store8()
    f.i32_const(CELL_VAL_BASE).local_get(IDX).i32_const(3).i32_shl().i32_add().local_get(VA).f64_store()
    push_val(lambda: f.i32_const(TAG_NUM), lambda: f.local_get(IDX).f64_convert_i32_s())
    f.br(num_ops - OP_CELL_NEW)

    # 238: OP_CELL_GET (replaces top cell_id with (CELL_TAG[c], CELL_VAL[c]))
    f.end()
    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add()
    f.f64_load().i32_trunc_f64_s().i32_const(63).i32_and().local_set(IDX)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add()
    f.i32_const(CELL_TAG_BASE).local_get(IDX).i32_add().i32_load8_u().i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add()
    f.i32_const(CELL_VAL_BASE).local_get(IDX).i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.br(num_ops - OP_CELL_GET)

    # 239: OP_CELL_SET (stack: [..., cell_id, val] -> stores val into CELL[c], leaves [..., val])
    f.end()
    pop_a()  # (TA, VA) = val
    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add()
    f.f64_load().i32_trunc_f64_s().i32_const(63).i32_and().local_set(IDX)
    f.i32_const(CELL_TAG_BASE).local_get(IDX).i32_add().local_get(TA).i32_store8()
    f.i32_const(CELL_VAL_BASE).local_get(IDX).i32_const(3).i32_shl().i32_add().local_get(VA).f64_store()
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().local_get(TA).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().local_get(VA).f64_store()
    f.br(num_ops - OP_CELL_SET)


def emit_vm_make_clos_body(
    f: WasmFunc,
    L: dict,
    read_u8,
    push_val,
    br_dispatch,
) -> None:
    """Drop-in opcode 57 (`OP_MAKE_CLOS <u8 fn_idx> <u8 n_upvals>`) handler.

    Supports both:
      - Normal mode (`(n_upvals & 0x80) == 0`): captures `SSP[0..n-1]` (outer fn locals).
      - Stack-capture mode (`(n_upvals & 0x80) != 0`): pops `k = n_upvals & 0x7F`
        values directly from the top of the operand stack into `CLOS_ENV[clos][0..k-1]`
        (used by top-level `for (let)` closures to capture per-iteration cell IDs).
    Bounds `clos_id` to `0..26` so `CLOS_EVAL_BASE` never overflows into Page 3.
    """
    PC, SP, SSP = L["PC"], L["SP"], L["SSP"]
    IDX, ARGC, PSYM, RESI, K, TB = L["IDX"], L["ARGC"], L["PSYM"], L["RESI"], L["K"], L["TB"]

    f.end()
    read_u8()  # IDX = fn_idx
    f.i32_const(BC_BASE).local_get(PC).i32_add().i32_load8_u().local_set(ARGC)
    f.local_get(PC).i32_const(1).i32_add().local_set(PC)

    # Allocate clos_id in 0..26 (CLOS_POOL_MAX = 27)
    f.i32_const(ST_CLOS_COUNT).i32_load().local_set(PSYM)
    f.local_get(PSYM).i32_const(CLOS_POOL_MAX).i32_ge_u().if_()
    f.local_get(PSYM).i32_const(CLOS_POOL_MAX).i32_rem_s().local_set(PSYM)
    f.end()
    f.i32_const(ST_CLOS_COUNT).local_get(PSYM).i32_const(1).i32_add().i32_store()
    f.i32_const(CLOS_FN_BASE).local_get(PSYM).i32_add().local_get(IDX).i32_store8()

    # Select source base slot in RESI: stack-top (when bit 7 set) vs SSP (normal)
    f.local_get(ARGC).i32_const(0x80).i32_and().if_()
    f.local_get(ARGC).i32_const(0x7F).i32_and().local_set(ARGC)
    f.local_get(SP).local_get(ARGC).i32_sub().local_tee(RESI).local_set(SP)
    f.else_()
    f.local_get(SSP).local_set(RESI)
    f.end()

    # Cap copied upvalues to 4 slots per closure
    f.local_get(ARGC).i32_const(4).i32_gt_s().if_(I32)
    f.i32_const(4)
    f.else_()
    f.local_get(ARGC)
    f.end().local_set(TB)

    f.i32_const(0).local_set(K)
    f.block()
    f.loop()
    f.local_get(K).local_get(TB).i32_ge_s().br_if(1)
    f.i32_const(CLOS_ETAG_BASE).local_get(PSYM).i32_const(2).i32_shl().i32_add().local_get(K).i32_add()
    f.i32_const(TAG_STACK_BASE).local_get(RESI).local_get(K).i32_add().i32_add().i32_load8_u().i32_store8()
    f.i32_const(CLOS_EVAL_BASE).local_get(PSYM).i32_const(2).i32_shl().local_get(K).i32_add().i32_const(3).i32_shl().i32_add()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end()
    f.end()

    push_val(
        lambda: f.i32_const(TAG_FN),
        lambda: f.local_get(PSYM).i32_const(128).i32_add().f64_convert_i32_s(),
    )
    br_dispatch(OP_MAKE_CLOS)


# ---------------------------------------------------------------------------
# Compiler helpers for `for (let ...)` per-iteration boxing
# ---------------------------------------------------------------------------

def _emit_prescan_for_has_closure(
    f: WasmFunc,
    start_tok_local: int,
    out_has_clos: int,
    j_local: int,
    t_local: int,
    d1_local: int,
    d2_local: int,
    is_blk_local: int,
) -> None:
    """Compile-time token prescan of `for (let ...; ...; ...) stmt`.

    Sets `out_has_clos = 1` iff a `TK_FUNCTION` or `TK_ARROW` appears inside
    the `for` header or body statement; otherwise `0`.
    Avoids allocating ring-buffer cells for closure-free numeric loops (preserving
    peephole superinstructions and preventing 64-cell wraparound in tight nested loops).
    """
    f.i32_const(0).local_set(out_has_clos)
    f.local_get(start_tok_local).local_set(j_local)
    f.i32_const(1).local_set(d1_local)  # paren depth inside `for (`

    # Phase 1: scan `for (...)` header until matching `)`
    f.block()
    f.loop()
    f.local_get(j_local).i32_const(ST_TOK_COUNT).i32_load().i32_ge_s().br_if(1)
    f.i32_const(TOK_KIND_BASE).local_get(j_local).i32_add().i32_load8_u().local_set(t_local)
    f.local_get(t_local).i32_const(TK_EOF).i32_eq().br_if(1)
    f.local_get(t_local).i32_const(TK_FUNCTION).i32_eq()
    f.local_get(t_local).i32_const(TK_ARROW).i32_eq().i32_or().if_()
    f.i32_const(1).local_set(out_has_clos)
    f.br(2)
    f.end()
    f.local_get(t_local).i32_const(TK_LPAREN).i32_eq().if_()
    f.local_get(d1_local).i32_const(1).i32_add().local_set(d1_local)
    f.else_()
    f.local_get(t_local).i32_const(TK_RPAREN).i32_eq().if_()
    f.local_get(d1_local).i32_const(1).i32_sub().local_tee(d1_local)
    f.local_get(j_local).i32_const(1).i32_add().local_set(j_local)
    f.i32_eqz().br_if(3)  # break Phase 1 block (0=if_rp, 1=else_lp, 2=loop, 3=block)
    f.br(2)               # continue Phase 1 loop
    f.end()
    f.end()
    f.local_get(j_local).i32_const(1).i32_add().local_set(j_local)
    f.br(0)
    f.end()
    f.end()

    # Phase 2: if not found in header, scan `for` body statement starting at j_local
    f.local_get(out_has_clos).i32_eqz()
    f.local_get(j_local).i32_const(ST_TOK_COUNT).i32_load().i32_lt_s().i32_and().if_()
    f.i32_const(0).local_set(d1_local)  # brace depth
    f.i32_const(0).local_set(d2_local)  # paren/bracket depth
    f.i32_const(TOK_KIND_BASE).local_get(j_local).i32_add().i32_load8_u()
    f.i32_const(TK_LBRACE).i32_eq().local_set(is_blk_local)

    def emit_next_is_clause_cont() -> None:
        # Push 1 iff j_local < ST_TOK_COUNT and TOK[j_local] in {else, catch, finally, while}
        f.local_get(j_local).i32_const(ST_TOK_COUNT).i32_load().i32_lt_s().if_(I32)
        f.i32_const(TOK_KIND_BASE).local_get(j_local).i32_add().i32_load8_u().local_tee(t_local)
        f.i32_const(TK_ELSE).i32_eq()
        f.local_get(t_local).i32_const(TK_CATCH).i32_eq().i32_or()
        f.local_get(t_local).i32_const(TK_FINALLY).i32_eq().i32_or()
        f.local_get(t_local).i32_const(TK_WHILE).i32_eq().i32_or()
        f.else_()
        f.i32_const(0)
        f.end()

    f.block()
    f.loop()
    f.local_get(j_local).i32_const(ST_TOK_COUNT).i32_load().i32_ge_s().br_if(1)
    f.i32_const(TOK_KIND_BASE).local_get(j_local).i32_add().i32_load8_u().local_set(t_local)
    f.local_get(t_local).i32_const(TK_EOF).i32_eq().br_if(1)

    f.local_get(t_local).i32_const(TK_FUNCTION).i32_eq()
    f.local_get(t_local).i32_const(TK_ARROW).i32_eq().i32_or().if_()
    f.i32_const(1).local_set(out_has_clos)
    f.br(2)
    f.end()

    # `{`
    f.local_get(t_local).i32_const(TK_LBRACE).i32_eq().if_()
    f.local_get(d1_local).i32_const(1).i32_add().local_set(d1_local)
    f.local_get(j_local).i32_const(1).i32_add().local_set(j_local)
    f.br(1)
    f.end()

    # `}`
    f.local_get(t_local).i32_const(TK_RBRACE).i32_eq().if_()
    f.local_get(d1_local).i32_eqz().br_if(2)  # enclosing block `}` -> done
    f.local_get(d1_local).i32_const(1).i32_sub().local_set(d1_local)
    f.local_get(j_local).i32_const(1).i32_add().local_set(j_local)
    f.local_get(d1_local).i32_eqz().local_get(d2_local).i32_eqz().i32_and().if_()
    f.local_get(is_blk_local).br_if(3)
    emit_next_is_clause_cont()
    f.i32_eqz().br_if(3)
    f.end()
    f.br(1)
    f.end()

    # `(` or `[`
    f.local_get(t_local).i32_const(TK_LPAREN).i32_eq()
    f.local_get(t_local).i32_const(TK_LBRACKET).i32_eq().i32_or().if_()
    f.local_get(d2_local).i32_const(1).i32_add().local_set(d2_local)
    f.local_get(j_local).i32_const(1).i32_add().local_set(j_local)
    f.br(1)
    f.end()

    # `)` or `]`
    f.local_get(t_local).i32_const(TK_RPAREN).i32_eq()
    f.local_get(t_local).i32_const(TK_RBRACKET).i32_eq().i32_or().if_()
    f.local_get(d2_local).i32_const(0).i32_gt_s().if_()
    f.local_get(d2_local).i32_const(1).i32_sub().local_set(d2_local)
    f.end()
    f.local_get(j_local).i32_const(1).i32_add().local_set(j_local)
    f.br(1)
    f.end()

    # `;` at depth 0 for non-block single-statement body
    f.local_get(t_local).i32_const(TK_SEMI).i32_eq()
    f.local_get(d1_local).i32_eqz().i32_and()
    f.local_get(d2_local).i32_eqz().i32_and()
    f.local_get(is_blk_local).i32_eqz().i32_and().if_()
    f.local_get(j_local).i32_const(1).i32_add().local_set(j_local)
    emit_next_is_clause_cont()
    f.i32_eqz().br_if(2)
    f.br(1)
    f.end()

    f.local_get(j_local).i32_const(1).i32_add().local_set(j_local)
    f.br(0)
    f.end()
    f.end()
    f.end()


def emit_for_let_init(
    f: WasmFunc,
    C: dict,
    emit_u8,
    emit_u8_const,
    peek_tk,
    advance,
    old_n_local: int,
) -> None:
    """Drop-in `for` initializer emitter with ES6 per-iteration `for (let)` boxing.

    Replaces lines 695-710 of `compiler_stmt.py`:
      - Saves `ST_FOR_LET_N` into `old_n_local` (caller uses e.g. `OLD_CONT`).
      - Sets `HAS_SCOPE = 0` (or `1` when pushing a lexical `for (let/const)` scope).
      - When `ST_IN_FN == 0`, `TK == TK_LET`, next token is `TK_IDENT`, AND the
        `for` header/body contains a closure (`function` or `=>`):
          * Pushes lexical scope (`FN_LEX_PUSH_SCOPE`), sets `HAS_SCOPE = 1`.
          * Parses comma-separated `let` declarators:
              - Binds each ident via `FN_LEX_BIND_SYM` (preserving TDZ during its init).
              - Allocates a companion box var `box_s` (counting down `ST_LEX_NEXT_SYM`).
              - Emits `<init>; OP_CELL_NEW; OP_STORE_VAR box_s; OP_POP`.
              - Records `(s, box_s)` in `FOR_LET_SYM_BASE/BOX_BASE` and increments
                `ST_FOR_LET_N` immediately so subsequent declarators (e.g.
                `let x = 'outside', _ = probeBefore = function() { return x; };`)
                capture `x`'s initial cell!
          * Consumes trailing `;`.
      - Otherwise runs the exact existing `FN_LEX_PUSH_SCOPE` + `FN_PARSE_STMT` path.
    """
    TK = C["TK"]
    CUR = C["CUR"]
    SYM = C["SYM"]
    P1 = C["P1"]
    P2 = C["P2"]
    BC = C["BC"]
    LPC = C["LPC"]
    ARGC = C["ARGC"]
    PSYM = C["PSYM"]
    HAS_SCOPE = C["HAS_SCOPE"]

    f.i32_const(0).local_set(HAS_SCOPE)
    f.i32_const(ST_FOR_LET_N).i32_load().local_set(old_n_local)
    peek_tk()

    # Check if eligible for per-iteration boxing: top-level `for (let ident ...)` with closure
    f.i32_const(0).local_set(BC)  # BC = do_box (0 or 1)
    f.i32_const(ST_IN_FN).i32_load().i32_eqz()
    f.local_get(TK).i32_const(TK_LET).i32_eq().i32_and().if_()
    f.i32_const(TOK_KIND_BASE).local_get(CUR).i32_const(1).i32_add().i32_add().i32_load8_u()
    f.i32_const(TK_IDENT).i32_eq().if_()
    _emit_prescan_for_has_closure(f, CUR, BC, P1, P2, LPC, ARGC, PSYM)
    f.end()
    f.end()

    f.local_get(BC).if_()
    # Boxed `for (let ...)` initializer
    f.call(FN_LEX_PUSH_SCOPE).drop()
    f.i32_const(1).local_set(HAS_SCOPE)
    advance()  # consume `let`

    f.block()
    f.loop()
    peek_tk()
    # Handle mixed destructuring declarator if present after an ident declarator
    f.local_get(TK).i32_const(TK_LBRACKET).i32_eq()
    f.local_get(TK).i32_const(TK_LBRACE).i32_eq().i32_or().if_()
    emit_dstr_var_decl(f, TK, CUR, P1, P2, BC, peek_tk, advance, mode=2)
    f.else_()
    f.local_get(TK).i32_const(TK_IDENT).i32_ne().if_().i32_const(-2).ret().end()
    f.i32_const(TOK_AUX_BASE).local_get(CUR).i32_const(2).i32_shl().i32_add().i32_load().local_set(SYM)
    advance()
    # Bind lexical renamed sym BEFORE parsing initializer (preserves TDZ)
    f.local_get(SYM).call(FN_LEX_BIND_SYM).local_set(SYM)
    peek_tk()
    f.local_get(TK).i32_const(TK_ASSIGN).i32_eq().if_()
    advance()
    f.i32_const(1).call(FN_PARSE_EXPR).if_().i32_const(-2).ret().end()
    f.else_()
    emit_u8_const(OP_PUSH_UNDEF)
    f.end()

    # Allocate companion box variable from ST_LEX_NEXT_SYM if < FOR_LET_MAX_VARS
    f.i32_const(ST_FOR_LET_N).i32_load().local_tee(P1)
    f.i32_const(FOR_LET_MAX_VARS).i32_lt_s().if_()
    f.i32_const(ST_LEX_NEXT_SYM).i32_load().local_tee(PSYM)
    f.i32_eqz().if_()
    f.i32_const(254).local_set(PSYM)
    f.end()
    f.local_get(PSYM).i32_const(ST_SYM_COUNT).i32_load().i32_const(2).i32_add().i32_gt_s().if_()
    f.i32_const(ST_LEX_NEXT_SYM).local_get(PSYM).i32_const(1).i32_sub().i32_store()
    f.i32_const(VAR_TAG_BASE).local_get(PSYM).i32_add().i32_const(TAG_UNDEF).i32_store8()
    # Emit: OP_CELL_NEW; OP_STORE_VAR box_s; OP_POP
    emit_u8_const(OP_CELL_NEW)
    emit_u8_const(OP_STORE_VAR)
    emit_u8(lambda: f.local_get(PSYM))
    emit_u8_const(OP_POP)
    # Register (SYM, PSYM) in FOR_LET_SYM/BOX_BASE[P1] and increment ST_FOR_LET_N
    f.i32_const(FOR_LET_SYM_BASE).local_get(P1).i32_add().local_get(SYM).i32_store8()
    f.i32_const(FOR_LET_BOX_BASE).local_get(P1).i32_add().local_get(PSYM).i32_store8()
    f.i32_const(ST_FOR_LET_N).local_get(P1).i32_const(1).i32_add().i32_store()
    f.else_()
    # Collision fallback: unboxed store
    emit_u8_const(OP_STORE_VAR)
    emit_u8(lambda: f.local_get(SYM))
    emit_u8_const(OP_POP)
    f.end()
    f.else_()
    # Capacity (> 4) fallback: unboxed store
    emit_u8_const(OP_STORE_VAR)
    emit_u8(lambda: f.local_get(SYM))
    emit_u8_const(OP_POP)
    f.end()
    f.end()

    peek_tk()
    f.local_get(TK).i32_const(TK_COMMA).i32_ne().br_if(1)
    advance()
    f.br(0)
    f.end()
    f.end()

    # Consume ';' ending the for-header initializer
    peek_tk()
    f.local_get(TK).i32_const(TK_SEMI).i32_ne().if_().i32_const(-2).ret().end()
    advance()

    f.else_()
    # Standard non-boxed `for` initializer (preserves `const`, destructuring, `var`, sloppy `let`)
    f.i32_const(ST_IN_FN).i32_load().i32_eqz()
    f.local_get(TK).i32_const(TK_LET).i32_eq().local_get(TK).i32_const(TK_CONST).i32_eq().i32_or()
    f.i32_and().if_()
    f.local_get(TK).i32_const(TK_CONST).i32_eq()
    f.i32_const(TOK_KIND_BASE).local_get(CUR).i32_const(1).i32_add().i32_add().i32_load8_u().local_tee(P1)
    f.i32_const(TK_IDENT).i32_eq()
    f.local_get(P1).i32_const(TK_LBRACKET).i32_eq().i32_or()
    f.local_get(P1).i32_const(TK_LBRACE).i32_eq().i32_or().i32_or().if_()
    f.call(FN_LEX_PUSH_SCOPE).drop()
    f.i32_const(1).local_set(HAS_SCOPE)
    f.end()
    f.end()
    f.call(FN_PARSE_STMT).if_().i32_const(-2).ret().end()
    f.end()


def emit_for_let_copy_cells(
    f: WasmFunc,
    old_n_local: int,
    tmp_local: int,
    emit_u8,
    emit_u8_const,
) -> None:
    """Emit ES6 13.7.4.9 `CreatePerIterationEnvironment` cell copies for this `for` loop.

    For each `k` in `[old_n_local .. ST_FOR_LET_N - 1]`, emits:
      `OP_LOAD_VAR box_k; OP_CELL_GET; OP_CELL_NEW; OP_STORE_VAR box_k; OP_POP`
    Emits ZERO bytes when this `for` loop has no boxed `let` variables.
    Call TWICE in `compiler_stmt.py`:
      1. Right BEFORE `cond_pc` (initial iteration env, ES6 13.7.4.8 step 2).
      2. Right AT `step_pc` BEFORE `<update>` (next iteration env, ES6 13.7.4.8 step 3.e).
    NOTE: Pass a free scratch local such as `PSYM` or `BC` for `tmp_local` — NEVER `P1`
    or `P2`, which hold live exit/body jump patch offsets at `step_pc`!
    """
    f.local_get(old_n_local).local_set(tmp_local)
    f.block()
    f.loop()
    f.local_get(tmp_local).i32_const(ST_FOR_LET_N).i32_load().i32_ge_s().br_if(1)
    emit_u8_const(OP_LOAD_VAR)
    emit_u8(lambda: f.i32_const(FOR_LET_BOX_BASE).local_get(tmp_local).i32_add().i32_load8_u())
    emit_u8_const(OP_CELL_GET)
    emit_u8_const(OP_CELL_NEW)
    emit_u8_const(OP_STORE_VAR)
    emit_u8(lambda: f.i32_const(FOR_LET_BOX_BASE).local_get(tmp_local).i32_add().i32_load8_u())
    emit_u8_const(OP_POP)
    f.local_get(tmp_local).i32_const(1).i32_add().local_set(tmp_local)
    f.br(0)
    f.end()
    f.end()


def emit_for_let_exit(f: WasmFunc, old_n_local: int) -> None:
    """Restore `ST_FOR_LET_N = old_n_local` when leaving a `for` loop."""
    f.i32_const(ST_FOR_LET_N).local_get(old_n_local).i32_store()


def emit_for_let_find(
    f: WasmFunc,
    sym_local: int,
    out_idx_local: int,
    tmp1_local: int,
    tmp2_local: int,
) -> None:
    """Find `sym_local` in active boxed `for (let)` bindings -> `out_idx_local` (`0..3` or `-1`).

    Fast-path: if `ST_FOR_LET_N == 0`, returns `-1` immediately.
    Also returns `-1` when:
      - inside a nested function that has outer function locals (`ST_IN_FN != 0 && ST_OUTER_LOC != 0`),
      - OR `sym_local` is shadowed by a function local (`FN_LEAF_FIND_LOCAL(sym) >= 0`).
    Resolves `sym_local` via `FN_LEX_RESOLVE_SYM` so inner block shadowing (`{ let x = ...; }`)
    never collides with the outer `for (let x)` cell.
    Scans from `ST_FOR_LET_N - 1` down to `0` so innermost nested `for (let)` wins.
    """
    f.i32_const(-1).local_set(out_idx_local)
    f.i32_const(ST_FOR_LET_N).i32_load().local_tee(tmp1_local).if_()
    f.i32_const(ST_IN_FN).i32_load().i32_eqz()
    f.i32_const(ST_OUTER_LOC).i32_load().i32_eqz().i32_or().if_()
    f.local_get(sym_local).call(FN_LEAF_FIND_LOCAL).i32_const(0).i32_lt_s().if_()
    f.local_get(sym_local).call(FN_LEX_RESOLVE_SYM).local_set(tmp2_local)
    f.block()
    f.loop()
    f.local_get(tmp1_local).i32_const(1).i32_sub().local_tee(tmp1_local)
    f.i32_const(0).i32_lt_s().br_if(1)
    f.i32_const(FOR_LET_SYM_BASE).local_get(tmp1_local).i32_add().i32_load8_u()
    f.local_get(tmp2_local).i32_eq().if_()
    f.local_get(tmp1_local).local_set(out_idx_local)
    f.br(2)
    f.end()
    f.br(0)
    f.end()
    f.end()
    f.end()
    f.end()
    f.end()


# Convenience alias matching prompt terminology
emit_for_let_lookup = emit_for_let_find


def _emit_push_cell_ref(
    f: WasmFunc,
    idx_local: int,
    emit_u8,
    emit_u8_const,
) -> None:
    """Emit bytecode pushing the cell_id for boxed `for (let)` slot `idx_local` (`0..3`).

    - At top level (`ST_IN_FN == 0`): `OP_LOAD_VAR FOR_LET_BOX_BASE[idx]`
    - Inside a closure (`ST_IN_FN != 0`): `OP_LOAD_UPV idx`
    """
    f.i32_const(ST_IN_FN).i32_load().if_()
    emit_u8_const(OP_LOAD_UPV)
    emit_u8(lambda: f.local_get(idx_local))
    f.else_()
    emit_u8_const(OP_LOAD_VAR)
    emit_u8(lambda: f.i32_const(FOR_LET_BOX_BASE).local_get(idx_local).i32_add().i32_load8_u())
    f.end()


def emit_for_let_get(
    f: WasmFunc,
    idx_local: int,
    emit_u8,
    emit_u8_const,
) -> None:
    """Emit read of boxed `for (let)` binding at `idx_local`: `<cell_ref>; OP_CELL_GET`."""
    _emit_push_cell_ref(f, idx_local, emit_u8, emit_u8_const)
    emit_u8_const(OP_CELL_GET)


def emit_for_let_assign(
    f: WasmFunc,
    idx_local: int,
    emit_u8,
    emit_u8_const,
) -> None:
    """Emit `x = expr` on boxed `for (let)` binding at `idx_local`.

    Emits: `<cell_ref>; <parse_expr(1)>; OP_CELL_SET` (leaves assigned value on stack).
    """
    _emit_push_cell_ref(f, idx_local, emit_u8, emit_u8_const)
    f.i32_const(1).call(FN_PARSE_EXPR).if_().i32_const(-2).ret().end()
    emit_u8_const(OP_CELL_SET)


def emit_for_let_compound(
    f: WasmFunc,
    idx_local: int,
    cmp_op: int,
    emit_u8,
    emit_u8_const,
) -> None:
    """Emit `x <op>= expr` (`+=`, `-=`, `*=`, `/=`, `%=`) on boxed `for (let)` binding.

    Stack trace: `[] -> [c] -> [c, c] -> [c, old] -> [c, old, rhs] -> [c, new] -> [new]`.
    """
    _emit_push_cell_ref(f, idx_local, emit_u8, emit_u8_const)
    emit_u8_const(OP_DUP)
    emit_u8_const(OP_CELL_GET)
    f.i32_const(1).call(FN_PARSE_EXPR).if_().i32_const(-2).ret().end()
    emit_u8_const(cmp_op)
    emit_u8_const(OP_CELL_SET)


def emit_for_let_update(
    f: WasmFunc,
    idx_local: int,
    adj_op: int,
    is_prefix: bool,
    tmp_cidx: int,
    emit_u8,
    emit_u8_const,
) -> None:
    """Emit `++x` / `--x` (`is_prefix=True`) or `x++` / `x--` (`is_prefix=False`) on boxed cell."""
    f.i32_const(ST_CONST_COUNT).i32_load().local_set(tmp_cidx)
    f.i32_const(CONST_BASE).local_get(tmp_cidx).i32_const(3).i32_shl().i32_add().f64_const(1.0).f64_store()
    f.i32_const(ST_CONST_COUNT).local_get(tmp_cidx).i32_const(1).i32_add().i32_store()

    if is_prefix:
        _emit_push_cell_ref(f, idx_local, emit_u8, emit_u8_const)
        emit_u8_const(OP_DUP)
        emit_u8_const(OP_CELL_GET)
        emit_u8_const(OP_TO_NUM)
        emit_u8_const(OP_PUSH_NUM)
        emit_u8(lambda: f.local_get(tmp_cidx).i32_const(0xFF).i32_and())
        emit_u8(lambda: f.local_get(tmp_cidx).i32_const(8).i32_shr_u().i32_const(0xFF).i32_and())
        emit_u8_const(adj_op)
        emit_u8_const(OP_CELL_SET)
    else:
        _emit_push_cell_ref(f, idx_local, emit_u8, emit_u8_const)
        emit_u8_const(OP_CELL_GET)
        emit_u8_const(OP_TO_NUM)
        _emit_push_cell_ref(f, idx_local, emit_u8, emit_u8_const)
        emit_u8_const(OP_DUP)
        emit_u8_const(OP_CELL_GET)
        emit_u8_const(OP_TO_NUM)
        emit_u8_const(OP_PUSH_NUM)
        emit_u8(lambda: f.local_get(tmp_cidx).i32_const(0xFF).i32_and())
        emit_u8(lambda: f.local_get(tmp_cidx).i32_const(8).i32_shr_u().i32_const(0xFF).i32_and())
        emit_u8_const(adj_op)
        emit_u8_const(OP_CELL_SET)
        emit_u8_const(OP_POP)


def emit_for_let_make_clos(
    f: WasmFunc,
    fn_idx_local: int,
    tmp_n: int,
    tmp_k: int,
    emit_u8,
    emit_u8_const,
) -> None:
    """Emit top-level function push (`ST_IN_FN == 0`): captures active `for (let)` box cells if any.

    - If `ST_FOR_LET_N > 0`: pushes `OP_LOAD_VAR box_0 .. box_{n-1}` onto the VM stack
      and emits `OP_MAKE_CLOS <fn_idx> <0x80 | n>` (stack-capture mode!).
    - Else (`ST_FOR_LET_N == 0`): emits standard `OP_PUSH_FN <fn_idx>`.
    """
    f.i32_const(ST_FOR_LET_N).i32_load().local_tee(tmp_n).if_()
    f.i32_const(0).local_set(tmp_k)
    f.block()
    f.loop()
    f.local_get(tmp_k).local_get(tmp_n).i32_ge_s().br_if(1)
    emit_u8_const(OP_LOAD_VAR)
    emit_u8(lambda: f.i32_const(FOR_LET_BOX_BASE).local_get(tmp_k).i32_add().i32_load8_u())
    f.local_get(tmp_k).i32_const(1).i32_add().local_set(tmp_k)
    f.br(0)
    f.end()
    f.end()
    emit_u8_const(OP_MAKE_CLOS)
    emit_u8(lambda: f.local_get(fn_idx_local))
    emit_u8(lambda: f.local_get(tmp_n).i32_const(0x80).i32_or())
    f.else_()
    emit_u8_const(OP_PUSH_FN)
    emit_u8(lambda: f.local_get(fn_idx_local))
    f.end()
