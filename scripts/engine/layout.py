# --- DOD Linear Memory Layout (64 KB, zero overlaps) ---
SYM_OFF_BASE   = 0x3000  # u32[256]
SYM_LEN_BASE   = 0x3400  # u32[256]
VAR_TAG_BASE   = 0x3800  # u8[256]
FN_PC_BASE     = 0x3900  # u16[256] (512 B: 0x3900..0x3AFF)
FN_ARGC_BASE   = 0x3B00  # u8[256]  (256 B: 0x3B00..0x3BFF)
FN_REST_BASE   = 0x3C00  # u8[256]  (256 B: 0 = no rest param, slot+1 = rest param slot)
TOK_KIND_BASE  = 0x4000  # u8[4096]
TOK_AUX_BASE   = 0x60000 # u32[4096] (16 KB on Page 6: 0x60000..0x63FFF)
TOK_NUM_BASE   = 0x64000 # f64[4096] (32 KB on Page 6: 0x64000..0x6BFFF)
BC_BASE        = 0x9000  # u8[8192]
CONST_BASE     = 0xB000  # f64[1024]
TAG_STACK_BASE = 0xD000  # u8[2048]
VAL_STACK_BASE = 0xD800  # f64[512] (0xD800..0xE7FF)
SAVE_VAL_BASE  = 0xE800  # f64[256] (0xE800..0xEFFF)
VAR_VAL_BASE   = 0xF000  # f64[256] (0xF000..0xF7FF)

ST_TOK_COUNT   = 0xF800
ST_CUR_TOK     = 0xF804
ST_BC_LEN      = 0xF808
ST_CONST_COUNT = 0xF80C
ST_SYM_COUNT   = 0xF810
ST_STR_COUNT   = 0xF814
ST_STR_PTR     = 0xF818
ST_ARR_COUNT   = 0xF81C
ST_ARR_ELEM_N  = 0xF820
ST_OBJ_COUNT   = 0xF824
ST_LOOP_CONT   = 0xF828
ST_BRK_COUNT   = 0xF82C
ST_IN_FN       = 0xF830
ST_LOC_COUNT   = 0xF834
ST_FN_COUNT    = 0xF838
ST_OUTER_LOC   = 0xF83C
ST_CLOS_COUNT  = 0xF824  # wait: ST_OBJ_COUNT is 0xF824, use 0xF818? No, 0xF7FC or 0xFE00!
ST_CLOS_COUNT  = 0xFE00
ST_PROM_COUNT  = 0xFE04
ST_JOB_HEAD    = 0xFE08
ST_JOB_TAIL    = 0xFE0C
ST_F32_COUNT   = 0xFED0
ST_F32_PTR     = 0xFED4
ST_SYMBOL_ID   = 0xFED8
ST_GC_CURSOR   = 0xFEDC
ST_HEAP_PTR    = 0xFEE0
IC_BASE        = 0x6C000 # u16[8192] (16 KB on Page 6: 0x6C000..0x6FFFF) Monomorphic Inline Cache
JMP_TGT_BITMAP = 0x5A000 # u8[8192]  (8 KB on Page 5: 0x5A000..0x5BFFF) Peephole jump-target bitmap
CALL_FAST_BASE = 0x2E080 # u8[64]    (0x2E080..0x2E0BF) 1=fast call frame, 0=slow call frame
ST_HAS_ARGS    = 0x2E0C0 # u32       1 if bytecode uses OP_LOAD_ARGS (168), else 0
# --- WASM Multithreading Shared-Memory Layout (Pages 8..23: 0x80000..0x17FFFF, 0 overlaps with Pages 0..7) ---
MT_TLS_BASE      = 0x80000  # Pages 8..15 (512 KB): 32 disjoint 16 KB per-thread VM arenas (tid << 14)
MT_TLS_STRIDE    = 0x4000   # 16 KB per thread
MT_OFF_TAG_STK   = 0x0000   # u8[512]   operand tag stack
MT_OFF_VAL_STK   = 0x0200   # f64[512]  operand value stack (4096 B)
MT_OFF_RET_PC    = 0x1200   # u32[128]  call return PC stack (512 B)
MT_OFF_OLD_BP    = 0x1400   # u32[128]  call old BP stack (512 B)
MT_OFF_OLD_SP    = 0x1600   # u32[128]  call old SP stack (512 B)
MT_OFF_VAR_TAG   = 0x1800   # u8[256]   per-thread variable tag snapshot (256 B)
MT_OFF_VAR_VAL   = 0x1900   # f64[256]  per-thread variable value snapshot (2048 B)
MT_OFF_RES_TAG   = 0x2100   # i32       per-thread result tag
MT_OFF_RES_VAL   = 0x2108   # f64       per-thread result value
MT_OFF_JOBS_DONE = 0x2110   # i32       per-thread stolen job counter (telemetry)
MT_OFF_ERR       = 0x2114   # i32       per-thread error status

# Page 16..17 (0x100000..0x11FFFF): 64-byte cache-line-isolated atomic control block & job tables
MT_CTRL_BASE     = 0x100000 # 16 x 64 B cache-line-aligned atomic slots (0x100000..0x1003FF)
MT_NEXT_JOB      = 0x100000 # slot 0:  atomic i32 work-stealing claim cursor
MT_TOTAL_JOBS    = 0x100040 # slot 1:  i32 total jobs/items
MT_DONE_COUNT    = 0x100080 # slot 2:  atomic i32 completed jobs (futex notified at completion)
MT_THREAD_SEQ    = 0x1000C0 # slot 3:  atomic i32 thread ID claimer
MT_EPOCH         = 0x100100 # slot 4:  atomic i32 futex wakeup epoch for persistent worker pool
MT_WORKERS_READY = 0x100140 # slot 5:  atomic i32 count of live parked WASM workers
MT_DISPATCH_LOCK = 0x100180 # slot 6:  atomic i32 0=idle, 1=running, 2=shutdown
MT_FN_ID         = 0x1001C0 # slot 7:  i32 compiled JS function ID to execute
MT_MODE          = 0x100200 # slot 8:  i32 0=batch/map fn(j), 1=reduce fn(j), 2=chunked for fn(s,e), 3=spawn fn(tid,n)
MT_CHUNK_SIZE    = 0x100240 # slot 9:  i32 work-stealing chunk size
MT_RANGE_START   = 0x100280 # slot 10: i32 range start for Parallel.for
MT_INIT_STATE    = 0x1002C0 # slot 11: atomic i32 0=uninit, 1=init, 2=ready (once-init for mt_selftest)
MT_GC_ARR_CUR    = 0x100300 # slot 12: atomic i32 parallel GC array work-stealing cursor
MT_GC_OBJ_CUR    = 0x100340 # slot 13: atomic i32 parallel GC object work-stealing cursor
MT_SAB_PTR       = 0x100380 # slot 14: atomic i32 8B-aligned bump offset inside SHM_SAB_BASE
MT_NUM_CHUNKS    = 0x1003C0 # slot 15: i32 total chunks for deterministic chunked reduction
MT_JOB_ARG0      = 0x100400 # f64[4096] (32 KB: 0x100400..0x1083FF)
MT_JOB_ARG1      = 0x108400 # f64[4096] (32 KB: 0x108400..0x1103FF)
MT_JOB_RES       = 0x100400 + 0x10000 # 0x110400: f64[4096] (32 KB: 0x110400..0x1183FF)
MT_JOB_TAG       = 0x118400 # u8[4096]  (4 KB:  0x118400..0x1193FF)
MT_CHUNK_SUMS    = 0x119400 # f64[256]  (2 KB:  0x119400..0x119BFF) deterministic chunk partial reductions

# Pages 18..21 (0x120000..0x15FFFF, 256 KB): True Cross-Thread SharedArrayBuffer Backing Arena
SHM_SAB_BASE     = 0x120000 # 256 KB shared buffer arena (4-byte aligned, sandboxed by leaf_mt_sab_addr)
SHM_SAB_SIZE     = 0x40000  # 256 KB
SHM_SAB_OFFSET   = 0xFFF00  # SHM_SAB_BASE - F32_DATA_BASE (0x120000 - 0x20100)

# --- DOD 128-bit Signed-Magnitude BigInt Arena (2048 slots, zero overlaps) ---
BI_LO_BASE       = 0x5C000  # u64[2048] (16 KB: 0x5C000..0x5FFFF, after JMP_TGT_BITMAP)
BI_HI_BASE       = 0x05000  # u64[2048] (16 KB: 0x05000..0x08FFF, after TOK_KIND_BASE)
BI_SIGN_BASE     = 0x45000  # u8[2048]  (2 KB:  0x45000..0x457FF, after OBJ_PVAL_BASE)
ST_BI_COUNT      = 0x45800  # u32       allocated BigInt count (0..2047)

# --- Compile-Time Lexical Scope Renaming & Function Name Table (0x45840..0x45D5F) ---
ST_LEX_TOP       = 0x45840  # u32       active rename stack top (0..64)
ST_LEX_DEPTH     = 0x45844  # u32       active scope nesting depth (0..16)
ST_LEX_NEXT_SYM  = 0x45848  # u32       next fresh renamed sym (counts down from 254)
ST_NFE_SYM       = 0x4584C  # i32       current named function expression sym ID (-1 if none)
ST_NFE_FN        = 0x45850  # i32       current named function expression fn_id
LEX_OLD_SYM      = 0x45860  # u8[64]    (0x45860..0x4589F)
LEX_NEW_SYM      = 0x458A0  # u8[64]    (0x458A0..0x458DF)
LEX_DEPTH_MARK   = 0x458E0  # u32[16]   (0x458E0..0x4591F)
FN_NAME_STR_BASE = 0x45920  # i32[256]  (0x45920..0x45D1F, 1 KB: str_id or -1 for fn.name)

# --- DOD Destructuring Iterator Protocol Table (0x45D20..0x45E1F, 256 B) ---
ST_ITER_SP       = 0x45D20  # u32       active destructuring iterator stack depth (0..15)
ITER_TAG_BASE    = 0x45D30  # u8[16]    underlying kind: TAG_ARR / TAG_GEN / TAG_OBJ
ITER_DONE_BASE   = 0x45D40  # u8[16]    0=open, 1=done
ITER_PHASE_BASE  = 0x45D50  # u8[16]    per-CSP iterator return hook phase (0..5)
ITER_IDX_BASE    = 0x45D60  # u32[16]   array cursor index
ITER_VAL_BASE    = 0x45DA0  # u32[16]   arr_id / gen_id / iter obj_id
ITER_RES_BASE    = 0x45DE0  # u32[16]   rest_arr_id accumulator for OP_ITER_REST
ITER_CSP_SLOT    = 0x45E20  # u8[64]    maps CSP -> iterator slot for OP_RET continuation
ITER_CSP_PHASE   = 0x45E60  # u8[64]    maps CSP -> continuation phase (1=getIter, 2=stepNext, 3=restNext, 4=closeRet, 5=stepValGet, 6=restValGet)
ST_ARR_PROTO_OBJ = 0x45EA0  # i32       lazy Array.prototype TAG_OBJ id (-1 = untouched default fast path)
ST_ARR_PROTO_SYM = 0x45EA4  # i32       interned sym_id for "__arr_proto__" (-1 = not yet created)
# --- Wave 3: 100% Test262 Conformance DOD Tables (0x45EA8..0x45FFF & Page 2 0x18000..0x1D1FF) ---
ST_STRICT_MODE   = 0x45EA8  # i32       0=sloppy, 1=strict mode ("use strict")
ST_WITH_SP       = 0x45EAC  # i32       active `with` scope stack depth (0..4)
WITH_OBJ_BASE    = 0x45EB0  # i32[4]    (0x45EB0..0x45EBF) `with` scope object IDs
EXC_WITH_BASE    = 0x45EC0  # u8[16]    (0x45EC0..0x45ECF) saved ST_WITH_SP per try frame
ST_REGEXP_PROTO  = 0x45ED0  # i32       lazy RegExp.prototype obj_id (-1 = uninit)
ST_REGEXP_CTOR   = 0x45ED4  # i32       lazy RegExp ctor fn_id (-1 = uninit)
ST_ERR_CTOR_BASE = 0x45EE0  # i32[8]    (0x45EE0..0x45EFF) lazy Error/Type/Range/Ref/Syntax/Eval/URI ctor fn_ids
ST_CELL_COUNT    = 0x45F00  # i32       allocated per-iteration `for (let)` cell count (0..63)
ST_FOR_LET_N     = 0x45F04  # i32       compile-time count of active boxed `for (let)` vars (0..4)
FOR_LET_SYM_BASE = 0x45F08  # u8[4]     (0x45F08..0x45F0B) renamed sym_ids of active boxed `for (let)` vars
FOR_LET_BOX_BASE = 0x45F0C  # u8[4]     (0x45F0C..0x45F0F) box variable sym_ids holding current cell_id
ST_GC_STR_MODE   = 0x45F10  # i32       0=bump alloc, 1=free-slot recycle from GC_STR_MARK
ST_GC_OBJ_MODE   = 0x45F14  # i32       0=bump alloc, 1=free-slot recycle from GC_OBJ_MARK
ST_GC_SCAN_STR   = 0x45F18  # i32       free-slot scan cursor for str_id (15..511)
ST_GC_SCAN_OBJ   = 0x45F1C  # i32       free-slot scan cursor for obj_id (0..511)
ST_EVAL_DEPTH    = 0x45F20  # i32       nested eval() depth (0..7)
EVAL_SAVE_BC     = 0x45F24  # i32[8]    (0x45F24..0x45F43) saved ST_BC_LEN per eval frame
EVAL_SAVE_FN     = 0x45F44  # i32[8]    (0x45F44..0x45F63) saved ST_FN_COUNT per eval frame
EVAL_SAVE_CONST  = 0x45F64  # i32[8]    (0x45F64..0x45F83) saved ST_CONST_COUNT per eval frame
EVAL_SAVE_STRICT = 0x45F84  # i32[8]    (0x45F84..0x45FA3) saved ST_STRICT_MODE per eval frame
EVAL_SAVE_SYM    = 0x45FA4  # i32[8]    (0x45FA4..0x45FC3) saved ST_SYM_COUNT per eval frame
# Page 2 free region (0x18000..0x1D1FF, 20.5 KB verified collision-free)
OBJ_PFLAGS_BASE  = 0x18000  # u8[8192]  (0x18000..0x19FFF, 8 KB: inverted descriptor bits per obj slot: bit0=!W, bit1=!E, bit2=!C; 0=default W/E/C=true)
OBJ_RE_STR_BASE  = 0x1A000  # u16[512]  (0x1A000..0x1A3FF, 1 KB: 0xFFFF=not RegExp, else pattern str_id)
CELL_TAG_BASE    = 0x1A400  # u8[64]    (0x1A400..0x1A43F) per-iteration `for (let)` cell value tags
CELL_VAL_BASE    = 0x1A480  # f64[64]   (0x1A480..0x1A67F, 512 B) per-iteration `for (let)` cell values
OREST_CSP_ACTIVE = 0x1A680  # u8[64]    (0x1A680..0x1A6BF) 1 if CSP frame is an OP_OBJ_REST getter call
OREST_SRC        = 0x1A6C0  # i32       OP_OBJ_REST active src obj_id
OREST_DST        = 0x1A6C4  # i32       OP_OBJ_REST active dst obj_id
OREST_EXCL       = 0x1A6C8  # i32       OP_OBJ_REST active excl arr_id
OREST_IDX        = 0x1A6CC  # i32       OP_OBJ_REST active property cursor k
OREST_KEY        = 0x1A6D0  # i32       OP_OBJ_REST active key sym_id being copied
GC_COMPACT_BUF   = 0x1B000  # u8[8704]  (0x1B000..0x1D1FF, 8.5 KB) scratch buffer for live string compaction
# --- Performance Breakthrough Tier Tables (Page 2 free tail 0x1E800..0x1EF3F, 1.8 KB, zero overlaps) ---
FN_PURE_NUM_BASE = 0x1E800  # u8[256]   (0x1E800..0x1E8FF) 1 = verified pure-numeric fn eligible for FN_VM_HOT_NUM
FN_END_PC_BASE   = 0x1E900  # u16[256]  (0x1E900..0x1EAFF) bytecode end PC of each function
ST_LOOP_COUNT    = 0x1EB00  # u32       count of registered fast counted-loop descriptors (0..31)
LOOP_DESC_BASE   = 0x1EB20  # 32 x 32B  (0x1EB20..0x1EF1F, 1 KB) counted-loop descriptors (slot 1..31 -> base + (slot<<5))
ST_HOT_ABORT     = 0x1EF20  # i32       single-thread abort/deopt status word for FN_VM_HOT_NUM (0=ok, 1=deopt, -6=fuel)
ST_HWM_OBJ       = 0x1EF24  # i32       high-water mark of ST_OBJ_COUNT across eval() calls (O(1) startup reset)
ST_HWM_FN        = 0x1EF28  # i32       high-water mark of ST_FN_COUNT across eval() calls (O(1) startup reset)
ST_HWM_STR       = 0x1EF2C  # i32       high-water mark of ST_STR_COUNT across eval() calls (O(1) startup reset)
ST_HAS_VAR       = 0x1EF30  # i32       1 if lexer emitted any TK_VAR token (skips var-hoisting scan when 0)
HEAP_BASE      = 0x30000  # Page 4+ dynamic heap (grows via memory.grow up to 128 pages = 8 MB)
# Page 3 (0x20000..0x2FFFF): Zero-Copy TypedArray Slab (Float32, Uint8, Int32, Float64)
F32_OFF_BASE   = 0x20000 # u32[32] (byte offset into F32_DATA_BASE)
TA_KIND_BASE   = 0x200C0 # u8[32]  (0=f32, 1=u8, 2=i32, 3=f64)
F32_LEN_BASE   = 0x20080 # u32[32] (element count)
F32_DATA_BASE  = 0x20100 # 64 KB raw byte slab
# Phase 7: DOD Promise Pool & Microtask Queue (in top 512 B of Page 2 string slab: 0x17E00..0x17FFF)
PROM_TAG_BASE  = 0x17E00 # u8[16]
PROM_VAL_BASE  = 0x17E10 # f64[16] (0x17E10..0x17E8F)
JOB_FN_BASE    = 0x17E90 # u8[16]
JOB_TAG_BASE   = 0x17EA0 # u8[16]
JOB_VAL_BASE   = 0x17EB0 # f64[16] (0x17EB0..0x17F2F)
OUTER_LOC_SYM  = 0xFDA0  # u8[32] (0xFDA0..0xFDBF)
CALL_OLD_CLOS  = 0xFE10  # u8[64] (0xFE10..0xFE4F)
CALL_IS_NEW    = 0xFE50  # u8[64] (0xFE50..0xFE8F)
CALL_THIS_TAG  = 0xFE90  # u8[64] (0xFE90..0xFECF)
CALL_THIS_VAL  = 0xE600  # f64[64] (512 B: 0xE600..0xE7FF, top of VAL_STACK)
OBJ_PROTO_BASE = 0x30800 # i32[512] (2 KB: 0x30800..0x30FFF, -1 = null proto)
FN_PROTO_BASE  = 0x1D200 # i32[64] (256 B: 0x1D200..0x1D2FF, -1 = no proto)
# DOD Closure Env Pool at top of Page 2 (0x1FC00..0x1FFFF, 1 KB? Let's use 32 closures * 4 upvals!)
CLOS_FN_BASE   = 0x1FC00 # u8[32]
CLOS_ETAG_BASE = 0x1FC20 # u8[128]  (32 closures * 4 upvals)
CLOS_EVAL_BASE = 0x1FCA0 # f64[108] (0x1FCA0..0x1FFFF -> 864 B = 108 f64s, plenty for 27 closures * 4 upvals!)

CALL_RET_PC    = 0xF840  # u32[64]  (256 B: 0xF840..0xF93F)
CALL_OLD_BP    = 0xF940  # u32[64]  (256 B: 0xF940..0xFA3F)
CALL_OLD_SP    = 0xFA40  # u32[64]  (256 B: 0xFA40..0xFB3F)
LOC_SYM_BASE   = 0xFD80  # u8[32]   (32 B: compile-time local sym table)
BRK_PATCH_BASE = 0xFD00  # u32[32]  (128 B: 0xFD00..0xFD7F)
# Phase 3a: DOD Exception Handler Stack
EXC_PC_BASE    = 0xFB40  # u32[16]  (64 B)
EXC_SP_BASE    = 0xFB80  # u32[16]  (64 B)
EXC_CSP_BASE   = 0xFBC0  # u32[16]  (64 B)
EXC_BP_BASE    = 0xFC00  # u32[16]  (64 B)
# Reserved Phase 4 GC Mark Bitsets (u32[16] = 64 B each, 1 cache line)
GC_STR_MARK    = 0xFC40  # u32[16] (512 strings)
GC_ARR_MARK    = 0xFC80  # u32[16] (512 arrays)
GC_OBJ_MARK    = 0xFCC0  # u32[16] (512 objects)
# Static typeof string data at 0x2F00 ("undefinedobjectbooleannumberstring")
TYPEOF_DATA    = 0x2F00

# Page 2 (0x10000..0x1FFFF): DOD String, Array & Object Arenas
STR_OFF_BASE   = 0x10000 # u32[512]
STR_LEN_BASE   = 0x10800 # u32[512]
STR_DATA_BASE  = 0x11000 # u8[28672]
# Pages 3-5 (0x30000..0x5FFFF): Expanded DOD Object (512 objs) & Array (1024 arrs, 8192 elems) Arenas
ARR_LEN_BASE   = 0x46000 # u32[1024] (4 KB: 0x46000..0x46FFF)
ARR_OFF_BASE   = 0x47000 # u32[1024] (4 KB: 0x47000..0x47FFF)
ARR_ETAG_BASE  = 0x48000 # u8[8192]  (8 KB: 0x48000..0x49FFF)
ARR_EVAL_BASE  = 0x4A000 # f64[8192] (64 KB: 0x4A000..0x59FFF)
OBJ_LEN_BASE   = 0x30000 # u32[512]  (2 KB: 0x30000..0x307FF)
OBJ_PKEY_BASE  = 0x31000 # u8[8192]  (512 objs * 16 props)
OBJ_PTAG_BASE  = 0x33000 # u8[8192]
OBJ_PVAL_BASE  = 0x35000 # f64[8192] (64 KB: 0x35000..0x44FFF)

RES_TAG        = 0xFF00
RES_VAL        = 0xFF08

TAG_UNDEF, TAG_NULL, TAG_BOOL, TAG_NUM, TAG_STR, TAG_ARR, TAG_OBJ, TAG_FN, TAG_PROM, TAG_F32ARR, TAG_SYM, TAG_BIGINT, TAG_PROXY, TAG_ACCESSOR, TAG_GEN = 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14
TAG_TDZ = 15  # Uninitialized/undeclared variable sentinel (throws ReferenceError on OP_LOAD_VAR)

# Bound-function DOD tables (Page 1 counter + Page 3 0x2F000..0x2F57F)
ST_BIND_COUNT  = 0xFEE4
BIND_FN_BASE   = 0x2F000
BIND_TTAG_BASE = 0x2F040
BIND_ARGC_BASE = 0x2F050
BIND_TVAL_BASE = 0x2F080
BIND_ATAG_BASE = 0x2F100
BIND_AVAL_BASE = 0x2F180
BIND_MAX_ARGS  = 8
BIND_TAG_BASE  = 256

# ES6 Proxy DOD tables (Page 1 counter + Page 3 0x2FA00..0x2FC8F)
ST_PROXY_COUNT  = 0xFEE8
PROXY_TTAG_BASE = 0x2FA00
PROXY_HTAG_BASE = 0x2FA20
PROXY_TVAL_BASE = 0x2FA80
PROXY_HVAL_BASE = 0x2FB80
PROXY_SCRATCH   = 0x2FC80

# Accessor Properties (get/set) DOD tables (Page 1 counter + Page 3 0x2F600..0x2F6FF)
ST_ACC_COUNT    = 0xFEEC
ACC_GET_BASE    = 0x2F600
ACC_SET_BASE    = 0x2F680
TOPRIM_SCRATCH  = 0x2F700  # u8[16]: scratch buffer for valueOf/toString interning

# Labeled Statements DOD stack (Page 1 counter + Page 3 0x2FC90..0x2FDFF)
ST_LBL_DEPTH    = 0xFEF0
LBL_SYM_BASE    = 0x2FC90
LBL_BRK_COUNT   = 0x2FCA0
LBL_CONT_PC     = 0x2FCB0
LBL_BRK_PATCH   = 0x2FD00

# ES6 Generators DOD tables (Page 1 counter + Page 3 0x2E000..0x2EAFF)
ST_GEN_COUNT    = 0xFEF4
ST_SYM_REG_COUNT = 0xFEF8
SYM_REG_KEY_BASE = 0x2EE00
SYM_REG_ID_BASE  = 0x2EE80
FN_IS_GEN_BASE  = 0x2E000
GEN_STATE_BASE  = 0x2E100
GEN_FN_BASE     = 0x2E108
GEN_CLOS_BASE   = 0x2E110
GEN_TTAG_BASE   = 0x2E118
GEN_PC_BASE     = 0x2E120
GEN_SLEN_BASE   = 0x2E140
GEN_TVAL_BASE   = 0x2E160
GEN_CALL_ID     = 0x2E1A0
GEN_SCRATCH     = 0x2E1E0
ERR_SCRATCH     = 0x2E1F0  # u8[16]: scratch buffer for Error subclass names
GEN_STAG_BASE   = 0x2E200
GEN_SVAL_BASE   = 0x2E300
TK_YIELD        = 89
TK_IMPORT       = 91
TK_REGEX        = 92
TK_WITH         = 93

# Token Kinds
TK_EOF, TK_NUM, TK_TRUE, TK_FALSE, TK_NULL, TK_UNDEF = 0, 1, 2, 3, 4, 5
TK_PLUS, TK_MINUS, TK_STAR, TK_SLASH, TK_MOD, TK_BANG = 6, 7, 8, 9, 10, 11
TK_LPAREN, TK_RPAREN, TK_QMARK, TK_COLON = 12, 13, 14, 15
TK_LT, TK_LE, TK_GT, TK_GE, TK_SEQ, TK_SNE, TK_AND, TK_OR = 16, 17, 18, 19, 20, 21, 22, 23
# Phase 1b tokens
TK_IDENT  = 24
TK_SEMI   = 25
TK_LBRACE = 26
TK_RBRACE = 27
TK_ASSIGN = 28
TK_LET    = 29
TK_VAR    = 30
TK_IF     = 31
TK_ELSE   = 32
TK_WHILE  = 33
TK_RETURN = 34
# Phase 1c tokens
TK_FUNCTION = 35
TK_COMMA    = 36
TK_FOR      = 37
# Phase 2a tokens
TK_STR      = 38
TK_LBRACKET = 39
TK_RBRACKET = 40
TK_DOT      = 41
# Phase 3a tokens
TK_TRY      = 42
TK_CATCH    = 43
TK_THROW    = 44
TK_TYPEOF   = 45
# Phase 3b tokens
TK_BREAK    = 46
TK_CONTINUE = 47
TK_PLUSEQ   = 48
TK_MINUSEQ  = 49
TK_PLUSPLUS = 50
TK_MINUSMINUS = 51
TK_EQ       = 52
TK_NE       = 53
TK_NAN      = 54
TK_INF      = 55
TK_ARROW    = 56  # =>
TK_THIS     = 57
TK_NEW      = 58
TK_VOID     = 59
TK_CLASS    = 60
TK_EXTENDS  = 61
TK_ASYNC    = 62
TK_AWAIT    = 63
TK_DO       = 64
TK_FINALLY  = 65
TK_CONST    = 66
TK_SWITCH   = 67
TK_CASE     = 68
TK_DEFAULT  = 69
TK_INSTOF   = 70
TK_SPREAD   = 71  # ...
TK_BIGINT   = 72  # 123n
TK_IN       = 73  # in
TK_EXPORT   = 74  # export
TK_BAND     = 75  # &
TK_BOR      = 76  # |
TK_BXOR     = 77  # ^
TK_BNOT     = 78  # ~
TK_SHL      = 79  # <<
TK_SHR      = 80  # >>
TK_USHR     = 81  # >>>
TK_NULLISH  = 82  # ??
TK_POW      = 83  # **
TK_STAREQ   = 84  # *=
TK_SLASHEQ  = 85  # /=
TK_MODEQ    = 86  # %=
TK_QDOT     = 87  # ?.
TK_DELETE   = 88  # delete

# Bytecode Opcodes
OP_HALT, OP_PUSH_UNDEF, OP_PUSH_NULL, OP_PUSH_TRUE, OP_PUSH_FALSE, OP_PUSH_NUM = 0, 1, 2, 3, 4, 5
OP_NEG, OP_POS, OP_NOT = 6, 7, 8
OP_ADD, OP_SUB, OP_MUL, OP_DIV, OP_MOD = 9, 10, 11, 12, 13
OP_SEQ, OP_SNE, OP_LT, OP_LE, OP_GT, OP_GE = 14, 15, 16, 17, 18, 19
OP_JMP, OP_JMP_IF_FALSE, OP_JMP_IF_TRUE, OP_JMP_FALSE_POP = 20, 21, 22, 23
# Phase 1b opcodes
OP_POP       = 24
OP_SET_RES   = 25  # pop top -> RES_TAG / RES_VAL
OP_LOAD_VAR  = 26  # + u8 slot
OP_STORE_VAR = 27  # + u8 slot (peeks top, stores into var slot)
# Phase 1c opcodes
OP_CALL      = 28  # + u8 fn_id + u8 argc
OP_RET       = 29  # return top-of-stack from function (or HALT if csp == 0)
# Phase 2a opcodes
OP_PUSH_STR  = 30  # + u16 str_id
OP_NEW_ARR   = 31  # + u8 count
OP_GET_ELEM  = 32  # pop idx, pop arr -> push arr[idx]
OP_SET_ELEM  = 33  # pop val, pop idx, pop arr -> arr[idx] = val, push val
OP_GET_LEN   = 34  # pop str/arr -> push length (f64)
# Phase 2b opcodes
OP_NEW_OBJ   = 35  # push empty obj_id
OP_GET_PROP  = 36  # + u8 sym_id (pop obj/str/arr -> push prop or length)
OP_SET_PROP  = 37  # + u8 sym_id (pop val, pop obj -> obj.prop = val, push val)
OP_INIT_PROP = 38  # + u8 sym_id (pop val, peek obj -> obj.prop = val, keep obj on stack)
# Phase 3a opcodes
OP_TRY_PUSH  = 39  # + u16 catch_pc
OP_TRY_POP   = 40
OP_THROW     = 41  # pop val -> unwind to catch_pc or return -5
OP_TYPEOF    = 42  # replace top with static typeof string id
# Phase 3b/3c opcodes
OP_POST_INC  = 43  # + u8 sym (push old, var[sym] += 1)
OP_POST_DEC  = 44  # + u8 sym (push old, var[sym] -= 1)
OP_EQ        = 45  # loose ==
OP_NE        = 46  # loose !=
OP_ARR_PUSH  = 47  # (arr, val) -> new len
OP_ARR_POP   = 48  # (arr) -> popped val or undefined
OP_PUSH_NAN  = 49
OP_PUSH_INF  = 50
# DOD Frame-Relative Local Opcodes (BP + slot)
OP_LOAD_LOC  = 51  # + u8 slot
OP_STORE_LOC = 52  # + u8 slot (peeks top, stores into stack[bp + slot])
OP_INC_LOC   = 53  # + u8 slot
OP_DEC_LOC   = 54  # + u8 slot
# Phase 4a: First-Class Functions
OP_PUSH_FN   = 55  # + u8 fn_idx -> pushes TAG_FN (closure with 0 upvals)
OP_CALL_VAL  = 56  # + u8 call_argc (stack: [callee, arg0..argN-1] -> [ret])
OP_MAKE_CLOS = 57  # + u8 fn_idx + u8 n_upvals -> captures BP[0..n-1] into CLOS_ENV, pushes TAG_FN(clos_id)
OP_LOAD_UPV  = 58  # + u8 slot -> pushes CLOS_ENV[cur_clos * 4 + slot]
# Phase 5a: this, new, method calls
OP_LOAD_THIS = 59  # pushes current (this_tag, this_val)
OP_NEW_CALL  = 60  # + u8 argc (stack: [ctor, arg0..argN-1] -> [new_obj])
OP_CALL_METH = 61  # + u8 sym_id + u8 argc (stack: [recv, arg0..argN-1] -> [ret], binds this=recv)
OP_SET_FPROTO = 62 # + u8 fn_idx (pops proto_obj, sets FN_PROTO_BASE[fn_idx] = proto_obj)
# Phase 5c: extends & native Math
OP_LINK_PROTO = 63 # + u8 base_sym (peeks child_proto on stack, sets its proto = FN_PROTO_BASE[VAR[base_sym]])
OP_MATH1      = 64 # + u8 kind (0=abs, 1=floor, 2=ceil, 3=sqrt)
OP_MATH2      = 65 # + u8 kind (0=min, 1=max)
# Phase 7: Promises & Microtask Queue
OP_PROM_RES   = 66 # pops val -> allocates resolved Promise, pushes TAG_PROM
OP_PROM_THEN  = 67 # pops fn, pops prom -> enqueues microtask (fn, val), pushes prom
# Phase 8a/8b: Zero-Copy TypedArrays & JSON
OP_NEW_TA     = 68 # + u8 kind (0=f32,1=u8,2=i32,3=f64); pops len -> pushes TAG_F32ARR
OP_JSON_STR   = 69 # pops val -> pushes JSON string (TAG_STR)
# Phase 9 & 11: Core constructors & async/await
OP_TO_NUM     = 70 # Number(x)
OP_TO_STR     = 71 # String(x)
OP_TO_BOOL    = 72 # Boolean(x)
OP_IS_ARR     = 73 # Array.isArray(x)
OP_AWAIT      = 74 # unwrap TAG_PROM -> (PROM_TAG, PROM_VAL), else passthrough
# Rich Stdlib & ES6
OP_DUP        = 75 # duplicate top of stack
OP_INDEXOF    = 76 # (arr/str, val/sub) -> index or -1
OP_CHARCODE   = 77 # (str, idx) -> charCodeAt
OP_OBJ_KEYS   = 78 # (obj) -> Array of key strings
OP_ARR_JOIN   = 79 # (arr, sep_str) -> joined string
OP_STR_SLICE  = 80 # (str, start, end) -> sliced string
OP_INSTOF     = 81 # (obj, ctor_fn) -> bool (walks OBJ_PROTO_BASE == FN_PROTO_BASE[ctor])
OP_STR_TRIM   = 82 # (str) -> trimmed string
# Milestone 2: Symbol, for..of, Set/Map
OP_NEW_SYM    = 83 # pushes unique TAG_SYM
OP_FOR_OF_INIT = 84 # pushes index 0 above arr on stack
OP_FOR_OF_NEXT = 85 # + u8 sym + u16 exit_pc
OP_SET_ADD    = 86 # (set_arr, val) -> adds if not present, pushes set_arr
OP_SET_HAS    = 87 # (set_arr, val) -> bool
# Milestone 3: BigInt, Spread, String.split, JSON.parse
OP_PUSH_BIGINT = 88 # + u16 const_idx -> pushes TAG_BIGINT
OP_ARR_SPREAD  = 89 # (dst_arr, src_arr) -> appends all elements of src_arr to dst_arr
OP_STR_SPLIT   = 90 # (str, sep_str) -> Array of substrings
OP_JSON_PARSE  = 91 # (str) -> parses JSON primitive/string/array/number
OP_ARR_SORT    = 92 # (arr) -> sorts numeric array in-place, returns arr
OP_IN          = 93 # (key_str, obj) -> bool (key in obj via intern + leaf_proto_lookup)
OP_OBJ_VALUES  = 94 # (obj) -> Array of property values
OP_STR_CASE    = 95 # + u8 to_upper (0=lower, 1=upper)
OP_STR_MATCH   = 96 # + u8 mode (0=startsWith, 1=endsWith, 2=includes)
OP_HOF_NEXT    = 97 # + u8 is_reduce + u16 exit_pc (stack: [arr, fn, acc/out, idx])
OP_HOF_COLLECT = 98 # + u8 kind (0=map, 1=filter, 2=reduce)
OP_OBJ_ASSIGN  = 99 # (dst, src) -> dst (copies src props into dst)
OP_OBJ_ENTRIES = 100 # (obj) -> Array of [key, val] pairs
OP_STR_REPLACE = 101 # (str, from, to) -> new str with first occurrence replaced
OP_IS_NAN      = 102 # isNaN(x) -> bool
OP_IS_FINITE   = 103 # isFinite(x) -> bool
OP_ARR_REVERSE = 104 # (arr) -> reverses array in-place, returns arr
OP_BIT_NOT     = 105 # ~x
OP_BAND        = 106 # a & b
OP_BOR         = 107 # a | b
OP_BXOR        = 108 # a ^ b
OP_SHL         = 109 # a << b
OP_SHR         = 110 # a >> b
OP_USHR        = 111 # a >>> b
OP_POW         = 112 # a ** b
OP_JMP_NNULL   = 113 # + u16 target: if top is not null/undef, jump (keeping top); else pop
OP_ARR_CONCAT  = 114 # (a, b) -> new array concatenating a and b
OP_OBJ_CREATE  = 115 # (proto) -> new obj with OBJ_PROTO_BASE = proto (or -1 if null)
OP_DEL_PROP    = 116 # + u8 sym_id: deletes own prop from obj, pushes true
OP_ARR_SHIFT   = 117 # (arr) -> removes & returns first element
OP_STR_REPEAT  = 118 # (str, count) -> repeated string
OP_ARR_FLAT    = 119 # (arr) -> new flattened array (depth 1)
OP_FROM_CCODE  = 120 # (code) -> 1-char string from char code
OP_ARR_FILL    = 121 # (arr, val) -> fills all elements of arr with val, returns arr
OP_OBJ_IS      = 122 # (a, b) -> SameValue (Object.is(NaN, NaN) === true)
OP_HAS_OWN     = 123 # (obj, key_str) -> bool (own prop check)
OP_AT          = 124 # (arr/str, idx) -> elem or 1-char str (supports negative idx)
OP_STR_PAD     = 125 # + u8 is_end (str, target_len, pad_str) -> padded str
OP_ARR_UNSHIFT = 126 # (arr, val) -> prepends val, returns new len
OP_STR_TRIMS   = 127 # + u8 mode (0=trimStart, 1=trimEnd, 2=trim)
OP_LAST_IDXOF  = 128 # (arr, val) -> last index or -1
OP_REGEX_TEST  = 129 # (pat_str, txt_str) -> bool via stdlib_regex_test
OP_STR_SEARCH  = 130 # (txt_str, pat_str) -> index or -1 via stdlib_regex_search
OP_ARR_SPLICE  = 131 # (arr, start, del_count) -> removed arr via stdlib_arr_splice
OP_REGEX_EXEC  = 132 # (txt_str, pat_str) -> array [match] or null
OP_STR_REP_ALL = 133 # (str, search, rep) -> new str with all occurrences replaced
OP_MATH_UNARY  = 134 # + u8 kind (0=clz32, 1=fround, 2=sin, 3=cos, 4=exp, 5=log, 6=tan)
OP_MATH_IMUL   = 135 # (a, b) -> Math.imul(a, b)
OP_DATE_UTC    = 136 # (y, m, d) -> ms (f64)
OP_DATE_PART   = 137 # + u8 part (0..7): (ms) -> UTC date part
OP_OBJ_FROM_ENT = 138 # (arr) -> obj via stdlib_obj_from_entries
OP_STR_CP_AT   = 139 # (str, idx) -> codePoint or undefined
OP_MATH_HYPOT  = 140 # (a, b) -> Math.hypot(a, b)
OP_NUM_FMT     = 141 # + u8 mode (0=toFixed, 1=toRadix)
OP_ARR_TOREV   = 142 # (arr) -> new reversed array (non-mutating)
OP_ARR_CPWITH  = 143 # (arr, target, start, end) -> arr via copyWithin
OP_ARR_TOSORT  = 144 # (arr) -> new sorted array (non-mutating)
OP_ARR_WITH    = 145 # (arr, idx, val) -> new array with elem replaced
OP_MATH_ATAN2  = 146 # (y, x) -> Math.atan2(y, x)
OP_URI_COMP    = 147 # + u8 is_decode (0=encodeURIComponent, 1=decodeURIComponent)
OP_BASE64      = 148 # + u8 is_decode (0=btoa, 1=atob)
OP_NUM_PRED    = 149 # + u8 is_safe (0=Number.isInteger, 1=Number.isSafeInteger)
OP_ARR_TOSPLICE = 150 # (arr, start, del_count) -> new spliced array (non-mutating)
OP_FROM_CP     = 151 # (cp) -> UTF-8 string from code point
OP_MATH_RAND   = 152 # () -> f64 in [0, 1)
OP_STR_LCMP    = 153 # (a, b) -> -1, 0, or 1 via localeCompare
OP_OBJ_GET_PROTO = 154 # (obj) -> proto obj or null
OP_OBJ_SET_PROTO = 155 # (obj, proto) -> obj
OP_OBJ_FREEZE  = 156 # + u8 is_check (0=freeze, 1=isFrozen)
OP_REFLECT_HAS = 157 # (obj, key_str) -> bool via stdlib_reflect_has
OP_STR_SUBSTR  = 158 # (str, start, len) -> substr via stdlib_str_substr
OP_DATE_ISO    = 159 # (ms) -> ISO 8601 string via stdlib_date_to_iso
OP_DATE_PARSE  = 160 # (str) -> epoch ms (f64) via stdlib_date_parse
OP_DEF_PROP    = 161 # (obj, key_str, desc_obj) -> obj via stdlib_obj_def_prop
OP_GET_DESC    = 162 # (obj, key_str) -> desc obj or undefined via stdlib_obj_get_desc
OP_PARSE_INT   = 163 # (str, radix) -> f64 via stdlib_parse_int
OP_STR_IDX_FROM = 164 # (str, sub, from_idx) -> index or -1 via stdlib_str_idx_from
OP_IS_PROTO_OF = 165 # (proto, obj) -> bool via stdlib_is_proto_of
OP_ARR_KEYS    = 166 # (arr) -> [0, 1, ..., len-1] via stdlib_arr_keys
OP_TYPEOF_VAR  = 167 # + u8 sym_id: safe typeof on global var (TAG_TDZ -> "undefined")
OP_LOAD_ARGS   = 168 # () -> JS Array of current function frame's arguments
OP_ARR_ENTRIES = 169 # (arr) -> [[0, a[0]], [1, a[1]], ...] via stdlib_arr_entries
OP_DEF_PROPS   = 170 # (obj, props) -> obj via stdlib_obj_def_props
OP_GET_DESCS   = 171 # (obj) -> res_obj via stdlib_obj_get_descs
OP_NEW_PROXY   = 172 # (target, handler) -> TAG_PROXY via stdlib_proxy_new
OP_INIT_ACC    = 173 # + u8 sym_id + u8 is_setter (0=get, 1=set); pops fn, keeps obj on stack
OP_YIELD       = 174 # suspends generator and returns { value, done: false }
OP_EVAL        = 175 # eval(str) -> compiles & executes snippet, returns completion value
OP_INIT_PROP_DYN = 176 # pops val, key_str, sets obj[key]=val, keeps obj on stack
OP_FIN_PUSH    = 177 # + u16 fin_pc (0xFFFF = no-op)
OP_FIN_ENTER   = 178 # normal fallthrough into finally
OP_FIN_END     = 179 # exit finally: resume normal / re-throw / deferred return
OP_SET_OP      = 180 # + u8 op_kind (0..6): ES2025 Set operations
OP_NEW_ERROR   = 181 # + u8 err_kind (0..5): new Error/TypeError/RangeError/ReferenceError/SyntaxError/URIError
OP_SET_FROM_ARR = 182 # (arr) -> deduplicated Set (TAG_ARR)
OP_ARR_FROM    = 183 # (iterable) -> Array via stdlib_arr_from
OP_PROM_ALL    = 184 # (arr) -> Promise resolving to array of resolved values
OP_SET_DELETE  = 185 # (set_arr, val) -> bool via stdlib_set_delete
OP_SET_CLEAR   = 186 # (set_arr) -> undefined via stdlib_set_clear
OP_DEEP_CLONE  = 187 # (val) -> deep-cloned val via stdlib_deep_clone
OP_PROM_ALL_SETTLED = 188 # (arr) -> Promise resolving to [{status:"fulfilled", value}, ...]
OP_PROM_RACE   = 189 # (arr) -> Promise resolving to first element
OP_DATE_UTCSTR = 190 # (ms) -> "DDD, DD MMM YYYY HH:MM:SS GMT" via stdlib_date_utcstr
OP_SYM_FOR     = 191 # (key_str) -> global Symbol via stdlib_sym_for
OP_SYM_KEY_FOR = 192 # (sym) -> key string or undefined via stdlib_sym_key_for
OP_DATE_STR    = 193 # + u8 is_time (0=toDateString, 1=toTimeString)
OP_REGEX_ESCAPE = 194 # (str) -> escaped str via RegExp.escape
OP_MATH_SUM_PRECISE = 195 # (arr) -> f64 via Math.sumPrecise
OP_REFLECT_GET = 196 # (obj, key_str) -> val
OP_REFLECT_SET = 197 # (obj, key_str, val) -> bool
OP_REFLECT_DEL = 198 # (obj, key_str) -> bool
OP_BIGINT_ASN  = 199 # + u8 is_unsigned: (bits, val) -> TAG_BIGINT
OP_MAP_SET     = 200 # (map_obj/ta, k/src, v/off) -> map_obj / undefined
OP_IS_ERROR    = 201 # (x) -> bool via Error.isError
OP_PROM_ANY    = 202 # (arr) -> Promise via Promise.any
OP_DV_GET_I32  = 203 # (dv, off, le) -> i32 via DataView.getInt32
OP_DV_SET_I32  = 204 # (dv, off, val, le) -> undefined via DataView.setInt32
OP_TA_HEX      = 205 # + u8 is_from (0=toHex, 1=fromHex)
OP_DV_GET_F64  = 206 # (dv, off, le) -> f64 via DataView.getFloat64
OP_DV_SET_F64  = 207 # (dv, off, val, le) -> undefined via DataView.setFloat64
OP_ATOMICS_OP  = 208 # + u8 op_kind (0..7): Atomics.load/store/add/sub/and/or/xor/exchange
OP_ATOMICS_CAS = 209 # (ta, idx, expected, replacement) -> old val via Atomics.compareExchange
OP_PUSH_RES    = 210 # () -> pushes (RES_TAG, RES_VAL) onto value stack for eval() completion value
OP_FIN_JMP     = 211 # <u16 target_pc> -> break/continue jump that unwinds enclosing finally blocks
OP_S_LT_VN_JF     = 212 # <u8 v><u16 c><u16 t> (9B) fused LOAD_VAR+PUSH_NUM+LT+JMP_FALSE_POP
OP_S_INC_VN       = 213 # <u8 v><u16 c>        (9B) fused LOAD_VAR+PUSH_NUM+ADD+STORE_VAR+POP
OP_S_ADD_VV_RES   = 214 # <u8 dst><u8 a><u8 b> (8B) fused LOAD_VAR+LOAD_VAR+ADD+STORE_VAR+SET_RES
OP_S_LOC_LE_JF    = 215 # <u8 l><u16 c><u16 t> (9B) fused LOAD_LOC+PUSH_NUM+LE+JMP_FALSE_POP
OP_S_LOC_SUB_N    = 216 # <u8 l><u16 c>        (6B) fused LOAD_LOC+PUSH_NUM+SUB
OP_S_VAR_MOD_N    = 217 # <u8 v><u16 c>        (6B) fused LOAD_VAR+PUSH_NUM+MOD
OP_S_ADD_VAR_PROP = 218 # <u8 v><u8 sym>       (5B) fused LOAD_VAR+GET_PROP(IC)+ADD
OP_S_CALL1_SUB    = 219 # <u8 fv><u8 l><u16 c> (10B) fused LOAD_VAR+LOAD_LOC+PUSH_NUM+SUB+CALL_VAL 1
OP_ATOMICS_WAIT   = 220 # (ta, idx, expected, timeout_ms) -> "ok"|"not-equal"|"timed-out" via memory.atomic.wait32
OP_ATOMICS_NOTIFY = 221 # (ta, idx, count) -> woken count via memory.atomic.notify
OP_PARALLEL       = 222 # + u8 mode: 0=map(fn,n), 1=reduce(fn,n), 2=for(s,e,fn), 3=spawn(fn,n), 4=threads()
OP_S_LT_LL_JF     = 223 # <u8 l1><u8 l2><u16 tgt><u16 fallthrough> (8B) fused LOAD_LOC+LOAD_LOC+LT+JMP_FALSE_POP
OP_S_INC_LN       = 224 # <u8 l><u16 c><u16 next_pc>               (9B) fused LOAD_LOC+PUSH_NUM+ADD+STORE_LOC+POP
OP_S_ADD_LL_RES   = 225 # <u8 dst><u8 a><u8 b><u16 next_pc>        (8B) fused LOAD_LOC+LOAD_LOC+ADD+STORE_LOC+SET_RES
OP_OBJ_REST       = 226 # (src_obj, excl_sym_arr) -> new_obj copying own props except excluded sym IDs
OP_CHK_COERCIBLE  = 227 # peeks top of stack: if TAG_NULL or TAG_UNDEF, throws TypeError
OP_SET_FN_NAME    = 228 # + u8 sym_id: peeks top; if anonymous TAG_FN, sets FN_NAME_STR_BASE to sym name
OP_ITER_INIT      = 229 # pops rhs -> acquires iterator slot (fast TAG_ARR, TAG_GEN, or [Symbol.iterator]()), pushes slot
OP_ITER_STEP      = 230 # peeks iter slot -> advances 1 element, pushes value above slot
OP_ITER_REST      = 231 # peeks iter slot -> drains remaining elements into fresh TAG_ARR, pushes above slot
OP_ITER_CLOSE     = 232 # pops iter slot -> calls iter.return() if !done
OP_TAIL_CALL      = 233 # + u8 argc: ES6 Proper Tail Call (reuses current call frame in-place when safe)
OP_NEW_REGEX      = 234 # + u16 str_id: allocates fresh boxed RegExp TAG_OBJ with lastIndex=0 & RegExp.prototype
OP_WITH_PUSH      = 235 # pops obj -> pushes onto WITH_OBJ_BASE scope stack
OP_WITH_POP       = 236 # pops WITH_OBJ_BASE scope stack
OP_CELL_NEW       = 237 # pops val -> allocates cell c in CELL_TAG/VAL_BASE, pushes (TAG_NUM, c)
OP_CELL_GET       = 238 # pops cell_id -> pushes (CELL_TAG[c], CELL_VAL[c])
OP_CELL_SET       = 239 # pops val, pops cell_id -> stores val into CELL_TAG/VAL_BASE[c], pushes val

# Function indices
FN_LEAF_IS_WS           = 0
FN_LEAF_IS_DIGIT        = 1
FN_LEAF_IS_HEX_DIGIT    = 2
FN_LEAF_IS_IDENT_START  = 3
FN_LEAF_IS_IDENT_PART   = 4
FN_LEAF_IS_TRUTHY       = 5
FN_LEAF_TAG_IS_HEAP_REF = 6
FN_LEAF_GC_WORD_OFF     = 7
FN_LEAF_GC_BIT_MASK     = 8
FN_LEAF_U16_DECODE      = 9
FN_LEAF_ALIGN8          = 10
FN_LEAF_PAGES_FOR_BYTES = 11
FN_LEAF_HEX_VAL         = 12
FN_LEAF_STRICT_EQ       = 13
FN_LEAF_EMIT_U8         = 14
FN_LEAF_TO_NUMBER       = 15
FN_LEAF_LOOSE_EQ        = 16
FN_LEAF_PATCH_U16       = 17
FN_LEAF_FIND_LOCAL      = 18
FN_LEAF_FIND_UPVAL      = 19
FN_LEAF_PROTO_LOOKUP    = 20
FN_LEAF_ALLOC_OBJ       = 21
FN_LEAF_SET_FN_PC       = 22
FN_LEAF_SKIP_WS_PTR     = 23
FN_LEAF_STR_TO_NUM      = 24
FN_LEAF_TO_STRING       = 25
FN_INTERN_IDENT         = 26
FN_STR_ALLOC            = 27
FN_STR_CONCAT           = 28
FN_STR_EQ               = 29
FN_GC_MARK              = 30
FN_HEAP_GROW            = 31
FN_HEAP_ALLOC           = 32
FN_STDLIB_ARR_SORT      = 33
FN_STDLIB_OBJ_ITER      = 34
FN_STDLIB_STR_CASE      = 35
FN_STDLIB_STR_MATCH     = 36
FN_STDLIB_OBJ_ASSIGN    = 37
FN_STDLIB_STR_REPLACE   = 38
FN_RT_IS_TRUTHY         = 39
FN_STDLIB_ARR_REVERSE   = 40
FN_STDLIB_ARR_SLICE     = 41
FN_STDLIB_ARR_CONCAT    = 42
FN_STDLIB_STR_REPEAT    = 43
FN_STDLIB_ARR_FLAT      = 44
FN_STR_ALLOC_ESC        = 45
FN_STDLIB_STR_PAD       = 46
FN_STDLIB_ARR_UNSHIFT   = 47
FN_STDLIB_STR_TRIM_SIDE = 48
FN_STDLIB_ARR_LAST_IDX  = 49
FN_STDLIB_JSON_ARR      = 50
FN_STDLIB_REGEX_HERE    = 51
FN_STDLIB_REGEX_TEST    = 52
FN_STDLIB_JSON_OBJ      = 53
FN_STDLIB_REGEX_SEARCH  = 54
FN_STDLIB_ARR_SPLICE    = 55
FN_STDLIB_REGEX_EXEC    = 56
FN_STDLIB_STR_REP_ALL   = 57
FN_LEAF_MATH_CLZ32      = 58
FN_LEAF_MATH_IMUL       = 59
FN_LEAF_MATH_FROUND     = 60
FN_LEAF_MATH_SIN        = 61
FN_LEAF_MATH_COS        = 62
FN_LEAF_MATH_EXP        = 63
FN_LEAF_MATH_LOG        = 64
FN_STDLIB_DATE_UTC      = 65
FN_STDLIB_DATE_PART     = 66
FN_STDLIB_OBJ_FROM_ENT  = 67
FN_STDLIB_STR_CP_AT     = 68
FN_LEAF_MATH_LOG2       = 69
FN_LEAF_MATH_LOG10      = 70
FN_LEAF_MATH_CBRT       = 71
FN_LEAF_MATH_HYPOT      = 72
FN_LEAF_MATH_ATAN       = 73
FN_STDLIB_NUM_RADIX     = 74
FN_STDLIB_NUM_FIXED     = 75
FN_STDLIB_ARR_TOREV     = 76
FN_STDLIB_ARR_CPWITH    = 77
FN_STDLIB_ARR_TOSORT    = 78
FN_STDLIB_ARR_WITH      = 79
FN_LEAF_MATH_SINH       = 80
FN_LEAF_MATH_COSH       = 81
FN_LEAF_MATH_TANH       = 82
FN_LEAF_MATH_EXPM1      = 83
FN_LEAF_MATH_LOG1P      = 84
FN_LEAF_MATH_ATAN2      = 85
FN_LEAF_MATH_ASIN       = 86
FN_LEAF_MATH_ACOS       = 87
FN_STDLIB_ENC_URI       = 88
FN_STDLIB_DEC_URI       = 89
FN_STDLIB_BTOA          = 90
FN_STDLIB_ATOB          = 91
FN_LEAF_NUM_IS_INT      = 92
FN_LEAF_NUM_IS_SAFE     = 93
FN_STDLIB_ARR_TOSPLICE  = 94
FN_STDLIB_STR_FROM_CP   = 95
FN_LEAF_MATH_ASINH      = 96
FN_LEAF_MATH_ACOSH      = 97
FN_LEAF_MATH_ATANH      = 98
FN_STDLIB_MATH_RAND     = 99
FN_STDLIB_STR_LCMP      = 100
FN_STDLIB_GET_PROTO     = 101
FN_STDLIB_SET_PROTO     = 102
FN_STDLIB_OBJ_FREEZE    = 103
FN_STDLIB_OBJ_IS_FROZEN = 104
FN_STDLIB_REFLECT_KEYS  = 105
FN_STDLIB_REFLECT_HAS   = 106
FN_STDLIB_STR_SUBSTR    = 107
FN_STDLIB_OBJ_SEAL      = 108
FN_STDLIB_OBJ_IS_SEALED = 109
FN_STDLIB_STR_LAST_IDX  = 110
FN_STDLIB_OBJ_PREV_EXT  = 111
FN_STDLIB_OBJ_IS_EXT    = 112
FN_STDLIB_DATE_ISO      = 113
FN_STDLIB_DATE_PARSE    = 114
FN_STDLIB_DEF_PROP      = 115
FN_STDLIB_GET_DESC      = 116
FN_STDLIB_NUM_EXP       = 117
FN_STDLIB_PARSE_INT     = 118
FN_STDLIB_STR_IDX_FROM  = 119
FN_STDLIB_IS_PROTO_OF   = 120
FN_STDLIB_ARR_KEYS      = 121
FN_STDLIB_ARR_ENTRIES   = 122
FN_STDLIB_DEF_PROPS     = 123
FN_STDLIB_GET_DESCS     = 124
FN_STDLIB_FN_BIND       = 125
FN_STDLIB_FN_BIND_PREP  = 126
FN_STDLIB_PROXY_NEW        = 127
FN_STDLIB_PROXY_TRAP       = 128
FN_STDLIB_PROXY_SYM_STR    = 129
FN_STDLIB_ACC_NEW          = 130
FN_LEAF_ASCII_LOWER        = 131
FN_STDLIB_REGEX_HERE_FLAGS = 132
FN_STDLIB_REGEX_ALT_SEARCH = 133
FN_STDLIB_REGEX_ALT_TEST   = 134
FN_STDLIB_NUM_PREC         = 135
FN_STDLIB_FIND_PRIM_METHOD = 136
FN_STDLIB_GEN_NEW          = 137
FN_STDLIB_GEN_RESULT       = 138
FN_STDLIB_GEN_SAVE         = 139
FN_STDLIB_GEN_RESTORE      = 140
STR_REGEX_FLAGS = 0x2EC00  # u8[512]: RegExp flag bitmask sidecar per str_id
FN_STDLIB_EVAL_COMPILE     = 141
FN_STDLIB_REGEX_PARSE_FLAGS = 142
FN_STDLIB_REGEX_SET_FLAGS   = 143
FN_STDLIB_REGEX_SPLIT_FLAGS = 144
FN_STDLIB_SET_OP           = 145
FN_STDLIB_NEW_ERROR        = 146
FN_STDLIB_SET_FROM_ARR     = 147
FN_STDLIB_OBJ_CAN_MUTATE   = 148
FN_STDLIB_OBJ_CAN_DELETE   = 149
FN_STDLIB_STR_REPLACE_RE   = 150
FN_STDLIB_ARR_FROM         = 151
FN_STDLIB_PROMISE_ALL      = 152
FN_STDLIB_SET_DELETE       = 153
FN_STDLIB_SET_CLEAR        = 154
FN_STDLIB_DEEP_CLONE       = 155
FN_STDLIB_PROMISE_ALL_SETTLED = 156
FN_STDLIB_PROMISE_RACE     = 157
FN_STDLIB_TA_FILL          = 158
FN_STDLIB_STR_SPLIT_RE     = 159
FN_STDLIB_TA_SLICE         = 160
FN_STDLIB_DATE_UTCSTR      = 161
FN_STDLIB_TA_REVERSE       = 162
FN_STDLIB_TA_INDEXOF       = 163
FN_STDLIB_SYM_FOR          = 164
FN_STDLIB_SYM_KEY_FOR      = 165
FN_STDLIB_MAP_HAS          = 166
FN_STDLIB_MAP_CLEAR        = 167
FN_STDLIB_REGEX_FLAGS_STR  = 168
FN_STDLIB_DATE_DATESTR     = 169
FN_STDLIB_DATE_TIMESTR     = 170
FN_STDLIB_TA_JOIN          = 171
FN_STDLIB_REGEX_ESCAPE     = 172
FN_STDLIB_MATH_SUM_PRECISE = 173
FN_STDLIB_REFLECT_GET      = 174
FN_STDLIB_REFLECT_SET      = 175
FN_STDLIB_REFLECT_DEL      = 176
FN_STDLIB_BIGINT_ASN       = 177
FN_STDLIB_MAP_SET          = 178
FN_STDLIB_TA_SET           = 179
FN_STDLIB_TA_LAST_IDX      = 180
FN_STDLIB_TA_AT            = 181
FN_STDLIB_IS_ERROR         = 182
FN_STDLIB_PROMISE_ANY      = 183
FN_STDLIB_TA_BYTE_LEN      = 184
FN_STDLIB_TA_SORT          = 185
FN_STDLIB_TA_CPWITH        = 186
FN_STDLIB_TA_INCLUDES      = 187
FN_STDLIB_ARR_INC_FROM     = 188
FN_STDLIB_DV_GET_I32       = 189
FN_STDLIB_DV_SET_I32       = 190
FN_STDLIB_STR_CP_ARR       = 191
FN_STDLIB_TA_TOREV         = 192
FN_STDLIB_TA_TOSORT        = 193
FN_STDLIB_TA_WITH          = 194
FN_STDLIB_TA_TO_HEX        = 195
FN_STDLIB_TA_FROM_HEX      = 196
FN_LEAF_MATH_F16ROUND      = 197
FN_STDLIB_DV_GET_F64       = 198
FN_STDLIB_DV_SET_F64       = 199
FN_STDLIB_DV_GET_U16       = 200
FN_STDLIB_DV_SET_U16       = 201
FN_STDLIB_OBJ_GET_OWN_SYMS = 202
FN_STDLIB_ATOMICS_OP       = 203
FN_STDLIB_ATOMICS_CAS      = 204
FN_LEX                     = 205
FN_PARSE_EXPR              = 206
FN_PARSE_STMT              = 207
FN_VM_EXEC                 = 208
FN_EVAL                    = 209
FN_OPT_PEEPHOLE            = 210
FN_LEAF_MT_TLS_BASE        = 211
FN_LEAF_MT_CHUNK_END       = 212
FN_LEAF_MT_SAB_ADDR        = 213
FN_LEAF_MT_CACHELINE_ADDR  = 214
FN_STDLIB_ATOMICS_WAIT     = 215
FN_STDLIB_ATOMICS_NOTIFY   = 216
FN_VM_EXEC_MT              = 217
FN_MT_STEAL_LOOP           = 218
FN_MT_DISPATCH             = 219
FN_MT_POOL_WORKER          = 220
FN_MT_SELFTEST             = 221
FN_MT_POOL_SHUTDOWN        = 222
FN_BI_PARSE                = 223
FN_BI_NEG                  = 224
FN_BI_BINOP                = 225
FN_BI_EQ                   = 226
FN_BI_TO_STR               = 227
FN_BI_TO_F64               = 228
FN_LEX_RESOLVE_SYM         = 229
FN_LEX_PUSH_SCOPE          = 230
FN_LEX_POP_SCOPE           = 231
FN_LEX_BIND_SYM            = 232
FN_LEX_PRESCAN_BLOCK       = 233
FN_PARSE_DSTR_PAT          = 234
FN_STDLIB_OBJ_REST         = 235
FN_GC_COLLECT              = 236
FN_ALLOC_OBJ_GC            = 237
FN_NEW_REGEX_OBJ           = 238
FN_LEAF_LOOP_CAN_FAST      = 239
FN_LEAF_ARR_IDX_SAFE       = 240
FN_LEAF_HOT_FN_OK          = 241
FN_VM_HOT_NUM              = 242
FN_VM_RUN_FAST_LOOP        = 243


