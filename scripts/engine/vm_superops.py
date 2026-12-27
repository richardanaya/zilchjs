"""Inline Cache (IC) for `OP_GET_PROP` and self-deoptimizing VM superops (`212..218`).

Memory layout (Page 6 tail, zero overlap with `TOK_AUX_BASE` 0x60000..0x63FFF
and `TOK_NUM_BASE` 0x64000..0x6BFFF):
  - `IC_BASE = 0x6C000`  # u16[8192] (16 KB: 0x6C000..0x6FFFF), indexed by PC << 1
    Entry bit layout (little-endian u16):
      - bit 15     : valid flag (1 = populated, 0 = empty)
      - bits 13..4 : `obj_id` (0..511; 9 bits used, bit 14 = 0)
      - bits 3..0  : own property slot index `k` (0..15)
    Since every IC hit validates `(entry >> 4) == (0x800 | obj_id)`,
    `k < OBJ_LEN_BASE[obj_id]`, `OBJ_PKEY_BASE[slot] == sym_id`, and the
    expected property tag (not `TAG_ACCESSOR` for `OP_GET_PROP`, `TAG_NUM`
    for `OP_S_ADD_VAR_PROP`), stale or deleted entries are always rejected.

Wiring instructions for `scripts/engine/vm.py`:
  1. Import:
       from .vm_superops import (
           IC_BASE,
           emit_vm_get_prop_ic_fast,
           emit_vm_get_prop_ic_store,
           emit_vm_superops,
       )
  2. Bump `NUM_OPS = 219` (opcodes 0..218).
  3. In `OP_GET_PROP` (op 36), right after `read_u8()` and loading
     `RESI = SP - 1`, `TA`, `ARGC` (before `emit_vm_proxy_get`):
       emit_vm_get_prop_ic_fast(f, L, lambda: f.br(NUM_OPS - 36 + 2))
     (`br_dispatch_36()` is called inside 2 nested `if_` blocks -> depth +2.)
  4. In `OP_GET_PROP` (op 36), on the `TAG_OBJ` hit path right after
     `emit_vm_acc_get(...)` (before writing `OBJ_PTAG_BASE[PSYM]` / `OBJ_PVAL_BASE[PSYM]`):
       emit_vm_get_prop_ic_store(f, L)
  5. Right after opcode 211 (`emit_vm_op_jmp_fin(...)`) and before `$default`:
       emit_vm_superops(f, L, push_val, NUM_OPS)
"""

from .wasm_emit import WasmFunc, F64, uleb
from .layout import (
    BC_BASE,
    CALL_FAST_BASE,
    CALL_OLD_BP,
    CALL_OLD_SP,
    CALL_RET_PC,
    CONST_BASE,
    FN_ARGC_BASE,
    FN_IS_GEN_BASE,
    FN_LEAF_PROTO_LOOKUP,
    FN_PC_BASE,
    FN_REST_BASE,
    OBJ_LEN_BASE,
    OBJ_PKEY_BASE,
    OBJ_PTAG_BASE,
    OBJ_PVAL_BASE,
    OP_ADD,
    OP_CALL_VAL,
    OP_GET_PROP,
    ST_HAS_ARGS,
    TAG_FN,
    OP_JMP_FALSE_POP,
    OP_LE,
    OP_LOAD_LOC,
    OP_LOAD_VAR,
    OP_LT,
    OP_MOD,
    OP_POP,
    OP_PUSH_NUM,
    OP_SET_RES,
    OP_STORE_LOC,
    OP_STORE_VAR,
    OP_SUB,
    OP_S_LT_LL_JF,
    OP_S_INC_LN,
    OP_S_ADD_LL_RES,
    RES_TAG,
    RES_VAL,
    TAG_ACCESSOR,
    TAG_NUM,
    TAG_OBJ,
    TAG_STACK_BASE,
    VAL_STACK_BASE,
    VAR_TAG_BASE,
    VAR_VAL_BASE,
)

# Inline Cache table on Page 6 tail: u16[8192] (0x6C000..0x6FFFF)
IC_BASE = 0x6C000

# Self-deoptimizing VM superop opcodes (212..218)
OP_S_LT_VN_JF     = 212  # <v> <c0> <c1> <t0> <t1>  (span 9B)
OP_S_INC_VN       = 213  # <v> <c0> <c1>            (span 9B)
OP_S_ADD_VV_RES   = 214  # <dst> <a> <b>            (span 8B)
OP_S_LOC_LE_JF    = 215  # <l> <c0> <c1> <t0> <t1>  (span 9B)
OP_S_LOC_SUB_N    = 216  # <l> <c0> <c1>            (span 6B)
OP_S_VAR_MOD_N    = 217  # <v> <c0> <c1>            (span 6B)
OP_S_ADD_VAR_PROP = 218
OP_S_CALL1_SUB    = 219  # <v> <sym>                (span 5B)


def _i32_load16_u(f: WasmFunc, off: int = 0, align: int = 1) -> WasmFunc:
    """Emit WebAssembly `i32.load16_u` (opcode 0x2F, little-endian)."""
    return f.op(0x2F, align, *uleb(off))


def _i32_store16(f: WasmFunc, off: int = 0, align: int = 1) -> WasmFunc:
    """Emit WebAssembly `i32.store16` (opcode 0x3B, little-endian)."""
    return f.op(0x3B, align, *uleb(off))


def emit_vm_get_prop_ic_fast(f: WasmFunc, L: dict, br_dispatch_36) -> None:
    """Emit monomorphic Inline Cache fast-path at the top of `OP_GET_PROP` (36).

    Placement:
      Right after `read_u8()` (`IDX = sym_id`, so instruction PC is `PC - 2`)
      and loading `RESI = SP - 1`, `TA = TAG_STACK[RESI]`,
      `ARGC = i32(VAL_STACK[RESI])`, before `emit_vm_proxy_get`.

    Checks:
      1. Outer `if_` (depth +1): `TA == TAG_OBJ` AND
         `(u16[IC_BASE + ((PC - 2) << 1)] >> 4) == (0x800 | ARGC)`.
      2. Inner `if_` (depth +2): with `K = entry & 0xF` and
         `PSYM = (ARGC << 4) | K`, verifies `K < OBJ_LEN_BASE[ARGC]`,
         `OBJ_PKEY_BASE[PSYM] == IDX`, and `OBJ_PTAG_BASE[PSYM] != TAG_ACCESSOR`.

    On hit:
      Writes `(OBJ_PTAG_BASE[PSYM], OBJ_PVAL_BASE[PSYM])` to `STACK[RESI]`
      and calls `br_dispatch_36()`.

    Nesting depth:
      `br_dispatch_36()` is invoked inside **2** nested `if_` blocks (depth +2
      relative to `OP_GET_PROP` body). Callers at top level of opcode 36 must
      pass `lambda: f.br(NUM_OPS - 36 + 2)`.

    On miss:
      Falls through with `PC`, `SP`, `IDX`, `RESI`, `TA`, and `ARGC` preserved
      (only scratch locals `TB`, `K`, `PSYM` may be modified).
    """
    PC = L["PC"]
    IDX = L["IDX"]
    TA = L["TA"]
    TB = L["TB"]
    RESI = L["RESI"]
    ARGC = L["ARGC"]
    K = L["K"]
    PSYM = L["PSYM"]

    # Outer if_ (depth +1): TA == TAG_OBJ && (u16[IC_BASE + ((PC - 2) << 1)] >> 4) == (0x800 | ARGC)
    f.local_get(TA).i32_const(TAG_OBJ).i32_eq()
    f.local_get(PC).i32_const(2).i32_sub().i32_const(1).i32_shl()
    _i32_load16_u(f, off=IC_BASE, align=1).local_tee(TB)
    f.i32_const(4).i32_shr_u()
    f.i32_const(0x800).local_get(ARGC).i32_or().i32_eq()
    f.i32_and().if_()

    # Extract K = entry & 0xF and PSYM = (ARGC << 4) | K
    f.local_get(TB).i32_const(0xF).i32_and().local_set(K)
    f.local_get(ARGC).i32_const(4).i32_shl().local_get(K).i32_or().local_set(PSYM)

    # Inner if_ (depth +2): K < OBJ_LEN[ARGC] && OBJ_PKEY[PSYM] == IDX && OBJ_PTAG[PSYM] != TAG_ACCESSOR
    f.local_get(K)
    f.local_get(ARGC).i32_const(2).i32_shl().i32_load(off=OBJ_LEN_BASE)
    f.i32_lt_s()
    f.local_get(PSYM).i32_load8_u(off=OBJ_PKEY_BASE).local_get(IDX).i32_eq().i32_and()
    f.local_get(PSYM).i32_load8_u(off=OBJ_PTAG_BASE).local_tee(TB)
    f.i32_const(TAG_ACCESSOR).i32_ne().i32_and()
    f.if_()

    # Hit: copy (tag, val) into STACK[RESI] and dispatch next opcode (depth +2)
    f.local_get(RESI).local_get(TB).i32_store8(off=TAG_STACK_BASE)
    f.local_get(RESI).i32_const(3).i32_shl()
    f.local_get(PSYM).i32_const(3).i32_shl().f64_load(off=OBJ_PVAL_BASE)
    f.f64_store(off=VAL_STACK_BASE)
    br_dispatch_36()

    f.end()  # end inner if_
    f.end()  # end outer if_


def emit_vm_get_prop_ic_store(f: WasmFunc, L: dict) -> None:
    """Populate the `OP_GET_PROP` Inline Cache on a non-accessor own-property hit.

    Placement:
      On the `OP_GET_PROP` `TAG_OBJ` hit path (`PSYM >= 0`), right after
      `emit_vm_acc_get(...)` when `PSYM` is the found property slot and `ARGC`
      is `obj_id`.

    Behavior:
      If `(PSYM >> 4) == ARGC` (own property, not inherited from prototype) and
      `ARGC < 512`, stores `0x8000 | (ARGC << 4) | (PSYM & 0xF)` (equivalently
      `0x8000 | PSYM`) as a little-endian u16 at `IC_BASE + ((PC - 2) << 1)`.
      Preserves all VM locals (`PC`, `RESI`, `PSYM`, `ARGC`, etc.).
    """
    PC = L["PC"]
    ARGC = L["ARGC"]
    PSYM = L["PSYM"]

    f.local_get(PSYM).i32_const(4).i32_shr_u().local_get(ARGC).i32_eq()
    f.local_get(ARGC).i32_const(512).i32_lt_u().i32_and().if_()
    f.local_get(PC).i32_const(2).i32_sub().i32_const(1).i32_shl()
    f.i32_const(0x8000).local_get(PSYM).i32_or()
    _i32_store16(f, off=IC_BASE, align=1)
    f.end()


def emit_vm_superops(f: WasmFunc, L: dict, push_val, num_ops: int) -> None:
    """Emit the 7 self-deoptimizing VM superop handlers (`212..218`).

    Each handler starts with `f.end()` (closing its dispatch block) and ends
    with `f.br(num_ops - op)` back to `$dispatch`. At entry to every handler,
    the dispatch fetch has already incremented `PC` by 1, so the instruction
    start offset is `start = PC - 1` and packed operands begin at `BC_BASE[PC]`.

    Opcodes emitted:
      - 212 `OP_S_LT_VN_JF`     `<v> <c0> <c1> <t0> <t1>` (9B)
      - 213 `OP_S_INC_VN`       `<v> <c0> <c1>`           (9B)
      - 214 `OP_S_ADD_VV_RES`   `<dst> <a> <b>`           (8B)
      - 215 `OP_S_LOC_LE_JF`    `<l> <c0> <c1> <t0> <t1>` (9B)
      - 216 `OP_S_LOC_SUB_N`    `<l> <c0> <c1>`           (6B)
      - 217 `OP_S_VAR_MOD_N`    `<v> <c0> <c1>`           (6B)
      - 218 `OP_S_ADD_VAR_PROP` `<v> <sym>`               (5B)
    """
    PC = L["PC"]
    SP = L["SP"]
    SSP = L["SSP"]
    TA = L["TA"]
    TB = L["TB"]
    VA = L["VA"]
    VB = L["VB"]
    ARGC = L["ARGC"]
    IDX = L["IDX"]
    RESI = L["RESI"]
    PSYM = L["PSYM"]
    K = L["K"]

    # ------------------------------------------------------------------
    # 212: OP_S_LT_VN_JF <v> <c0> <c1> <t0> <t1>  (span 9B, start = PC - 1)
    #   Fast: VAR_TAG[v] == TAG_NUM -> VAR_VAL[v] < CONST[c] ? start+9 : tgt
    #   Deopt: restore [26, v, 5, c0, c1, 16, 23, t0, t1], PC = start
    # ------------------------------------------------------------------
    f.end()
    f.local_get(PC).i32_load8_u(off=BC_BASE).local_tee(IDX)  # IDX = v
    f.i32_load8_u(off=VAR_TAG_BASE).i32_const(TAG_NUM).i32_eq().if_()
    f.local_get(PC)
    _i32_load16_u(f, off=BC_BASE + 1, align=0).local_set(K)  # K = c
    f.local_get(IDX).i32_const(3).i32_shl().f64_load(off=VAR_VAL_BASE)
    f.local_get(K).i32_const(3).i32_shl().f64_load(off=CONST_BASE)
    f.f64_lt().if_()
    # Threaded fallthrough PC stored at BC[start + 6..7] == BC[PC + 5..6]
    f.local_get(PC)
    _i32_load16_u(f, off=BC_BASE + 5, align=0).local_tee(K)
    f.local_get(PC).i32_lt_s().if_()
    f.local_get(L.get("FUEL", 15)).i32_const(1).i32_sub().local_tee(L.get("FUEL", 15)).i32_eqz().if_().i32_const(-6).ret().end()
    f.end()
    f.local_get(K).local_set(PC)
    f.else_()
    f.local_get(PC)
    _i32_load16_u(f, off=BC_BASE + 3, align=0).local_set(PC)  # tgt
    f.end()
    f.else_()
    # Deopt: save c and tgt before overwriting BC_BASE[start..start+8]
    f.local_get(PC)
    _i32_load16_u(f, off=BC_BASE + 1, align=0).local_set(K)     # c0..c1
    f.local_get(PC)
    _i32_load16_u(f, off=BC_BASE + 3, align=0).local_set(ARGC)  # t0..t1
    f.local_get(PC).i32_const(1).i32_sub().local_tee(RESI)      # RESI = start
    f.i32_const(OP_LOAD_VAR).i32_store8(off=BC_BASE)
    f.local_get(RESI).local_get(IDX).i32_store8(off=BC_BASE + 1)
    f.local_get(RESI).i32_const(OP_PUSH_NUM).i32_store8(off=BC_BASE + 2)
    f.local_get(RESI).local_get(K)
    _i32_store16(f, off=BC_BASE + 3, align=0)
    f.local_get(RESI).i32_const(OP_LT).i32_store8(off=BC_BASE + 5)
    f.local_get(RESI).i32_const(OP_JMP_FALSE_POP).i32_store8(off=BC_BASE + 6)
    f.local_get(RESI).local_get(ARGC)
    _i32_store16(f, off=BC_BASE + 7, align=0)
    f.local_get(RESI).local_set(PC)
    f.end()
    f.br(num_ops - OP_S_LT_VN_JF)

    # ------------------------------------------------------------------
    # 213: OP_S_INC_VN <v> <c0> <c1>  (span 9B, start = PC - 1)
    #   Fast: VAR_TAG[v] == TAG_NUM -> VAR_VAL[v] += CONST[c], PC = start + 9
    #   Deopt: restore [26, v, 5, c0, c1, 9, 27, v, 24], PC = start
    # ------------------------------------------------------------------
    f.end()
    f.local_get(PC).i32_load8_u(off=BC_BASE).local_set(IDX)  # IDX = v
    f.local_get(PC)
    _i32_load16_u(f, off=BC_BASE + 1, align=0).local_set(K)  # K = c
    f.local_get(IDX).i32_load8_u(off=VAR_TAG_BASE).i32_const(TAG_NUM).i32_eq().if_()
    f.local_get(IDX).i32_const(3).i32_shl().local_tee(PSYM)
    f.local_get(PSYM).f64_load(off=VAR_VAL_BASE)
    f.local_get(K).i32_const(3).i32_shl().f64_load(off=CONST_BASE)
    f.f64_add().f64_store(off=VAR_VAL_BASE)
    # Threaded next PC stored at BC[start + 4..5] == BC[PC + 3..4]
    f.local_get(PC)
    _i32_load16_u(f, off=BC_BASE + 3, align=0).local_tee(K)
    f.local_get(PC).i32_lt_s().if_()
    f.local_get(L.get("FUEL", 15)).i32_const(1).i32_sub().local_tee(L.get("FUEL", 15)).i32_eqz().if_().i32_const(-6).ret().end()
    f.end()
    f.local_get(K).local_set(PC)
    f.else_()
    # Deopt: restore [26, v, 5, c0, c1, 9, 27, v, 24]
    f.local_get(PC).i32_const(1).i32_sub().local_tee(RESI)  # RESI = start
    f.i32_const(OP_LOAD_VAR).i32_store8(off=BC_BASE)
    f.local_get(RESI).local_get(IDX).i32_store8(off=BC_BASE + 1)
    f.local_get(RESI).i32_const(OP_PUSH_NUM).i32_store8(off=BC_BASE + 2)
    f.local_get(RESI).local_get(K)
    _i32_store16(f, off=BC_BASE + 3, align=0)
    f.local_get(RESI).i32_const(OP_ADD).i32_store8(off=BC_BASE + 5)
    f.local_get(RESI).i32_const(OP_STORE_VAR).i32_store8(off=BC_BASE + 6)
    f.local_get(RESI).local_get(IDX).i32_store8(off=BC_BASE + 7)
    f.local_get(RESI).i32_const(OP_POP).i32_store8(off=BC_BASE + 8)
    f.local_get(RESI).local_set(PC)
    f.end()
    f.br(num_ops - OP_S_INC_VN)

    # ------------------------------------------------------------------
    # 214: OP_S_ADD_VV_RES <dst> <a> <b>  (span 8B, start = PC - 1)
    #   Fast: ((VAR_TAG[a] - 3) | (VAR_TAG[b] - 3)) == 0 ->
    #         VA = VAR_VAL[a] + VAR_VAL[b],
    #         store (TAG_NUM, VA) to VAR[dst] & (RES_TAG, RES_VAL), PC = start + 8
    #   Deopt: restore [26, a, 26, b, 9, 27, dst, 25], PC = start
    # ------------------------------------------------------------------
    f.end()
    f.local_get(PC).i32_load8_u(off=BC_BASE).local_set(IDX)       # IDX = dst
    f.local_get(PC).i32_load8_u(off=BC_BASE + 1).local_set(ARGC)  # ARGC = a
    f.local_get(PC).i32_load8_u(off=BC_BASE + 2).local_set(K)     # K = b
    f.local_get(ARGC).i32_load8_u(off=VAR_TAG_BASE).i32_const(TAG_NUM).i32_sub()
    f.local_get(K).i32_load8_u(off=VAR_TAG_BASE).i32_const(TAG_NUM).i32_sub()
    f.i32_or().i32_eqz().if_()
    f.local_get(ARGC).i32_const(3).i32_shl().f64_load(off=VAR_VAL_BASE)
    f.local_get(K).i32_const(3).i32_shl().f64_load(off=VAR_VAL_BASE)
    f.f64_add().local_set(VA)
    f.local_get(IDX).i32_const(TAG_NUM).i32_store8(off=VAR_TAG_BASE)
    f.local_get(IDX).i32_const(3).i32_shl().local_get(VA).f64_store(off=VAR_VAL_BASE)
    f.i32_const(RES_TAG).i32_const(TAG_NUM).i32_store()
    f.i32_const(RES_VAL).local_get(VA).f64_store()
    # Threaded next PC stored at BC[start + 4..5] == BC[PC + 3..4]
    f.local_get(PC)
    _i32_load16_u(f, off=BC_BASE + 3, align=0).local_tee(K)
    f.local_get(PC).i32_lt_s().if_()
    f.local_get(L.get("FUEL", 15)).i32_const(1).i32_sub().local_tee(L.get("FUEL", 15)).i32_eqz().if_().i32_const(-6).ret().end()
    f.end()
    f.local_get(K).local_set(PC)
    f.else_()
    # Deopt: restore [26, a, 26, b, 9, 27, dst, 25]
    f.local_get(PC).i32_const(1).i32_sub().local_tee(RESI)  # RESI = start
    f.i32_const(OP_LOAD_VAR).i32_store8(off=BC_BASE)
    f.local_get(RESI).local_get(ARGC).i32_store8(off=BC_BASE + 1)
    f.local_get(RESI).i32_const(OP_LOAD_VAR).i32_store8(off=BC_BASE + 2)
    f.local_get(RESI).local_get(K).i32_store8(off=BC_BASE + 3)
    f.local_get(RESI).i32_const(OP_ADD).i32_store8(off=BC_BASE + 4)
    f.local_get(RESI).i32_const(OP_STORE_VAR).i32_store8(off=BC_BASE + 5)
    f.local_get(RESI).local_get(IDX).i32_store8(off=BC_BASE + 6)
    f.local_get(RESI).i32_const(OP_SET_RES).i32_store8(off=BC_BASE + 7)
    f.local_get(RESI).local_set(PC)
    f.end()
    f.br(num_ops - OP_S_ADD_VV_RES)

    # ------------------------------------------------------------------
    # 215: OP_S_LOC_LE_JF <l> <c0> <c1> <t0> <t1>  (span 9B, start = PC - 1)
    #   Fast: TAG_STACK[SSP + l] == TAG_NUM ->
    #         VAL_STACK[SSP + l] <= CONST[c] ? start+9 : tgt
    #   Deopt: restore [51, l, 5, c0, c1, 17, 23, t0, t1], PC = start
    # ------------------------------------------------------------------
    f.end()
    f.local_get(PC).i32_load8_u(off=BC_BASE).local_tee(IDX)  # IDX = l
    f.local_get(SSP).i32_add().local_tee(PSYM)               # PSYM = SSP + l
    f.i32_load8_u(off=TAG_STACK_BASE).i32_const(TAG_NUM).i32_eq().if_()
    f.local_get(PC)
    _i32_load16_u(f, off=BC_BASE + 1, align=0).local_set(K)  # K = c
    f.local_get(PSYM).i32_const(3).i32_shl().f64_load(off=VAL_STACK_BASE)
    f.local_get(K).i32_const(3).i32_shl().f64_load(off=CONST_BASE)
    f.f64_le().if_()
    f.local_get(PC).i32_const(8).i32_add().local_set(PC)  # start + 9
    f.else_()
    f.local_get(PC)
    _i32_load16_u(f, off=BC_BASE + 3, align=0).local_set(PC)  # tgt
    f.end()
    f.else_()
    # Deopt: save c and tgt before overwriting BC_BASE[start..start+8]
    f.local_get(PC)
    _i32_load16_u(f, off=BC_BASE + 1, align=0).local_set(K)     # c0..c1
    f.local_get(PC)
    _i32_load16_u(f, off=BC_BASE + 3, align=0).local_set(ARGC)  # t0..t1
    f.local_get(PC).i32_const(1).i32_sub().local_tee(RESI)      # RESI = start
    f.i32_const(OP_LOAD_LOC).i32_store8(off=BC_BASE)
    f.local_get(RESI).local_get(IDX).i32_store8(off=BC_BASE + 1)
    f.local_get(RESI).i32_const(OP_PUSH_NUM).i32_store8(off=BC_BASE + 2)
    f.local_get(RESI).local_get(K)
    _i32_store16(f, off=BC_BASE + 3, align=0)
    f.local_get(RESI).i32_const(OP_LE).i32_store8(off=BC_BASE + 5)
    f.local_get(RESI).i32_const(OP_JMP_FALSE_POP).i32_store8(off=BC_BASE + 6)
    f.local_get(RESI).local_get(ARGC)
    _i32_store16(f, off=BC_BASE + 7, align=0)
    f.local_get(RESI).local_set(PC)
    f.end()
    f.br(num_ops - OP_S_LOC_LE_JF)

    # ------------------------------------------------------------------
    # 216: OP_S_LOC_SUB_N <l> <c0> <c1>  (span 6B, start = PC - 1)
    #   Fast: TAG_STACK[SSP + l] == TAG_NUM ->
    #         push_val(TAG_NUM, VAL_STACK[SSP + l] - CONST[c]), PC = start + 6
    #   Deopt: restore [51, l, 5, c0, c1, 10], PC = start
    # ------------------------------------------------------------------
    f.end()
    f.local_get(PC).i32_load8_u(off=BC_BASE).local_tee(IDX)  # IDX = l
    f.local_get(SSP).i32_add().local_set(PSYM)               # PSYM = SSP + l
    f.local_get(PC)
    _i32_load16_u(f, off=BC_BASE + 1, align=0).local_set(K)  # K = c
    f.local_get(PSYM).i32_load8_u(off=TAG_STACK_BASE).i32_const(TAG_NUM).i32_eq().if_()

    def _emit_loc_sub_n_val():
        f.local_get(PSYM).i32_const(3).i32_shl().f64_load(off=VAL_STACK_BASE)
        f.local_get(K).i32_const(3).i32_shl().f64_load(off=CONST_BASE)
        f.f64_sub()

    push_val(lambda: f.i32_const(TAG_NUM), _emit_loc_sub_n_val)
    f.local_get(PC).i32_const(5).i32_add().local_set(PC)  # start + 6
    f.else_()
    # Deopt: restore [51, l, 5, c0, c1, 10]
    f.local_get(PC).i32_const(1).i32_sub().local_tee(RESI)  # RESI = start
    f.i32_const(OP_LOAD_LOC).i32_store8(off=BC_BASE)
    f.local_get(RESI).local_get(IDX).i32_store8(off=BC_BASE + 1)
    f.local_get(RESI).i32_const(OP_PUSH_NUM).i32_store8(off=BC_BASE + 2)
    f.local_get(RESI).local_get(K)
    _i32_store16(f, off=BC_BASE + 3, align=0)
    f.local_get(RESI).i32_const(OP_SUB).i32_store8(off=BC_BASE + 5)
    f.local_get(RESI).local_set(PC)
    f.end()
    f.br(num_ops - OP_S_LOC_SUB_N)

    # ------------------------------------------------------------------
    # 217: OP_S_VAR_MOD_N <v> <c0> <c1>  (span 6B, start = PC - 1)
    #   Fast: VAR_TAG[v] == TAG_NUM -> VA = VAR_VAL[v], VB = CONST[c];
    #         int fast-path (i32.rem_s) or float mod; push_val(TAG_NUM, res), PC = start + 6
    #   Deopt: restore [26, v, 5, c0, c1, 13], PC = start
    # ------------------------------------------------------------------
    f.end()
    f.local_get(PC).i32_load8_u(off=BC_BASE).local_set(IDX)  # IDX = v
    f.local_get(PC)
    _i32_load16_u(f, off=BC_BASE + 1, align=0).local_set(K)  # K = c
    f.local_get(IDX).i32_load8_u(off=VAR_TAG_BASE).i32_const(TAG_NUM).i32_eq().if_()
    f.local_get(IDX).i32_const(3).i32_shl().f64_load(off=VAR_VAL_BASE).local_set(VA)
    f.local_get(K).i32_const(3).i32_shl().f64_load(off=CONST_BASE).local_set(VB)

    def _emit_var_mod_n_val():
        # Integer fast-path: VA == trunc(VA) && VB == trunc(VB) && VB != 0
        # && -2e9 < VA < 2e9 && -2e9 < VB < 2e9 -> i32.rem_s (trap-free)
        f.local_get(VA).local_get(VA).f64_trunc().f64_eq()
        f.local_get(VB).local_get(VB).f64_trunc().f64_eq().i32_and()
        f.local_get(VB).f64_const(0.0).f64_ne().i32_and()
        f.local_get(VA).f64_const(2000000000.0).f64_lt().i32_and()
        f.local_get(VA).f64_const(-2000000000.0).f64_gt().i32_and()
        f.local_get(VB).f64_const(2000000000.0).f64_lt().i32_and()
        f.local_get(VB).f64_const(-2000000000.0).f64_gt().i32_and().if_(F64)
        f.local_get(VA).i32_trunc_f64_s().local_get(VB).i32_trunc_f64_s()
        f.i32_rem_s().f64_convert_i32_s()
        f.else_()
        f.local_get(VA).local_get(VA).local_get(VB).f64_div().f64_trunc()
        f.local_get(VB).f64_mul().f64_sub()
        f.end()

    push_val(lambda: f.i32_const(TAG_NUM), _emit_var_mod_n_val)
    f.local_get(PC).i32_const(5).i32_add().local_set(PC)  # start + 6
    f.else_()
    # Deopt: restore [26, v, 5, c0, c1, 13]
    f.local_get(PC).i32_const(1).i32_sub().local_tee(RESI)  # RESI = start
    f.i32_const(OP_LOAD_VAR).i32_store8(off=BC_BASE)
    f.local_get(RESI).local_get(IDX).i32_store8(off=BC_BASE + 1)
    f.local_get(RESI).i32_const(OP_PUSH_NUM).i32_store8(off=BC_BASE + 2)
    f.local_get(RESI).local_get(K)
    _i32_store16(f, off=BC_BASE + 3, align=0)
    f.local_get(RESI).i32_const(OP_MOD).i32_store8(off=BC_BASE + 5)
    f.local_get(RESI).local_set(PC)
    f.end()
    f.br(num_ops - OP_S_VAR_MOD_N)

    # ------------------------------------------------------------------
    # 218: OP_S_ADD_VAR_PROP <v> <sym>  (span 5B, start = PC - 1)
    #   Fast: TAG_STACK[SP - 1] == TAG_NUM && VAR_TAG[v] == TAG_OBJ:
    #     - IC hit at IC_BASE[start << 1] with OBJ_PTAG[slot] == TAG_NUM ->
    #       VAL_STACK[SP - 1] += OBJ_PVAL[slot], PC = start + 5, br $dispatch
    #     - IC miss: FN_LEAF_PROTO_LOOKUP(ARGC, sym); if found, own
    #       (slot >> 4 == ARGC), ARGC < 512, and OBJ_PTAG[slot] == TAG_NUM ->
    #       populate IC_BASE[start << 1], VAL_STACK[SP - 1] += OBJ_PVAL[slot],
    #       PC = start + 5, br $dispatch
    #   Deopt: restore [26, v, 36, sym, 9], PC = start
    # ------------------------------------------------------------------
    f.end()
    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)      # RESI = SP - 1
    f.local_get(PC).i32_const(1).i32_sub().local_set(TA)        # TA = start
    f.local_get(PC).i32_load8_u(off=BC_BASE).local_set(TB)      # TB = v
    f.local_get(PC).i32_load8_u(off=BC_BASE + 1).local_set(IDX) # IDX = sym

    # Guard: TAG_STACK[RESI] == TAG_NUM && VAR_TAG[v] == TAG_OBJ (depth +1)
    f.local_get(RESI).i32_load8_u(off=TAG_STACK_BASE).i32_const(TAG_NUM).i32_eq()
    f.local_get(TB).i32_load8_u(off=VAR_TAG_BASE).i32_const(TAG_OBJ).i32_eq()
    f.i32_and().if_()

    # ARGC = obj_id = i32(VAR_VAL[v])
    f.local_get(TB).i32_const(3).i32_shl().f64_load(off=VAR_VAL_BASE)
    f.i32_trunc_f64_s().local_set(ARGC)

    # IC fast-path: entry = u16[IC_BASE + (start << 1)] (depth +2)
    f.local_get(TA).i32_const(1).i32_shl()
    _i32_load16_u(f, off=IC_BASE, align=1).local_tee(K)
    f.i32_const(4).i32_shr_u()
    f.i32_const(0x800).local_get(ARGC).i32_or().i32_eq().if_()
    f.local_get(K).i32_const(0xF).i32_and().local_set(K)
    f.local_get(ARGC).i32_const(4).i32_shl().local_get(K).i32_or().local_set(PSYM)
    # Verify k < OBJ_LEN[ARGC] && OBJ_PKEY[slot] == sym && OBJ_PTAG[slot] == TAG_NUM (depth +3)
    f.local_get(K)
    f.local_get(ARGC).i32_const(2).i32_shl().i32_load(off=OBJ_LEN_BASE)
    f.i32_lt_s()
    f.local_get(PSYM).i32_load8_u(off=OBJ_PKEY_BASE).local_get(IDX).i32_eq().i32_and()
    f.local_get(PSYM).i32_load8_u(off=OBJ_PTAG_BASE).i32_const(TAG_NUM).i32_eq().i32_and()
    f.if_()
    f.local_get(RESI).i32_const(3).i32_shl().local_tee(K)
    f.local_get(K).f64_load(off=VAL_STACK_BASE)
    f.local_get(PSYM).i32_const(3).i32_shl().f64_load(off=OBJ_PVAL_BASE)
    f.f64_add().f64_store(off=VAL_STACK_BASE)
    f.local_get(TA).i32_const(5).i32_add().local_set(PC)
    f.br(num_ops - OP_S_ADD_VAR_PROP + 3)
    f.end()  # end depth +3
    f.end()  # end depth +2

    # IC miss: call FN_LEAF_PROTO_LOOKUP(ARGC, sym) -> PSYM
    f.local_get(ARGC).local_get(IDX).call(FN_LEAF_PROTO_LOOKUP).local_tee(PSYM)
    # Check found (PSYM >= 0), own ((PSYM >> 4) == ARGC), and ARGC < 512 (depth +2)
    f.i32_const(0).i32_ge_s()
    f.local_get(PSYM).i32_const(4).i32_shr_u().local_get(ARGC).i32_eq().i32_and()
    f.local_get(ARGC).i32_const(512).i32_lt_u().i32_and().if_()
    # Check OBJ_PTAG[PSYM] == TAG_NUM (depth +3)
    f.local_get(PSYM).i32_load8_u(off=OBJ_PTAG_BASE).i32_const(TAG_NUM).i32_eq().if_()
    # Populate IC_BASE[start << 1] = 0x8000 | (ARGC << 4) | (PSYM & 0xF) == 0x8000 | PSYM
    f.local_get(TA).i32_const(1).i32_shl()
    f.i32_const(0x8000).local_get(PSYM).i32_or()
    _i32_store16(f, off=IC_BASE, align=1)
    # Add OBJ_PVAL[PSYM] into VAL_STACK[RESI]
    f.local_get(RESI).i32_const(3).i32_shl().local_tee(K)
    f.local_get(K).f64_load(off=VAL_STACK_BASE)
    f.local_get(PSYM).i32_const(3).i32_shl().f64_load(off=OBJ_PVAL_BASE)
    f.f64_add().f64_store(off=VAL_STACK_BASE)
    f.local_get(TA).i32_const(5).i32_add().local_set(PC)
    f.br(num_ops - OP_S_ADD_VAR_PROP + 3)
    f.end()  # end depth +3
    f.end()  # end depth +2
    f.end()  # end depth +1

    # Deopt: restore [26, v, 36, sym, 9] at BC_BASE[start..], PC = start
    f.local_get(TA).i32_const(OP_LOAD_VAR).i32_store8(off=BC_BASE)
    f.local_get(TA).local_get(TB).i32_store8(off=BC_BASE + 1)
    f.local_get(TA).i32_const(OP_GET_PROP).i32_store8(off=BC_BASE + 2)
    f.local_get(TA).local_get(IDX).i32_store8(off=BC_BASE + 3)
    f.local_get(TA).i32_const(OP_ADD).i32_store8(off=BC_BASE + 4)
    f.local_get(TA).local_set(PC)
    f.br(num_ops - OP_S_ADD_VAR_PROP)

    # ------------------------------------------------------------------
    # 219: OP_S_CALL1_SUB <fv> <l> <c0> <c1>  (span 10B, start = PC - 1)
    #   Replaces: [26, fv, 51, l, 5, c0, c1, 10, 56, 1]  (e.g. fib(n - 1))
    #   Fast: VAR_TAG[fv] == TAG_FN && TAG_STACK[SSP + l] == TAG_NUM && fast 1-arg fn ->
    #         writes arg0 directly at SP, pushes fast call frame with ret_pc = start + 10
    #   Deopt: restores [26, fv, 51, l, 5, c0, c1, 10, 56, 1], PC = start
    # ------------------------------------------------------------------
    CSP = L["CSP"]
    FUEL = L.get("FUEL", 15)
    f.end()
    f.local_get(PC).i32_const(1).i32_sub().local_set(TA)             # TA = start
    f.local_get(PC).i32_load8_u(off=BC_BASE).local_set(TB)           # TB = fv
    f.local_get(PC).i32_load8_u(off=BC_BASE + 1).local_set(IDX)      # IDX = l
    f.local_get(PC)
    _i32_load16_u(f, off=BC_BASE + 2, align=0).local_set(K)          # K = c
    f.local_get(SSP).local_get(IDX).i32_add().local_set(PSYM)        # PSYM = SSP + l
    f.local_get(TB).i32_load8_u(off=VAR_TAG_BASE).i32_const(TAG_FN).i32_eq()
    f.local_get(PSYM).i32_load8_u(off=TAG_STACK_BASE).i32_const(TAG_NUM).i32_eq().i32_and().if_()
    f.local_get(TB).i32_const(3).i32_shl().f64_load(off=VAR_VAL_BASE).i32_trunc_f64_s().local_tee(ARGC)
    f.i32_const(-128).i32_and()
    f.i32_const(ST_HAS_ARGS).i32_load().i32_or()
    f.local_get(ARGC).i32_const(127).i32_and().local_tee(RESI).i32_load8_u(off=FN_IS_GEN_BASE).i32_or()
    f.local_get(RESI).i32_load8_u(off=FN_REST_BASE).i32_or()
    f.local_get(RESI).i32_load8_u(off=FN_ARGC_BASE).i32_const(1).i32_xor().i32_or()
    f.i32_eqz().if_()
    # Compute arg0 = VAL_STACK[SSP + l] - CONST[c] directly into STACK[SP]
    f.local_get(SP).i32_const(TAG_NUM).i32_store8(off=TAG_STACK_BASE)
    f.local_get(SP).i32_const(3).i32_shl()
    f.local_get(PSYM).i32_const(3).i32_shl().f64_load(off=VAL_STACK_BASE)
    f.local_get(K).i32_const(3).i32_shl().f64_load(off=CONST_BASE)
    f.f64_sub().f64_store(off=VAL_STACK_BASE)
    # Push fast call frame (ret_pc = start + 10, old_bp = SSP, old_sp = SP, fast = 1)
    f.local_get(CSP).i32_const(2).i32_shl().local_tee(RESI)
    f.local_get(TA).i32_const(10).i32_add().i32_store(off=CALL_RET_PC)
    f.local_get(RESI).local_get(SSP).i32_store(off=CALL_OLD_BP)
    f.local_get(RESI).local_get(SP).i32_store(off=CALL_OLD_SP)
    f.local_get(CSP).i32_const(1).i32_store8(off=CALL_FAST_BASE)
    f.local_get(CSP).i32_const(1).i32_add().local_set(CSP)
    f.local_get(SP).local_set(SSP)
    f.local_get(SP).i32_const(1).i32_add().local_set(SP)
    f.local_get(ARGC).i32_const(1).i32_shl()
    _i32_load16_u(f, off=FN_PC_BASE, align=1).local_set(PC)
    f.local_get(FUEL).i32_const(1).i32_sub().local_tee(FUEL).i32_eqz().if_().i32_const(-6).ret().end()
    f.br(num_ops - OP_S_CALL1_SUB + 2)
    f.end()
    f.end()
    # Deopt: restore [26, fv, 51, l, 5, c0, c1, 10, 56, 1] at BC_BASE[start..], PC = start
    f.local_get(TA).i32_const(OP_LOAD_VAR).i32_store8(off=BC_BASE)
    f.local_get(TA).local_get(TB).i32_store8(off=BC_BASE + 1)
    f.local_get(TA).i32_const(OP_LOAD_LOC).i32_store8(off=BC_BASE + 2)
    f.local_get(TA).local_get(IDX).i32_store8(off=BC_BASE + 3)
    f.local_get(TA).i32_const(OP_PUSH_NUM).i32_store8(off=BC_BASE + 4)
    f.local_get(TA).local_get(K)
    _i32_store16(f, off=BC_BASE + 5, align=0)
    f.local_get(TA).i32_const(OP_SUB).i32_store8(off=BC_BASE + 7)
    f.local_get(TA).i32_const(OP_CALL_VAL).i32_store8(off=BC_BASE + 8)
    f.local_get(TA).i32_const(1).i32_store8(off=BC_BASE + 9)
    f.local_get(TA).local_set(PC)
    f.br(num_ops - OP_S_CALL1_SUB)


def emit_vm_local_loop_superops(f: WasmFunc, L: dict, num_ops: int) -> None:
    """Emit self-deoptimizing local-variable loop superops (`223..225`) in `vm.py`."""
    PC = L["PC"]
    SSP = L["SSP"]
    TA = L["TA"]
    TB = L["TB"]
    ARGC = L["ARGC"]
    IDX = L["IDX"]
    RESI = L["RESI"]
    PSYM = L["PSYM"]
    K = L["K"]
    FUEL = L.get("FUEL", 15)

    # 223: OP_S_LT_LL_JF <l1> <l2> <t0> <t1> <f0> <f1> (span 8B, start = PC - 1)
    f.end()
    f.local_get(PC).i32_load8_u(off=BC_BASE).local_tee(IDX)       # IDX = l1
    f.local_get(SSP).i32_add().local_set(PSYM)                    # PSYM = BP + l1
    f.local_get(PC).i32_load8_u(off=BC_BASE + 1).local_tee(TB)    # TB = l2
    f.local_get(SSP).i32_add().local_set(RESI)                    # RESI = BP + l2
    f.local_get(PSYM).i32_load8_u(off=TAG_STACK_BASE).i32_const(TAG_NUM).i32_sub()
    f.local_get(RESI).i32_load8_u(off=TAG_STACK_BASE).i32_const(TAG_NUM).i32_sub()
    f.i32_or().i32_eqz().if_()
    f.local_get(PSYM).i32_const(3).i32_shl().f64_load(off=VAL_STACK_BASE)
    f.local_get(RESI).i32_const(3).i32_shl().f64_load(off=VAL_STACK_BASE)
    f.f64_lt().if_()
    f.local_get(PC)
    _i32_load16_u(f, off=BC_BASE + 4, align=0).local_tee(K)       # threaded fallthrough
    f.local_get(PC).i32_lt_s().if_()
    f.local_get(FUEL).i32_const(1).i32_sub().local_tee(FUEL).i32_eqz().if_().i32_const(-6).ret().end()
    f.end()
    f.local_get(K).local_set(PC)
    f.else_()
    f.local_get(PC)
    _i32_load16_u(f, off=BC_BASE + 2, align=0).local_set(PC)      # tgt
    f.end()
    f.else_()
    # Deopt: restore [51, l1, 51, l2, 16, 23, t0, t1]
    f.local_get(PC)
    _i32_load16_u(f, off=BC_BASE + 2, align=0).local_set(ARGC)    # t0..t1
    f.local_get(PC).i32_const(1).i32_sub().local_tee(TA)          # start
    f.i32_const(OP_LOAD_LOC).i32_store8(off=BC_BASE)
    f.local_get(TA).local_get(IDX).i32_store8(off=BC_BASE + 1)
    f.local_get(TA).i32_const(OP_LOAD_LOC).i32_store8(off=BC_BASE + 2)
    f.local_get(TA).local_get(TB).i32_store8(off=BC_BASE + 3)
    f.local_get(TA).i32_const(OP_LT).i32_store8(off=BC_BASE + 4)
    f.local_get(TA).i32_const(OP_JMP_FALSE_POP).i32_store8(off=BC_BASE + 5)
    f.local_get(TA).local_get(ARGC)
    _i32_store16(f, off=BC_BASE + 6, align=0)
    f.local_get(TA).local_set(PC)
    f.end()
    f.br(num_ops - OP_S_LT_LL_JF)

    # 224: OP_S_INC_LN <l> <c0> <c1> <n0> <n1> (span 9B, start = PC - 1)
    f.end()
    f.local_get(PC).i32_load8_u(off=BC_BASE).local_tee(IDX)       # IDX = l
    f.local_get(SSP).i32_add().local_set(PSYM)                    # PSYM = BP + l
    f.local_get(PC)
    _i32_load16_u(f, off=BC_BASE + 1, align=0).local_set(K)       # K = c
    f.local_get(PSYM).i32_load8_u(off=TAG_STACK_BASE).i32_const(TAG_NUM).i32_eq().if_()
    f.local_get(PSYM).i32_const(3).i32_shl().local_tee(RESI)
    f.local_get(RESI).f64_load(off=VAL_STACK_BASE)
    f.local_get(K).i32_const(3).i32_shl().f64_load(off=CONST_BASE)
    f.f64_add().f64_store(off=VAL_STACK_BASE)
    f.local_get(PC)
    _i32_load16_u(f, off=BC_BASE + 3, align=0).local_tee(K)       # threaded next_pc
    f.local_get(PC).i32_lt_s().if_()
    f.local_get(FUEL).i32_const(1).i32_sub().local_tee(FUEL).i32_eqz().if_().i32_const(-6).ret().end()
    f.end()
    f.local_get(K).local_set(PC)
    f.else_()
    # Deopt: restore [51, l, 5, c0, c1, 9, 52, l, 24]
    f.local_get(PC).i32_const(1).i32_sub().local_tee(TA)
    f.i32_const(OP_LOAD_LOC).i32_store8(off=BC_BASE)
    f.local_get(TA).local_get(IDX).i32_store8(off=BC_BASE + 1)
    f.local_get(TA).i32_const(OP_PUSH_NUM).i32_store8(off=BC_BASE + 2)
    f.local_get(TA).local_get(K)
    _i32_store16(f, off=BC_BASE + 3, align=0)
    f.local_get(TA).i32_const(OP_ADD).i32_store8(off=BC_BASE + 5)
    f.local_get(TA).i32_const(OP_STORE_LOC).i32_store8(off=BC_BASE + 6)
    f.local_get(TA).local_get(IDX).i32_store8(off=BC_BASE + 7)
    f.local_get(TA).i32_const(OP_POP).i32_store8(off=BC_BASE + 8)
    f.local_get(TA).local_set(PC)
    f.end()
    f.br(num_ops - OP_S_INC_LN)

    # 225: OP_S_ADD_LL_RES <dst> <a> <b> <n0> <n1> (span 8B, start = PC - 1)
    f.end()
    f.local_get(PC).i32_load8_u(off=BC_BASE).local_set(IDX)       # dst
    f.local_get(PC).i32_load8_u(off=BC_BASE + 1).local_set(ARGC)  # a
    f.local_get(PC).i32_load8_u(off=BC_BASE + 2).local_set(K)     # b
    f.local_get(SSP).local_get(ARGC).i32_add().local_set(PSYM)    # BP + a
    f.local_get(SSP).local_get(K).i32_add().local_set(RESI)       # BP + b
    f.local_get(PSYM).i32_load8_u(off=TAG_STACK_BASE).i32_const(TAG_NUM).i32_sub()
    f.local_get(RESI).i32_load8_u(off=TAG_STACK_BASE).i32_const(TAG_NUM).i32_sub()
    f.i32_or().i32_eqz().if_()
    f.local_get(PSYM).i32_const(3).i32_shl().f64_load(off=VAL_STACK_BASE)
    f.local_get(RESI).i32_const(3).i32_shl().f64_load(off=VAL_STACK_BASE)
    f.f64_add().local_set(L["VA"])
    f.local_get(SSP).local_get(IDX).i32_add().local_tee(TA)
    f.i32_const(TAG_NUM).i32_store8(off=TAG_STACK_BASE)
    f.local_get(TA).i32_const(3).i32_shl().local_get(L["VA"]).f64_store(off=VAL_STACK_BASE)
    f.i32_const(RES_TAG).i32_const(TAG_NUM).i32_store()
    f.i32_const(RES_VAL).local_get(L["VA"]).f64_store()
    f.local_get(PC)
    _i32_load16_u(f, off=BC_BASE + 3, align=0).local_tee(K)       # threaded next_pc
    f.local_get(PC).i32_lt_s().if_()
    f.local_get(FUEL).i32_const(1).i32_sub().local_tee(FUEL).i32_eqz().if_().i32_const(-6).ret().end()
    f.end()
    f.local_get(K).local_set(PC)
    f.else_()
    # Deopt: restore [51, a, 51, b, 9, 52, dst, 25]
    f.local_get(PC).i32_const(1).i32_sub().local_tee(TA)
    f.i32_const(OP_LOAD_LOC).i32_store8(off=BC_BASE)
    f.local_get(TA).local_get(ARGC).i32_store8(off=BC_BASE + 1)
    f.local_get(TA).i32_const(OP_LOAD_LOC).i32_store8(off=BC_BASE + 2)
    f.local_get(TA).local_get(K).i32_store8(off=BC_BASE + 3)
    f.local_get(TA).i32_const(OP_ADD).i32_store8(off=BC_BASE + 4)
    f.local_get(TA).i32_const(OP_STORE_LOC).i32_store8(off=BC_BASE + 5)
    f.local_get(TA).local_get(IDX).i32_store8(off=BC_BASE + 6)
    f.local_get(TA).i32_const(OP_SET_RES).i32_store8(off=BC_BASE + 7)
    f.local_get(TA).local_set(PC)
    f.end()
    f.br(num_ops - OP_S_ADD_LL_RES)
