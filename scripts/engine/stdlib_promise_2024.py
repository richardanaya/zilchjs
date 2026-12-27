"""ES2021 Promise Combinator: Promise.any(arr).

Exact Wiring Instructions
-------------------------
1. `scripts/engine/layout.py`:
   - Add opcode (next free opcode):
       OP_PROM_ANY = <next_op>  # (arr) -> Promise resolving to first element (or undefined)
   - Add function index (before `FN_LEX`, shifting `FN_LEX..FN_EVAL` by +1):
       FN_STDLIB_PROMISE_ANY = <next_fn>

2. `scripts/engine/compiler_expr.py`:
   - In `Promise.<method>(...)` static method dispatch (alongside `Promise.all` / `Promise.race`):
     - Recognize `"any"` -> compile 1 arg, emit `OP_PROM_ANY`.

3. `scripts/engine/vm.py`:
   - Bump `NUM_OPS` by +1 and add dispatch entry for `OP_PROM_ANY`:
       `pop_a()` -> `f.local_get(VA).i32_trunc_f64_s().call(FN_STDLIB_PROMISE_ANY).local_set(K)`
       `push_val(lambda: f.i32_const(TAG_PROM), lambda: f.local_get(K).f64_convert_i32_s())`
       `br_dispatch(OP_PROM_ANY)`

4. `scripts/build-wasm.py`:
   - Import `build_stdlib_promise_any` from `engine.stdlib_promise_2024`.
   - Register in the Wasm function table at `FN_STDLIB_PROMISE_ANY`
     (right before `build_lex`), with type index `0` (`(i32) -> i32`).
"""

from .wasm_emit import WasmFunc, I32
from .layout import (
    TAG_UNDEF,
    TAG_PROM,
    ARR_LEN_BASE,
    ARR_OFF_BASE,
    ARR_ETAG_BASE,
    ARR_EVAL_BASE,
    ST_PROM_COUNT,
    PROM_TAG_BASE,
    PROM_VAL_BASE,
)


def build_stdlib_promise_any() -> WasmFunc:
    """stdlib_promise_any(arr_id: i32) -> i32: Promise.any(arr).

    If `ARR_LEN_BASE[arr_id] > 0`, unwraps element `0` (reading `PROM_TAG_BASE[p]`
    and `PROM_VAL_BASE[p]` if `TAG_PROM`, else using element `0` directly) and
    returns a newly allocated `TAG_PROM` with that value.
    If `len == 0`, returns a `TAG_PROM` resolved with `TAG_UNDEF`.
    """
    # params: 0=ARR_ID; locals: 1=LEN, 2=SOFF, 3=ETAG, 4=SRC_PID, 5=PID
    f = WasmFunc([I32], [I32], [(5, I32)])
    ARR_ID, LEN, SOFF, ETAG, SRC_PID, PID = range(6)

    # Read source array length
    f.i32_const(ARR_LEN_BASE).local_get(ARR_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)

    # Allocate result Promise (pid = ST_PROM_COUNT++)
    f.i32_const(ST_PROM_COUNT).i32_load().local_set(PID)
    f.i32_const(ST_PROM_COUNT).local_get(PID).i32_const(1).i32_add().i32_store()

    f.local_get(LEN).i32_const(0).i32_gt_s().if_()
    f.i32_const(ARR_OFF_BASE).local_get(ARR_ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(SOFF)
    f.i32_const(ARR_ETAG_BASE).local_get(SOFF).i32_add().i32_load8_u().local_set(ETAG)

    f.local_get(ETAG).i32_const(TAG_PROM).i32_eq().if_()
    # Unwrap Promise at index 0
    f.i32_const(ARR_EVAL_BASE).local_get(SOFF).i32_const(3).i32_shl().i32_add()
    f.f64_load().i32_trunc_f64_s().local_set(SRC_PID)
    f.i32_const(PROM_TAG_BASE).local_get(PID).i32_add()
    f.i32_const(PROM_TAG_BASE).local_get(SRC_PID).i32_add().i32_load8_u().i32_store8()
    f.i32_const(PROM_VAL_BASE).local_get(PID).i32_const(3).i32_shl().i32_add()
    f.i32_const(PROM_VAL_BASE).local_get(SRC_PID).i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.else_()
    # Use element 0 directly
    f.i32_const(PROM_TAG_BASE).local_get(PID).i32_add().local_get(ETAG).i32_store8()
    f.i32_const(PROM_VAL_BASE).local_get(PID).i32_const(3).i32_shl().i32_add()
    f.i32_const(ARR_EVAL_BASE).local_get(SOFF).i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.end()
    f.else_()
    # Empty array -> TAG_UNDEF
    f.i32_const(PROM_TAG_BASE).local_get(PID).i32_add().i32_const(TAG_UNDEF).i32_store8()
    f.i32_const(PROM_VAL_BASE).local_get(PID).i32_const(3).i32_shl().i32_add().f64_const(0.0).f64_store()
    f.end()

    f.local_get(PID)
    return f
