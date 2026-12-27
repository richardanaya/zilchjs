"""O(1) High-Water-Mark Startup Reset for `build_eval()` in `scripts/engine/vm.py`.

Replaces the fixed 256-iteration table-clear loop in `build_eval()` AND the
8,192-byte (`OBJ_PFLAGS_BASE`) + 1,024-byte (`OBJ_RE_STR_BASE`) full-arena clears
in `emit_eval_init_regex_box()` with:
  - Unrolled 64-bit stores for fixed small tables (`VAR_TAG_BASE`, `GEN_CALL_ID`,
    `CALL_FAST_BASE`, `ST_REGEXP_PROTO/CTOR`, `ST_ERR_CTOR_BASE`, `ST_HAS_VAR`).
  - One-time cold-start initialization of non-zero default arenas on a fresh WASM
    instance (`ST_HWM_OBJ == 0`).
  - Per-run dirty-range resets on all subsequent `eval()` invocations, proportional
    ONLY to the objects, functions, and strings touched by the previous `eval()`
    (0 object-reset iterations when the previous `eval()` allocated 0 objects!).

Memory layout (locked in `scripts/engine/layout.py` & `vm_fn_props.py`):
  - `ST_HWM_OBJ       = 0x1EF24` (i32: `0` = fresh instance needing 1-time init;
                                  `1 + dirty_obj` (`1..513`) thereafter)
  - `ST_HWM_FN        = 0x1EF28` (i32: dirty function slots `0..256`)
  - `ST_HWM_STR       = 0x1EF2C` (i32: dirty string slots `0..512`)
  - `ST_HAS_VAR       = 0x1EF30` (i32: cleared to `0` before `FN_LEX`; lexer sets
                                  `1` iff any `TK_VAR` token is emitted)
  - `ST_HOT_ABORT     = 0x1EF20` (i32: cleared to `0`)
  - `ST_LOOP_COUNT    = 0x1EB00` (u32: cleared to `0`)
  - `FN_PURE_NUM_BASE = 0x1E800` (u8[256])
  - `FN_END_PC_BASE   = 0x1E900` (u16[256])
  - `FN_PLEN_BASE     = 0x1D300` (u8[128], from `vm_fn_props.py`)

Wiring instructions for `scripts/engine/vm.py` (`build_eval()`):
  1. Import:
       from .vm_startup_fast import emit_eval_fast_reset, emit_eval_hwm_update
  2. At the VERY TOP of `build_eval()` (BEFORE zeroing `ST_OBJ_COUNT`,
     `ST_FN_COUNT`, `ST_STR_COUNT`, `ST_GC_OBJ_MODE`, `ST_GC_STR_MODE`):
       emit_eval_hwm_update(f)
     Placing this at the top captures counts from the previous `eval()` call
     automatically across EVERY exit path (normal return AND early `-1`/`-2`/
     `-5`/`-6` error returns), while leaving `ST_HWM_OBJ == 0` untouched on the
     very first call of a fresh WASM instance!
  3. Delete `emit_eval_init_regex_box(f, I)` AND replace the 256-iteration clear
     loop (right before `FN_LEX`) with:
       emit_eval_fast_reset(f, I)
  4. Wrap the global `var` hoisting loop (right after `FN_LEX`) with:
       f.i32_const(ST_HAS_VAR).i32_load().if_()
       ... existing var-hoisting loop ...
       f.end()
"""

from .wasm_emit import WasmFunc, I32
from .layout import (
    CALL_FAST_BASE,
    FN_END_PC_BASE,
    FN_IS_GEN_BASE,
    FN_NAME_STR_BASE,
    FN_PROTO_BASE,
    FN_PURE_NUM_BASE,
    FN_REST_BASE,
    GEN_CALL_ID,
    OBJ_PFLAGS_BASE,
    OBJ_RE_STR_BASE,
    ST_ERR_CTOR_BASE,
    ST_FN_COUNT,
    ST_GC_OBJ_MODE,
    ST_GC_STR_MODE,
    ST_GEN_COUNT,
    ST_HAS_VAR,
    ST_HOT_ABORT,
    ST_HWM_FN,
    ST_HWM_OBJ,
    ST_HWM_STR,
    ST_LOOP_COUNT,
    ST_OBJ_COUNT,
    ST_REGEXP_CTOR,
    ST_REGEXP_PROTO,
    ST_STR_COUNT,
    STR_REGEX_FLAGS,
    TAG_TDZ,
    VAR_TAG_BASE,
)
from .vm_fn_props import FN_PLEN_BASE

# Compile-time alignment assertions for 8-byte aligned i64 stores
assert VAR_TAG_BASE % 8 == 0
assert GEN_CALL_ID % 8 == 0
assert CALL_FAST_BASE % 8 == 0
assert ST_REGEXP_PROTO % 8 == 0 and ST_REGEXP_CTOR == ST_REGEXP_PROTO + 4
assert ST_ERR_CTOR_BASE % 8 == 0
assert OBJ_RE_STR_BASE % 8 == 0
assert OBJ_PFLAGS_BASE % 8 == 0
assert FN_NAME_STR_BASE % 8 == 0
assert FN_PROTO_BASE % 8 == 0
assert STR_REGEX_FLAGS % 8 == 0
assert TAG_TDZ == 0x0F

_TAG_TDZ_X8 = 0x0F0F0F0F0F0F0F0F


def emit_eval_hwm_update(f: WasmFunc) -> None:
    """Capture dirty object/function/string counts from the previous `eval()` call.

    Uses ZERO locals (pure WASM stack). Place at the VERY TOP of `build_eval()`
    BEFORE zeroing `ST_OBJ_COUNT`, `ST_FN_COUNT`, `ST_STR_COUNT`,
    `ST_GC_OBJ_MODE`, and `ST_GC_STR_MODE`.

    Behavior:
      - On the very first `eval()` call of a fresh WASM instance (`ST_HWM_OBJ == 0`),
        does nothing so `emit_eval_fast_reset` sees `ST_HWM_OBJ == 0` and runs the
        one-time cold-start initialization.
      - On every subsequent `eval()` call (`ST_HWM_OBJ != 0`), records:
          * `ST_HWM_OBJ = 1 + dirty_obj`:
              - `512` if `ST_GC_OBJ_MODE != 0` (GC recycled slots across 0..511),
              - `max(ST_OBJ_COUNT, 64)` if `ST_GEN_COUNT != 0` (guards against
                legacy `FN_LEAF_ALLOC_OBJ` 64-slot wraparound in generators),
              - `clamp(ST_OBJ_COUNT, 0, 512)` otherwise (only 1 object on `1+2`,
                `fib`, `1M for-loop`, `100k arr loop` — just `globalThis`!).
          * `ST_HWM_FN = min(max(ST_FN_COUNT, 0) + 4, 256)` (covers all compiled
            functions plus any rolled-back `eval()` SyntaxError functions).
          * `ST_HWM_STR = 512` if `ST_GC_STR_MODE != 0` else `clamp(ST_STR_COUNT, 0, 512)`.
    """
    f.i32_const(ST_HWM_OBJ).i32_load().if_()

    # 1. ST_HWM_OBJ = 1 + dirty_obj (always in 1..513)
    f.i32_const(ST_HWM_OBJ)
    f.i32_const(ST_GC_OBJ_MODE).i32_load().if_(I32)
    f.i32_const(513)  # 512 + 1
    f.else_()
    f.i32_const(ST_OBJ_COUNT).i32_load().i32_const(0).i32_le_s().if_(I32)
    f.i32_const(1)    # 0 + 1
    f.else_()
    f.i32_const(ST_OBJ_COUNT).i32_load().i32_const(512).i32_ge_s().if_(I32)
    f.i32_const(513)  # 512 + 1
    f.else_()
    f.i32_const(ST_GEN_COUNT).i32_load().i32_const(0).i32_gt_s()
    f.i32_const(ST_OBJ_COUNT).i32_load().i32_const(64).i32_lt_s().i32_and().if_(I32)
    f.i32_const(65)   # 64 + 1 (generator wrap guard)
    f.else_()
    f.i32_const(ST_OBJ_COUNT).i32_load().i32_const(1).i32_add()
    f.end().end().end().end()
    f.i32_store()

    # 2. ST_HWM_FN = min(max(ST_FN_COUNT, 0) + 4, 256)
    f.i32_const(ST_HWM_FN)
    f.i32_const(ST_FN_COUNT).i32_load().i32_const(0).i32_le_s().if_(I32)
    f.i32_const(4)
    f.else_()
    f.i32_const(ST_FN_COUNT).i32_load().i32_const(252).i32_ge_s().if_(I32)
    f.i32_const(256)
    f.else_()
    f.i32_const(ST_FN_COUNT).i32_load().i32_const(4).i32_add()
    f.end().end()
    f.i32_store()

    # 3. ST_HWM_STR = 512 if ST_GC_STR_MODE else clamp(ST_STR_COUNT, 0, 512)
    f.i32_const(ST_HWM_STR)
    f.i32_const(ST_GC_STR_MODE).i32_load().if_(I32)
    f.i32_const(512)
    f.else_()
    f.i32_const(ST_STR_COUNT).i32_load().i32_const(0).i32_le_s().if_(I32)
    f.i32_const(0)
    f.else_()
    f.i32_const(ST_STR_COUNT).i32_load().i32_const(512).i32_ge_s().if_(I32)
    f.i32_const(512)
    f.else_()
    f.i32_const(ST_STR_COUNT).i32_load()
    f.end().end().end()
    f.i32_store()

    f.end()  # end if (ST_HWM_OBJ != 0)


def emit_eval_fast_reset(f: WasmFunc, i_local: int) -> None:
    """Fast O(1) + dirty-range startup reset replacing `emit_eval_init_regex_box`
    and the 256-iteration clear loop in `build_eval()`.

    Uses only `i_local` (1 i32 scratch local).
    Always resets (unrolled 64-bit stores, zero loop overhead):
      - `VAR_TAG_BASE[0..255] = TAG_TDZ (15)` (32 unrolled `i64.store`)
      - `GEN_CALL_ID[0..63] = 0xFF` (8 unrolled `i64.store(-1)`)
      - `CALL_FAST_BASE[0..63] = 0` (8 unrolled `i64.store(0)`)
      - `ST_REGEXP_PROTO = -1`, `ST_REGEXP_CTOR = -1` (1 `i64.store(-1)`)
      - `ST_ERR_CTOR_BASE[0..7] = -1` (4 unrolled `i64.store(-1)`)
      - `ST_HAS_VAR = 0`, `ST_HOT_ABORT = 0`, `ST_LOOP_COUNT = 0`

    Cold start (`ST_HWM_OBJ == 0`, fresh zeroed WASM instance):
      - One-time init of non-zero default arenas:
          * `OBJ_RE_STR_BASE[0..511] = 0xFFFF` (128 qwords)
          * `FN_NAME_STR_BASE[0..255] = -1` (128 qwords)
          * `FN_PROTO_BASE[0..63] = -1` (32 qwords)
        (Zero-default arenas `OBJ_PFLAGS_BASE`, `FN_PLEN_BASE`, `FN_REST_BASE`,
         `FN_IS_GEN_BASE`, `FN_PURE_NUM_BASE`, `FN_END_PC_BASE`, `STR_REGEX_FLAGS`
         are already zero in fresh WASM memory.)
      - Sets `ST_HWM_OBJ = 1`, `ST_HWM_FN = 0`, `ST_HWM_STR = 0`.

    Warm start (`ST_HWM_OBJ != 0`, all subsequent `eval()` calls):
      - Resets ONLY the dirty ranges `[0..dirty_obj-1]`, `[0..dirty_fn-1]`, and
        `[0..dirty_str-1]` captured by `emit_eval_hwm_update(f)`.
    """
    # ------------------------------------------------------------------
    # 1. Fixed O(1) unrolled resets (zero loops!)
    # ------------------------------------------------------------------
    # VAR_TAG_BASE[0..255] = TAG_TDZ (0x0F): 32 unrolled i64.store
    for off in range(0, 256, 8):
        f.i32_const(VAR_TAG_BASE + off).i64_const(_TAG_TDZ_X8).i64_store()

    # GEN_CALL_ID[0..63] = 0xFF (indexed by CSP, not fn_id): 8 unrolled i64.store(-1)
    for off in range(0, 64, 8):
        f.i32_const(GEN_CALL_ID + off).i64_const(-1).i64_store()

    # CALL_FAST_BASE[0..63] = 0 (indexed by CSP, not fn_id): 8 unrolled i64.store(0)
    for off in range(0, 64, 8):
        f.i32_const(CALL_FAST_BASE + off).i64_const(0).i64_store()

    # ST_REGEXP_PROTO = -1, ST_REGEXP_CTOR = -1 (adjacent pair at 8B-aligned 0x45ED0)
    f.i32_const(ST_REGEXP_PROTO).i64_const(-1).i64_store()

    # ST_ERR_CTOR_BASE[0..7] = -1: 4 unrolled i64.store(-1)
    for off in range(0, 32, 8):
        f.i32_const(ST_ERR_CTOR_BASE + off).i64_const(-1).i64_store()

    # Scalar flags cleared before FN_LEX / FN_OPT_PEEPHOLE / FN_VM_EXEC
    f.i32_const(ST_HAS_VAR).i32_const(0).i32_store()
    f.i32_const(ST_HOT_ABORT).i32_const(0).i32_store()
    f.i32_const(ST_LOOP_COUNT).i32_const(0).i32_store()

    # ------------------------------------------------------------------
    # 2. Cold-start 1-time init vs Warm-start dirty-range reset
    # ------------------------------------------------------------------
    f.i32_const(ST_HWM_OBJ).i32_load().i32_eqz().if_()

    # Cold start (once per WASM instance): init non-zero default arenas
    f.i32_const(128).local_set(i_local)
    f.block()
    f.loop()
    f.local_get(i_local).i32_eqz().br_if(1)
    f.local_get(i_local).i32_const(1).i32_sub().local_tee(i_local)
    f.i32_const(3).i32_shl().i64_const(-1).i64_store(off=OBJ_RE_STR_BASE)
    f.local_get(i_local).i32_const(3).i32_shl().i64_const(-1).i64_store(off=FN_NAME_STR_BASE)
    f.local_get(i_local).i32_const(32).i32_lt_s().if_()
    f.local_get(i_local).i32_const(3).i32_shl().i64_const(-1).i64_store(off=FN_PROTO_BASE)
    f.end()
    f.br(0)
    f.end()
    f.end()
    f.i32_const(ST_HWM_OBJ).i32_const(1).i32_store()
    f.i32_const(ST_HWM_FN).i32_const(0).i32_store()
    f.i32_const(ST_HWM_STR).i32_const(0).i32_store()

    f.else_()

    # Warm start: reset ONLY dirty ranges from previous eval()
    # (a) Objects: OBJ_RE_STR_BASE (qwords = ceil(n_obj / 4), 0..128)
    f.i32_const(ST_HWM_OBJ).i32_load().i32_const(1).i32_sub()
    f.i32_const(3).i32_add().i32_const(2).i32_shr_s().local_tee(i_local)
    f.i32_const(128).i32_gt_s().if_()
    f.i32_const(128).local_set(i_local)
    f.end()
    f.block()
    f.loop()
    f.local_get(i_local).i32_const(0).i32_le_s().br_if(1)
    f.local_get(i_local).i32_const(1).i32_sub().local_tee(i_local)
    f.i32_const(3).i32_shl().i64_const(-1).i64_store(off=OBJ_RE_STR_BASE)
    f.br(0)
    f.end()
    f.end()

    # (b) Objects: OBJ_PFLAGS_BASE (16 B per object = 2 x i64.store(0), 0..512)
    f.i32_const(ST_HWM_OBJ).i32_load().i32_const(1).i32_sub().local_tee(i_local)
    f.i32_const(512).i32_gt_s().if_()
    f.i32_const(512).local_set(i_local)
    f.end()
    f.block()
    f.loop()
    f.local_get(i_local).i32_const(0).i32_le_s().br_if(1)
    f.local_get(i_local).i32_const(1).i32_sub().local_tee(i_local)
    f.i32_const(4).i32_shl().i64_const(0).i64_store(off=OBJ_PFLAGS_BASE)
    f.local_get(i_local).i32_const(4).i32_shl().i64_const(0).i64_store(off=OBJ_PFLAGS_BASE + 8)
    f.br(0)
    f.end()
    f.end()

    # (c) Functions: 0 .. min(ST_HWM_FN, 256) - 1
    f.i32_const(ST_HWM_FN).i32_load().local_tee(i_local)
    f.i32_const(256).i32_gt_s().if_()
    f.i32_const(256).local_set(i_local)
    f.end()
    f.block()
    f.loop()
    f.local_get(i_local).i32_const(0).i32_le_s().br_if(1)
    f.local_get(i_local).i32_const(1).i32_sub().local_tee(i_local)
    f.i32_const(2).i32_shl().i32_const(-1).i32_store(off=FN_NAME_STR_BASE)
    f.local_get(i_local).i32_const(1).i32_shl().i32_const(0).i32_store16(off=FN_END_PC_BASE)
    f.local_get(i_local).i32_const(0).i32_store8(off=FN_REST_BASE)
    f.local_get(i_local).i32_const(0).i32_store8(off=FN_IS_GEN_BASE)
    f.local_get(i_local).i32_const(0).i32_store8(off=FN_PURE_NUM_BASE)
    f.local_get(i_local).i32_const(128).i32_lt_s().if_()
    f.local_get(i_local).i32_const(0).i32_store8(off=FN_PLEN_BASE)
    f.end()
    f.local_get(i_local).i32_const(64).i32_lt_s().if_()
    f.local_get(i_local).i32_const(2).i32_shl().i32_const(-1).i32_store(off=FN_PROTO_BASE)
    f.end()
    f.br(0)
    f.end()
    f.end()

    # (d) Strings: STR_REGEX_FLAGS (qwords = ceil(n_str / 8), 0..64)
    f.i32_const(ST_HWM_STR).i32_load().i32_const(7).i32_add().i32_const(3).i32_shr_s().local_tee(i_local)
    f.i32_const(64).i32_gt_s().if_()
    f.i32_const(64).local_set(i_local)
    f.end()
    f.block()
    f.loop()
    f.local_get(i_local).i32_const(0).i32_le_s().br_if(1)
    f.local_get(i_local).i32_const(1).i32_sub().local_tee(i_local)
    f.i32_const(3).i32_shl().i64_const(0).i64_store(off=STR_REGEX_FLAGS)
    f.br(0)
    f.end()
    f.end()

    f.end()  # end cold/warm branch
