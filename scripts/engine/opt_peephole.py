"""WASM-native, jump-target-safe in-place bytecode superinstruction optimizer.

Exports:
  build_opt_peephole() -> WasmFunc  # signature ([I32, I32], []) -> (start_pc, end_pc)

Memory addresses (collision-free):
  BC_BASE        = 0x9000   # u8[8192]  bytecode buffer (from layout.py)
  FN_PC_BASE     = 0x3900   # u16[256]  function entry PCs (from layout.py)
  ST_FN_COUNT    = 0xF838   # u32       function count (from layout.py)
  JMP_TGT_BITMAP = 0x5A000  # u8[8192]  1 byte per PC: 0 = not target, 1 = target
  ST_HAS_ARGS    = 0xFE64   # u32       set to 1 if OP_LOAD_ARGS (168) is present

Superinstruction opcodes (in-place rewrites; VM advances PC by original span):
  212 OP_S_LT_VN_JF     9B [26, v, 5, c0, c1, 16, 23, t0, t1] -> [212, v, c0, c1, t0, t1]
  213 OP_S_INC_VN       9B [26, v, 5, c0, c1, 9, 27, v, 24]   -> [213, v, c0, c1]
  214 OP_S_ADD_VV_RES   8B [26, a, 26, b, 9, 27, dst, 25]     -> [214, dst, a, b]
  215 OP_S_LOC_LE_JF    9B [51, l, 5, c0, c1, 17, 23, t0, t1] -> [215, l, c0, c1, t0, t1]
  216 OP_S_LOC_SUB_N    6B [51, l, 5, c0, c1, 10]             -> [216, l, c0, c1]
  217 OP_S_VAR_MOD_N    6B [26, v, 5, c0, c1, 13]             -> [217, v, c0, c1]
  218 OP_S_ADD_VAR_PROP 5B [26, v, 36, sym, 9]                -> [218, v, sym]
"""

from .wasm_emit import WasmFunc, I32
from .layout import *

# Standalone defaults so this module can be imported before layout.py is patched.
JMP_TGT_BITMAP    = globals().get("JMP_TGT_BITMAP",    0x5A000)
ST_HAS_ARGS       = globals().get("ST_HAS_ARGS",       0xFE64)

OP_S_LT_VN_JF     = globals().get("OP_S_LT_VN_JF",     212)
OP_S_INC_VN       = globals().get("OP_S_INC_VN",       213)
OP_S_ADD_VV_RES   = globals().get("OP_S_ADD_VV_RES",   214)
OP_S_LOC_LE_JF    = globals().get("OP_S_LOC_LE_JF",    215)
OP_S_LOC_SUB_N    = globals().get("OP_S_LOC_SUB_N",    216)
OP_S_VAR_MOD_N    = globals().get("OP_S_VAR_MOD_N",    217)
OP_S_ADD_VAR_PROP = globals().get("OP_S_ADD_VAR_PROP", 218)
OP_S_CALL1_SUB    = globals().get("OP_S_CALL1_SUB",    219)
OP_S_LT_LL_JF     = globals().get("OP_S_LT_LL_JF",     223)
OP_S_INC_LN       = globals().get("OP_S_INC_LN",       224)
OP_S_ADD_LL_RES   = globals().get("OP_S_ADD_LL_RES",   225)
OP_TAIL_CALL      = globals().get("OP_TAIL_CALL",      233)
OP_NEW_REGEX      = globals().get("OP_NEW_REGEX",      234)

BC_MAX_LEN = 8192
FN_MAX_CNT = 256

# Exact instruction byte length tables for opcodes 0..239.
# (235..239 OP_WITH_PUSH/POP, OP_CELL_NEW/GET/SET are 1-byte opcodes -> default 0.)
_OPS_LEN4_JMP = frozenset({
    85, 97,
})
_OPS_LEN3_JMP = frozenset({
    20, 21, 22, 23, 39, 113, 177, 211,
})
_OPS_LEN3_NON = frozenset({
    5, 28, 30, 57, 61, 88, 173, 234,
})
_OPS_LEN2 = frozenset({
    26, 27, 31, 36, 37, 38, 43, 44, 51, 52, 53, 54, 55, 56, 58, 60,
    62, 63, 64, 65, 68, 95, 96, 98, 116, 125, 127, 132, 134, 137, 141, 147,
    148, 149, 156, 167, 180, 181, 193, 199, 205, 208, 222, 228, 233,
})


def _emit_switch(f: WasmFunc, local_idx: int, targets: list[int], default_target: int, handlers: list) -> None:
    """Emit an O(1) br_table dispatch over `local_idx` with `len(handlers)` cases."""
    n = len(handlers)
    f.block()  # outer $done
    for _ in range(n):
        f.block()  # B[n-1] .. B[0]
    f.local_get(local_idx)
    f.br_table(targets, default_target)
    for k, handler in enumerate(handlers):
        f.end()  # close B[k]
        handler()
        rem = n - 1 - k
        if rem > 0:
            f.br(rem)  # break to $done
    f.end()  # close $done


def build_opt_peephole() -> WasmFunc:
    """opt_peephole(start_pc: i32, end_pc: i32) -> ().

    Pass 1:
      - If start_pc == 0, clears ST_HAS_ARGS = 0.
      - Zeroes JMP_TGT_BITMAP[start_pc .. end_pc - 1].
      - Marks all function entry PCs in FN_PC_BASE[0 .. ST_FN_COUNT - 1] (< 8192).
      - Walks [start_pc, end_pc) by instruction length, marking every jump target
        (< 8192) in JMP_TGT_BITMAP and setting ST_HAS_ARGS = 1 on OP_LOAD_ARGS (168).

    Pass 2:
      - Walks [start_pc, end_pc) by instruction length.
      - For OP_LOAD_VAR (26) and OP_LOAD_LOC (51), checks superinstruction patterns
        longest-first. Only rewrites in-place if pc + span <= end_pc AND every byte
        in JMP_TGT_BITMAP[pc + 1 .. pc + span - 1] is 0.
      - Advances pc by the matched span (or normal instruction length if unmatched).
    """
    # params: 0=START_PC, 1=END_PC
    # locals: 2=PC, 3=OP, 4=TGT, 5=I, 6=CNT, 7=TMP0, 8=TMP1, 9=TMP2, 10=TMP3, 11=FIN_D
    f = WasmFunc([I32, I32], [], [(10, I32)])
    START_PC, END_PC, PC, OP, TGT, I, CNT, TMP0, TMP1, TMP2, TMP3, FIN_D = range(12)

    max_op = max(
        239,
        OP_S_LT_VN_JF,
        OP_S_INC_VN,
        OP_S_ADD_VV_RES,
        OP_S_LOC_LE_JF,
        OP_S_LOC_SUB_N,
        OP_S_VAR_MOD_N,
        OP_S_ADD_VAR_PROP,
        OP_S_CALL1_SUB,
        OP_S_LT_LL_JF,
        OP_S_INC_LN,
        OP_S_ADD_LL_RES,
        OP_TAIL_CALL,
        OP_NEW_REGEX,
    )

    def emit_bc_eq(off: int, val: int) -> None:
        f.local_get(PC).i32_load8_u(off=BC_BASE + off).i32_const(val).i32_eq()

    def emit_is_tail_pos(next_pc_off: int) -> None:
        """Push 1 iff PC + next_pc_off reaches OP_RET (29) via 0..6 OP_JMP (20) hops."""
        f.local_get(PC).i32_const(next_pc_off).i32_add().local_set(TGT)
        f.i32_const(0).local_set(TMP0)  # hop counter
        f.i32_const(0).local_set(TMP1)  # result = 0
        f.block()
        f.loop()
        f.local_get(TGT).i32_const(0).i32_lt_s()
        f.local_get(TGT).local_get(END_PC).i32_ge_s().i32_or().br_if(1)
        f.local_get(TGT).i32_load8_u(off=BC_BASE).local_tee(I)
        f.i32_const(OP_RET).i32_eq().if_()
        f.i32_const(1).local_set(TMP1)
        f.br(2)
        f.end()
        f.local_get(I).i32_const(OP_JMP).i32_ne().br_if(1)
        f.local_get(TMP0).i32_const(6).i32_ge_s().br_if(1)
        f.local_get(TGT).i32_const(3).i32_add().local_get(END_PC).i32_gt_s().br_if(1)
        f.local_get(TGT).i32_load8_u(off=BC_BASE + 1)
        f.local_get(TGT).i32_load8_u(off=BC_BASE + 2).i32_const(8).i32_shl().i32_or()
        f.local_set(TGT)
        f.local_get(TMP0).i32_const(1).i32_add().local_set(TMP0)
        f.br(0)
        f.end()
        f.end()
        f.local_get(TMP1)

    def emit_mark_jmp_at(u16_off: int, inst_len: int) -> None:
        # Guard reads against end_pc before decoding u16 jump target at PC + u16_off.
        f.local_get(PC).i32_const(u16_off + 2).i32_add().local_get(END_PC).i32_le_s().if_()
        f.local_get(PC).i32_load8_u(off=BC_BASE + u16_off)
        f.local_get(PC).i32_load8_u(off=BC_BASE + u16_off + 1).i32_const(8).i32_shl().i32_or()
        f.local_tee(TGT)
        f.i32_const(BC_MAX_LEN).i32_lt_u().if_()
        f.local_get(TGT)
        f.local_get(TGT).i32_load8_u(off=JMP_TGT_BITMAP).i32_const(1).i32_or()
        f.i32_store8(off=JMP_TGT_BITMAP)
        f.end()
        f.end()
        f.local_get(PC).i32_const(inst_len).i32_add().local_set(PC)

    def emit_adv(n: int) -> None:
        f.local_get(PC).i32_const(n).i32_add().local_set(PC)

    def emit_no_interior_jmp(span: int) -> None:
        """Push 1 iff JMP_TGT_BITMAP[PC + 1 .. PC + span - 1] are all 0."""
        f.local_get(PC).i32_load8_u(off=JMP_TGT_BITMAP + 1)
        for k in range(2, span):
            f.local_get(PC).i32_load8_u(off=JMP_TGT_BITMAP + k).i32_or()
        f.i32_eqz()

    def emit_try_pattern(span: int, check_fn, rewrite_fn) -> None:
        """Inside a `$done` block: check bounds, bytecode pattern, and interior jump bitmap."""
        # Depth 2: bounds check pc + span <= end_pc
        f.local_get(PC).i32_const(span).i32_add().local_get(END_PC).i32_le_s().if_()
        # Depth 1: bytecode sequence match
        check_fn()
        f.if_()
        # Depth 0: no jump targets strictly inside (pc + 1 .. pc + span - 1)
        emit_no_interior_jmp(span)
        f.if_()
        rewrite_fn()
        emit_adv(span)
        f.br(3)  # break out of all 3 ifs and the enclosing $done block
        f.end()
        f.end()
        f.end()

    # ------------------------------------------------------------------
    # Entry guards & ST_HAS_ARGS reset
    # ------------------------------------------------------------------
    f.local_get(START_PC).i32_eqz().if_()
    f.i32_const(ST_HAS_ARGS).i32_const(0).i32_store()
    f.end()

    f.local_get(END_PC).i32_const(BC_MAX_LEN).i32_gt_s().if_()
    f.i32_const(BC_MAX_LEN).local_set(END_PC)
    f.end()

    f.local_get(START_PC).i32_const(0).i32_lt_s()
    f.local_get(START_PC).local_get(END_PC).i32_ge_s()
    f.i32_or().if_()
    f.ret()
    f.end()

    # ------------------------------------------------------------------
    # Pass 1a: Zero JMP_TGT_BITMAP[start_pc .. end_pc - 1]
    # ------------------------------------------------------------------
    f.local_get(START_PC).local_set(I)
    f.block()
    f.loop()
    f.local_get(I).local_get(END_PC).i32_ge_s().br_if(1)
    f.local_get(I).i32_const(0).i32_store8(off=JMP_TGT_BITMAP)
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end()
    f.end()

    # ------------------------------------------------------------------
    # Pass 1b: Mark FN_PC_BASE[0 .. ST_FN_COUNT - 1] in JMP_TGT_BITMAP
    # ------------------------------------------------------------------
    f.i32_const(ST_FN_COUNT).i32_load().local_set(CNT)
    f.local_get(CNT).i32_const(FN_MAX_CNT).i32_gt_s().if_()
    f.i32_const(FN_MAX_CNT).local_set(CNT)
    f.end()
    f.i32_const(0).local_set(I)
    f.block()
    f.loop()
    f.local_get(I).local_get(CNT).i32_ge_s().br_if(1)
    f.local_get(I).i32_const(1).i32_shl().local_set(TMP0)
    f.local_get(TMP0).i32_load8_u(off=FN_PC_BASE)
    f.local_get(TMP0).i32_load8_u(off=FN_PC_BASE + 1).i32_const(8).i32_shl().i32_or()
    f.local_tee(TGT)
    f.local_get(START_PC).i32_ge_s()
    f.local_get(TGT).local_get(END_PC).i32_lt_s().i32_and().if_()
    f.local_get(TGT)
    f.local_get(TGT).i32_load8_u(off=JMP_TGT_BITMAP).i32_const(2).i32_or()
    f.i32_store8(off=JMP_TGT_BITMAP)
    f.end()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end()
    f.end()

    # ------------------------------------------------------------------
    # Pass 1c: Walk [start_pc, end_pc), mark jump targets & OP_LOAD_ARGS
    # ------------------------------------------------------------------
    p1_targets = [0] * (max_op + 1)
    for op in _OPS_LEN2:
        p1_targets[op] = 1
    for op in _OPS_LEN3_NON:
        p1_targets[op] = 2
    for op in _OPS_LEN3_JMP:
        p1_targets[op] = 3
    for op in _OPS_LEN4_JMP:
        p1_targets[op] = 4
    p1_targets[OP_LOAD_ARGS] = 5
    p1_targets[OP_S_LT_VN_JF] = 6
    p1_targets[OP_S_LOC_LE_JF] = 6
    p1_targets[OP_S_INC_VN] = 7
    p1_targets[OP_S_ADD_VV_RES] = 8
    p1_targets[OP_S_LOC_SUB_N] = 9
    p1_targets[OP_S_VAR_MOD_N] = 9
    p1_targets[OP_S_ADD_VAR_PROP] = 10
    p1_targets[OP_S_CALL1_SUB] = 11
    p1_targets[OP_S_LT_LL_JF] = 12
    p1_targets[OP_S_INC_LN] = 7
    p1_targets[OP_S_ADD_LL_RES] = 8

    def p1_load_args() -> None:
        f.i32_const(ST_HAS_ARGS).i32_const(1).i32_store()
        emit_adv(1)

    p1_handlers = [
        lambda: emit_adv(1),                  # 0: 1-byte opcodes (default)
        lambda: emit_adv(2),                  # 1: 2-byte opcodes
        lambda: emit_adv(3),                  # 2: 3-byte non-jump opcodes
        lambda: emit_mark_jmp_at(1, 3),       # 3: 3-byte jump opcodes (u16 at +1)
        lambda: emit_mark_jmp_at(2, 4),       # 4: 4-byte jump opcodes (u16 at +2)
        p1_load_args,                         # 5: OP_LOAD_ARGS (168)
        lambda: emit_mark_jmp_at(4, 9),       # 6: 212/215 (span 9, u16 at +4)
        lambda: emit_adv(9),                  # 7: 213/224 (span 9)
        lambda: emit_adv(8),                  # 8: 214/225 (span 8)
        lambda: emit_adv(6),                  # 9: 216/217 (span 6)
        lambda: emit_adv(5),                  # 10: 218 (span 5)
        lambda: emit_adv(10),                 # 11: 219 (span 10)
        lambda: emit_mark_jmp_at(3, 8),       # 12: 223 (span 8, u16 at +3)
    ]

    f.local_get(START_PC).local_set(PC)
    f.block()
    f.loop()
    f.local_get(PC).local_get(END_PC).i32_ge_s().br_if(1)
    f.local_get(PC).i32_load8_u(off=BC_BASE).local_set(OP)
    _emit_switch(f, OP, p1_targets, 0, p1_handlers)
    f.br(0)
    f.end()
    f.end()

    # ------------------------------------------------------------------
    # Pass 2: Walk [start_pc, end_pc), fuse jump-target-safe patterns
    # ------------------------------------------------------------------
    def emit_thread_next_pc(span: int, dst_off: int) -> None:
        """Store threaded next_pc (skipping an immediately following OP_JMP) into BC[PC + dst_off..+1]."""
        f.local_get(PC).i32_const(span + 3).i32_add().local_get(END_PC).i32_le_s()
        f.if_()
        f.local_get(PC).i32_load8_u(off=BC_BASE + span).i32_const(OP_JMP).i32_eq().if_()
        f.local_get(PC).local_get(PC).i32_load8_u(off=BC_BASE + span + 1).i32_store8(off=BC_BASE + dst_off)
        f.local_get(PC).local_get(PC).i32_load8_u(off=BC_BASE + span + 2).i32_store8(off=BC_BASE + dst_off + 1)
        f.else_()
        f.local_get(PC).i32_const(span).i32_add().local_set(TGT)
        f.local_get(PC).local_get(TGT).i32_const(0xFF).i32_and().i32_store8(off=BC_BASE + dst_off)
        f.local_get(PC).local_get(TGT).i32_const(8).i32_shr_u().i32_store8(off=BC_BASE + dst_off + 1)
        f.end()
        f.else_()
        f.local_get(PC).i32_const(span).i32_add().local_set(TGT)
        f.local_get(PC).local_get(TGT).i32_const(0xFF).i32_and().i32_store8(off=BC_BASE + dst_off)
        f.local_get(PC).local_get(TGT).i32_const(8).i32_shr_u().i32_store8(off=BC_BASE + dst_off + 1)
        f.end()

    def handle_load_var() -> None:
        f.block()  # $done26

        # 0. OP_S_CALL1_SUB (219, span 10): [26, fv, 51, l, 5, c0, c1, 10, 56, 1] -> [219, fv, l, c0, c1]
        #    Do NOT fuse if the call is in tail position so Pass 3 rewrites OP_CALL_VAL 1 -> OP_TAIL_CALL 1!
        def check_219() -> None:
            emit_bc_eq(2, OP_LOAD_LOC)
            emit_bc_eq(4, OP_PUSH_NUM)
            f.i32_and()
            emit_bc_eq(7, OP_SUB)
            f.i32_and()
            emit_bc_eq(8, OP_CALL_VAL)
            f.i32_and()
            emit_bc_eq(9, 1)
            f.i32_and()
            emit_is_tail_pos(10)
            f.i32_eqz()
            f.i32_and()

        def rewrite_219() -> None:
            f.local_get(PC).i32_load8_u(off=BC_BASE + 3).local_set(TMP0)  # l
            f.local_get(PC).i32_load8_u(off=BC_BASE + 5).local_set(TMP1)  # c0
            f.local_get(PC).i32_load8_u(off=BC_BASE + 6).local_set(TMP2)  # c1
            f.local_get(PC).i32_const(OP_S_CALL1_SUB).i32_store8(off=BC_BASE + 0)
            # BC[PC + 1] already holds fv
            f.local_get(PC).local_get(TMP0).i32_store8(off=BC_BASE + 2)
            f.local_get(PC).local_get(TMP1).i32_store8(off=BC_BASE + 3)
            f.local_get(PC).local_get(TMP2).i32_store8(off=BC_BASE + 4)

        emit_try_pattern(10, check_219, rewrite_219)

        # 1. OP_S_LT_VN_JF (212, span 9): [26, v, 5, c0, c1, 16, 23, t0, t1] -> [212, v, c0, c1, t0, t1]
        def check_212() -> None:
            emit_bc_eq(2, OP_PUSH_NUM)
            emit_bc_eq(5, OP_LT)
            f.i32_and()
            emit_bc_eq(6, OP_JMP_FALSE_POP)
            f.i32_and()

        def rewrite_212() -> None:
            f.local_get(PC).i32_load8_u(off=BC_BASE + 3).local_set(TMP0)  # c0
            f.local_get(PC).i32_load8_u(off=BC_BASE + 4).local_set(TMP1)  # c1
            f.local_get(PC).i32_load8_u(off=BC_BASE + 7).local_set(TMP2)  # t0
            f.local_get(PC).i32_load8_u(off=BC_BASE + 8).local_set(TMP3)  # t1
            f.local_get(PC).i32_const(OP_S_LT_VN_JF).i32_store8(off=BC_BASE + 0)
            # BC[PC + 1] already holds v
            f.local_get(PC).local_get(TMP0).i32_store8(off=BC_BASE + 2)
            f.local_get(PC).local_get(TMP1).i32_store8(off=BC_BASE + 3)
            f.local_get(PC).local_get(TMP2).i32_store8(off=BC_BASE + 4)
            f.local_get(PC).local_get(TMP3).i32_store8(off=BC_BASE + 5)
            emit_thread_next_pc(9, 6)

        emit_try_pattern(9, check_212, rewrite_212)

        # 2. OP_S_INC_VN (213, span 9): [26, v, 5, c0, c1, 9, 27, v, 24] -> [213, v, c0, c1]
        def check_213() -> None:
            emit_bc_eq(2, OP_PUSH_NUM)
            emit_bc_eq(5, OP_ADD)
            f.i32_and()
            emit_bc_eq(6, OP_STORE_VAR)
            f.i32_and()
            emit_bc_eq(8, OP_POP)
            f.i32_and()
            f.local_get(PC).i32_load8_u(off=BC_BASE + 1)
            f.local_get(PC).i32_load8_u(off=BC_BASE + 7).i32_eq()
            f.i32_and()

        def rewrite_213() -> None:
            f.local_get(PC).i32_load8_u(off=BC_BASE + 3).local_set(TMP0)  # c0
            f.local_get(PC).i32_load8_u(off=BC_BASE + 4).local_set(TMP1)  # c1
            f.local_get(PC).i32_const(OP_S_INC_VN).i32_store8(off=BC_BASE + 0)
            # BC[PC + 1] already holds v
            f.local_get(PC).local_get(TMP0).i32_store8(off=BC_BASE + 2)
            f.local_get(PC).local_get(TMP1).i32_store8(off=BC_BASE + 3)
            emit_thread_next_pc(9, 4)

        emit_try_pattern(9, check_213, rewrite_213)

        # 3. OP_S_ADD_VV_RES (214, span 8): [26, a, 26, b, 9, 27, dst, 25] -> [214, dst, a, b]
        def check_214() -> None:
            emit_bc_eq(2, OP_LOAD_VAR)
            emit_bc_eq(4, OP_ADD)
            f.i32_and()
            emit_bc_eq(5, OP_STORE_VAR)
            f.i32_and()
            emit_bc_eq(7, OP_SET_RES)
            f.i32_and()

        def rewrite_214() -> None:
            f.local_get(PC).i32_load8_u(off=BC_BASE + 6).local_set(TMP0)  # dst
            f.local_get(PC).i32_load8_u(off=BC_BASE + 1).local_set(TMP1)  # a
            f.local_get(PC).i32_load8_u(off=BC_BASE + 3).local_set(TMP2)  # b
            f.local_get(PC).i32_const(OP_S_ADD_VV_RES).i32_store8(off=BC_BASE + 0)
            f.local_get(PC).local_get(TMP0).i32_store8(off=BC_BASE + 1)
            f.local_get(PC).local_get(TMP1).i32_store8(off=BC_BASE + 2)
            f.local_get(PC).local_get(TMP2).i32_store8(off=BC_BASE + 3)
            emit_thread_next_pc(8, 4)

        emit_try_pattern(8, check_214, rewrite_214)

        # 4. OP_S_VAR_MOD_N (217, span 6): [26, v, 5, c0, c1, 13] -> [217, v, c0, c1]
        def check_217() -> None:
            emit_bc_eq(2, OP_PUSH_NUM)
            emit_bc_eq(5, OP_MOD)
            f.i32_and()

        def rewrite_217() -> None:
            f.local_get(PC).i32_load8_u(off=BC_BASE + 3).local_set(TMP0)  # c0
            f.local_get(PC).i32_load8_u(off=BC_BASE + 4).local_set(TMP1)  # c1
            f.local_get(PC).i32_const(OP_S_VAR_MOD_N).i32_store8(off=BC_BASE + 0)
            # BC[PC + 1] already holds v
            f.local_get(PC).local_get(TMP0).i32_store8(off=BC_BASE + 2)
            f.local_get(PC).local_get(TMP1).i32_store8(off=BC_BASE + 3)

        emit_try_pattern(6, check_217, rewrite_217)

        # 5. OP_S_ADD_VAR_PROP (218, span 5): [26, v, 36, sym, 9] -> [218, v, sym]
        def check_218() -> None:
            emit_bc_eq(2, OP_GET_PROP)
            emit_bc_eq(4, OP_ADD)
            f.i32_and()

        def rewrite_218() -> None:
            f.local_get(PC).i32_load8_u(off=BC_BASE + 3).local_set(TMP0)  # sym
            f.local_get(PC).i32_const(OP_S_ADD_VAR_PROP).i32_store8(off=BC_BASE + 0)
            # BC[PC + 1] already holds v
            f.local_get(PC).local_get(TMP0).i32_store8(off=BC_BASE + 2)

        emit_try_pattern(5, check_218, rewrite_218)

        # Unmatched OP_LOAD_VAR: advance by 2 bytes
        emit_adv(2)
        f.end()  # $done26

    def handle_load_loc() -> None:
        f.block()  # $done51

        # 1. OP_S_LOC_LE_JF (215, span 9): [51, l, 5, c0, c1, 17, 23, t0, t1] -> [215, l, c0, c1, t0, t1]
        def check_215() -> None:
            emit_bc_eq(2, OP_PUSH_NUM)
            emit_bc_eq(5, OP_LE)
            f.i32_and()
            emit_bc_eq(6, OP_JMP_FALSE_POP)
            f.i32_and()

        def rewrite_215() -> None:
            f.local_get(PC).i32_load8_u(off=BC_BASE + 3).local_set(TMP0)  # c0
            f.local_get(PC).i32_load8_u(off=BC_BASE + 4).local_set(TMP1)  # c1
            f.local_get(PC).i32_load8_u(off=BC_BASE + 7).local_set(TMP2)  # t0
            f.local_get(PC).i32_load8_u(off=BC_BASE + 8).local_set(TMP3)  # t1
            f.local_get(PC).i32_const(OP_S_LOC_LE_JF).i32_store8(off=BC_BASE + 0)
            # BC[PC + 1] already holds l
            f.local_get(PC).local_get(TMP0).i32_store8(off=BC_BASE + 2)
            f.local_get(PC).local_get(TMP1).i32_store8(off=BC_BASE + 3)
            f.local_get(PC).local_get(TMP2).i32_store8(off=BC_BASE + 4)
            f.local_get(PC).local_get(TMP3).i32_store8(off=BC_BASE + 5)

        emit_try_pattern(9, check_215, rewrite_215)

        # 2. OP_S_INC_LN (224, span 9): [51, l, 5, c0, c1, 9, 52, l, 24] -> [224, l, c0, c1, n0, n1]
        def check_224() -> None:
            emit_bc_eq(2, OP_PUSH_NUM)
            emit_bc_eq(5, OP_ADD)
            f.i32_and()
            emit_bc_eq(6, OP_STORE_LOC)
            f.i32_and()
            emit_bc_eq(8, OP_POP)
            f.i32_and()
            f.local_get(PC).i32_load8_u(off=BC_BASE + 1)
            f.local_get(PC).i32_load8_u(off=BC_BASE + 7).i32_eq()
            f.i32_and()

        def rewrite_224() -> None:
            f.local_get(PC).i32_load8_u(off=BC_BASE + 3).local_set(TMP0)  # c0
            f.local_get(PC).i32_load8_u(off=BC_BASE + 4).local_set(TMP1)  # c1
            f.local_get(PC).i32_const(OP_S_INC_LN).i32_store8(off=BC_BASE + 0)
            # BC[PC + 1] already holds l
            f.local_get(PC).local_get(TMP0).i32_store8(off=BC_BASE + 2)
            f.local_get(PC).local_get(TMP1).i32_store8(off=BC_BASE + 3)
            emit_thread_next_pc(9, 4)

        emit_try_pattern(9, check_224, rewrite_224)

        # 3. OP_S_LT_LL_JF (223, span 8): [51, l1, 51, l2, 16, 23, t0, t1] -> [223, l1, l2, t0, t1, f0, f1]
        def check_223() -> None:
            emit_bc_eq(2, OP_LOAD_LOC)
            emit_bc_eq(4, OP_LT)
            f.i32_and()
            emit_bc_eq(5, OP_JMP_FALSE_POP)
            f.i32_and()

        def rewrite_223() -> None:
            f.local_get(PC).i32_load8_u(off=BC_BASE + 3).local_set(TMP0)  # l2
            f.local_get(PC).i32_load8_u(off=BC_BASE + 6).local_set(TMP1)  # t0
            f.local_get(PC).i32_load8_u(off=BC_BASE + 7).local_set(TMP2)  # t1
            f.local_get(PC).i32_const(OP_S_LT_LL_JF).i32_store8(off=BC_BASE + 0)
            # BC[PC + 1] already holds l1
            f.local_get(PC).local_get(TMP0).i32_store8(off=BC_BASE + 2)
            f.local_get(PC).local_get(TMP1).i32_store8(off=BC_BASE + 3)
            f.local_get(PC).local_get(TMP2).i32_store8(off=BC_BASE + 4)
            emit_thread_next_pc(8, 5)

        emit_try_pattern(8, check_223, rewrite_223)

        # 4. OP_S_ADD_LL_RES (225, span 8): [51, a, 51, b, 9, 52, dst, 25] -> [225, dst, a, b, n0, n1]
        def check_225() -> None:
            emit_bc_eq(2, OP_LOAD_LOC)
            emit_bc_eq(4, OP_ADD)
            f.i32_and()
            emit_bc_eq(5, OP_STORE_LOC)
            f.i32_and()
            emit_bc_eq(7, OP_SET_RES)
            f.i32_and()

        def rewrite_225() -> None:
            f.local_get(PC).i32_load8_u(off=BC_BASE + 6).local_set(TMP0)  # dst
            f.local_get(PC).i32_load8_u(off=BC_BASE + 1).local_set(TMP1)  # a
            f.local_get(PC).i32_load8_u(off=BC_BASE + 3).local_set(TMP2)  # b
            f.local_get(PC).i32_const(OP_S_ADD_LL_RES).i32_store8(off=BC_BASE + 0)
            f.local_get(PC).local_get(TMP0).i32_store8(off=BC_BASE + 1)
            f.local_get(PC).local_get(TMP1).i32_store8(off=BC_BASE + 2)
            f.local_get(PC).local_get(TMP2).i32_store8(off=BC_BASE + 3)
            emit_thread_next_pc(8, 4)

        emit_try_pattern(8, check_225, rewrite_225)

        # 5. OP_S_LOC_SUB_N (216, span 6): [51, l, 5, c0, c1, 10] -> [216, l, c0, c1]
        def check_216() -> None:
            emit_bc_eq(2, OP_PUSH_NUM)
            emit_bc_eq(5, OP_SUB)
            f.i32_and()

        def rewrite_216() -> None:
            f.local_get(PC).i32_load8_u(off=BC_BASE + 3).local_set(TMP0)  # c0
            f.local_get(PC).i32_load8_u(off=BC_BASE + 4).local_set(TMP1)  # c1
            f.local_get(PC).i32_const(OP_S_LOC_SUB_N).i32_store8(off=BC_BASE + 0)
            # BC[PC + 1] already holds l
            f.local_get(PC).local_get(TMP0).i32_store8(off=BC_BASE + 2)
            f.local_get(PC).local_get(TMP1).i32_store8(off=BC_BASE + 3)

        emit_try_pattern(6, check_216, rewrite_216)

        # Unmatched OP_LOAD_LOC: advance by 2 bytes
        emit_adv(2)
        f.end()  # $done51

    p2_targets = [0] * (max_op + 1)
    for op in _OPS_LEN2:
        p2_targets[op] = 1
    for op in _OPS_LEN3_NON | _OPS_LEN3_JMP:
        p2_targets[op] = 2
    for op in _OPS_LEN4_JMP:
        p2_targets[op] = 3
    p2_targets[OP_LOAD_VAR] = 4
    p2_targets[OP_LOAD_LOC] = 5
    p2_targets[OP_S_ADD_VAR_PROP] = 6
    p2_targets[OP_S_LOC_SUB_N] = 7
    p2_targets[OP_S_VAR_MOD_N] = 7
    p2_targets[OP_S_ADD_VV_RES] = 8
    p2_targets[OP_S_LT_VN_JF] = 9
    p2_targets[OP_S_INC_VN] = 9
    p2_targets[OP_S_LOC_LE_JF] = 9
    p2_targets[OP_S_CALL1_SUB] = 10
    p2_targets[OP_S_LT_LL_JF] = 8
    p2_targets[OP_S_INC_LN] = 9
    p2_targets[OP_S_ADD_LL_RES] = 8

    p2_handlers = [
        lambda: emit_adv(1),   # 0: 1-byte opcodes (default)
        lambda: emit_adv(2),   # 1: 2-byte opcodes (excluding 26, 51)
        lambda: emit_adv(3),   # 2: 3-byte opcodes
        lambda: emit_adv(4),   # 3: 4-byte opcodes
        handle_load_var,       # 4: OP_LOAD_VAR (26) -> 219, 212, 213, 214, 217, 218
        handle_load_loc,       # 5: OP_LOAD_LOC (51) -> 215, 216
        lambda: emit_adv(5),   # 6: 218 (span 5)
        lambda: emit_adv(6),   # 7: 216/217 (span 6)
        lambda: emit_adv(8),   # 8: 214 (span 8)
        lambda: emit_adv(9),   # 9: 212/213/215 (span 9)
        lambda: emit_adv(10),  # 10: 219 (span 10)
    ]

    f.local_get(START_PC).local_set(PC)
    f.block()
    f.loop()
    f.local_get(PC).local_get(END_PC).i32_ge_s().br_if(1)
    f.local_get(PC).i32_load8_u(off=BC_BASE).local_set(OP)
    _emit_switch(f, OP, p2_targets, 0, p2_handlers)
    f.br(0)
    f.end()
    f.end()

    # ------------------------------------------------------------------
    # Pass 3: ES6 Proper Tail Call rewrite pass
    #   Rewrites `OP_CALL_VAL <argc>` in tail position (reaching `OP_RET`
    #   via 0..6 `OP_JMP` hops) to `OP_TAIL_CALL <(fin_pop << 5) | argc>`.
    #   Tracks per-function executing `finally` depth (`FIN_D`) using
    #   `OP_FIN_ENTER`/`OP_FIN_END` and saves/restores outer `FIN_D` across
    #   any nested function bodies defined inside a `finally` block via
    #   upper bits (0x20 + bits 2..4) of `JMP_TGT_BITMAP`.
    # ------------------------------------------------------------------
    def p3_handle_jmp() -> None:
        # If this OP_JMP skips a nested function entry (`JMP_TGT_BITMAP[PC + 3] & 2`)
        # while inside a `finally` block (`FIN_D > 0`), stash outer `FIN_D` at `tgt`
        # and reset `FIN_D = 0` for the nested function body.
        f.local_get(FIN_D).i32_const(0).i32_gt_s()
        f.local_get(PC).i32_const(3).i32_add().local_get(END_PC).i32_lt_s().i32_and().if_()
        f.local_get(PC).i32_load8_u(off=JMP_TGT_BITMAP + 3).i32_const(2).i32_and().if_()
        f.local_get(PC).i32_load8_u(off=BC_BASE + 1)
        f.local_get(PC).i32_load8_u(off=BC_BASE + 2).i32_const(8).i32_shl().i32_or()
        f.local_tee(TGT)
        f.local_get(PC).i32_const(3).i32_add().i32_gt_s()
        f.local_get(TGT).local_get(END_PC).i32_lt_s().i32_and().if_()
        f.local_get(TGT)
        f.local_get(TGT).i32_load8_u(off=JMP_TGT_BITMAP).i32_const(3).i32_and()
        f.i32_const(0x20).i32_or()
        f.local_get(FIN_D).i32_const(7).i32_and().i32_const(2).i32_shl().i32_or()
        f.i32_store8(off=JMP_TGT_BITMAP)
        f.i32_const(0).local_set(FIN_D)
        f.end()
        f.end()
        f.end()
        emit_adv(3)

    def p3_handle_call_val() -> None:
        f.local_get(PC).i32_const(2).i32_add().local_get(END_PC).i32_le_s().if_()
        f.local_get(PC).i32_load8_u(off=BC_BASE + 1).local_tee(TMP2)
        f.i32_const(32).i32_lt_u()
        f.local_get(FIN_D).i32_const(8).i32_lt_u().i32_and().if_()
        emit_is_tail_pos(2)
        f.if_()
        f.local_get(PC).i32_const(OP_TAIL_CALL).i32_store8(off=BC_BASE)
        f.local_get(PC)
        f.local_get(FIN_D).i32_const(5).i32_shl().local_get(TMP2).i32_or()
        f.i32_store8(off=BC_BASE + 1)
        f.end()
        f.end()
        f.end()
        emit_adv(2)

    def p3_handle_fin_enter() -> None:
        f.local_get(FIN_D).i32_const(1).i32_add().local_set(FIN_D)
        emit_adv(1)

    def p3_handle_fin_end() -> None:
        f.local_get(FIN_D).i32_const(0).i32_gt_s().if_()
        f.local_get(FIN_D).i32_const(1).i32_sub().local_set(FIN_D)
        f.end()
        emit_adv(1)

    p3_targets = [0] * (max_op + 1)
    for op in _OPS_LEN2:
        p3_targets[op] = 1
    for op in _OPS_LEN3_NON | _OPS_LEN3_JMP:
        p3_targets[op] = 2
    for op in _OPS_LEN4_JMP:
        p3_targets[op] = 3
    p3_targets[OP_JMP] = 4
    p3_targets[OP_CALL_VAL] = 5
    p3_targets[OP_FIN_ENTER] = 6
    p3_targets[OP_FIN_END] = 7
    p3_targets[OP_S_ADD_VAR_PROP] = 8
    p3_targets[OP_S_LOC_SUB_N] = 9
    p3_targets[OP_S_VAR_MOD_N] = 9
    p3_targets[OP_S_ADD_VV_RES] = 10
    p3_targets[OP_S_LT_LL_JF] = 10
    p3_targets[OP_S_ADD_LL_RES] = 10
    p3_targets[OP_S_LT_VN_JF] = 11
    p3_targets[OP_S_INC_VN] = 11
    p3_targets[OP_S_LOC_LE_JF] = 11
    p3_targets[OP_S_INC_LN] = 11
    p3_targets[OP_S_CALL1_SUB] = 12

    p3_handlers = [
        lambda: emit_adv(1),   # 0: 1-byte opcodes (default)
        lambda: emit_adv(2),   # 1: 2-byte opcodes (excluding 56)
        lambda: emit_adv(3),   # 2: 3-byte opcodes (excluding 20)
        lambda: emit_adv(4),   # 3: 4-byte opcodes
        p3_handle_jmp,         # 4: OP_JMP (20) -> track nested fn inside finally
        p3_handle_call_val,    # 5: OP_CALL_VAL (56) -> rewrite tail calls to OP_TAIL_CALL
        p3_handle_fin_enter,   # 6: OP_FIN_ENTER (178) -> FIN_D += 1
        p3_handle_fin_end,     # 7: OP_FIN_END (179) -> FIN_D -= 1
        lambda: emit_adv(5),   # 8: 218 (span 5)
        lambda: emit_adv(6),   # 9: 216/217 (span 6)
        lambda: emit_adv(8),   # 10: 214/223/225 (span 8)
        lambda: emit_adv(9),   # 11: 212/213/215/224 (span 9)
        lambda: emit_adv(10),  # 12: 219 (span 10)
    ]

    f.i32_const(0).local_set(FIN_D)
    f.local_get(START_PC).local_set(PC)
    f.block()
    f.loop()
    f.local_get(PC).local_get(END_PC).i32_ge_s().br_if(1)
    # Restore outer FIN_D if returning from a nested function body defined inside a finally block
    f.local_get(PC).i32_load8_u(off=JMP_TGT_BITMAP).local_tee(TMP0)
    f.i32_const(0x20).i32_and().if_()
    f.local_get(TMP0).i32_const(2).i32_shr_u().i32_const(7).i32_and().local_set(FIN_D)
    f.end()
    f.local_get(PC).i32_load8_u(off=BC_BASE).local_set(OP)
    _emit_switch(f, OP, p3_targets, 0, p3_handlers)
    f.br(0)
    f.end()
    f.end()

    return f
