"""
Function.prototype.bind(thisArg, ...boundArgs) implementation for zerolang-js-wasm.

Bound functions are represented as TAG_FN values with payload `256 + bind_id`
(0..127 = plain fn_idx, 128..255 = closure 128+clos_id, 256+ = bound fn).
Supports up to 16 bound functions, each with up to 8 bound arguments.
"""
from .wasm_emit import WasmFunc, I32, F64
from .layout import *

# --- DOD Memory Layout for Bound Functions (zero overlaps with layout.py) ---
# Counter in Page 1 right after ST_HEAP_PTR (0xFEE0..0xFEE3):
ST_BIND_COUNT  = 0xFEE4   # u32 (0xFEE4..0xFEE7)

# Bound-function tables in Page 3 (0x2F000..0x2F57F, well below 0x2FE00 arguments slab):
BIND_FN_BASE   = 0x2F000  # i32[16]  (64 B:   0x2F000..0x2F03F) target TAG_FN payload
BIND_TTAG_BASE = 0x2F040  # u8[16]   (16 B:   0x2F040..0x2F04F) bound `this` tag
BIND_ARGC_BASE = 0x2F050  # u8[16]   (16 B:   0x2F050..0x2F05F) bound arg count (0..8)
BIND_TVAL_BASE = 0x2F080  # f64[16]  (128 B:  0x2F080..0x2F0FF) bound `this` value
BIND_ATAG_BASE = 0x2F100  # u8[128]  (128 B:  0x2F100..0x2F17F) bound arg tags (16 * 8)
BIND_AVAL_BASE = 0x2F180  # f64[128] (1024 B: 0x2F180..0x2F57F) bound arg vals (16 * 8)

BIND_MAX_ARGS  = 8
BIND_TAG_BASE  = 256


def build_stdlib_fn_bind() -> WasmFunc:
    """stdlib_fn_bind(target_fn: i32, args_bp: i32, call_argc: i32) -> i32
    Allocates a bound function record from stack[args_bp .. args_bp + call_argc - 1]
    where stack[args_bp] is thisArg and stack[args_bp + 1 ..] are up to 8 boundArgs.
    Returns encoded TAG_FN payload (256 + bind_id).
    """
    # params: 0=target_fn, 1=args_bp, 2=call_argc
    # locals: 3=bind_id, 4=n_bound, 5=k, 6=base_idx
    f = WasmFunc([I32, I32, I32], [I32], [(4, I32)])
    TARGET, BP, ARGC, BID, NBOUND, K, BASE = range(7)

    # Allocate bind_id = ST_BIND_COUNT++
    f.i32_const(ST_BIND_COUNT).i32_load().local_set(BID)
    f.i32_const(ST_BIND_COUNT).local_get(BID).i32_const(1).i32_add().i32_store()

    # Store target_fn
    f.i32_const(BIND_FN_BASE).local_get(BID).i32_const(2).i32_shl().i32_add()
    f.local_get(TARGET).i32_store()

    # If call_argc > 0: capture thisArg = stack[BP] and boundArgs = stack[BP+1 ..]
    f.local_get(ARGC).i32_const(0).i32_gt_s().if_()
    # thisArg tag & val
    f.i32_const(BIND_TTAG_BASE).local_get(BID).i32_add()
    f.i32_const(TAG_STACK_BASE).local_get(BP).i32_add().i32_load8_u().i32_store8()
    f.i32_const(BIND_TVAL_BASE).local_get(BID).i32_const(3).i32_shl().i32_add()
    f.i32_const(VAL_STACK_BASE).local_get(BP).i32_const(3).i32_shl().i32_add().f64_load().f64_store()

    # n_bound = min(call_argc - 1, BIND_MAX_ARGS)
    f.local_get(ARGC).i32_const(1).i32_sub().local_set(NBOUND)
    f.local_get(NBOUND).i32_const(BIND_MAX_ARGS).i32_gt_s().if_()
    f.i32_const(BIND_MAX_ARGS).local_set(NBOUND)
    f.end()
    f.i32_const(BIND_ARGC_BASE).local_get(BID).i32_add().local_get(NBOUND).i32_store8()

    # Copy boundArgs into BIND_ATAG_BASE / BIND_AVAL_BASE at (BID * 8 + K)
    f.local_get(BID).i32_const(3).i32_shl().local_set(BASE)
    f.i32_const(0).local_set(K)
    f.block().loop()
    f.local_get(K).local_get(NBOUND).i32_ge_s().br_if(1)
    f.i32_const(BIND_ATAG_BASE).local_get(BASE).local_get(K).i32_add().i32_add()
    f.i32_const(TAG_STACK_BASE).local_get(BP).i32_const(1).i32_add().local_get(K).i32_add().i32_add().i32_load8_u().i32_store8()
    f.i32_const(BIND_AVAL_BASE).local_get(BASE).local_get(K).i32_add().i32_const(3).i32_shl().i32_add()
    f.i32_const(VAL_STACK_BASE).local_get(BP).i32_const(1).i32_add().local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()
    f.else_()
    # No args: thisArg = undefined, n_bound = 0
    f.i32_const(BIND_TTAG_BASE).local_get(BID).i32_add().i32_const(TAG_UNDEF).i32_store8()
    f.i32_const(BIND_TVAL_BASE).local_get(BID).i32_const(3).i32_shl().i32_add().f64_const(0.0).f64_store()
    f.i32_const(BIND_ARGC_BASE).local_get(BID).i32_add().i32_const(0).i32_store8()
    f.end()

    # Return 256 + bind_id
    f.local_get(BID).i32_const(BIND_TAG_BASE).i32_add()
    return f


def build_stdlib_fn_bind_prep() -> WasmFunc:
    """stdlib_fn_bind_prep(bind_id: i32, args_bp: i32, call_argc: i32) -> i32
    Prepends the bound arguments for `bind_id` before the `call_argc` arguments
    currently at stack[args_bp .. args_bp + call_argc - 1].
    Returns the new total argument count (n_bound + call_argc).
    """
    # params: 0=bind_id, 1=args_bp, 2=call_argc
    # locals: 3=n_bound, 4=k, 5=base_idx
    f = WasmFunc([I32, I32, I32], [I32], [(3, I32)])
    BID, BP, ARGC, NBOUND, K, BASE = range(6)

    f.i32_const(BIND_ARGC_BASE).local_get(BID).i32_add().i32_load8_u().local_set(NBOUND)
    f.local_get(NBOUND).i32_const(0).i32_gt_s().if_()

    # Shift existing call args right by n_bound (backwards to avoid overwrite)
    f.local_get(ARGC).i32_const(1).i32_sub().local_set(K)
    f.block().loop()
    f.local_get(K).i32_const(0).i32_lt_s().br_if(1)
    f.i32_const(TAG_STACK_BASE).local_get(BP).local_get(NBOUND).i32_add().local_get(K).i32_add().i32_add()
    f.i32_const(TAG_STACK_BASE).local_get(BP).local_get(K).i32_add().i32_add().i32_load8_u().i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(BP).local_get(NBOUND).i32_add().local_get(K).i32_add().i32_const(3).i32_shl().i32_add()
    f.i32_const(VAL_STACK_BASE).local_get(BP).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.local_get(K).i32_const(1).i32_sub().local_set(K)
    f.br(0)
    f.end().end()

    # Copy boundArgs into stack[BP .. BP + n_bound - 1]
    f.local_get(BID).i32_const(3).i32_shl().local_set(BASE)
    f.i32_const(0).local_set(K)
    f.block().loop()
    f.local_get(K).local_get(NBOUND).i32_ge_s().br_if(1)
    f.i32_const(TAG_STACK_BASE).local_get(BP).local_get(K).i32_add().i32_add()
    f.i32_const(BIND_ATAG_BASE).local_get(BASE).local_get(K).i32_add().i32_add().i32_load8_u().i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(BP).local_get(K).i32_add().i32_const(3).i32_shl().i32_add()
    f.i32_const(BIND_AVAL_BASE).local_get(BASE).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()

    f.end()

    # Return new total argc = n_bound + call_argc
    f.local_get(NBOUND).local_get(ARGC).i32_add()
    return f
