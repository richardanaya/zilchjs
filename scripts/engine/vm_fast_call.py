"""Zero-overhead fast paths for `OP_CALL_VAL (56)` and `OP_RET (29)`.

Eliminates closure/bound/generator/rest/`arguments`/`new`/`this`/`finally`/ToPrimitive
overhead on hot plain function calls (e.g. recursive `fib`, tight helper loops) by
tagging each call stack frame in `CALL_FAST_BASE[CSP]`:
  - `1`: fast call frame (plain fn_id < 128, non-generator, no rest param,
    program has no `OP_LOAD_ARGS` (`ST_HAS_ARGS == 0`), exact arity `IDX == FN_ARGC_BASE[ARGC]`,
    never modifies `CLOS`, `THIST`, `THISV`, `CALL_IS_NEW`, `GEN_CALL_ID`, or `TOPRIM_*`).
  - `0`: slow call frame (every non-fast call push across `scripts/engine/` must store `0`
    into `CALL_FAST_BASE[CSP]` before incrementing `CSP`).

Memory layout:
  - `CALL_FAST_BASE = 0x2E080`  (`u8[64]`, `0x2E080..0x2E0BF` — 100% free in Page 3,
    between `FN_IS_GEN_BASE[0..127]` `0x2E000..0x2E07F` and `GEN_STATE_BASE` `0x2E100`).
  - `ST_HAS_ARGS    = 0xFE64`   (`u32`, written by `opt_peephole.py`: `0` = program never
    uses `arguments`, `1` = uses `arguments`).
    WARNING: `0xFE64..0xFE67` lies inside `CALL_IS_NEW` (`0xFE50..0xFE8F`, bytes 20..23);
    a slow call at `CSP in 20..23` will overwrite `0xFE64` unless `ST_HAS_ARGS` is moved
    to a dedicated free slot (e.g. `0xFEFC` or `0x2E0C0`) in both `opt_peephole.py` and here.
  - `ST_FIN_SP      = 0x2F720`  (`u32`, from `stmt_finally.py`: active finally depth 0..16).

Wiring instructions for `scripts/engine/vm.py`:
  1. Import:
       from .vm_fast_call import (
           CALL_FAST_BASE,
           ST_HAS_ARGS,
           emit_vm_call_val_fast,
           emit_vm_ret_fast,
           emit_vm_mark_slow_call,
       )
  2. Add `FUEL=FUEL` to the locals dict `L` in `build_vm_exec()` (local index 15).
  3. Inside `OP_CALL_VAL (56)` right after `ARGC` is loaded and verified `TAG_FN`,
     BEFORE the slow-path frame saves:
       emit_vm_call_val_fast(f, L, lambda: f.br(NUM_OPS - 56 + 1))
     (Invokes `br_dispatch_56()` at nesting depth +1, inside exactly 1 `if_()`.)
     In the slow path immediately after, store `0` to `CALL_FAST_BASE[CSP]` before `CSP += 1`.
  4. At the top of `OP_RET (29)` right after `pop_a()`, BEFORE `emit_vm_ret_fin_hook`:
       emit_vm_ret_fast(f, L, push_val, lambda: f.br(NUM_OPS - 29 + 1))
     (Invokes `br_dispatch_29()` at nesting depth +1, inside exactly 1 `if_()`.)
  5. Guard slow-frame restores of `CALL_IS_NEW`, `CALL_OLD_CLOS`, `CALL_THIS_TAG`,
     `CALL_THIS_VAL` in slow `OP_RET` (`vm.py:454-463`) and `PEND_RET`
     (`stmt_finally_jmp.py:178-186`, `stmt_finally.py:364-372`) with
     `if (CALL_FAST_BASE[CSP] == 0)` so a fast frame that exits via an active `finally`
     block never reads stale `CALL_IS_NEW`/`CALL_OLD_CLOS`/`CALL_THIS_*` slots.
  6. Store `0` to `CALL_FAST_BASE[CSP]` at every slow call-frame push site before `CSP += 1`,
     and zero `CALL_FAST_BASE[0..63]` in `build_eval()`.
"""

from . import layout as _layout
from .wasm_emit import WasmFunc, uleb
from .layout import (
    CALL_RET_PC,
    CALL_OLD_BP,
    CALL_OLD_SP,
    FN_PC_BASE,
    FN_ARGC_BASE,
    FN_REST_BASE,
    FN_IS_GEN_BASE,
)
from .stmt_finally import ST_FIN_SP

# Per-call-frame fast flag table in free Page 3 space (u8[64]: 0x2E080..0x2E0BF)
CALL_FAST_BASE = getattr(_layout, "CALL_FAST_BASE", 0x2E080)  # 1 = fast, 0 = slow

# Peephole-computed program flag (u32): 0 = no OP_LOAD_ARGS, 1 = uses `arguments`
ST_HAS_ARGS = getattr(_layout, "ST_HAS_ARGS", 0xFE64)

# WASM MVP opcode for `i32.load16_u` (align=1 -> 2-byte aligned u16 load)
_OP_I32_LOAD16_U = 0x2F


def emit_vm_mark_slow_call(f: WasmFunc, L: dict) -> None:
    """Mark `CALL_FAST_BASE[CSP] = 0` for a slow call-frame push (before `CSP += 1`)."""
    CSP = L["CSP"]
    f.local_get(CSP).i32_const(0).i32_store8(off=CALL_FAST_BASE)


def emit_vm_call_val_fast(f: WasmFunc, L: dict, br_dispatch_56) -> None:
    """Emit zero-overhead fast path inside `OP_CALL_VAL (56)`.

    Placement:
      Right after `ARGC` (callee fn_id) is loaded and verified `TAG_FN`, BEFORE the
      slow-path frame setup in `OP_CALL_VAL (56)`.

    Preconditions:
      - `IDX`  = `call_argc` (u8)
      - `RESI` = `SP - IDX` (new frame base pointer `BP`)
      - `PSYM` = `RESI - 1` (callee slot = saved old `SP` where return value lands)
      - `ARGC` = callee id (i32, already verified `TAG_FN`)
      - `PC`   = return PC (already advanced past opcode 56 and `u8 call_argc`)
      - `K`    = dead scratch local (overwritten to `0` at start of slow path)

    Fast-path condition (single `if_()`, so `br_dispatch_56()` is at nesting depth +1):
      `(u32)ARGC < 128`
      AND `FN_IS_GEN_BASE[ARGC] == 0`
      AND `FN_REST_BASE[ARGC] == 0`
      AND `ST_HAS_ARGS == 0`
      AND `IDX == FN_ARGC_BASE[ARGC]`

    Branch depth:
      `br_dispatch_56()` is called inside exactly **1** `if_()`, so callers in `vm.py`
      must pass `lambda: f.br(NUM_OPS - 56 + 1)`.
    """
    PC = L["PC"]
    SP = L["SP"]
    CSP = L["CSP"]
    SSP = L["SSP"]
    ARGC = L["ARGC"]
    IDX = L["IDX"]
    RESI = L["RESI"]
    PSYM = L["PSYM"]
    K = L["K"]
    FUEL = L.get("FUEL", 15)

    # Mask `K = ARGC & 127` so all table loads stay strictly in-bounds [0..127] even
    # when ARGC >= 128 (closures/bound fns) or negative, with a single branchless check:
    #   ((ARGC & -128) | ST_HAS_ARGS | FN_IS_GEN_BASE[K] | FN_REST_BASE[K]
    #    | (IDX ^ FN_ARGC_BASE[K])) == 0
    f.local_get(ARGC).i32_const(127).i32_and().local_set(K)
    f.local_get(ARGC).i32_const(-128).i32_and()
    f.i32_const(0).i32_load(off=ST_HAS_ARGS).i32_or()
    f.local_get(K).i32_load8_u(off=FN_IS_GEN_BASE).i32_or()
    f.local_get(K).i32_load8_u(off=FN_REST_BASE).i32_or()
    f.local_get(K).i32_load8_u(off=FN_ARGC_BASE).local_get(IDX).i32_xor().i32_or()
    f.i32_eqz().if_()

    # Save minimal call frame (PC, old BP, old SP) and tag frame as fast (1)
    f.local_get(CSP).i32_const(2).i32_shl().local_set(K)
    f.local_get(K).local_get(PC).i32_store(off=CALL_RET_PC)
    f.local_get(K).local_get(SSP).i32_store(off=CALL_OLD_BP)
    f.local_get(K).local_get(PSYM).i32_store(off=CALL_OLD_SP)
    f.local_get(CSP).i32_const(1).i32_store8(off=CALL_FAST_BASE)

    # Advance call stack and activate callee frame (exact arity => no UNDEF zero-fill)
    f.local_get(CSP).i32_const(1).i32_add().local_set(CSP)
    f.local_get(RESI).local_set(SSP)
    f.local_get(RESI).local_get(IDX).i32_add().local_set(SP)

    # Load PC = u16(FN_PC_BASE[ARGC]) in a single aligned 16-bit load
    f.local_get(ARGC).i32_const(1).i32_shl().op(_OP_I32_LOAD16_U, 1, *uleb(FN_PC_BASE)).local_set(PC)

    # Fuel check (closed before br_dispatch_56 so nesting depth remains +1)
    f.local_get(FUEL).i32_const(1).i32_sub().local_tee(FUEL).i32_eqz().if_()
    f.i32_const(-6).ret()
    f.end()

    # Dispatch next instruction from inside 1 enclosing `if_()` (+1 depth)
    br_dispatch_56()
    f.end()


def emit_vm_ret_fast(f: WasmFunc, L: dict, push_val, br_dispatch_29) -> None:
    """Emit zero-overhead fast path at the top of `OP_RET (29)`.

    Placement:
      Immediately after `pop_a()` at the top of `OP_RET (29)`, BEFORE
      `emit_vm_ret_fin_hook(...)` and the slow return teardown.

    Preconditions:
      - `(TA, VA)` holds the popped return value.
      - `CSP >= 0`.

    Fast-path condition (single `if_()`, so `br_dispatch_29()` is at nesting depth +1):
      `ST_FIN_SP == 0` AND `CSP > 0` AND `CALL_FAST_BASE[CSP - 1] != 0`

    Branch depth:
      `br_dispatch_29()` is called inside exactly **1** `if_()`, so callers in `vm.py`
      must pass `lambda: f.br(NUM_OPS - 29 + 1)`.
    """
    PC = L["PC"]
    SP = L["SP"]
    CSP = L["CSP"]
    SSP = L["SSP"]
    TA = L["TA"]
    VA = L["VA"]
    IDX = L["IDX"]

    # Using `off=CALL_FAST_BASE - 1` keeps effective address at `0x2E07F` when `CSP == 0`
    # (valid Page 3 byte, zero u32 wraparound trap), while `CSP > 0` forces false.
    f.i32_const(0).i32_load(off=ST_FIN_SP).i32_eqz()
    f.local_get(CSP).i32_const(0).i32_gt_s().i32_and()
    f.local_get(CSP).i32_load8_u(off=CALL_FAST_BASE - 1).i32_const(0).i32_ne().i32_and()
    f.if_()

    # Pop minimal call frame and restore PC, BP (SSP), SP
    f.local_get(CSP).i32_const(1).i32_sub().local_tee(CSP)
    f.i32_const(2).i32_shl().local_set(IDX)
    f.local_get(IDX).i32_load(off=CALL_RET_PC).local_set(PC)
    f.local_get(IDX).i32_load(off=CALL_OLD_BP).local_set(SSP)
    f.local_get(IDX).i32_load(off=CALL_OLD_SP).local_set(SP)

    # Push return value (TA, VA) onto caller's stack
    push_val(lambda: f.local_get(TA), lambda: f.local_get(VA))

    # Dispatch next instruction from inside 1 enclosing `if_()` (+1 depth)
    br_dispatch_29()
    f.end()
