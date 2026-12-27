"""ES6 Generators minimal core: function* declarations/expressions, yield expr,
.next(arg) returning { value, done }, and for (let x of gen()).

Architecture
------------
Uses a compact DOD Generator Table in unused Page 3 space (0x2E000..0x2EAFF,
zero overlaps with TypedArray/Bind/Proxy/Accessor/Label slabs) supporting up to
8 concurrent generators (`GEN_MAX = 8`), each with up to 32 saved frame slots
(`GEN_MAX_STACK = 32` for params + locals + live operand stack).

When a `function*` is called:
  - Instead of entering its bytecode immediately, `stdlib_gen_new` allocates a
    generator slot, copies the call arguments into `GEN_STAG`/`GEN_SVAL`, sets
    `GEN_PC = FN_PC[fn_idx]`, `GEN_STATE = GEN_SUSPENDED_START (0)`, and pushes
    `(TAG_GEN, gen_id)`.

When `gen.next(arg)` is called:
  - If `GEN_STATE == GEN_COMPLETED (3)`, returns `{ value: undefined, done: true }`.
  - Otherwise, pushes a normal VM call frame with `GEN_CALL_ID[csp] = gen_id`,
    restores the generator's saved stack onto `BP..SP`, pushes `arg` (or
    `undefined`) if resuming from `GEN_SUSPENDED_YIELD (1)`, and jumps to `GEN_PC`.

When `OP_YIELD` executes inside a generator:
  - Pops the yielded value `(TA, VA)`.
  - Saves `(PC, BP..SP)` into the generator's DOD slot (`GEN_STATE = 1`).
  - Wraps `(TA, VA)` in `{ value, done: false }` via `stdlib_gen_result`.
  - Tears down the call frame and returns the result object to `.next()`'s caller.

When `OP_RET` executes inside a generator:
  - Marks `GEN_STATE = GEN_COMPLETED (3)` and clears `GEN_CALL_ID[csp] = 0xFF`.
  - Wraps the return value `(TA, VA)` in `{ value, done: true }` via
    `stdlib_gen_result` before normal frame teardown.

When `for (let x of gen())` runs:
  - `OP_FOR_OF_NEXT` detects `TAG_GEN` and uses a 2-phase protocol in the
    existing `idx` stack slot (0 = invoke next & rewind PC by 4; 1 = inspect
    returned `{ value, done }` object, assign `sym = value` or exit loop).

Exact Wiring Instructions
-------------------------
1. `scripts/engine/layout.py`:
   - Add tag:
       TAG_GEN = 14
   - Add Page 1 counter (clear to 0 in `build_eval`):
       ST_GEN_COUNT = 0xFEF4
   - Add Page 3 DOD tables (0x2E000..0x2EAFF):
       FN_IS_GEN_BASE = 0x2E000  # u8[256]
       GEN_STATE_BASE = 0x2E100  # u8[8]
       GEN_FN_BASE    = 0x2E108  # u8[8]
       GEN_CLOS_BASE  = 0x2E110  # u8[8]
       GEN_TTAG_BASE  = 0x2E118  # u8[8]
       GEN_PC_BASE    = 0x2E120  # u32[8]
       GEN_SLEN_BASE  = 0x2E140  # u32[8]
       GEN_TVAL_BASE  = 0x2E160  # f64[8]
       GEN_CALL_ID    = 0x2E1A0  # u8[64]
       GEN_SCRATCH    = 0x2E1E0  # u8[16]
       GEN_STAG_BASE  = 0x2E200  # u8[256]  (8 * 32)
       GEN_SVAL_BASE  = 0x2E300  # f64[256] (8 * 32)
   - Add token & opcode:
       TK_YIELD = 89
       OP_YIELD = 173
   - Add function indices (before `FN_LEX`, shifting `FN_LEX..FN_EVAL` by +4):
       FN_STDLIB_GEN_NEW     = 137
       FN_STDLIB_GEN_RESULT  = 138
       FN_STDLIB_GEN_SAVE    = 139
       FN_STDLIB_GEN_RESTORE = 140

2. `scripts/engine/lexer.py`:
   - Recognize keyword `"yield"` -> emit `TK_YIELD`.

3. `scripts/engine/compiler_stmt.py` & `scripts/engine/compiler_expr.py`:
   - In `function` declaration (`compiler_stmt.py`) and `function` expression
     (`compiler_expr.py`): after consuming `TK_FUNCTION`, check if the next
     token is `TK_STAR`. If so, consume `TK_STAR` and store `1` into
     `FN_IS_GEN_BASE[fn_idx]` (else `0`).
   - In `compiler_expr.py` (assignment/unary expression level):
     if current token is `TK_YIELD`, consume it; if followed by an expression
     (not `;`, `}`, `)`, `,`, `]`, `EOF`), compile the expression, else emit
     `OP_PUSH_UNDEF`; then emit `OP_YIELD`.

4. `scripts/engine/vm.py`:
   - Initialize `GEN_CALL_ID[0..63] = 0xFF` at VM startup (or on each normal
     call frame push, set `GEN_CALL_ID[csp] = 0xFF`).
   - In `OP_CALL` (28) and `OP_CALL_VAL` (56): call `emit_vm_gen_call_intercept`
     before pushing a normal call frame.
   - In `OP_CALL_METH` (61): when `recv_tag == TAG_GEN`, call `emit_vm_gen_next`.
   - In `OP_RET` (29): right after `CSP -= 1`, call `emit_vm_gen_ret`.
   - In `OP_FOR_OF_NEXT` (85): right after reading `PSYM` and `IDX` (exit_pc),
     call `emit_vm_for_of_gen`.
   - Add opcode dispatch entry `173: OP_YIELD` calling `emit_vm_yield` (and bump
     `NUM_OPS` by +1).

5. `scripts/build-wasm.py`:
   - Import `build_gen_new`, `build_gen_result`, `build_gen_save`,
     `build_gen_restore` from `engine.stdlib_generator`.
   - Append them to the Wasm function table at indices `FN_STDLIB_GEN_NEW`..
     `FN_STDLIB_GEN_RESTORE` (right before `build_lex`).
   - Clear `ST_GEN_COUNT` to 0 in `build_eval` (and clear `FN_IS_GEN_BASE`
     entries when allocating functions).
"""

from .wasm_emit import WasmFunc, I32, F64
from .layout import *

# Standalone defaults so this module can be imported & verified before layout.py is patched.
ST_GEN_COUNT   = globals().get("ST_GEN_COUNT",   0xFEF4)
FN_IS_GEN_BASE = globals().get("FN_IS_GEN_BASE", 0x2E000)
GEN_STATE_BASE = globals().get("GEN_STATE_BASE", 0x2E100)
GEN_FN_BASE    = globals().get("GEN_FN_BASE",    0x2E108)
GEN_CLOS_BASE  = globals().get("GEN_CLOS_BASE",  0x2E110)
GEN_TTAG_BASE  = globals().get("GEN_TTAG_BASE",  0x2E118)
GEN_PC_BASE    = globals().get("GEN_PC_BASE",    0x2E120)
GEN_SLEN_BASE  = globals().get("GEN_SLEN_BASE",  0x2E140)
GEN_TVAL_BASE  = globals().get("GEN_TVAL_BASE",  0x2E160)
GEN_CALL_ID    = globals().get("GEN_CALL_ID",    0x2E1A0)
GEN_SCRATCH    = globals().get("GEN_SCRATCH",    0x2E1E0)
GEN_STAG_BASE  = globals().get("GEN_STAG_BASE",  0x2E200)
GEN_SVAL_BASE  = globals().get("GEN_SVAL_BASE",  0x2E300)

TAG_GEN  = globals().get("TAG_GEN",  14)
TK_YIELD = globals().get("TK_YIELD", 89)
OP_YIELD = globals().get("OP_YIELD", 173)

FN_STDLIB_GEN_NEW     = globals().get("FN_STDLIB_GEN_NEW",     137)
FN_STDLIB_GEN_RESULT  = globals().get("FN_STDLIB_GEN_RESULT",  138)
FN_STDLIB_GEN_SAVE    = globals().get("FN_STDLIB_GEN_SAVE",    139)
FN_STDLIB_GEN_RESTORE = globals().get("FN_STDLIB_GEN_RESTORE", 140)

GEN_MAX       = 8
GEN_MAX_STACK = 32

GEN_SUSPENDED_START = 0
GEN_SUSPENDED_YIELD = 1
GEN_EXECUTING       = 2
GEN_COMPLETED       = 3
GEN_NO_FRAME        = 0xFF


# ---------------------------------------------------------------------------
# Wasm Helper Functions (registered in build-wasm.py)
# ---------------------------------------------------------------------------

def build_gen_new() -> WasmFunc:
    """stdlib_gen_new(fn_idx: i32, clos: i32, this_tag: i32, this_val: f64,
                      arg_sp: i32, argc: i32) -> i32.

    Allocates a generator slot (0..7), initializes its metadata and entry PC,
    copies `argc` arguments from the VM stack starting at `arg_sp` into the
    generator's saved stack slab, pads omitted parameters with TAG_UNDEF up to
    FN_ARGC[fn_idx], and returns `gen_id`.
    """
    # params: 0=FN, 1=CLOS, 2=TTAG, 3=TVAL(f64), 4=ARGSP, 5=ARGC
    # locals: 6=GID, 7=BASE, 8=K, 9=FNARGC, 10=TOTAL
    f = WasmFunc([I32, I32, I32, F64, I32, I32], [I32], [(5, I32)])
    FN, CLOS, TTAG, TVAL, ARGSP, ARGC = 0, 1, 2, 3, 4, 5
    GID, BASE, K, FNARGC, TOTAL = 6, 7, 8, 9, 10

    # gid = ST_GEN_COUNT & 7; ST_GEN_COUNT += 1
    f.i32_const(ST_GEN_COUNT).i32_load().i32_const(GEN_MAX - 1).i32_and().local_set(GID)
    f.i32_const(ST_GEN_COUNT).local_get(GID).i32_const(1).i32_add().i32_store()

    # Store metadata
    f.i32_const(GEN_STATE_BASE).local_get(GID).i32_add().i32_const(GEN_SUSPENDED_START).i32_store8()
    f.i32_const(GEN_FN_BASE).local_get(GID).i32_add().local_get(FN).i32_store8()
    f.i32_const(GEN_CLOS_BASE).local_get(GID).i32_add().local_get(CLOS).i32_store8()
    f.i32_const(GEN_TTAG_BASE).local_get(GID).i32_add().local_get(TTAG).i32_store8()
    f.i32_const(GEN_TVAL_BASE).local_get(GID).i32_const(3).i32_shl().i32_add().local_get(TVAL).f64_store()

    # Entry PC = u16(FN_PC_BASE[fn_idx * 2])
    f.i32_const(GEN_PC_BASE).local_get(GID).i32_const(2).i32_shl().i32_add()
    f.i32_const(FN_PC_BASE).local_get(FN).i32_const(1).i32_shl().i32_add().i32_load8_u()
    f.i32_const(FN_PC_BASE + 1).local_get(FN).i32_const(1).i32_shl().i32_add().i32_load8_u()
    f.i32_const(8).i32_shl().i32_or().i32_store()

    # BASE = gid * 32
    f.local_get(GID).i32_const(5).i32_shl().local_set(BASE)
    f.i32_const(FN_ARGC_BASE).local_get(FN).i32_add().i32_load8_u().local_set(FNARGC)

    # Copy passed args (clamped to GEN_MAX_STACK)
    f.i32_const(0).local_set(K)
    f.block().loop()
    f.local_get(K).local_get(ARGC).i32_ge_s().br_if(1)
    f.local_get(K).i32_const(GEN_MAX_STACK).i32_ge_s().br_if(1)
    f.i32_const(GEN_STAG_BASE).local_get(BASE).local_get(K).i32_add().i32_add()
    f.i32_const(TAG_STACK_BASE).local_get(ARGSP).local_get(K).i32_add().i32_add().i32_load8_u().i32_store8()
    f.i32_const(GEN_SVAL_BASE).local_get(BASE).local_get(K).i32_add().i32_const(3).i32_shl().i32_add()
    f.i32_const(VAL_STACK_BASE).local_get(ARGSP).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()

    # Pad omitted parameters with TAG_UNDEF
    f.block().loop()
    f.local_get(K).local_get(FNARGC).i32_ge_s().br_if(1)
    f.local_get(K).i32_const(GEN_MAX_STACK).i32_ge_s().br_if(1)
    f.i32_const(GEN_STAG_BASE).local_get(BASE).local_get(K).i32_add().i32_add().i32_const(TAG_UNDEF).i32_store8()
    f.i32_const(GEN_SVAL_BASE).local_get(BASE).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_const(0.0).f64_store()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()

    # GEN_SLEN[gid] = K
    f.local_get(K).local_set(TOTAL)
    f.i32_const(GEN_SLEN_BASE).local_get(GID).i32_const(2).i32_shl().i32_add().local_get(TOTAL).i32_store()

    f.local_get(GID)
    return f


def build_gen_result() -> WasmFunc:
    """stdlib_gen_result(val_tag: i32, val_f64: f64, is_done: i32) -> i32.

    Allocates and returns a JS object `{ value: (val_tag, val_f64), done: Boolean(is_done) }`.
    """
    # params: 0=VTAG, 1=VVAL(f64), 2=DONE; locals: 3=OBJ, 4=BASE, 5=SYM
    f = WasmFunc([I32, F64, I32], [I32], [(3, I32)])
    VTAG, VVAL, DONE, OBJ, BASE, SYM = 0, 1, 2, 3, 4, 5

    f.i32_const(-1).call(FN_LEAF_ALLOC_OBJ).local_set(OBJ)
    f.local_get(OBJ).i32_const(4).i32_shl().local_set(BASE)  # obj_id * 16

    def intern_literal(name: str):
        for idx, ch in enumerate(name.encode("ascii")):
            f.i32_const(GEN_SCRATCH + idx).i32_const(ch).i32_store8()
        f.i32_const(GEN_SCRATCH).i32_const(len(name)).call(FN_INTERN_IDENT).local_set(SYM)

    # Property 0: "value"
    intern_literal("value")
    f.i32_const(OBJ_PKEY_BASE).local_get(BASE).i32_add().local_get(SYM).i32_store8()
    f.i32_const(OBJ_PTAG_BASE).local_get(BASE).i32_add().local_get(VTAG).i32_store8()
    f.i32_const(OBJ_PVAL_BASE).local_get(BASE).i32_const(3).i32_shl().i32_add().local_get(VVAL).f64_store()

    # Property 1: "done"
    intern_literal("done")
    f.i32_const(OBJ_PKEY_BASE).local_get(BASE).i32_const(1).i32_add().i32_add().local_get(SYM).i32_store8()
    f.i32_const(OBJ_PTAG_BASE).local_get(BASE).i32_const(1).i32_add().i32_add().i32_const(TAG_BOOL).i32_store8()
    f.i32_const(OBJ_PVAL_BASE).local_get(BASE).i32_const(1).i32_add().i32_const(3).i32_shl().i32_add()
    f.local_get(DONE).i32_const(0).i32_ne().f64_convert_i32_s().f64_store()

    # OBJ_LEN[obj] = 2
    f.i32_const(OBJ_LEN_BASE).local_get(OBJ).i32_const(2).i32_shl().i32_add().i32_const(2).i32_store()

    f.local_get(OBJ)
    return f


def build_gen_save() -> WasmFunc:
    """stdlib_gen_save(gid: i32, pc: i32, bp: i32, sp: i32) -> ().

    Suspends generator `gid` at `pc` by copying its active VM frame slice
    `[bp .. sp)` into `GEN_STAG[gid*32..]` / `GEN_SVAL[gid*32..]`.
    """
    # params: 0=GID, 1=PC, 2=BP, 3=SP; locals: 4=BASE, 5=SLEN, 6=K
    f = WasmFunc([I32, I32, I32, I32], [], [(3, I32)])
    GID, PC, BP, SP, BASE, SLEN, K = 0, 1, 2, 3, 4, 5, 6

    f.i32_const(GEN_STATE_BASE).local_get(GID).i32_add().i32_const(GEN_SUSPENDED_YIELD).i32_store8()
    f.i32_const(GEN_PC_BASE).local_get(GID).i32_const(2).i32_shl().i32_add().local_get(PC).i32_store()

    f.local_get(SP).local_get(BP).i32_sub().local_set(SLEN)
    f.local_get(SLEN).i32_const(0).i32_lt_s().if_()
    f.i32_const(0).local_set(SLEN)
    f.end()
    f.local_get(SLEN).i32_const(GEN_MAX_STACK).i32_gt_s().if_()
    f.i32_const(GEN_MAX_STACK).local_set(SLEN)
    f.end()
    f.i32_const(GEN_SLEN_BASE).local_get(GID).i32_const(2).i32_shl().i32_add().local_get(SLEN).i32_store()

    f.local_get(GID).i32_const(5).i32_shl().local_set(BASE)
    f.i32_const(0).local_set(K)
    f.block().loop()
    f.local_get(K).local_get(SLEN).i32_ge_s().br_if(1)
    f.i32_const(GEN_STAG_BASE).local_get(BASE).local_get(K).i32_add().i32_add()
    f.i32_const(TAG_STACK_BASE).local_get(BP).local_get(K).i32_add().i32_add().i32_load8_u().i32_store8()
    f.i32_const(GEN_SVAL_BASE).local_get(BASE).local_get(K).i32_add().i32_const(3).i32_shl().i32_add()
    f.i32_const(VAL_STACK_BASE).local_get(BP).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()
    return f


def build_gen_restore() -> WasmFunc:
    """stdlib_gen_restore(gid: i32, bp: i32) -> i32.

    Restores generator `gid`'s saved frame slice onto the VM stack starting at
    `bp`, marks `GEN_STATE = GEN_EXECUTING`, and returns the new `SP = bp + slen`.
    """
    # params: 0=GID, 1=BP; locals: 2=BASE, 3=SLEN, 4=K
    f = WasmFunc([I32, I32], [I32], [(3, I32)])
    GID, BP, BASE, SLEN, K = 0, 1, 2, 3, 4

    f.i32_const(GEN_STATE_BASE).local_get(GID).i32_add().i32_const(GEN_EXECUTING).i32_store8()
    f.i32_const(GEN_SLEN_BASE).local_get(GID).i32_const(2).i32_shl().i32_add().i32_load().local_set(SLEN)
    f.local_get(GID).i32_const(5).i32_shl().local_set(BASE)

    f.i32_const(0).local_set(K)
    f.block().loop()
    f.local_get(K).local_get(SLEN).i32_ge_s().br_if(1)
    f.i32_const(TAG_STACK_BASE).local_get(BP).local_get(K).i32_add().i32_add()
    f.i32_const(GEN_STAG_BASE).local_get(BASE).local_get(K).i32_add().i32_add().i32_load8_u().i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(BP).local_get(K).i32_add().i32_const(3).i32_shl().i32_add()
    f.i32_const(GEN_SVAL_BASE).local_get(BASE).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()

    f.local_get(BP).local_get(SLEN).i32_add()
    return f


# ---------------------------------------------------------------------------
# VM Dispatch Helpers (to be called from build_vm_exec() in vm.py)
# ---------------------------------------------------------------------------

def emit_vm_gen_call_intercept(f: WasmFunc, L: dict, callee_slot_local: int,
                               fn_idx_local: int, clos_local: int,
                               this_tag_local: int, this_val_local: int,
                               argc_local: int, push_val, br_dispatch_fn,
                               opcode_num: int):
    """Insert in OP_CALL / OP_CALL_VAL before pushing a normal call frame.

    If `FN_IS_GEN_BASE[fn_idx] != 0`, allocates a suspended generator object,
    pops the call arguments, pushes `(TAG_GEN, gid)`, and dispatches.
    """
    SP, K = L["SP"], L["K"]
    f.i32_const(FN_IS_GEN_BASE).local_get(fn_idx_local).i32_add().i32_load8_u().if_()
    f.local_get(fn_idx_local)
    f.local_get(clos_local)
    f.local_get(this_tag_local)
    f.local_get(this_val_local)
    f.local_get(callee_slot_local).i32_const(1).i32_add()
    f.local_get(argc_local)
    f.call(FN_STDLIB_GEN_NEW).local_set(K)
    f.local_get(callee_slot_local).local_set(SP)
    push_val(lambda: f.i32_const(TAG_GEN), lambda: f.local_get(K).f64_convert_i32_s())
    br_dispatch_fn(opcode_num)
    f.end()


def emit_vm_gen_next(f: WasmFunc, L: dict, recv_slot_local: int, gid_local: int,
                     argc_local: int, push_val, br_dispatch_fn, opcode_num: int = 61):
    """Insert in OP_CALL_METH when `recv_tag == TAG_GEN` (handles `gen.next(arg)`).

    Expects:
      - `recv_slot_local`: stack index of the generator receiver
      - `gid_local`: generator id (0..7)
      - `argc_local`: number of arguments passed to `.next(...)`
    """
    PC, SP, CSP, SSP = L["PC"], L["SP"], L["CSP"], L["SSP"]
    CLOS, THIST, THISV = L["CLOS"], L["THIST"], L["THISV"]
    TA, VA, TB, K = L["TA"], L["VA"], L["TB"], L["K"]

    # Check if already completed
    f.i32_const(GEN_STATE_BASE).local_get(gid_local).i32_add().i32_load8_u().local_set(TB)
    f.local_get(TB).i32_const(GEN_COMPLETED).i32_eq().if_()
    f.i32_const(TAG_UNDEF).f64_const(0.0).i32_const(1).call(FN_STDLIB_GEN_RESULT).local_set(K)
    f.local_get(recv_slot_local).local_set(SP)
    push_val(lambda: f.i32_const(TAG_OBJ), lambda: f.local_get(K).f64_convert_i32_s())
    br_dispatch_fn(opcode_num)
    f.end()

    # Capture optional `.next(arg)` value into (TA, VA) before overwriting stack
    f.local_get(argc_local).i32_const(0).i32_gt_s().if_()
    f.i32_const(TAG_STACK_BASE).local_get(recv_slot_local).i32_const(1).i32_add().i32_add().i32_load8_u().local_set(TA)
    f.i32_const(VAL_STACK_BASE).local_get(recv_slot_local).i32_const(1).i32_add().i32_const(3).i32_shl().i32_add().f64_load().local_set(VA)
    f.else_()
    f.i32_const(TAG_UNDEF).local_set(TA)
    f.f64_const(0.0).local_set(VA)
    f.end()

    # Save caller frame and tag this CSP slot with gid
    f.i32_const(CALL_RET_PC).local_get(CSP).i32_const(2).i32_shl().i32_add().local_get(PC).i32_store()
    f.i32_const(CALL_OLD_BP).local_get(CSP).i32_const(2).i32_shl().i32_add().local_get(SSP).i32_store()
    f.i32_const(CALL_OLD_SP).local_get(CSP).i32_const(2).i32_shl().i32_add().local_get(recv_slot_local).i32_store()
    f.i32_const(CALL_OLD_CLOS).local_get(CSP).i32_add().local_get(CLOS).i32_store8()
    f.i32_const(CALL_IS_NEW).local_get(CSP).i32_add().i32_const(0).i32_store8()
    f.i32_const(CALL_THIS_TAG).local_get(CSP).i32_add().local_get(THIST).i32_store8()
    f.i32_const(CALL_THIS_VAL).local_get(CSP).i32_const(3).i32_shl().i32_add().local_get(THISV).f64_store()
    f.i32_const(GEN_CALL_ID).local_get(CSP).i32_add().local_get(gid_local).i32_store8()
    f.i32_const(CALL_FAST_BASE).local_get(CSP).i32_add().i32_const(0).i32_store8()
    f.local_get(CSP).i32_const(1).i32_add().local_set(CSP)

    # Restore generator frame at BP = recv_slot + 1
    f.local_get(recv_slot_local).i32_const(1).i32_add().local_set(SSP)
    f.local_get(gid_local).local_get(SSP).call(FN_STDLIB_GEN_RESTORE).local_set(SP)

    # If resuming from OP_YIELD, push the `.next(arg)` value as the yield result
    f.local_get(TB).i32_const(GEN_SUSPENDED_YIELD).i32_eq().if_()
    push_val(lambda: f.local_get(TA), lambda: f.local_get(VA))
    f.end()

    # Restore generator closure, `this`, and PC
    f.i32_const(GEN_CLOS_BASE).local_get(gid_local).i32_add().i32_load8_u().local_set(CLOS)
    f.i32_const(GEN_TTAG_BASE).local_get(gid_local).i32_add().i32_load8_u().local_set(THIST)
    f.i32_const(GEN_TVAL_BASE).local_get(gid_local).i32_const(3).i32_shl().i32_add().f64_load().local_set(THISV)
    f.i32_const(GEN_PC_BASE).local_get(gid_local).i32_const(2).i32_shl().i32_add().i32_load().local_set(PC)
    br_dispatch_fn(opcode_num)


def emit_vm_yield(f: WasmFunc, L: dict, pop_a, push_val, br_dispatch_fn):
    """VM handler for OP_YIELD (173): suspends active generator and returns `{ value, done: false }`."""
    PC, SP, CSP, SSP = L["PC"], L["SP"], L["CSP"], L["SSP"]
    CLOS, THIST, THISV = L["CLOS"], L["THIST"], L["THISV"]
    TA, VA, IDX, K = L["TA"], L["VA"], L["IDX"], L["K"]

    pop_a()  # yielded value -> (TA, VA)
    f.local_get(CSP).i32_const(1).i32_sub().local_set(CSP)
    f.i32_const(GEN_CALL_ID).local_get(CSP).i32_add().i32_load8_u().local_set(K)
    f.i32_const(GEN_CALL_ID).local_get(CSP).i32_add().i32_const(GEN_NO_FRAME).i32_store8()

    # Save generator state (PC, BP..SP)
    f.local_get(K).local_get(PC).local_get(SSP).local_get(SP).call(FN_STDLIB_GEN_SAVE)

    # Build { value: (TA, VA), done: false }
    f.local_get(TA).local_get(VA).i32_const(0).call(FN_STDLIB_GEN_RESULT).local_set(K)

    # Tear down caller frame
    f.i32_const(CALL_OLD_CLOS).local_get(CSP).i32_add().i32_load8_u().local_set(CLOS)
    f.i32_const(CALL_THIS_TAG).local_get(CSP).i32_add().i32_load8_u().local_set(THIST)
    f.i32_const(CALL_THIS_VAL).local_get(CSP).i32_const(3).i32_shl().i32_add().f64_load().local_set(THISV)
    f.local_get(CSP).i32_const(2).i32_shl().local_set(IDX)
    f.i32_const(CALL_RET_PC).local_get(IDX).i32_add().i32_load().local_set(PC)
    f.i32_const(CALL_OLD_BP).local_get(IDX).i32_add().i32_load().local_set(SSP)
    f.i32_const(CALL_OLD_SP).local_get(IDX).i32_add().i32_load().local_set(SP)
    push_val(lambda: f.i32_const(TAG_OBJ), lambda: f.local_get(K).f64_convert_i32_s())
    br_dispatch_fn(OP_YIELD)


def emit_vm_gen_ret(f: WasmFunc, L: dict):
    """Insert in OP_RET right after `CSP -= 1`.

    If the returning frame belongs to a generator (`GEN_CALL_ID[CSP] != 0xFF`),
    marks the generator COMPLETED and wraps `(TA, VA)` in `{ value, done: true }`.
    """
    CSP, TA, VA, K = L["CSP"], L["TA"], L["VA"], L["K"]
    f.i32_const(GEN_CALL_ID).local_get(CSP).i32_add().i32_load8_u().local_tee(K)
    f.i32_const(GEN_NO_FRAME).i32_ne().if_()
    f.i32_const(GEN_STATE_BASE).local_get(K).i32_add().i32_const(GEN_COMPLETED).i32_store8()
    f.i32_const(GEN_CALL_ID).local_get(CSP).i32_add().i32_const(GEN_NO_FRAME).i32_store8()
    f.local_get(TA).local_get(VA).i32_const(1).call(FN_STDLIB_GEN_RESULT).local_set(K)
    f.i32_const(TAG_OBJ).local_set(TA)
    f.local_get(K).f64_convert_i32_s().local_set(VA)
    f.end()


def emit_vm_for_of_gen(f: WasmFunc, L: dict, br_dispatch_fn):
    """Insert in OP_FOR_OF_NEXT (85) right after reading PSYM (sym) and IDX (exit_pc).

    Handles `for (let x of gen())` using a 2-phase protocol in the `idx` slot:
      - Phase 0 (idx == 0): if generator is completed, exit loop; else set idx=1,
        rewind PC by 4 bytes so OP_FOR_OF_NEXT re-runs on return, and resume
        the generator with CALL_OLD_SP = SP (so `{ value, done }` lands at SP).
      - Phase 1 (idx == 1): pop `{ value, done }` from top of stack, reset idx=0;
        if `done` (prop 1) is truthy, pop (gen, idx) and jump to exit_pc; else
        store `value` (prop 0) into VAR[PSYM] and enter the loop body.
    """
    PC, SP, CSP, SSP = L["PC"], L["SP"], L["CSP"], L["SSP"]
    CLOS, THIST, THISV = L["CLOS"], L["THIST"], L["THISV"]
    PSYM, IDX, RESI, K, ARGC, TB = L["PSYM"], L["IDX"], L["RESI"], L["K"], L["ARGC"], L["TB"]

    # Check if we are in Phase 1 (top of stack is { value, done } above idx==1 and TAG_GEN)
    # or Phase 0 (top of stack is idx==0 above TAG_GEN).
    # In Phase 0: SP-2 is TAG_GEN, SP-1 is idx (0.0).
    # In Phase 1: SP-3 is TAG_GEN, SP-2 is idx (1.0), SP-1 is result obj.
    f.local_get(SP).i32_const(3).i32_ge_s().if_()
    f.i32_const(TAG_STACK_BASE).local_get(SP).i32_const(3).i32_sub().i32_add().i32_load8_u()
    f.i32_const(TAG_GEN).i32_eq()
    f.i32_const(VAL_STACK_BASE).local_get(SP).i32_const(2).i32_sub().i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s()
    f.i32_const(1).i32_eq().i32_and().if_()
    # --- Phase 1: inspect { value, done } at SP-1 ---
    f.local_get(SP).i32_const(1).i32_sub().local_set(SP)
    f.i32_const(VAL_STACK_BASE).local_get(SP).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ARGC)
    # Reset idx slot (SP-1) back to 0.0
    f.i32_const(VAL_STACK_BASE).local_get(SP).i32_const(1).i32_sub().i32_const(3).i32_shl().i32_add().f64_const(0.0).f64_store()
    # Prop 1 of result obj is `done` (slot = obj_id * 16 + 1)
    f.local_get(ARGC).i32_const(4).i32_shl().local_set(RESI)
    f.i32_const(OBJ_PVAL_BASE).local_get(RESI).i32_const(1).i32_add().i32_const(3).i32_shl().i32_add().f64_load()
    f.f64_const(0.0).f64_ne().if_()
    # done === true -> pop (gen, idx) and jump to exit_pc
    f.local_get(SP).i32_const(2).i32_sub().local_set(SP)
    f.local_get(IDX).local_set(PC)
    f.else_()
    # done === false -> VAR[PSYM] = prop 0 (`value`)
    f.i32_const(VAR_TAG_BASE).local_get(PSYM).i32_add()
    f.i32_const(OBJ_PTAG_BASE).local_get(RESI).i32_add().i32_load8_u().i32_store8()
    f.i32_const(VAR_VAL_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add()
    f.i32_const(OBJ_PVAL_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.end()
    br_dispatch_fn(85)
    f.end().end()

    # --- Phase 0: check if iterable at SP-2 is TAG_GEN ---
    f.i32_const(TAG_STACK_BASE).local_get(SP).i32_const(2).i32_sub().i32_add().i32_load8_u()
    f.i32_const(TAG_GEN).i32_eq().if_()
    f.i32_const(VAL_STACK_BASE).local_get(SP).i32_const(2).i32_sub().i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(K)
    f.i32_const(GEN_STATE_BASE).local_get(K).i32_add().i32_load8_u().local_set(TB)
    f.local_get(TB).i32_const(GEN_COMPLETED).i32_eq().if_()
    f.local_get(SP).i32_const(2).i32_sub().local_set(SP)
    f.local_get(IDX).local_set(PC)
    br_dispatch_fn(85)
    f.end()
    # Mark idx = 1.0 and rewind PC by 4 bytes (OP_FOR_OF_NEXT + u8 sym + u16 exit_pc)
    f.i32_const(VAL_STACK_BASE).local_get(SP).i32_const(1).i32_sub().i32_const(3).i32_shl().i32_add().f64_const(1.0).f64_store()
    f.local_get(PC).i32_const(4).i32_sub().local_set(PC)
    # Push frame so generator's { value, done } lands at current SP
    f.i32_const(CALL_RET_PC).local_get(CSP).i32_const(2).i32_shl().i32_add().local_get(PC).i32_store()
    f.i32_const(CALL_OLD_BP).local_get(CSP).i32_const(2).i32_shl().i32_add().local_get(SSP).i32_store()
    f.i32_const(CALL_OLD_SP).local_get(CSP).i32_const(2).i32_shl().i32_add().local_get(SP).i32_store()
    f.i32_const(CALL_OLD_CLOS).local_get(CSP).i32_add().local_get(CLOS).i32_store8()
    f.i32_const(CALL_IS_NEW).local_get(CSP).i32_add().i32_const(0).i32_store8()
    f.i32_const(CALL_THIS_TAG).local_get(CSP).i32_add().local_get(THIST).i32_store8()
    f.i32_const(CALL_THIS_VAL).local_get(CSP).i32_const(3).i32_shl().i32_add().local_get(THISV).f64_store()
    f.i32_const(GEN_CALL_ID).local_get(CSP).i32_add().local_get(K).i32_store8()
    f.i32_const(CALL_FAST_BASE).local_get(CSP).i32_add().i32_const(0).i32_store8()
    f.local_get(CSP).i32_const(1).i32_add().local_set(CSP)
    # Restore generator frame at BP = SP
    f.local_get(SP).local_set(SSP)
    f.local_get(K).local_get(SSP).call(FN_STDLIB_GEN_RESTORE).local_set(SP)
    # If resuming from yield, push undefined as the yield expression result
    f.local_get(TB).i32_const(GEN_SUSPENDED_YIELD).i32_eq().if_()
    f.i32_const(TAG_STACK_BASE).local_get(SP).i32_add().i32_const(TAG_UNDEF).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(SP).i32_const(3).i32_shl().i32_add().f64_const(0.0).f64_store()
    f.local_get(SP).i32_const(1).i32_add().local_set(SP)
    f.end()
    # Restore generator closure, `this`, and PC
    f.i32_const(GEN_CLOS_BASE).local_get(K).i32_add().i32_load8_u().local_set(CLOS)
    f.i32_const(GEN_TTAG_BASE).local_get(K).i32_add().i32_load8_u().local_set(THIST)
    f.i32_const(GEN_TVAL_BASE).local_get(K).i32_const(3).i32_shl().i32_add().f64_load().local_set(THISV)
    f.i32_const(GEN_PC_BASE).local_get(K).i32_const(2).i32_shl().i32_add().i32_load().local_set(PC)
    br_dispatch_fn(85, 1)
    f.end()
