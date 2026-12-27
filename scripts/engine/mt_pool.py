"""
WASM-native futex worker pool, lock-free work-stealing scheduler,
deterministic parallel dispatcher, and parallel JS VM selftest.

Exports 5 builder functions (each taking `atomic: bool = False`):
  1. build_mt_steal_loop(atomic=False)    -> ([I32], [I32])
  2. build_mt_dispatch(atomic=False)      -> ([I32, I32, I32, I32, I32], [F64])
  3. build_mt_pool_worker(atomic=False)   -> ([I32], [I32])
  4. build_mt_pool_shutdown(atomic=False) -> ([], [I32])
  5. build_mt_selftest(atomic=False)      -> ([], [I32])
"""

from .wasm_emit import WasmFunc, I32, F64
from .layout import (
    MT_OFF_JOBS_DONE,
    MT_NEXT_JOB,
    MT_TOTAL_JOBS,
    MT_DONE_COUNT,
    MT_THREAD_SEQ,
    MT_EPOCH,
    MT_WORKERS_READY,
    MT_DISPATCH_LOCK,
    MT_FN_ID,
    MT_MODE,
    MT_CHUNK_SIZE,
    MT_RANGE_START,
    MT_INIT_STATE,
    MT_NUM_CHUNKS,
    MT_JOB_ARG0,
    MT_JOB_RES,
    MT_CHUNK_SUMS,
    FN_HEAP_GROW,
    FN_EVAL,
    FN_LEAF_MT_TLS_BASE,
    FN_LEAF_MT_CHUNK_END,
    FN_VM_EXEC_MT,
    FN_MT_STEAL_LOOP,
)

# In-flight worker counter packed in the unused tail of MT_DISPATCH_LOCK's
# 64-byte cache-line slot (0x100180..0x1001BF) to guarantee zero torn reads
# or stale-local steals across back-to-back mt_dispatch waves.
MT_IN_FLIGHT = MT_DISPATCH_LOCK + 4

# End of MT control/job/chunk region (MT_CHUNK_SUMS ends at 0x119C00 < 0x120000).
MT_MEM_REQUIRED_END = 0x120000

# 66-byte JS program compiled once by mt_selftest and executed in parallel across threads.
SELFTEST_JS = b"function fib(n){if(n<=1)return n;return fib(n-1)+fib(n-2);}fib(1);"


def _emit_load_i32(f: WasmFunc, addr: int, atomic: bool):
    f.i32_const(addr)
    if atomic:
        f.i32_atomic_load()
    else:
        f.i32_load()


def _emit_store_i32_const(f: WasmFunc, addr: int, val: int, atomic: bool):
    f.i32_const(addr).i32_const(val)
    if atomic:
        f.i32_atomic_store()
    else:
        f.i32_store()


def _emit_store_i32_local(f: WasmFunc, addr: int, local_idx: int, atomic: bool):
    f.i32_const(addr).local_get(local_idx)
    if atomic:
        f.i32_atomic_store()
    else:
        f.i32_store()


def _emit_fetch_add_i32(f: WasmFunc, addr: int, delta: int, tmp_local: int, atomic: bool):
    """Atomically (when atomic=True) adds delta to *addr and leaves the previous value on the stack."""
    if atomic:
        f.i32_const(addr).i32_const(delta).i32_atomic_rmw_add()
    else:
        f.i32_const(addr).i32_load().local_set(tmp_local)
        f.i32_const(addr).local_get(tmp_local).i32_const(delta).i32_add().i32_store()
        f.local_get(tmp_local)


def build_mt_steal_loop(atomic: bool = False) -> WasmFunc:
    """
    mt_steal_loop(tid: i32) -> jobs_done: i32

    Lock-free work-stealing loop executed concurrently by Thread 0 and all worker threads.
    Supports modes:
      0: map    fn(j)             -> MT_JOB_RES[j]
      1: reduce fn(j)             -> MT_JOB_RES[j]
      2: for    fn(c_start,c_end) -> MT_CHUNK_SUMS[c]
      3: spawn  fn(k, nthreads)   -> MT_JOB_RES[k]
      4: batch  fn(MT_JOB_ARG0[j])-> MT_JOB_RES[j]
    """
    f = WasmFunc([I32], [I32], [(14, I32), (2, F64)])
    (
        TID,
        MODE, FN_ID, TOTAL, CHUNK, RSTART, NCHUNKS,
        TLS, LIMIT, OFF, IDX, JOBS_DONE, CSTART, CEND, TMP,
        VAL, ARG0,
    ) = range(17)

    # Snapshot wave control parameters
    _emit_load_i32(f, MT_MODE, atomic)
    f.local_set(MODE)
    _emit_load_i32(f, MT_FN_ID, atomic)
    f.local_set(FN_ID)
    _emit_load_i32(f, MT_TOTAL_JOBS, atomic)
    f.local_set(TOTAL)
    _emit_load_i32(f, MT_CHUNK_SIZE, atomic)
    f.local_set(CHUNK)
    _emit_load_i32(f, MT_RANGE_START, atomic)
    f.local_set(RSTART)
    _emit_load_i32(f, MT_NUM_CHUNKS, atomic)
    f.local_set(NCHUNKS)

    f.local_get(TID).call(FN_LEAF_MT_TLS_BASE).local_set(TLS)

    # limit = (mode == 2) ? nchunks : total
    f.local_get(MODE).i32_const(2).i32_eq().if_(I32)
    f.local_get(NCHUNKS)
    f.else_()
    f.local_get(TOTAL)
    f.end().local_set(LIMIT)

    f.i32_const(0).local_set(JOBS_DONE)

    # Work-stealing loop
    f.block().loop()
    _emit_fetch_add_i32(f, MT_NEXT_JOB, 1, TMP, atomic)
    f.local_tee(IDX)
    f.local_get(LIMIT).i32_ge_s().br_if(1)

    # Dispatch by mode
    f.local_get(MODE).i32_const(2).i32_eq().if_()
    # Mode 2: chunked Parallel.for(start, end, fn(c_start, c_end))
    # Compute relative offset off = c * chunk so leaf_mt_chunk_end(off, chunk, span)
    # is overflow-safe and works for negative rstart as well as non-negative rstart.
    f.local_get(IDX).local_get(CHUNK).i32_mul().local_set(OFF)
    f.local_get(RSTART).local_get(OFF).i32_add().local_set(CSTART)
    f.local_get(RSTART)
    f.local_get(OFF).local_get(CHUNK).local_get(TOTAL).call(FN_LEAF_MT_CHUNK_END)
    f.i32_add().local_set(CEND)

    f.local_get(TID).local_get(FN_ID).i32_const(2)
    f.local_get(CSTART).f64_convert_i32_s()
    f.local_get(CEND).f64_convert_i32_s()
    f.call(FN_VM_EXEC_MT).local_set(VAL)

    f.local_get(IDX).i32_const(256).i32_lt_u().if_()
    f.i32_const(MT_CHUNK_SUMS).local_get(IDX).i32_const(3).i32_shl().i32_add()
    f.local_get(VAL).f64_store()
    f.end()

    f.else_()
    f.local_get(MODE).i32_const(3).i32_eq().if_()
    # Mode 3: concurrent Parallel.spawn(fn(k, nthreads))
    f.local_get(TID).local_get(FN_ID).i32_const(2)
    f.local_get(IDX).f64_convert_i32_s()
    f.local_get(TOTAL).f64_convert_i32_s()
    f.call(FN_VM_EXEC_MT).local_set(VAL)

    f.else_()
    f.local_get(MODE).i32_const(4).i32_eq().if_()
    # Mode 4: batch fn(MT_JOB_ARG0[j])
    f.local_get(IDX).i32_const(4096).i32_lt_u().if_(F64)
    f.i32_const(MT_JOB_ARG0).local_get(IDX).i32_const(3).i32_shl().i32_add().f64_load()
    f.else_()
    f.f64_const(0.0)
    f.end().local_set(ARG0)

    f.local_get(TID).local_get(FN_ID).i32_const(1)
    f.local_get(ARG0).f64_const(0.0)
    f.call(FN_VM_EXEC_MT).local_set(VAL)

    f.else_()
    # Mode 0 (map) and Mode 1 (reduce): fn(j)
    f.local_get(TID).local_get(FN_ID).i32_const(1)
    f.local_get(IDX).f64_convert_i32_s().f64_const(0.0)
    f.call(FN_VM_EXEC_MT).local_set(VAL)
    f.end()
    f.end()

    # Store result for modes 0, 1, 3, 4 into MT_JOB_RES[idx]
    f.local_get(IDX).i32_const(4096).i32_lt_u().if_()
    f.i32_const(MT_JOB_RES).local_get(IDX).i32_const(3).i32_shl().i32_add()
    f.local_get(VAL).f64_store()
    f.end()
    f.end()

    # Increment local stolen counter and global completion counter
    f.local_get(JOBS_DONE).i32_const(1).i32_add().local_set(JOBS_DONE)
    _emit_fetch_add_i32(f, MT_DONE_COUNT, 1, TMP, atomic)
    f.local_set(TMP)

    if atomic:
        f.local_get(TMP).i32_const(1).i32_add().local_get(LIMIT).i32_eq().if_()
        f.i32_const(MT_DONE_COUNT).i32_const(1).atomic_notify().drop()
        f.end()

    # Early exit once all items in this wave have completed
    f.local_get(TMP).i32_const(1).i32_add().local_get(LIMIT).i32_ge_s().br_if(1)
    f.br(0)
    f.end().end()

    # Accumulate per-thread telemetry at tls + MT_OFF_JOBS_DONE
    if atomic:
        f.local_get(TLS).i32_const(MT_OFF_JOBS_DONE).i32_add()
        f.local_get(JOBS_DONE).i32_atomic_rmw_add().drop()
    else:
        f.local_get(TLS).i32_const(MT_OFF_JOBS_DONE).i32_add().local_tee(TMP)
        f.local_get(TMP).i32_load().local_get(JOBS_DONE).i32_add().i32_store()

    f.local_get(JOBS_DONE)
    return f


def build_mt_dispatch(atomic: bool = False) -> WasmFunc:
    """
    mt_dispatch(mode: i32, fn_id: i32, arg_a: i32, arg_b: i32, chunk_hint: i32) -> f64

    Called on Thread 0 (main thread):
      - Configures the shared control block
      - Wakes all parked pool workers via MT_EPOCH futex
      - Participates as tid=0 in mt_steal_loop
      - Spin-waits on MT_DONE_COUNT (browser-safe, sub-microsecond latency)
      - Performs deterministic fixed-order reduction across 0..N-1
    """
    f = WasmFunc([I32, I32, I32, I32, I32], [F64], [(8, I32), (1, F64)])
    (
        MODE, FN_ID, ARG_A, ARG_B, CHUNK_HINT,
        SPAN, NWORKERS, NCHUNKS, CSIZE, ACTUAL_CHUNKS, TOTAL, TARGET_DONE, I,
        ACC,
    ) = range(14)

    if not atomic:
        f.i32_const(MT_MEM_REQUIRED_END).call(FN_HEAP_GROW).drop()

    # Early validation before modifying control block
    f.local_get(MODE).i32_const(2).i32_eq().if_()
    f.local_get(ARG_B).local_get(ARG_A).i32_sub().local_tee(SPAN)
    f.i32_const(0).i32_le_s().if_()
    f.f64_const(0.0).ret()
    f.end()
    f.else_()
    f.local_get(ARG_A).local_tee(TOTAL)
    f.i32_const(0).i32_le_s().if_()
    f.f64_const(0.0).ret()
    f.end()
    f.local_get(TOTAL).i32_const(4096).i32_gt_s().if_()
    f.i32_const(4096).local_set(TOTAL)
    f.end()
    f.end()

    # Ensure no lingering worker from a previous wave is still inside mt_steal_loop
    if atomic:
        f.i32_const(MT_DISPATCH_LOCK).i32_const(0).i32_atomic_store()
        f.block().loop()
        f.i32_const(MT_IN_FLIGHT).i32_atomic_load().i32_eqz().br_if(1)
        f.br(0)
        f.end().end()

    # Configure control block
    _emit_store_i32_local(f, MT_MODE, MODE, atomic)
    _emit_store_i32_local(f, MT_FN_ID, FN_ID, atomic)
    _emit_store_i32_const(f, MT_NEXT_JOB, 0, atomic)
    _emit_store_i32_const(f, MT_DONE_COUNT, 0, atomic)

    f.local_get(MODE).i32_const(2).i32_eq().if_()
    # Mode 2: chunked Parallel.for(start=arg_a, end=arg_b, fn)
    if atomic:
        f.i32_const(1).i32_const(MT_WORKERS_READY).i32_atomic_load().i32_add().local_set(NWORKERS)
    else:
        f.i32_const(1).local_set(NWORKERS)

    f.local_get(CHUNK_HINT).i32_const(0).i32_gt_s().if_(I32)
    f.local_get(CHUNK_HINT)
    f.else_()
    f.local_get(NWORKERS).i32_const(2).i32_shl()
    f.end().local_set(NCHUNKS)

    # Clamp nchunks to [1, 256] and <= span
    f.local_get(NCHUNKS).i32_const(1).i32_lt_s().if_()
    f.i32_const(1).local_set(NCHUNKS)
    f.end()
    f.local_get(NCHUNKS).i32_const(256).i32_gt_s().if_()
    f.i32_const(256).local_set(NCHUNKS)
    f.end()
    f.local_get(NCHUNKS).local_get(SPAN).i32_gt_s().if_()
    f.local_get(SPAN).local_set(NCHUNKS)
    f.end()

    # csize = ceil(span / nchunks) = (span - 1) / nchunks + 1 (overflow-safe)
    f.local_get(SPAN).i32_const(1).i32_sub().local_get(NCHUNKS).i32_div_s()
    f.i32_const(1).i32_add().local_set(CSIZE)

    # actual_chunks = ceil(span / csize) = (span - 1) / csize + 1, clamped <= 256
    f.local_get(SPAN).i32_const(1).i32_sub().local_get(CSIZE).i32_div_s()
    f.i32_const(1).i32_add().local_set(ACTUAL_CHUNKS)
    f.local_get(ACTUAL_CHUNKS).i32_const(256).i32_gt_s().if_()
    f.i32_const(256).local_set(ACTUAL_CHUNKS)
    f.end()

    _emit_store_i32_local(f, MT_RANGE_START, ARG_A, atomic)
    _emit_store_i32_local(f, MT_TOTAL_JOBS, SPAN, atomic)
    _emit_store_i32_local(f, MT_CHUNK_SIZE, CSIZE, atomic)
    _emit_store_i32_local(f, MT_NUM_CHUNKS, ACTUAL_CHUNKS, atomic)
    f.local_get(ACTUAL_CHUNKS).local_set(TARGET_DONE)

    f.else_()
    # Modes 0, 1, 3, 4
    _emit_store_i32_local(f, MT_TOTAL_JOBS, TOTAL, atomic)
    _emit_store_i32_const(f, MT_CHUNK_SIZE, 1, atomic)
    f.local_get(TOTAL).local_set(TARGET_DONE)
    f.end()

    # Publish wave and wake background pool workers
    if atomic:
        f.atomic_fence()
        f.i32_const(MT_DISPATCH_LOCK).i32_const(1).i32_atomic_store()
        f.atomic_fence()
        f.i32_const(MT_WORKERS_READY).i32_atomic_load().i32_const(0).i32_gt_s().if_()
        f.i32_const(MT_EPOCH).i32_const(1).i32_atomic_rmw_add().drop()
        f.i32_const(MT_EPOCH).i32_const(32).atomic_notify().drop()
        f.end()
    else:
        f.i32_const(MT_DISPATCH_LOCK).i32_const(1).i32_store()

    # Main thread participates directly as tid = 0
    f.i32_const(0).call(FN_MT_STEAL_LOOP).drop()

    # Wait for all worker-stolen items to complete (tight atomic spin on Thread 0)
    if atomic:
        f.block().loop()
        f.i32_const(MT_DONE_COUNT).i32_atomic_load().local_get(TARGET_DONE).i32_ge_s().br_if(1)
        f.br(0)
        f.end().end()
        f.atomic_fence()
        f.i32_const(MT_DISPATCH_LOCK).i32_const(0).i32_atomic_store()
    else:
        f.i32_const(MT_DISPATCH_LOCK).i32_const(0).i32_store()

    # Deterministic fixed-order reduction
    # Mode 0 (map): return f64(total); caller reads MT_JOB_RES[0..total-1]
    f.local_get(MODE).i32_eqz().if_()
    f.local_get(TOTAL).f64_convert_i32_s().ret()
    f.end()

    # Mode 2 (chunked for): sum MT_CHUNK_SUMS[0..actual_chunks-1]
    f.local_get(MODE).i32_const(2).i32_eq().if_()
    f.f64_const(0.0).local_set(ACC)
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(ACTUAL_CHUNKS).i32_ge_s().br_if(1)
    f.local_get(ACC)
    f.i32_const(MT_CHUNK_SUMS).local_get(I).i32_const(3).i32_shl().i32_add().f64_load()
    f.f64_add().local_set(ACC)
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()
    f.local_get(ACC).ret()
    f.end()

    # Modes 1, 3, 4: sum MT_JOB_RES[0..total-1]
    f.f64_const(0.0).local_set(ACC)
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(TOTAL).i32_ge_s().br_if(1)
    f.local_get(ACC)
    f.i32_const(MT_JOB_RES).local_get(I).i32_const(3).i32_shl().i32_add().f64_load()
    f.f64_add().local_set(ACC)
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()
    f.local_get(ACC)
    return f


def build_mt_pool_worker(atomic: bool = False) -> WasmFunc:
    """
    mt_pool_worker(tid: i32) -> total_jobs_done: i32

    Persistent WASM-native futex worker loop. Parks with 0% idle CPU via
    memory.atomic.wait32(MT_EPOCH, seen_epoch, -1) until woken by mt_dispatch
    or mt_pool_shutdown.
    """
    if not atomic:
        f = WasmFunc([I32], [I32], [])
        f.i32_const(0)
        return f

    f = WasmFunc([I32], [I32], [(3, I32)])
    TID, SEEN_EPOCH, TOTAL_DONE, CUR = 0, 1, 2, 3

    f.i32_const(MT_EPOCH).i32_atomic_load().local_set(SEEN_EPOCH)
    f.i32_const(MT_WORKERS_READY).i32_const(1).i32_atomic_rmw_add().drop()
    f.i32_const(0).local_set(TOTAL_DONE)

    f.block().loop()
    # Check shutdown before sleeping (covers shutdown racing worker startup)
    f.i32_const(MT_DISPATCH_LOCK).i32_atomic_load().i32_const(2).i32_eq().br_if(1)

    # Sleep until MT_EPOCH advances past seen_epoch
    f.i32_const(MT_EPOCH).i32_atomic_load().local_tee(CUR)
    f.local_get(SEEN_EPOCH).i32_eq().if_()
    f.i32_const(MT_EPOCH).local_get(SEEN_EPOCH).i64_const(-1).atomic_wait32().drop()
    f.br(1)  # continue outer loop
    f.end()
    f.local_get(CUR).local_set(SEEN_EPOCH)

    # Check shutdown after wakeup
    f.i32_const(MT_DISPATCH_LOCK).i32_atomic_load().i32_const(2).i32_eq().br_if(1)

    # Announce in-flight before verifying wave is still active
    f.i32_const(MT_IN_FLIGHT).i32_const(1).i32_atomic_rmw_add().drop()
    f.i32_const(MT_DISPATCH_LOCK).i32_atomic_load().i32_const(1).i32_eq().if_()
    f.local_get(TOTAL_DONE)
    f.local_get(TID).call(FN_MT_STEAL_LOOP)
    f.i32_add().local_set(TOTAL_DONE)
    f.end()
    f.i32_const(MT_IN_FLIGHT).i32_const(-1).i32_atomic_rmw_add().drop()
    f.br(0)
    f.end().end()

    f.i32_const(MT_WORKERS_READY).i32_const(-1).i32_atomic_rmw_add().drop()
    f.local_get(TOTAL_DONE)
    return f


def build_mt_pool_shutdown(atomic: bool = False) -> WasmFunc:
    """
    mt_pool_shutdown() -> 0: i32

    Signals all parked pool workers to terminate cleanly and wakes them via futex notify.
    """
    f = WasmFunc([], [I32], [])
    if atomic:
        f.i32_const(MT_DISPATCH_LOCK).i32_const(2).i32_atomic_store()
        f.atomic_fence()
        f.i32_const(MT_EPOCH).i32_const(1).i32_atomic_rmw_add().drop()
        f.i32_const(MT_EPOCH).i32_const(32).atomic_notify().drop()
    f.i32_const(0)
    return f


def build_mt_selftest(atomic: bool = False) -> WasmFunc:
    """
    mt_selftest() -> jobs_done: i32

    Self-contained parallel JS VM verification harness for `zero test --threads`:
      1. Lock-free once-init compiles `fib(n)` via full eval(0, 66) -> fn_id = 0
      2. Populates 16 jobs in MT_JOB_ARG0[0..15] = f64(10 + (j & 7))
      3. Every thread claims a unique tid and steals jobs via FN_MT_STEAL_LOOP
      4. MT_JOB_RES[0..15] (0x110400, 128 B) is bit-for-bit identical across 1..N threads
    """
    f = WasmFunc([], [I32], [(3, I32)])
    PREV, J, TID = 0, 1, 2

    if not atomic:
        f.i32_const(MT_MEM_REQUIRED_END).call(FN_HEAP_GROW).drop()

    # Lock-free once-init: cmpxchg(MT_INIT_STATE, 0, 1)
    if atomic:
        f.i32_const(MT_INIT_STATE).i32_const(0).i32_const(1).i32_atomic_rmw_cmpxchg().local_set(PREV)
    else:
        f.i32_const(MT_INIT_STATE).i32_load().local_tee(PREV)
        f.i32_eqz().if_()
        f.i32_const(MT_INIT_STATE).i32_const(1).i32_store()
        f.end()

    f.local_get(PREV).i32_eqz().if_()
    # Write 66-byte JS source to 0x0000 and compile+execute via full JS engine eval(0, 66)
    for i, b in enumerate(SELFTEST_JS):
        f.i32_const(i).i32_const(b).i32_store8()
    f.i32_const(0).i32_const(len(SELFTEST_JS)).call(FN_EVAL).drop()

    # Populate 16 jobs: arg0[j] = f64(4 + (j & 7)) -> fib(4..11) twice
    f.i32_const(0).local_set(J)
    f.block().loop()
    f.local_get(J).i32_const(16).i32_ge_s().br_if(1)
    f.i32_const(MT_JOB_ARG0).local_get(J).i32_const(3).i32_shl().i32_add()
    f.i32_const(4).local_get(J).i32_const(7).i32_and().i32_add().f64_convert_i32_s()
    f.f64_store()
    f.local_get(J).i32_const(1).i32_add().local_set(J)
    f.br(0)
    f.end().end()

    # Configure batch job control block (mode 4, fn_id 0, 16 jobs)
    _emit_store_i32_const(f, MT_MODE, 4, atomic)
    _emit_store_i32_const(f, MT_FN_ID, 0, atomic)
    _emit_store_i32_const(f, MT_TOTAL_JOBS, 16, atomic)
    _emit_store_i32_const(f, MT_CHUNK_SIZE, 1, atomic)
    _emit_store_i32_const(f, MT_NEXT_JOB, 0, atomic)
    _emit_store_i32_const(f, MT_DONE_COUNT, 0, atomic)

    if atomic:
        f.atomic_fence()
    _emit_store_i32_const(f, MT_INIT_STATE, 2, atomic)

    f.else_()
    # Spin-wait until winner finishes compilation and control block initialization
    if atomic:
        f.block().loop()
        f.i32_const(MT_INIT_STATE).i32_atomic_load().i32_const(2).i32_eq().br_if(1)
        f.br(0)
        f.end().end()
    f.end()

    # Claim unique per-thread ID and participate in lock-free work stealing
    if atomic:
        f.i32_const(MT_THREAD_SEQ).i32_const(1).i32_atomic_rmw_add().local_set(TID)
    else:
        f.i32_const(0).local_set(TID)

    f.local_get(TID).call(FN_MT_STEAL_LOOP)
    return f
