"""
DOD Labeled Statements (`label: stmt`, `break label`, `continue label`) helper module.

Provides:
- Page 3 DOD label stack memory constants (0x2FC90..0x2FDFF, zero collisions with
  0x2FA00..0x2FC8F Proxy tables or 0x2FE00+ arguments slab) + Page 1 counter ST_LBL_DEPTH.
- Clean Python Wasm emitter helpers for `build_parse_stmt()` in `compiler_stmt.py`:
  * `emit_label_stmt(...)`: handles `IDENT : stmt`, pushes label, compiles body,
    patches all pending `break <label>` jumps, and pops the label.
  * `emit_label_bind_cont(...)`: binds the continue target PC on any immediately
    enclosing pending labels when entering `while` / `do` / `for`.
  * `emit_labeled_break(...)`: resolves `break <label>;` top-down (returns -2 if
    label not found), emits `OP_JMP` placeholder, and records the patch slot.
  * `emit_labeled_continue(...)`: resolves `continue <label>;` top-down (returns -2
    if label not found or not a loop), and emits `OP_JMP` to `LBL_CONT_PC[slot]`.
"""

from .wasm_emit import WasmFunc
from .layout import (
    BC_BASE,
    FN_LEAF_EMIT_U8,
    FN_LEAF_PATCH_U16,
    FN_PARSE_STMT,
    OP_JMP,
    ST_BC_LEN,
    ST_CUR_TOK,
    TK_COLON,
    TK_IDENT,
    TK_SEMI,
    TOK_AUX_BASE,
    TOK_KIND_BASE,
)

# --- DOD Label Stack Layout (Page 1 counter + Page 3 0x2FC90..0x2FDFF) ---
# Zero collisions with Proxy (0x2FA00..0x2FC8F) and Arguments slab (0x2FE00+).
LBL_MAX_DEPTH  = 16
LBL_MAX_BREAKS = 4

ST_LBL_DEPTH   = 0xFEF0  # u32: current label stack depth (0..16), cleared in build_eval()
LBL_SYM_BASE   = 0x2FC90 # u8[16]  (16 B: 0x2FC90..0x2FC9F) label sym_id
LBL_BRK_COUNT  = 0x2FCA0 # u8[16]  (16 B: 0x2FCA0..0x2FCAF) pending break patch count per label
LBL_CONT_PC    = 0x2FCB0 # i32[16] (64 B: 0x2FCB0..0x2FCEF) continue target PC (-1 = unbound)
LBL_BRK_PATCH  = 0x2FD00 # u32[64] (256 B: 0x2FD00..0x2FDFF) up to 4 break patches per label


def _emit_u8_const(f: WasmFunc, v: int) -> None:
    f.i32_const(ST_BC_LEN).i32_const(BC_BASE).i32_const(v).call(FN_LEAF_EMIT_U8).drop()


def _emit_u16_placeholder(f: WasmFunc, save_local: int) -> None:
    f.i32_const(ST_BC_LEN).i32_const(BC_BASE).i32_const(0).call(FN_LEAF_EMIT_U8).local_set(save_local)
    _emit_u8_const(f, 0)


def _emit_u16_local(f: WasmFunc, val_local: int) -> None:
    f.i32_const(ST_BC_LEN).i32_const(BC_BASE)
    f.local_get(val_local).i32_const(0xFF).i32_and()
    f.call(FN_LEAF_EMIT_U8).drop()
    f.i32_const(ST_BC_LEN).i32_const(BC_BASE)
    f.local_get(val_local).i32_const(8).i32_shr_u().i32_const(0xFF).i32_and()
    f.call(FN_LEAF_EMIT_U8).drop()


def _patch_u16(f: WasmFunc, patch_local: int) -> None:
    f.local_get(patch_local).i32_const(BC_BASE).i32_const(ST_BC_LEN).i32_load().call(FN_LEAF_PATCH_U16).drop()


def _skip_semi(f: WasmFunc, tk_local: int, cur_local: int) -> None:
    f.i32_const(ST_CUR_TOK).i32_load().local_tee(cur_local)
    f.i32_const(TOK_KIND_BASE).i32_add().i32_load8_u().local_set(tk_local)
    f.local_get(tk_local).i32_const(TK_SEMI).i32_eq().if_()
    f.i32_const(ST_CUR_TOK).local_get(cur_local).i32_const(1).i32_add().i32_store()
    f.end()


def emit_find_label(f: WasmFunc, sym_local: int, slot_local: int) -> None:
    """
    Search the label stack top-down for `sym_local`.
    Sets `slot_local` to the matching stack index (0..depth-1), or -1 if not found.
    """
    f.i32_const(ST_LBL_DEPTH).i32_load().i32_const(1).i32_sub().local_set(slot_local)
    f.block().loop()
    f.local_get(slot_local).i32_const(0).i32_lt_s().br_if(1)
    f.i32_const(LBL_SYM_BASE).local_get(slot_local).i32_add().i32_load8_u()
    f.local_get(sym_local).i32_eq().br_if(1)
    f.local_get(slot_local).i32_const(1).i32_sub().local_set(slot_local)
    f.br(0)
    f.end().end()


def emit_label_bind_cont(f: WasmFunc, cont_pc_local: int, tmp_local: int) -> None:
    """
    Bind `cont_pc_local` as the continue target for any immediately enclosing
    unbound labels (where `LBL_CONT_PC[i] == -1`, supporting stacked labels
    like `outer: inner: while (...)`).
    Call right after setting `ST_LOOP_CONT` in `while`, `do`, and `for`.
    """
    f.i32_const(ST_LBL_DEPTH).i32_load().i32_const(1).i32_sub().local_set(tmp_local)
    f.block().loop()
    f.local_get(tmp_local).i32_const(0).i32_lt_s().br_if(1)
    f.i32_const(LBL_CONT_PC).local_get(tmp_local).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(-1).i32_ne().br_if(1)
    f.i32_const(LBL_CONT_PC).local_get(tmp_local).i32_const(2).i32_shl().i32_add()
    f.local_get(cont_pc_local).i32_store()
    f.local_get(tmp_local).i32_const(1).i32_sub().local_set(tmp_local)
    f.br(0)
    f.end().end()


def emit_label_stmt(
    f: WasmFunc,
    tk_local: int,
    cur_local: int,
    sym_local: int,
    slot_local: int,
    idx_local: int,
    patch_local: int,
) -> None:
    """
    Emit handling for `IDENT : stmt` in `parse_stmt()`.
    Place before the final expression-statement fallback.
    - Checks `TK == TK_IDENT` and `TOK_KIND_BASE[CUR + 1] == TK_COLON`.
    - Pushes `(sym_id, cont_pc=-1, brk_count=0)` onto the label stack.
    - Recursively compiles the labeled statement via `FN_PARSE_STMT`.
    - Patches all pending `break <label>` jumps to the end of the statement and pops the label.
    """
    f.local_get(tk_local).i32_const(TK_IDENT).i32_eq()
    f.i32_const(TOK_KIND_BASE).local_get(cur_local).i32_const(1).i32_add().i32_add().i32_load8_u()
    f.i32_const(TK_COLON).i32_eq().i32_and().if_()

    # Read label sym_id and consume IDENT + ':'
    f.i32_const(TOK_AUX_BASE).local_get(cur_local).i32_const(2).i32_shl().i32_add().i32_load().local_set(sym_local)
    f.i32_const(ST_CUR_TOK).local_get(cur_local).i32_const(2).i32_add().i32_store()

    # Push label onto stack (guard depth < LBL_MAX_DEPTH)
    f.i32_const(ST_LBL_DEPTH).i32_load().local_tee(slot_local)
    f.i32_const(LBL_MAX_DEPTH).i32_ge_s().if_().i32_const(-2).ret().end()
    f.i32_const(LBL_SYM_BASE).local_get(slot_local).i32_add().local_get(sym_local).i32_store8()
    f.i32_const(LBL_BRK_COUNT).local_get(slot_local).i32_add().i32_const(0).i32_store8()
    f.i32_const(LBL_CONT_PC).local_get(slot_local).i32_const(2).i32_shl().i32_add().i32_const(-1).i32_store()
    f.i32_const(ST_LBL_DEPTH).local_get(slot_local).i32_const(1).i32_add().i32_store()

    # Compile the labeled statement; pop label on error too
    f.call(FN_PARSE_STMT).if_()
    f.i32_const(ST_LBL_DEPTH).local_get(slot_local).i32_store()
    f.i32_const(-2).ret()
    f.end()

    # Patch all pending `break <label>` jumps to current ST_BC_LEN
    f.i32_const(0).local_set(idx_local)
    f.block().loop()
    f.local_get(idx_local)
    f.i32_const(LBL_BRK_COUNT).local_get(slot_local).i32_add().i32_load8_u()
    f.i32_ge_s().br_if(1)
    f.i32_const(LBL_BRK_PATCH)
    f.local_get(slot_local).i32_const(2).i32_shl().local_get(idx_local).i32_add().i32_const(2).i32_shl()
    f.i32_add().i32_load().local_set(patch_local)
    _patch_u16(f, patch_local)
    f.local_get(idx_local).i32_const(1).i32_add().local_set(idx_local)
    f.br(0)
    f.end().end()

    # Pop label
    f.i32_const(ST_LBL_DEPTH).local_get(slot_local).i32_store()
    f.i32_const(0).ret()
    f.end()


def emit_labeled_break(
    f: WasmFunc,
    tk_local: int,
    cur_local: int,
    sym_local: int,
    slot_local: int,
    patch_local: int,
    cnt_local: int,
) -> None:
    """
    Emit handling for `break <label>;` inside the `TK_BREAK` branch of `parse_stmt()`.
    Call right after `advance()` and `peek_tk()` on `TK_BREAK`.
    If the next token is `TK_IDENT`, resolves the label top-down (returning -2 if
    not found or if break patch slots overflow), emits `OP_JMP` + placeholder,
    records the patch address in `LBL_BRK_PATCH`, skips optional `;`, and returns 0.
    Otherwise falls through to the existing unlabeled `break;` logic.
    """
    f.local_get(tk_local).i32_const(TK_IDENT).i32_eq().if_()
    f.i32_const(TOK_AUX_BASE).local_get(cur_local).i32_const(2).i32_shl().i32_add().i32_load().local_set(sym_local)
    f.i32_const(ST_CUR_TOK).local_get(cur_local).i32_const(1).i32_add().i32_store()

    emit_find_label(f, sym_local, slot_local)
    f.local_get(slot_local).i32_const(0).i32_lt_s().if_().i32_const(-2).ret().end()

    # Check break patch capacity (< LBL_MAX_BREAKS)
    f.i32_const(LBL_BRK_COUNT).local_get(slot_local).i32_add().i32_load8_u().local_tee(cnt_local)
    f.i32_const(LBL_MAX_BREAKS).i32_ge_s().if_().i32_const(-2).ret().end()

    # Emit OP_JMP + placeholder and record patch position
    _emit_u8_const(f, OP_JMP)
    _emit_u16_placeholder(f, patch_local)
    f.i32_const(LBL_BRK_PATCH)
    f.local_get(slot_local).i32_const(2).i32_shl().local_get(cnt_local).i32_add().i32_const(2).i32_shl()
    f.i32_add().local_get(patch_local).i32_store()
    f.i32_const(LBL_BRK_COUNT).local_get(slot_local).i32_add()
    f.local_get(cnt_local).i32_const(1).i32_add().i32_store8()

    _skip_semi(f, tk_local, cur_local)
    f.i32_const(0).ret()
    f.end()


def emit_labeled_continue(
    f: WasmFunc,
    tk_local: int,
    cur_local: int,
    sym_local: int,
    slot_local: int,
    pc_local: int,
) -> None:
    """
    Emit handling for `continue <label>;` inside the `TK_CONTINUE` branch of `parse_stmt()`.
    Call right after `advance()` and `peek_tk()` on `TK_CONTINUE`.
    If the next token is `TK_IDENT`, resolves the label top-down (returning -2 if
    not found or if `LBL_CONT_PC[slot] < 0`), emits `OP_JMP` to `LBL_CONT_PC[slot]`,
    skips optional `;`, and returns 0.
    Otherwise falls through to the existing unlabeled `continue;` logic.
    """
    f.local_get(tk_local).i32_const(TK_IDENT).i32_eq().if_()
    f.i32_const(TOK_AUX_BASE).local_get(cur_local).i32_const(2).i32_shl().i32_add().i32_load().local_set(sym_local)
    f.i32_const(ST_CUR_TOK).local_get(cur_local).i32_const(1).i32_add().i32_store()

    emit_find_label(f, sym_local, slot_local)
    f.local_get(slot_local).i32_const(0).i32_lt_s().if_().i32_const(-2).ret().end()

    # Load continue target PC; -1 means label does not target a loop -> SyntaxError (-2)
    f.i32_const(LBL_CONT_PC).local_get(slot_local).i32_const(2).i32_shl().i32_add().i32_load().local_tee(pc_local)
    f.i32_const(0).i32_lt_s().if_().i32_const(-2).ret().end()

    _emit_u8_const(f, OP_JMP)
    _emit_u16_local(f, pc_local)

    _skip_semi(f, tk_local, cur_local)
    f.i32_const(0).ret()
    f.end()
