from .wasm_emit import WasmFunc, I32, F64
from .layout import *

def build_vm_exec() -> WasmFunc:
    # i32 locals: 0=pc, 1=sp, 2=op, 3=idx, 4=ta, 5=tb, 6=resi, 7=csp, 8=ssp(BP), 9=argc, 10=k, 11=psym, 12=esp, 13=clos, 14=thist, 15=fuel
    # f64 locals: 16=va, 17=vb, 18=thisv
    f = WasmFunc([], [I32], [(16, I32), (3, F64)])
    PC, SP, OP, IDX, TA, TB, RESI, CSP, SSP, ARGC, K, PSYM, ESP, CLOS, THIST, FUEL, VA, VB, THISV = range(19)

    f.i32_const(0).local_set(PC)
    f.i32_const(0).local_set(SP)
    f.i32_const(0).local_set(CSP)
    f.i32_const(0).local_set(SSP)
    f.i32_const(0).local_set(ESP)
    f.i32_const(0).local_set(CLOS)
    f.i32_const(TAG_UNDEF).local_set(THIST)
    f.f64_const(0.0).local_set(THISV)
    f.i32_const(20000000).local_set(FUEL)
    f.i32_const(RES_TAG).i32_const(TAG_UNDEF).i32_store()
    f.i32_const(RES_VAL).f64_const(0.0).f64_store()

    def push_val(tag_fn, val_fn):
        f.i32_const(TAG_STACK_BASE).local_get(SP).i32_add()
        tag_fn()
        f.i32_store8()
        f.i32_const(VAL_STACK_BASE).local_get(SP).i32_const(3).i32_shl().i32_add()
        val_fn()
        f.f64_store()
        f.local_get(SP).i32_const(1).i32_add().local_set(SP)

    def pop_a():
        f.local_get(SP).i32_const(1).i32_sub().local_tee(SP)
        f.i32_const(TAG_STACK_BASE).i32_add().i32_load8_u().local_set(TA)
        f.i32_const(VAL_STACK_BASE).local_get(SP).i32_const(3).i32_shl().i32_add().f64_load().local_set(VA)

    def load_bin_f64():
        # Fast-path: if both operands are TAG_NUM (99.9% of hot loops), skip FN_LEAF_TO_NUMBER calls!
        f.local_get(SP).i32_const(1).i32_sub().local_tee(SP)
        f.i32_const(TAG_STACK_BASE).i32_add().i32_load8_u().local_set(TB)
        f.i32_const(VAL_STACK_BASE).local_get(SP).i32_const(3).i32_shl().i32_add().f64_load().local_set(VB)
        f.local_get(SP).i32_const(1).i32_sub().local_tee(RESI)
        f.i32_const(TAG_STACK_BASE).i32_add().i32_load8_u().local_set(TA)
        f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().local_set(VA)
        f.local_get(TA).i32_const(TAG_NUM).i32_ne().if_()
        f.local_get(TA).local_get(VA).call(FN_LEAF_TO_NUMBER).local_set(VA)
        f.end()
        f.local_get(TB).i32_const(TAG_NUM).i32_ne().if_()
        f.local_get(TB).local_get(VB).call(FN_LEAF_TO_NUMBER).local_set(VB)
        f.end()

    def read_u8():
        f.i32_const(BC_BASE).local_get(PC).i32_add().i32_load8_u().local_set(IDX)
        f.local_get(PC).i32_const(1).i32_add().local_set(PC)

    def read_u16():
        f.i32_const(BC_BASE).local_get(PC).i32_add().i32_load8_u()
        f.i32_const(BC_BASE + 1).local_get(PC).i32_add().i32_load8_u().i32_const(8).i32_shl().i32_or()
        f.local_set(IDX)
        f.local_get(PC).i32_const(2).i32_add().local_set(PC)

    NUM_OPS = 119  # opcodes 0..118
    # Outer: block $halt -> loop $dispatch -> block $default -> block $op_{N-1} .. block $op_0
    f.block()  # $halt
    f.loop()   # $dispatch
    for _ in range(NUM_OPS + 1):  # $default + $op_29..$op_0
        f.block()

    # Fuel check (prevents infinite loops in untrusted scripts)
    f.local_get(FUEL).i32_const(1).i32_sub().local_tee(FUEL).i32_eqz().if_().i32_const(-6).ret().end()
    # Fetch opcode and dispatch via O(1) br_table
    f.i32_const(BC_BASE).local_get(PC).i32_add().i32_load8_u().local_set(OP)
    f.local_get(PC).i32_const(1).i32_add().local_set(PC)
    f.local_get(OP).br_table(list(range(NUM_OPS)), NUM_OPS)

    def next_op(op_idx: int):
        # After closing $op_{op_idx}, depth to $dispatch is (NUM_OPS - op_idx)
        # Depth to $halt is (NUM_OPS - op_idx + 1)
        pass

    def br_dispatch(op_idx: int):
        f.br(NUM_OPS - op_idx)

    def br_halt(op_idx: int):
        f.br(NUM_OPS - op_idx + 1)

    # 0: OP_HALT — drain any queued microtasks (FIFO) before halting!
    f.end()
    f.i32_const(ST_JOB_HEAD).i32_load().local_tee(IDX)
    f.i32_const(ST_JOB_TAIL).i32_load().i32_lt_s().if_()
    # Dequeue job[IDX]
    f.i32_const(ST_JOB_HEAD).local_get(IDX).i32_const(1).i32_add().i32_store()
    f.i32_const(JOB_FN_BASE).local_get(IDX).i32_add().i32_load8_u().local_set(ARGC)
    f.i32_const(JOB_TAG_BASE).local_get(IDX).i32_add().i32_load8_u().local_set(TA)
    f.i32_const(JOB_VAL_BASE).local_get(IDX).i32_const(3).i32_shl().i32_add().f64_load().local_set(VA)
    # Push arg onto stack at SP (becomes BP[0]), return PC = PC - 1 (re-runs OP_HALT!)
    f.local_get(SP).local_set(RESI)
    push_val(lambda: f.local_get(TA), lambda: f.local_get(VA))
    f.i32_const(CALL_RET_PC).local_get(CSP).i32_const(2).i32_shl().i32_add().local_get(PC).i32_const(1).i32_sub().i32_store()
    f.i32_const(CALL_OLD_BP).local_get(CSP).i32_const(2).i32_shl().i32_add().local_get(SSP).i32_store()
    f.i32_const(CALL_OLD_SP).local_get(CSP).i32_const(2).i32_shl().i32_add().local_get(RESI).i32_store()
    f.i32_const(CALL_OLD_CLOS).local_get(CSP).i32_add().local_get(CLOS).i32_store8()
    f.i32_const(CALL_IS_NEW).local_get(CSP).i32_add().i32_const(0).i32_store8()
    f.i32_const(CALL_THIS_TAG).local_get(CSP).i32_add().local_get(THIST).i32_store8()
    f.i32_const(CALL_THIS_VAL).local_get(CSP).i32_const(3).i32_shl().i32_add().local_get(THISV).f64_store()
    f.local_get(CSP).i32_const(1).i32_add().local_set(CSP)
    f.local_get(ARGC).i32_const(128).i32_ge_s().if_()
    f.local_get(ARGC).i32_const(128).i32_sub().local_tee(CLOS)
    f.i32_const(CLOS_FN_BASE).i32_add().i32_load8_u().local_set(ARGC)
    f.end()
    f.local_get(RESI).local_set(SSP)
    f.i32_const(FN_ARGC_BASE).local_get(ARGC).i32_add().i32_load8_u().local_set(TB)
    f.local_get(RESI).local_get(TB).i32_add().local_set(SP)
    f.i32_const(FN_PC_BASE).local_get(ARGC).i32_const(1).i32_shl().i32_add().i32_load8_u()
    f.i32_const(FN_PC_BASE + 1).local_get(ARGC).i32_const(1).i32_shl().i32_add().i32_load8_u().i32_const(8).i32_shl().i32_or()
    f.local_set(PC)
    f.br(NUM_OPS + 1)  # continue $dispatch from inside if_
    f.end()
    br_halt(0)

    # 1: OP_PUSH_UNDEF
    f.end()
    push_val(lambda: f.i32_const(TAG_UNDEF), lambda: f.f64_const(0.0))
    br_dispatch(1)

    # 2: OP_PUSH_NULL
    f.end()
    push_val(lambda: f.i32_const(TAG_NULL), lambda: f.f64_const(0.0))
    br_dispatch(2)

    # 3: OP_PUSH_TRUE
    f.end()
    push_val(lambda: f.i32_const(TAG_BOOL), lambda: f.f64_const(1.0))
    br_dispatch(3)

    # 4: OP_PUSH_FALSE
    f.end()
    push_val(lambda: f.i32_const(TAG_BOOL), lambda: f.f64_const(0.0))
    br_dispatch(4)

    # 5: OP_PUSH_NUM
    f.end()
    read_u16()
    push_val(
        lambda: f.i32_const(TAG_NUM),
        lambda: f.i32_const(CONST_BASE).local_get(IDX).i32_const(3).i32_shl().i32_add().f64_load(),
    )
    br_dispatch(5)

    # 6: OP_NEG (in-place with ToNumber)
    f.end()
    f.local_get(SP).i32_const(1).i32_sub().local_tee(RESI)
    f.i32_const(TAG_STACK_BASE).i32_add().i32_load8_u()
    f.local_get(RESI).i32_const(3).i32_shl().i32_const(VAL_STACK_BASE).i32_add().f64_load()
    f.call(FN_LEAF_TO_NUMBER).f64_neg().local_set(VA)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_NUM).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().local_get(VA).f64_store()
    br_dispatch(6)

    # 7: OP_POS (in-place with ToNumber)
    f.end()
    f.local_get(SP).i32_const(1).i32_sub().local_tee(RESI)
    f.i32_const(TAG_STACK_BASE).i32_add().i32_load8_u()
    f.local_get(RESI).i32_const(3).i32_shl().i32_const(VAL_STACK_BASE).i32_add().f64_load()
    f.call(FN_LEAF_TO_NUMBER).local_set(VA)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_NUM).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().local_get(VA).f64_store()
    br_dispatch(7)

    # 8: OP_NOT (in-place)
    f.end()
    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_load8_u()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load()
    f.call(FN_RT_IS_TRUTHY).i32_eqz().f64_convert_i32_s().local_set(VA)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_BOOL).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().local_get(VA).f64_store()
    br_dispatch(8)

    # 9: OP_ADD (if either operand is TAG_STR -> ToString both & concat; else numeric add!)
    f.end()
    f.local_get(SP).i32_const(1).i32_sub().local_tee(SP)
    f.i32_const(TAG_STACK_BASE).i32_add().i32_load8_u().local_set(TB)
    f.i32_const(VAL_STACK_BASE).local_get(SP).i32_const(3).i32_shl().i32_add().f64_load().local_set(VB)
    f.local_get(SP).i32_const(1).i32_sub().local_tee(RESI)
    f.i32_const(TAG_STACK_BASE).i32_add().i32_load8_u().local_set(TA)
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().local_set(VA)
    f.local_get(TA).i32_const(TAG_STR).i32_eq().local_get(TB).i32_const(TAG_STR).i32_eq().i32_or().if_()
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_STR).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add()
    f.local_get(TA).local_get(VA).call(FN_LEAF_TO_STRING)
    f.local_get(TB).local_get(VB).call(FN_LEAF_TO_STRING)
    f.call(FN_STR_CONCAT).f64_convert_i32_s().f64_store()
    f.else_()
    f.local_get(TA).i32_const(TAG_NUM).i32_ne().if_()
    f.local_get(TA).local_get(VA).call(FN_LEAF_TO_NUMBER).local_set(VA)
    f.end()
    f.local_get(TB).i32_const(TAG_NUM).i32_ne().if_()
    f.local_get(TB).local_get(VB).call(FN_LEAF_TO_NUMBER).local_set(VB)
    f.end()
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_NUM).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add()
    f.local_get(VA).local_get(VB).f64_add().f64_store()
    f.end()
    br_dispatch(9)

    # 10..12: OP_SUB, OP_MUL, OP_DIV (in-place binary)
    for op_code, fn in [
        (10, lambda: f.local_get(VA).local_get(VB).f64_sub()),
        (11, lambda: f.local_get(VA).local_get(VB).f64_mul()),
        (12, lambda: f.local_get(VA).local_get(VB).f64_div()),
    ]:
        f.end()
        load_bin_f64()
        f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_NUM).i32_store8()
        f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add()
        fn().f64_store()
        br_dispatch(op_code)

    # 13: OP_MOD with i32.rem_s fast-path for integers!
    f.end()
    load_bin_f64()
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_NUM).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add()
    # Fast-path: if va == trunc(va) && vb == trunc(vb) && vb != 0 && |va| < 2e9 -> i32.rem_s
    f.local_get(VA).local_get(VA).f64_trunc().f64_eq()
    f.local_get(VB).local_get(VB).f64_trunc().f64_eq().i32_and()
    f.local_get(VB).f64_const(0.0).f64_ne().i32_and()
    f.local_get(VA).f64_const(2000000000.0).f64_lt().i32_and()
    f.local_get(VA).f64_const(-2000000000.0).f64_gt().i32_and().if_(F64)
    f.local_get(VA).i32_trunc_f64_s().local_get(VB).i32_trunc_f64_s().i32_rem_s().f64_convert_i32_s()
    f.else_()
    f.local_get(VA).local_get(VA).local_get(VB).f64_div().f64_trunc().local_get(VB).f64_mul().f64_sub()
    f.end()
    f.f64_store()
    br_dispatch(13)

    # 14: OP_SEQ (in-place)
    f.end()
    f.local_get(SP).i32_const(1).i32_sub().local_tee(SP)
    f.i32_const(TAG_STACK_BASE).i32_add().i32_load8_u().local_set(TB)
    f.i32_const(VAL_STACK_BASE).local_get(SP).i32_const(3).i32_shl().i32_add().f64_load().local_set(VB)
    f.local_get(SP).i32_const(1).i32_sub().local_tee(RESI)
    f.i32_const(TAG_STACK_BASE).i32_add().i32_load8_u().local_set(TA)
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().local_set(VA)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_BOOL).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add()
    f.local_get(TA).local_get(VA).local_get(TB).local_get(VB).call(FN_LEAF_STRICT_EQ).f64_convert_i32_s().f64_store()
    br_dispatch(14)

    # 15: OP_SNE (in-place)
    f.end()
    f.local_get(SP).i32_const(1).i32_sub().local_tee(SP)
    f.i32_const(TAG_STACK_BASE).i32_add().i32_load8_u().local_set(TB)
    f.i32_const(VAL_STACK_BASE).local_get(SP).i32_const(3).i32_shl().i32_add().f64_load().local_set(VB)
    f.local_get(SP).i32_const(1).i32_sub().local_tee(RESI)
    f.i32_const(TAG_STACK_BASE).i32_add().i32_load8_u().local_set(TA)
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().local_set(VA)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_BOOL).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add()
    f.local_get(TA).local_get(VA).local_get(TB).local_get(VB).call(FN_LEAF_STRICT_EQ).i32_eqz().f64_convert_i32_s().f64_store()
    br_dispatch(15)

    # 16..19: OP_LT, OP_LE, OP_GT, OP_GE (in-place)
    for op_code, cmp_fn in [
        (16, lambda: f.local_get(VA).local_get(VB).f64_lt()),
        (17, lambda: f.local_get(VA).local_get(VB).f64_le()),
        (18, lambda: f.local_get(VA).local_get(VB).f64_gt()),
        (19, lambda: f.local_get(VA).local_get(VB).f64_ge()),
    ]:
        f.end()
        load_bin_f64()
        f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_BOOL).i32_store8()
        f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add()
        cmp_fn().f64_convert_i32_s().f64_store()
        br_dispatch(op_code)

    # 20: OP_JMP
    f.end()
    read_u16()
    f.local_get(IDX).local_set(PC)
    br_dispatch(20)

    # 21: OP_JMP_IF_FALSE
    f.end()
    read_u16()
    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_load8_u().local_set(TA)
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().local_set(VA)
    f.local_get(TA).local_get(VA).call(FN_RT_IS_TRUTHY).i32_eqz().if_()
    f.local_get(IDX).local_set(PC)
    f.else_()
    f.local_get(RESI).local_set(SP)
    f.end()
    br_dispatch(21)

    # 22: OP_JMP_IF_TRUE
    f.end()
    read_u16()
    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_load8_u().local_set(TA)
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().local_set(VA)
    f.local_get(TA).local_get(VA).call(FN_RT_IS_TRUTHY).if_()
    f.local_get(IDX).local_set(PC)
    f.else_()
    f.local_get(RESI).local_set(SP)
    f.end()
    br_dispatch(22)

    # 23: OP_JMP_FALSE_POP
    f.end()
    read_u16()
    pop_a()
    f.local_get(TA).local_get(VA).call(FN_RT_IS_TRUTHY).i32_eqz().if_()
    f.local_get(IDX).local_set(PC)
    f.end()
    br_dispatch(23)

    # 24: OP_POP
    f.end()
    f.local_get(SP).i32_const(1).i32_sub().local_set(SP)
    br_dispatch(24)

    # 25: OP_SET_RES
    f.end()
    pop_a()
    f.i32_const(RES_TAG).local_get(TA).i32_store()
    f.i32_const(RES_VAL).local_get(VA).f64_store()
    br_dispatch(25)

    # 26: OP_LOAD_VAR
    f.end()
    read_u8()
    push_val(
        lambda: f.i32_const(VAR_TAG_BASE).local_get(IDX).i32_add().i32_load8_u(),
        lambda: f.i32_const(VAR_VAL_BASE).local_get(IDX).i32_const(3).i32_shl().i32_add().f64_load(),
    )
    br_dispatch(26)

    # 27: OP_STORE_VAR
    f.end()
    read_u8()
    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
    f.i32_const(VAR_TAG_BASE).local_get(IDX).i32_add()
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_load8_u().i32_store8()
    f.i32_const(VAR_VAL_BASE).local_get(IDX).i32_const(3).i32_shl().i32_add()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    br_dispatch(27)

    # 28: OP_CALL <u8 fn_id> <u8 call_argc> — O(1) zero-copy frame setup! (SSP local reused as BP)
    f.end()
    read_u8()  # IDX = fn_id
    f.i32_const(BC_BASE).local_get(PC).i32_add().i32_load8_u().local_set(ARGC)
    f.local_get(PC).i32_const(1).i32_add().local_set(PC)
    f.local_get(SP).local_get(ARGC).i32_sub().local_set(RESI)  # new BP = SP - call_argc
    f.i32_const(CALL_RET_PC).local_get(CSP).i32_const(2).i32_shl().i32_add().local_get(PC).i32_store()
    f.i32_const(CALL_OLD_BP).local_get(CSP).i32_const(2).i32_shl().i32_add().local_get(SSP).i32_store()
    f.i32_const(CALL_OLD_SP).local_get(CSP).i32_const(2).i32_shl().i32_add().local_get(RESI).i32_store()
    f.local_get(CSP).i32_const(1).i32_add().local_set(CSP)
    f.local_get(RESI).local_set(SSP)  # BP = RESI
    f.i32_const(FN_ARGC_BASE).local_get(IDX).i32_add().i32_load8_u().local_set(TB)  # nlocs
    f.local_get(RESI).local_get(TB).i32_add().local_set(SP)  # SP = BP + nlocs
    f.i32_const(FN_PC_BASE).local_get(IDX).i32_const(1).i32_shl().i32_add().i32_load8_u()
    f.i32_const(FN_PC_BASE + 1).local_get(IDX).i32_const(1).i32_shl().i32_add().i32_load8_u().i32_const(8).i32_shl().i32_or()
    f.local_set(PC)
    br_dispatch(28)

    # 29: OP_RET — O(1) frame teardown (returns `this` if `new` call returned non-object!)
    f.end()
    pop_a()
    f.local_get(CSP).i32_eqz().if_()
    f.i32_const(RES_TAG).local_get(TA).i32_store()
    f.i32_const(RES_VAL).local_get(VA).f64_store()
    f.br(NUM_OPS - 29 + 2)
    f.end()
    f.local_get(CSP).i32_const(1).i32_sub().local_set(CSP)
    # If CALL_IS_NEW[csp] && TA != TAG_OBJ: return (THIST, THISV)
    f.i32_const(CALL_IS_NEW).local_get(CSP).i32_add().i32_load8_u()
    f.local_get(TA).i32_const(TAG_OBJ).i32_ne().i32_and().if_()
    f.local_get(THIST).local_set(TA)
    f.local_get(THISV).local_set(VA)
    f.end()
    f.i32_const(CALL_OLD_CLOS).local_get(CSP).i32_add().i32_load8_u().local_set(CLOS)
    f.i32_const(CALL_THIS_TAG).local_get(CSP).i32_add().i32_load8_u().local_set(THIST)
    f.i32_const(CALL_THIS_VAL).local_get(CSP).i32_const(3).i32_shl().i32_add().f64_load().local_set(THISV)
    f.local_get(CSP).i32_const(2).i32_shl().local_set(IDX)
    f.i32_const(CALL_RET_PC).local_get(IDX).i32_add().i32_load().local_set(PC)
    f.i32_const(CALL_OLD_BP).local_get(IDX).i32_add().i32_load().local_set(SSP)
    f.i32_const(CALL_OLD_SP).local_get(IDX).i32_add().i32_load().local_set(SP)
    push_val(lambda: f.local_get(TA), lambda: f.local_get(VA))
    br_dispatch(29)

    # 30: OP_PUSH_STR <u16 str_id>
    f.end()
    read_u16()
    push_val(lambda: f.i32_const(TAG_STR), lambda: f.local_get(IDX).f64_convert_i32_s())
    br_dispatch(30)

    # 31: OP_NEW_ARR <u8 count>
    f.end()
    read_u8()  # IDX = count
    f.i32_const(ST_ARR_COUNT).i32_load().local_set(ARGC)  # ARGC = arr_id
    f.i32_const(ST_ARR_ELEM_N).i32_load().local_set(PSYM) # PSYM = data_off
    f.i32_const(ARR_LEN_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().local_get(IDX).i32_store()
    f.i32_const(ARR_OFF_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().local_get(PSYM).i32_store()
    f.local_get(SP).local_get(IDX).i32_sub().local_set(RESI)  # RESI = stack base
    f.i32_const(0).local_set(K)
    f.block().loop()
    f.local_get(K).local_get(IDX).i32_ge_s().br_if(1)
    f.i32_const(ARR_ETAG_BASE).local_get(PSYM).local_get(K).i32_add().i32_add()
    f.i32_const(TAG_STACK_BASE).local_get(RESI).local_get(K).i32_add().i32_add().i32_load8_u().i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(PSYM).local_get(K).i32_add().i32_const(3).i32_shl().i32_add()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()
    f.i32_const(ST_ARR_COUNT).local_get(ARGC).i32_const(1).i32_add().i32_store()
    f.i32_const(ST_ARR_ELEM_N).local_get(PSYM).local_get(IDX).i32_add().i32_store()
    f.local_get(RESI).local_set(SP)
    push_val(lambda: f.i32_const(TAG_ARR), lambda: f.local_get(ARGC).f64_convert_i32_s())
    br_dispatch(31)

    # 32: OP_GET_ELEM (arr/str/f32arr, idx -> elem)
    f.end()
    f.local_get(SP).i32_const(1).i32_sub().local_tee(SP)
    f.i32_const(3).i32_shl().i32_const(VAL_STACK_BASE).i32_add().f64_load().i32_trunc_f64_s().local_set(K)
    f.local_get(SP).i32_const(1).i32_sub().local_tee(RESI)
    f.i32_const(3).i32_shl().i32_const(VAL_STACK_BASE).i32_add().f64_load().i32_trunc_f64_s().local_set(ARGC)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_load8_u().local_tee(TA).i32_const(TAG_STR).i32_eq().if_()
    f.i32_const(STR_OFF_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load()
    f.local_get(K).i32_add().i32_const(STR_DATA_BASE).i32_add().i32_const(1).call(FN_STR_ALLOC).f64_convert_i32_s().local_set(VA)
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().local_get(VA).f64_store()
    f.else_()
    f.local_get(TA).i32_const(TAG_F32ARR).i32_eq().if_()
    f.i32_const(F32_OFF_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().i32_const(F32_DATA_BASE).i32_add().local_set(PSYM)
    f.i32_const(TA_KIND_BASE).local_get(ARGC).i32_add().i32_load8_u().local_set(TB)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_NUM).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add()
    f.local_get(TB).i32_eqz().if_(F64)
    f.local_get(PSYM).local_get(K).i32_const(2).i32_shl().i32_add().f32_load().f64_promote_f32()
    f.else_()
    f.local_get(TB).i32_const(1).i32_eq().if_(F64)
    f.local_get(PSYM).local_get(K).i32_add().i32_load8_u().f64_convert_i32_s()
    f.else_()
    f.local_get(TB).i32_const(2).i32_eq().if_(F64)
    f.local_get(PSYM).local_get(K).i32_const(2).i32_shl().i32_add().i32_load().f64_convert_i32_s()
    f.else_()
    f.local_get(PSYM).local_get(K).i32_const(3).i32_shl().i32_add().f64_load()
    f.end().end().end()
    f.f64_store()
    f.else_()
    f.i32_const(ARR_OFF_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().local_get(K).i32_add().local_set(PSYM)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add()
    f.i32_const(ARR_ETAG_BASE).local_get(PSYM).i32_add().i32_load8_u().i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add()
    f.i32_const(ARR_EVAL_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.end().end()
    br_dispatch(32)

    # 33: OP_SET_ELEM (arr/f32arr, idx, val -> val)
    f.end()
    pop_a()  # TA, VA = val
    f.local_get(SP).i32_const(1).i32_sub().local_tee(SP)
    f.i32_const(3).i32_shl().i32_const(VAL_STACK_BASE).i32_add().f64_load().i32_trunc_f64_s().local_set(K)
    f.local_get(SP).i32_const(1).i32_sub().local_tee(RESI)
    f.i32_const(3).i32_shl().i32_const(VAL_STACK_BASE).i32_add().f64_load().i32_trunc_f64_s().local_set(ARGC)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_load8_u().i32_const(TAG_F32ARR).i32_eq().if_()
    f.i32_const(F32_OFF_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().i32_const(F32_DATA_BASE).i32_add().local_set(PSYM)
    f.i32_const(TA_KIND_BASE).local_get(ARGC).i32_add().i32_load8_u().local_set(TB)
    f.local_get(TB).i32_eqz().if_()
    f.local_get(PSYM).local_get(K).i32_const(2).i32_shl().i32_add().local_get(VA).f32_demote_f64().f32_store()
    f.else_()
    f.local_get(TB).i32_const(1).i32_eq().if_()
    f.local_get(PSYM).local_get(K).i32_add().local_get(VA).i32_trunc_f64_s().i32_store8()
    f.else_()
    f.local_get(TB).i32_const(2).i32_eq().if_()
    f.local_get(PSYM).local_get(K).i32_const(2).i32_shl().i32_add().local_get(VA).i32_trunc_f64_s().i32_store()
    f.else_()
    f.local_get(PSYM).local_get(K).i32_const(3).i32_shl().i32_add().local_get(VA).f64_store()
    f.end().end().end()
    f.else_()
    f.i32_const(ARR_OFF_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().local_get(K).i32_add().local_set(PSYM)
    f.i32_const(ARR_ETAG_BASE).local_get(PSYM).i32_add().local_get(TA).i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add().local_get(VA).f64_store()
    f.end()
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().local_get(TA).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().local_get(VA).f64_store()
    br_dispatch(33)

    # 34: OP_GET_LEN (str/arr -> length)
    f.end()
    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_load8_u().local_set(TA)
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(IDX)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_NUM).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add()
    f.local_get(TA).i32_const(TAG_STR).i32_eq().if_(F64)
    f.i32_const(STR_LEN_BASE).local_get(IDX).i32_const(2).i32_shl().i32_add().i32_load().f64_convert_i32_s()
    f.else_()
    f.i32_const(ARR_LEN_BASE).local_get(IDX).i32_const(2).i32_shl().i32_add().i32_load().f64_convert_i32_s()
    f.end()
    f.f64_store()
    br_dispatch(34)

    # 35: OP_NEW_OBJ via shared leaf_alloc_obj
    f.end()
    f.i32_const(-1).call(FN_LEAF_ALLOC_OBJ).local_set(IDX)
    push_val(lambda: f.i32_const(TAG_OBJ), lambda: f.local_get(IDX).f64_convert_i32_s())
    br_dispatch(35)

    # 36: OP_GET_PROP <u8 sym_id> (handles TAG_STR/TAG_ARR .length and TAG_OBJ .prop)
    f.end()
    read_u8()  # IDX = sym_id
    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_load8_u().local_set(TA)
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ARGC)
    f.local_get(TA).i32_const(TAG_OBJ).i32_eq().if_()
    # Search via shared leaf_proto_lookup(obj_id, sym_id) -> slot or -1
    f.local_get(ARGC).local_get(IDX).call(FN_LEAF_PROTO_LOOKUP).local_tee(PSYM)
    f.i32_const(0).i32_ge_s().if_()
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add()
    f.i32_const(OBJ_PTAG_BASE).local_get(PSYM).i32_add().i32_load8_u().i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add()
    f.i32_const(OBJ_PVAL_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.else_()
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_UNDEF).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_const(0.0).f64_store()
    f.end()
    f.else_()
    # TAG_STR, TAG_F32ARR, or TAG_ARR -> .length
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_NUM).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add()
    f.local_get(TA).i32_const(TAG_STR).i32_eq().if_(F64)
    f.i32_const(STR_LEN_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().f64_convert_i32_s()
    f.else_()
    f.local_get(TA).i32_const(TAG_F32ARR).i32_eq().if_(F64)
    f.i32_const(F32_LEN_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().f64_convert_i32_s()
    f.else_()
    f.i32_const(ARR_LEN_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().f64_convert_i32_s()
    f.end().end()
    f.f64_store()
    f.end()
    br_dispatch(36)

    # Helper for OP_SET_PROP (37) and OP_INIT_PROP (38)
    def emit_set_prop_body(keep_obj: bool, op_num: int):
        f.end()
        read_u8()  # IDX = sym_id
        pop_a()    # TA, VA = val
        f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
        f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ARGC)
        f.i32_const(OBJ_LEN_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().local_set(TB)
        f.local_get(ARGC).i32_const(4).i32_shl().local_set(PSYM)
        f.i32_const(0).local_set(K)
        f.block()  # found_or_added
        f.block()
        f.loop()
        f.local_get(K).local_get(TB).i32_ge_s().br_if(1)
        f.i32_const(OBJ_PKEY_BASE).local_get(PSYM).local_get(K).i32_add().i32_add().i32_load8_u()
        f.local_get(IDX).i32_eq().if_()
        f.i32_const(OBJ_PTAG_BASE).local_get(PSYM).local_get(K).i32_add().i32_add().local_get(TA).i32_store8()
        f.i32_const(OBJ_PVAL_BASE).local_get(PSYM).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().local_get(VA).f64_store()
        f.br(3)
        f.end()
        f.local_get(K).i32_const(1).i32_add().local_set(K)
        f.br(0)
        f.end().end()
        # Append new property at slot TB
        f.i32_const(OBJ_PKEY_BASE).local_get(PSYM).local_get(TB).i32_add().i32_add().local_get(IDX).i32_store8()
        f.i32_const(OBJ_PTAG_BASE).local_get(PSYM).local_get(TB).i32_add().i32_add().local_get(TA).i32_store8()
        f.i32_const(OBJ_PVAL_BASE).local_get(PSYM).local_get(TB).i32_add().i32_const(3).i32_shl().i32_add().local_get(VA).f64_store()
        f.i32_const(OBJ_LEN_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().local_get(TB).i32_const(1).i32_add().i32_store()
        f.end()
        if not keep_obj:
            f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().local_get(TA).i32_store8()
            f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().local_get(VA).f64_store()
        br_dispatch(op_num)

    # 37: OP_SET_PROP (leaves val on stack)
    emit_set_prop_body(keep_obj=False, op_num=37)
    # 38: OP_INIT_PROP (leaves obj on stack)
    emit_set_prop_body(keep_obj=True, op_num=38)

    # 39: OP_TRY_PUSH <u16 catch_pc>
    f.end()
    read_u16()
    f.i32_const(EXC_PC_BASE).local_get(ESP).i32_const(2).i32_shl().i32_add().local_get(IDX).i32_store()
    f.i32_const(EXC_SP_BASE).local_get(ESP).i32_const(2).i32_shl().i32_add().local_get(SP).i32_store()
    f.i32_const(EXC_CSP_BASE).local_get(ESP).i32_const(2).i32_shl().i32_add().local_get(CSP).i32_store()
    f.i32_const(EXC_BP_BASE).local_get(ESP).i32_const(2).i32_shl().i32_add().local_get(SSP).i32_store()
    f.local_get(ESP).i32_const(1).i32_add().local_set(ESP)
    br_dispatch(39)

    # 40: OP_TRY_POP
    f.end()
    f.local_get(ESP).i32_const(1).i32_sub().local_set(ESP)
    br_dispatch(40)

    # 41: OP_THROW
    f.end()
    pop_a()  # thrown (TA, VA)
    f.local_get(ESP).i32_eqz().if_().i32_const(-5).ret().end()  # uncaught exception
    f.local_get(ESP).i32_const(1).i32_sub().local_tee(ESP)
    f.i32_const(2).i32_shl().local_set(IDX)
    f.i32_const(EXC_PC_BASE).local_get(IDX).i32_add().i32_load().local_set(PC)
    f.i32_const(EXC_SP_BASE).local_get(IDX).i32_add().i32_load().local_set(SP)
    f.i32_const(EXC_CSP_BASE).local_get(IDX).i32_add().i32_load().local_set(CSP)
    f.i32_const(EXC_BP_BASE).local_get(IDX).i32_add().i32_load().local_set(SSP)
    push_val(lambda: f.local_get(TA), lambda: f.local_get(VA))
    br_dispatch(41)

    # 42: OP_TYPEOF (maps tag -> static str_id: 0=undef, 1=object, 2=boolean, 3=number, 4=string, 9=symbol)
    f.end()
    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_load8_u().local_set(TA)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_STR).i32_store8()
    f.local_get(TA).i32_const(TAG_SYM).i32_eq().if_()
    f.i32_const(9).local_set(TA)
    f.else_()
    f.local_get(TA).i32_const(TAG_ARR).i32_ge_s().if_()
    f.i32_const(1).local_set(TA)
    f.end().end()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add()
    f.local_get(TA).f64_convert_i32_s().f64_store()
    br_dispatch(42)

    # 43: OP_POST_INC <u8 sym>
    f.end()
    read_u8()
    f.i32_const(VAR_VAL_BASE).local_get(IDX).i32_const(3).i32_shl().i32_add().f64_load().local_set(VA)
    push_val(lambda: f.i32_const(TAG_NUM), lambda: f.local_get(VA))
    f.i32_const(VAR_TAG_BASE).local_get(IDX).i32_add().i32_const(TAG_NUM).i32_store8()
    f.i32_const(VAR_VAL_BASE).local_get(IDX).i32_const(3).i32_shl().i32_add()
    f.local_get(VA).f64_const(1.0).f64_add().f64_store()
    br_dispatch(43)

    # 44: OP_POST_DEC <u8 sym>
    f.end()
    read_u8()
    f.i32_const(VAR_VAL_BASE).local_get(IDX).i32_const(3).i32_shl().i32_add().f64_load().local_set(VA)
    push_val(lambda: f.i32_const(TAG_NUM), lambda: f.local_get(VA))
    f.i32_const(VAR_TAG_BASE).local_get(IDX).i32_add().i32_const(TAG_NUM).i32_store8()
    f.i32_const(VAR_VAL_BASE).local_get(IDX).i32_const(3).i32_shl().i32_add()
    f.local_get(VA).f64_const(1.0).f64_sub().f64_store()
    br_dispatch(44)

    # 45: OP_EQ (loose ==) & 46: OP_NE (loose !=) via shared leaf_loose_eq
    def emit_loose_eq(invert: bool, op_num: int):
        f.end()
        f.local_get(SP).i32_const(1).i32_sub().local_tee(SP)
        f.i32_const(TAG_STACK_BASE).i32_add().i32_load8_u().local_set(TB)
        f.i32_const(VAL_STACK_BASE).local_get(SP).i32_const(3).i32_shl().i32_add().f64_load().local_set(VB)
        f.local_get(SP).i32_const(1).i32_sub().local_tee(RESI)
        f.i32_const(TAG_STACK_BASE).i32_add().i32_load8_u().local_set(TA)
        f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().local_set(VA)
        f.local_get(TA).local_get(VA).local_get(TB).local_get(VB).call(FN_LEAF_LOOSE_EQ)
        if invert:
            f.i32_eqz()
        f.f64_convert_i32_s().local_set(VA)
        f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_BOOL).i32_store8()
        f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().local_get(VA).f64_store()
        br_dispatch(op_num)

    emit_loose_eq(False, 45)
    emit_loose_eq(True,  46)

    # 47: OP_ARR_PUSH (arr, val -> new len)
    f.end()
    pop_a()  # TA, VA = val
    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ARGC)
    f.i32_const(ARR_LEN_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().local_set(K)
    f.i32_const(ARR_OFF_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().local_get(K).i32_add().local_set(PSYM)
    f.i32_const(ARR_ETAG_BASE).local_get(PSYM).i32_add().local_get(TA).i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add().local_get(VA).f64_store()
    f.local_get(K).i32_const(1).i32_add().local_tee(K)
    f.i32_const(ARR_LEN_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().local_get(K).i32_store()
    f.drop()
    f.i32_const(ST_ARR_ELEM_N).i32_const(ST_ARR_ELEM_N).i32_load().i32_const(1).i32_add().i32_store()
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_NUM).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().local_get(K).f64_convert_i32_s().f64_store()
    br_dispatch(47)

    # 48: OP_ARR_POP (arr -> popped val or undefined)
    f.end()
    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ARGC)
    f.i32_const(ARR_LEN_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().local_set(K)
    f.local_get(K).i32_eqz().if_()
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_UNDEF).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_const(0.0).f64_store()
    f.else_()
    f.local_get(K).i32_const(1).i32_sub().local_tee(K)
    f.i32_const(ARR_LEN_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().local_get(K).i32_store()
    f.drop()
    f.i32_const(ARR_OFF_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().local_get(K).i32_add().local_set(PSYM)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add()
    f.i32_const(ARR_ETAG_BASE).local_get(PSYM).i32_add().i32_load8_u().i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add()
    f.i32_const(ARR_EVAL_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.end()
    br_dispatch(48)

    # 49: OP_PUSH_NAN
    f.end()
    push_val(lambda: f.i32_const(TAG_NUM), lambda: f.f64_const(float("nan")))
    br_dispatch(49)

    # 50: OP_PUSH_INF
    f.end()
    push_val(lambda: f.i32_const(TAG_NUM), lambda: f.f64_const(float("inf")))
    br_dispatch(50)

    # 51: OP_LOAD_LOC <u8 slot> (push stack[BP + slot])
    f.end()
    read_u8()
    f.local_get(SSP).local_get(IDX).i32_add().local_set(RESI)
    push_val(
        lambda: f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_load8_u(),
        lambda: f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load(),
    )
    br_dispatch(51)

    # 52: OP_STORE_LOC <u8 slot> (peek top -> stack[BP + slot])
    f.end()
    read_u8()
    f.local_get(SSP).local_get(IDX).i32_add().local_set(PSYM)
    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
    f.i32_const(TAG_STACK_BASE).local_get(PSYM).i32_add()
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_load8_u().i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    br_dispatch(52)

    # 53: OP_INC_LOC <u8 slot>
    f.end()
    read_u8()
    f.local_get(SSP).local_get(IDX).i32_add().local_set(PSYM)
    f.i32_const(VAL_STACK_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add().f64_load().local_set(VA)
    push_val(lambda: f.i32_const(TAG_NUM), lambda: f.local_get(VA))
    f.i32_const(TAG_STACK_BASE).local_get(PSYM).i32_add().i32_const(TAG_NUM).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add().local_get(VA).f64_const(1.0).f64_add().f64_store()
    br_dispatch(53)

    # 54: OP_DEC_LOC <u8 slot>
    f.end()
    read_u8()
    f.local_get(SSP).local_get(IDX).i32_add().local_set(PSYM)
    f.i32_const(VAL_STACK_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add().f64_load().local_set(VA)
    push_val(lambda: f.i32_const(TAG_NUM), lambda: f.local_get(VA))
    f.i32_const(TAG_STACK_BASE).local_get(PSYM).i32_add().i32_const(TAG_NUM).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add().local_get(VA).f64_const(1.0).f64_sub().f64_store()
    br_dispatch(54)

    # 55: OP_PUSH_FN <u8 fn_idx>
    f.end()
    read_u8()
    push_val(lambda: f.i32_const(TAG_FN), lambda: f.local_get(IDX).f64_convert_i32_s())
    br_dispatch(55)

    # 56: OP_CALL_VAL <u8 call_argc> — unified O(1) call for TAG_FN (fn_idx or 128+clos_id)!
    f.end()
    read_u8()  # IDX = call_argc
    f.local_get(SP).local_get(IDX).i32_sub().local_set(RESI)  # new BP = SP - call_argc
    f.local_get(RESI).i32_const(1).i32_sub().local_set(PSYM)  # callee_slot = BP - 1
    f.i32_const(TAG_STACK_BASE).local_get(PSYM).i32_add().i32_load8_u().i32_const(TAG_FN).i32_ne().if_().i32_const(-4).ret().end()
    f.i32_const(VAL_STACK_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ARGC)
    f.i32_const(CALL_RET_PC).local_get(CSP).i32_const(2).i32_shl().i32_add().local_get(PC).i32_store()
    f.i32_const(CALL_OLD_BP).local_get(CSP).i32_const(2).i32_shl().i32_add().local_get(SSP).i32_store()
    f.i32_const(CALL_OLD_SP).local_get(CSP).i32_const(2).i32_shl().i32_add().local_get(PSYM).i32_store()
    f.i32_const(CALL_OLD_CLOS).local_get(CSP).i32_add().local_get(CLOS).i32_store8()
    f.i32_const(CALL_IS_NEW).local_get(CSP).i32_add().i32_const(0).i32_store8()
    f.i32_const(CALL_THIS_TAG).local_get(CSP).i32_add().local_get(THIST).i32_store8()
    f.i32_const(CALL_THIS_VAL).local_get(CSP).i32_const(3).i32_shl().i32_add().local_get(THISV).f64_store()
    f.local_get(CSP).i32_const(1).i32_add().local_set(CSP)
    # If callee >= 128, it's a closure (clos_id = callee - 128)
    f.local_get(ARGC).i32_const(128).i32_ge_s().if_()
    f.local_get(ARGC).i32_const(128).i32_sub().local_tee(CLOS)
    f.i32_const(CLOS_FN_BASE).i32_add().i32_load8_u().local_set(ARGC)
    f.end()
    f.local_get(RESI).local_set(SSP)  # BP = RESI
    # If function has rest parameter (FN_REST_BASE[fn] > 0), pack args[rest_slot..call_argc-1] into an Array!
    f.i32_const(FN_REST_BASE).local_get(ARGC).i32_add().i32_load8_u().local_tee(TB).if_()
    f.local_get(TB).i32_const(1).i32_sub().local_set(TB)  # rest_slot
    f.i32_const(ST_ARR_COUNT).i32_load().local_set(TA)    # new arr_id
    f.i32_const(ST_ARR_ELEM_N).i32_load().local_set(PSYM) # elem_off
    f.local_get(IDX).local_get(TB).i32_gt_s().if_(I32)
    f.local_get(IDX).local_get(TB).i32_sub()
    f.else_()
    f.i32_const(0)
    f.end().local_set(K)  # rest_len
    f.i32_const(ARR_LEN_BASE).local_get(TA).i32_const(2).i32_shl().i32_add().local_get(K).i32_store()
    f.i32_const(ARR_OFF_BASE).local_get(TA).i32_const(2).i32_shl().i32_add().local_get(PSYM).i32_store()
    f.i32_const(ST_ARR_COUNT).local_get(TA).i32_const(1).i32_add().i32_store()
    f.i32_const(ST_ARR_ELEM_N).local_get(PSYM).local_get(K).i32_add().i32_store()
    f.local_get(TB).local_set(K)
    f.block().loop()
    f.local_get(K).local_get(IDX).i32_ge_s().br_if(1)
    f.i32_const(ARR_ETAG_BASE).local_get(PSYM).local_get(K).local_get(TB).i32_sub().i32_add().i32_add()
    f.i32_const(TAG_STACK_BASE).local_get(RESI).local_get(K).i32_add().i32_add().i32_load8_u().i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(PSYM).local_get(K).local_get(TB).i32_sub().i32_add().i32_const(3).i32_shl().i32_add()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()
    f.i32_const(TAG_STACK_BASE).local_get(RESI).local_get(TB).i32_add().i32_add().i32_const(TAG_ARR).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).local_get(TB).i32_add().i32_const(3).i32_shl().i32_add().local_get(TA).f64_convert_i32_s().f64_store()
    f.local_get(TB).i32_const(1).i32_add().local_set(IDX)
    f.end()
    f.i32_const(FN_ARGC_BASE).local_get(ARGC).i32_add().i32_load8_u().local_set(TB)
    # Initialize omitted params / uninitialized locals [call_argc .. fn_argc-1] to TAG_UNDEF
    f.local_get(IDX).local_set(K)
    f.block().loop()
    f.local_get(K).local_get(TB).i32_ge_s().br_if(1)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).local_get(K).i32_add().i32_add().i32_const(TAG_UNDEF).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_const(0.0).f64_store()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()
    f.local_get(RESI).local_get(TB).i32_add().local_set(SP)
    f.i32_const(FN_PC_BASE).local_get(ARGC).i32_const(1).i32_shl().i32_add().i32_load8_u()
    f.i32_const(FN_PC_BASE + 1).local_get(ARGC).i32_const(1).i32_shl().i32_add().i32_load8_u().i32_const(8).i32_shl().i32_or()
    f.local_set(PC)
    br_dispatch(56)

    # 57: OP_MAKE_CLOS <u8 fn_idx> <u8 n_upvals>
    f.end()
    read_u8()  # IDX = fn_idx
    f.i32_const(BC_BASE).local_get(PC).i32_add().i32_load8_u().local_set(ARGC)  # n_upvals
    f.local_get(PC).i32_const(1).i32_add().local_set(PC)
    f.i32_const(ST_CLOS_COUNT).i32_load().local_set(PSYM)  # clos_id
    f.i32_const(ST_CLOS_COUNT).local_get(PSYM).i32_const(1).i32_add().i32_store()
    f.i32_const(CLOS_FN_BASE).local_get(PSYM).i32_add().local_get(IDX).i32_store8()
    f.i32_const(0).local_set(K)
    f.block().loop()
    f.local_get(K).local_get(ARGC).i32_ge_s().br_if(1)
    f.i32_const(CLOS_ETAG_BASE).local_get(PSYM).i32_const(2).i32_shl().i32_add().local_get(K).i32_add()
    f.i32_const(TAG_STACK_BASE).local_get(SSP).local_get(K).i32_add().i32_add().i32_load8_u().i32_store8()
    f.i32_const(CLOS_EVAL_BASE).local_get(PSYM).i32_const(2).i32_shl().local_get(K).i32_add().i32_const(3).i32_shl().i32_add()
    f.i32_const(VAL_STACK_BASE).local_get(SSP).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()
    push_val(lambda: f.i32_const(TAG_FN), lambda: f.local_get(PSYM).i32_const(128).i32_add().f64_convert_i32_s())
    br_dispatch(57)

    # 58: OP_LOAD_UPV <u8 slot>
    f.end()
    read_u8()
    f.local_get(CLOS).i32_const(2).i32_shl().local_get(IDX).i32_add().local_set(RESI)
    push_val(
        lambda: f.i32_const(CLOS_ETAG_BASE).local_get(RESI).i32_add().i32_load8_u(),
        lambda: f.i32_const(CLOS_EVAL_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load(),
    )
    br_dispatch(58)

    # 59: OP_LOAD_THIS
    f.end()
    push_val(lambda: f.local_get(THIST), lambda: f.local_get(THISV))
    br_dispatch(59)

    # 60: OP_NEW_CALL <u8 call_argc> — allocates new obj, binds this=obj, calls Ctor!
    f.end()
    read_u8()  # IDX = call_argc
    f.local_get(SP).local_get(IDX).i32_sub().local_set(RESI)  # new BP
    f.local_get(RESI).i32_const(1).i32_sub().local_set(PSYM)  # ctor_slot
    f.i32_const(VAL_STACK_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ARGC)
    # Save frame with CALL_IS_NEW = 1
    f.i32_const(CALL_RET_PC).local_get(CSP).i32_const(2).i32_shl().i32_add().local_get(PC).i32_store()
    f.i32_const(CALL_OLD_BP).local_get(CSP).i32_const(2).i32_shl().i32_add().local_get(SSP).i32_store()
    f.i32_const(CALL_OLD_SP).local_get(CSP).i32_const(2).i32_shl().i32_add().local_get(PSYM).i32_store()
    f.i32_const(CALL_OLD_CLOS).local_get(CSP).i32_add().local_get(CLOS).i32_store8()
    f.i32_const(CALL_IS_NEW).local_get(CSP).i32_add().i32_const(1).i32_store8()
    f.i32_const(CALL_THIS_TAG).local_get(CSP).i32_add().local_get(THIST).i32_store8()
    f.i32_const(CALL_THIS_VAL).local_get(CSP).i32_const(3).i32_shl().i32_add().local_get(THISV).f64_store()
    f.local_get(CSP).i32_const(1).i32_add().local_set(CSP)
    # Allocate fresh object for `this` via shared leaf_alloc_obj
    f.i32_const(FN_PROTO_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().call(FN_LEAF_ALLOC_OBJ).local_set(K)
    f.i32_const(TAG_OBJ).local_set(THIST)
    f.local_get(K).f64_convert_i32_s().local_set(THISV)
    # Enter ctor
    f.local_get(ARGC).i32_const(128).i32_ge_s().if_()
    f.local_get(ARGC).i32_const(128).i32_sub().local_tee(CLOS)
    f.i32_const(CLOS_FN_BASE).i32_add().i32_load8_u().local_set(ARGC)
    f.end()
    f.local_get(RESI).local_set(SSP)
    f.i32_const(FN_ARGC_BASE).local_get(ARGC).i32_add().i32_load8_u().local_set(TB)
    f.local_get(RESI).local_get(TB).i32_add().local_set(SP)
    f.i32_const(FN_PC_BASE).local_get(ARGC).i32_const(1).i32_shl().i32_add().i32_load8_u()
    f.i32_const(FN_PC_BASE + 1).local_get(ARGC).i32_const(1).i32_shl().i32_add().i32_load8_u().i32_const(8).i32_shl().i32_or()
    f.local_set(PC)
    br_dispatch(60)

    # 61: OP_CALL_METH <u8 sym_id> <u8 call_argc> — binds this=recv, looks up recv.sym_id, calls it!
    f.end()
    read_u8()  # IDX = sym_id
    f.i32_const(BC_BASE).local_get(PC).i32_add().i32_load8_u().local_set(TA)  # call_argc
    f.local_get(PC).i32_const(1).i32_add().local_set(PC)
    f.local_get(SP).local_get(TA).i32_sub().local_set(RESI)  # new BP
    f.local_get(RESI).i32_const(1).i32_sub().local_set(PSYM)  # recv_slot
    # Save frame
    f.i32_const(CALL_RET_PC).local_get(CSP).i32_const(2).i32_shl().i32_add().local_get(PC).i32_store()
    f.i32_const(CALL_OLD_BP).local_get(CSP).i32_const(2).i32_shl().i32_add().local_get(SSP).i32_store()
    f.i32_const(CALL_OLD_SP).local_get(CSP).i32_const(2).i32_shl().i32_add().local_get(PSYM).i32_store()
    f.i32_const(CALL_OLD_CLOS).local_get(CSP).i32_add().local_get(CLOS).i32_store8()
    f.i32_const(CALL_IS_NEW).local_get(CSP).i32_add().i32_const(0).i32_store8()
    f.i32_const(CALL_THIS_TAG).local_get(CSP).i32_add().local_get(THIST).i32_store8()
    f.i32_const(CALL_THIS_VAL).local_get(CSP).i32_const(3).i32_shl().i32_add().local_get(THISV).f64_store()
    f.local_get(CSP).i32_const(1).i32_add().local_set(CSP)
    # Bind this = stack[recv_slot]
    f.i32_const(TAG_STACK_BASE).local_get(PSYM).i32_add().i32_load8_u().local_tee(THIST)
    # If receiver is TAG_ARR (Set.add(v)): add arg[0] if not present and return receiver!
    f.i32_const(TAG_ARR).i32_eq().if_()
    f.local_get(CSP).i32_const(1).i32_sub().local_set(CSP)
    f.i32_const(CALL_THIS_TAG).local_get(CSP).i32_add().i32_load8_u().local_set(THIST)
    f.i32_const(CALL_THIS_VAL).local_get(CSP).i32_const(3).i32_shl().i32_add().f64_load().local_set(THISV)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_load8_u().local_set(TA)
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().local_set(VA)
    f.i32_const(VAL_STACK_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ARGC)
    f.i32_const(ARR_LEN_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().local_set(TB)
    f.i32_const(ARR_OFF_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().local_set(IDX)
    f.i32_const(0).local_set(K)
    f.block()
    f.block().loop()
    f.local_get(K).local_get(TB).i32_ge_s().br_if(1)
    f.i32_const(ARR_ETAG_BASE).local_get(IDX).local_get(K).i32_add().i32_add().i32_load8_u()
    f.i32_const(ARR_EVAL_BASE).local_get(IDX).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_load()
    f.local_get(TA).local_get(VA).call(FN_LEAF_STRICT_EQ).br_if(2)
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()
    f.i32_const(ARR_ETAG_BASE).local_get(IDX).local_get(TB).i32_add().i32_add().local_get(TA).i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(IDX).local_get(TB).i32_add().i32_const(3).i32_shl().i32_add().local_get(VA).f64_store()
    f.i32_const(ARR_LEN_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().local_get(TB).i32_const(1).i32_add().i32_store()
    f.i32_const(ST_ARR_ELEM_N).i32_const(ST_ARR_ELEM_N).i32_load().i32_const(1).i32_add().i32_store()
    f.end()
    f.local_get(RESI).local_set(SP)
    f.br(NUM_OPS - 61 + 1)
    f.end()
    # If receiver is TAG_FN (fn.call(thisArg, ...args) or fn.apply(thisArg, argsArr))
    f.local_get(THIST).i32_const(TAG_FN).i32_eq().if_()
    f.i32_const(VAL_STACK_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ARGC)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_load8_u().local_set(THIST)
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().local_set(THISV)
    f.local_get(ARGC).i32_const(128).i32_ge_s().if_()
    f.local_get(ARGC).i32_const(128).i32_sub().local_tee(CLOS)
    f.i32_const(CLOS_FN_BASE).i32_add().i32_load8_u().local_set(ARGC)
    f.end()
    f.local_get(RESI).i32_const(1).i32_add().local_set(SSP)  # new BP = RESI + 1
    # Check if method is 'apply' (SYM_OFF[IDX] == 'a' = 97)
    f.i32_const(SYM_OFF_BASE).local_get(IDX).i32_const(2).i32_shl().i32_add().i32_load().i32_load8_u().i32_const(97).i32_eq().if_()
    f.i32_const(VAL_STACK_BASE).local_get(SSP).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(PSYM)  # args arr_id
    f.i32_const(ARR_LEN_BASE).local_get(PSYM).i32_const(2).i32_shl().i32_add().i32_load().local_set(TA)  # provided = arr.len
    f.i32_const(ARR_OFF_BASE).local_get(PSYM).i32_const(2).i32_shl().i32_add().i32_load().local_set(IDX)
    f.i32_const(0).local_set(K)
    f.block().loop()
    f.local_get(K).local_get(TA).i32_ge_s().br_if(1)
    f.i32_const(TAG_STACK_BASE).local_get(SSP).local_get(K).i32_add().i32_add()
    f.i32_const(ARR_ETAG_BASE).local_get(IDX).local_get(K).i32_add().i32_add().i32_load8_u().i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(SSP).local_get(K).i32_add().i32_const(3).i32_shl().i32_add()
    f.i32_const(ARR_EVAL_BASE).local_get(IDX).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()
    f.else_()
    f.local_get(TA).i32_const(1).i32_sub().local_set(TA)  # provided = call_argc - 1
    f.end()
    f.i32_const(FN_ARGC_BASE).local_get(ARGC).i32_add().i32_load8_u().local_set(TB)
    f.local_get(TA).local_set(K)
    f.block().loop()
    f.local_get(K).local_get(TB).i32_ge_s().br_if(1)
    f.i32_const(TAG_STACK_BASE).local_get(SSP).local_get(K).i32_add().i32_add().i32_const(TAG_UNDEF).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(SSP).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_const(0.0).f64_store()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()
    f.local_get(SSP).local_get(TB).i32_add().local_set(SP)
    f.i32_const(FN_PC_BASE).local_get(ARGC).i32_const(1).i32_shl().i32_add().i32_load8_u()
    f.i32_const(FN_PC_BASE + 1).local_get(ARGC).i32_const(1).i32_shl().i32_add().i32_load8_u().i32_const(8).i32_shl().i32_or()
    f.local_set(PC)
    f.br(NUM_OPS - 61 + 1)
    f.end()
    f.local_get(THIST).i32_const(TAG_OBJ).i32_ne().if_().i32_const(-4).ret().end()
    f.i32_const(VAL_STACK_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add().f64_load().local_tee(THISV)
    f.i32_trunc_f64_s().local_set(ARGC)  # obj_id
    # Look up sym_id via shared leaf_proto_lookup -> fn_val in ARGC
    f.local_get(ARGC).local_get(IDX).call(FN_LEAF_PROTO_LOOKUP).local_tee(PSYM)
    f.i32_const(0).i32_lt_s().if_().i32_const(-4).ret().end()
    f.i32_const(OBJ_PVAL_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ARGC)
    # Enter method
    f.local_get(ARGC).i32_const(128).i32_ge_s().if_()
    f.local_get(ARGC).i32_const(128).i32_sub().local_tee(CLOS)
    f.i32_const(CLOS_FN_BASE).i32_add().i32_load8_u().local_set(ARGC)
    f.end()
    f.local_get(RESI).local_set(SSP)
    f.i32_const(FN_ARGC_BASE).local_get(ARGC).i32_add().i32_load8_u().local_set(TB)
    f.local_get(RESI).local_get(TB).i32_add().local_set(SP)
    f.i32_const(FN_PC_BASE).local_get(ARGC).i32_const(1).i32_shl().i32_add().i32_load8_u()
    f.i32_const(FN_PC_BASE + 1).local_get(ARGC).i32_const(1).i32_shl().i32_add().i32_load8_u().i32_const(8).i32_shl().i32_or()
    f.local_set(PC)
    br_dispatch(61)

    # 62: OP_SET_FPROTO <u8 fn_idx> (pops proto_obj, sets FN_PROTO_BASE[fn_idx] = proto_obj)
    f.end()
    read_u8()
    pop_a()
    f.i32_const(FN_PROTO_BASE).local_get(IDX).i32_const(2).i32_shl().i32_add()
    f.local_get(VA).i32_trunc_f64_s().i32_store()
    br_dispatch(62)

    # 63: OP_LINK_PROTO <u8 base_sym> (peeks child_proto on stack, links to Base's prototype!)
    f.end()
    read_u8()  # IDX = base_sym
    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ARGC)  # child_proto
    f.i32_const(VAR_VAL_BASE).local_get(IDX).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(PSYM)    # base_fn_idx
    f.i32_const(OBJ_PROTO_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add()
    f.i32_const(FN_PROTO_BASE).local_get(PSYM).i32_const(2).i32_shl().i32_add().i32_load().i32_store()
    br_dispatch(63)

    # 64: OP_MATH1 <u8 kind> (0=abs, 1=floor, 2=ceil, 3=sqrt) — native hardware f64 instructions!
    f.end()
    read_u8()
    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().local_set(VA)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_NUM).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add()
    f.local_get(IDX).i32_eqz().if_(F64)
    f.local_get(VA).f64_abs()
    f.else_()
    f.local_get(IDX).i32_const(1).i32_eq().if_(F64)
    f.local_get(VA).f64_floor()
    f.else_()
    f.local_get(IDX).i32_const(2).i32_eq().if_(F64)
    f.local_get(VA).f64_ceil()
    f.else_()
    f.local_get(IDX).i32_const(4).i32_eq().if_(F64)
    f.local_get(VA).f64_trunc()
    f.else_()
    f.local_get(IDX).i32_const(5).i32_eq().if_(F64)
    f.local_get(VA).f64_const(0.5).f64_add().f64_floor()
    f.else_()
    f.local_get(IDX).i32_const(6).i32_eq().if_(F64)
    f.local_get(VA).f64_const(0.0).f64_gt().if_(F64).f64_const(1.0).else_().local_get(VA).f64_const(0.0).f64_lt().if_(F64).f64_const(-1.0).else_().f64_const(0.0).end().end()
    f.else_()
    f.local_get(VA).f64_sqrt()
    f.end().end().end().end().end().end()
    f.f64_store()
    br_dispatch(64)

    # 65: OP_MATH2 <u8 kind> (0=min, 1=max) — native hardware f64.min / f64.max!
    f.end()
    read_u8()
    load_bin_f64()
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_NUM).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add()
    f.local_get(IDX).i32_eqz().if_(F64)
    f.local_get(VA).local_get(VB).f64_min()
    f.else_()
    f.local_get(VA).local_get(VB).f64_max()
    f.end()
    f.f64_store()
    br_dispatch(65)

    # 66: OP_PROM_RES (pop val -> allocate resolved Promise, push TAG_PROM)
    f.end()
    pop_a()
    f.i32_const(ST_PROM_COUNT).i32_load().local_set(IDX)
    f.i32_const(ST_PROM_COUNT).local_get(IDX).i32_const(1).i32_add().i32_store()
    f.i32_const(PROM_TAG_BASE).local_get(IDX).i32_add().local_get(TA).i32_store8()
    f.i32_const(PROM_VAL_BASE).local_get(IDX).i32_const(3).i32_shl().i32_add().local_get(VA).f64_store()
    push_val(lambda: f.i32_const(TAG_PROM), lambda: f.local_get(IDX).f64_convert_i32_s())
    br_dispatch(66)

    # 67: OP_PROM_THEN (pop fn, peek prom -> enqueue microtask (fn, prom_val), leave prom on stack)
    f.end()
    pop_a()  # VA = fn_val
    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ARGC)  # prom_id
    f.i32_const(ST_JOB_TAIL).i32_load().local_set(IDX)
    f.i32_const(ST_JOB_TAIL).local_get(IDX).i32_const(1).i32_add().i32_store()
    f.i32_const(JOB_FN_BASE).local_get(IDX).i32_add().local_get(VA).i32_trunc_f64_s().i32_store8()
    f.i32_const(JOB_TAG_BASE).local_get(IDX).i32_add()
    f.i32_const(PROM_TAG_BASE).local_get(ARGC).i32_add().i32_load8_u().i32_store8()
    f.i32_const(JOB_VAL_BASE).local_get(IDX).i32_const(3).i32_shl().i32_add()
    f.i32_const(PROM_VAL_BASE).local_get(ARGC).i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    br_dispatch(67)

    # 68: OP_NEW_TA <u8 kind> (0=f32,1=u8,2=i32,3=f64)
    f.end()
    read_u8()  # IDX = kind
    pop_a()
    f.local_get(VA).i32_trunc_f64_s().local_set(ARGC)  # elem len
    # byte_len in TB: kind==1 -> len, kind==3 -> len<<3, else len<<2
    f.local_get(IDX).i32_const(1).i32_eq().if_(I32)
    f.local_get(ARGC)
    f.else_()
    f.local_get(IDX).i32_const(3).i32_eq().if_(I32)
    f.local_get(ARGC).i32_const(3).i32_shl()
    f.else_()
    f.local_get(ARGC).i32_const(2).i32_shl()
    f.end().end().local_set(TB)
    # Align ST_F32_PTR to 8 bytes and dynamically grow Wasm memory if needed (>192 KB)
    f.i32_const(ST_F32_PTR).i32_load().call(FN_LEAF_ALIGN8).local_set(PSYM)
    f.i32_const(F32_DATA_BASE).local_get(PSYM).i32_add().local_get(TB).i32_add().call(FN_HEAP_GROW).drop()
    f.i32_const(ST_F32_COUNT).i32_load().local_set(RESI)  # ta_id
    f.i32_const(F32_OFF_BASE).local_get(RESI).i32_const(2).i32_shl().i32_add().local_get(PSYM).i32_store()
    f.i32_const(F32_LEN_BASE).local_get(RESI).i32_const(2).i32_shl().i32_add().local_get(ARGC).i32_store()
    f.i32_const(TA_KIND_BASE).local_get(RESI).i32_add().local_get(IDX).i32_store8()
    f.i32_const(ST_F32_COUNT).local_get(RESI).i32_const(1).i32_add().i32_store()
    f.i32_const(ST_F32_PTR).local_get(PSYM).local_get(TB).i32_add().i32_store()
    f.i32_const(0).local_set(K)
    f.block().loop()
    f.local_get(K).local_get(TB).i32_ge_s().br_if(1)
    f.i32_const(F32_DATA_BASE).local_get(PSYM).local_get(K).i32_add().i32_add().i32_const(0).i32_store8()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()
    push_val(lambda: f.i32_const(TAG_F32ARR), lambda: f.local_get(RESI).f64_convert_i32_s())
    br_dispatch(68)

    # 69: OP_JSON_STR (pop val -> push JSON string; handles primitives, quoted strings, and flat arrays)
    f.end()
    pop_a()
    f.local_get(TA).i32_const(TAG_STR).i32_eq().if_()
    # Wrap in quotes using scratch 0x2F60 = '"'
    f.i32_const(0x2F60).i32_const(34).i32_store8()
    f.i32_const(0x2F60).i32_const(1).call(FN_STR_ALLOC).local_set(IDX)
    f.local_get(IDX).local_get(VA).i32_trunc_f64_s().call(FN_STR_CONCAT).local_get(IDX).call(FN_STR_CONCAT).local_set(RESI)
    push_val(lambda: f.i32_const(TAG_STR), lambda: f.local_get(RESI).f64_convert_i32_s())
    f.else_()
    f.local_get(TA).i32_const(TAG_ARR).i32_eq().if_()
    # Format [e0,e1,...]
    f.i32_const(0x2F60).i32_const(91).i32_store8()  # '['
    f.i32_const(0x2F61).i32_const(44).i32_store8()  # ','
    f.i32_const(0x2F62).i32_const(93).i32_store8()  # ']'
    f.i32_const(0x2F60).i32_const(1).call(FN_STR_ALLOC).local_set(RESI)  # acc str
    f.local_get(VA).i32_trunc_f64_s().local_set(ARGC)
    f.i32_const(ARR_LEN_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().local_set(TB)
    f.i32_const(ARR_OFF_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().local_set(PSYM)
    f.i32_const(0).local_set(K)
    f.block().loop()
    f.local_get(K).local_get(TB).i32_ge_s().br_if(1)
    f.local_get(K).i32_const(0).i32_gt_s().if_()
    f.local_get(RESI).i32_const(0x2F61).i32_const(1).call(FN_STR_ALLOC).call(FN_STR_CONCAT).local_set(RESI)
    f.end()
    f.i32_const(ARR_ETAG_BASE).local_get(PSYM).local_get(K).i32_add().i32_add().i32_load8_u()
    f.i32_const(ARR_EVAL_BASE).local_get(PSYM).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_load()
    f.call(FN_LEAF_TO_STRING).local_set(IDX)
    f.local_get(RESI).local_get(IDX).call(FN_STR_CONCAT).local_set(RESI)
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()
    f.local_get(RESI).i32_const(0x2F62).i32_const(1).call(FN_STR_ALLOC).call(FN_STR_CONCAT).local_set(RESI)
    push_val(lambda: f.i32_const(TAG_STR), lambda: f.local_get(RESI).f64_convert_i32_s())
    f.else_()
    f.local_get(TA).local_get(VA).call(FN_LEAF_TO_STRING).local_set(RESI)
    push_val(lambda: f.i32_const(TAG_STR), lambda: f.local_get(RESI).f64_convert_i32_s())
    f.end().end()
    br_dispatch(69)

    # 70: OP_TO_NUM (Number(x))
    f.end()
    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_load8_u()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load()
    f.call(FN_LEAF_TO_NUMBER).local_set(VA)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_NUM).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().local_get(VA).f64_store()
    br_dispatch(70)

    # 71: OP_TO_STR (String(x))
    f.end()
    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_load8_u()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load()
    f.call(FN_LEAF_TO_STRING).f64_convert_i32_s().local_set(VA)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_STR).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().local_get(VA).f64_store()
    br_dispatch(71)

    # 72: OP_TO_BOOL (Boolean(x))
    f.end()
    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_load8_u()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load()
    f.call(FN_RT_IS_TRUTHY).f64_convert_i32_s().local_set(VA)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_BOOL).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().local_get(VA).f64_store()
    br_dispatch(72)

    # 73: OP_IS_ARR (Array.isArray(x))
    f.end()
    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_load8_u().i32_const(TAG_ARR).i32_eq().f64_convert_i32_s().local_set(VA)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_BOOL).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().local_get(VA).f64_store()
    br_dispatch(73)

    # 74: OP_AWAIT (unwrap TAG_PROM -> resolved value; passthrough otherwise)
    f.end()
    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_load8_u().i32_const(TAG_PROM).i32_eq().if_()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(IDX)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add()
    f.i32_const(PROM_TAG_BASE).local_get(IDX).i32_add().i32_load8_u().i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add()
    f.i32_const(PROM_VAL_BASE).local_get(IDX).i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.end()
    br_dispatch(74)

    # 75: OP_DUP (duplicate top of stack)
    f.end()
    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
    push_val(
        lambda: f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_load8_u(),
        lambda: f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load(),
    )
    br_dispatch(75)

    # 76: OP_INDEXOF (arr, val -> index or -1)
    f.end()
    pop_a()  # TA, VA = needle
    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ARGC)
    f.i32_const(ARR_LEN_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().local_set(TB)
    f.i32_const(ARR_OFF_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().local_set(PSYM)
    f.i32_const(-1).local_set(IDX)
    f.i32_const(0).local_set(K)
    f.block().loop()
    f.local_get(K).local_get(TB).i32_ge_s().br_if(1)
    f.i32_const(ARR_ETAG_BASE).local_get(PSYM).local_get(K).i32_add().i32_add().i32_load8_u()
    f.i32_const(ARR_EVAL_BASE).local_get(PSYM).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_load()
    f.local_get(TA).local_get(VA).call(FN_LEAF_STRICT_EQ).if_()
    f.local_get(K).local_set(IDX)
    f.br(2)
    f.end()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_NUM).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().local_get(IDX).f64_convert_i32_s().f64_store()
    br_dispatch(76)

    # 77: OP_CHARCODE (str, idx -> charCodeAt)
    f.end()
    pop_a()  # VA = idx
    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ARGC)
    f.i32_const(STR_OFF_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load()
    f.local_get(VA).i32_trunc_f64_s().i32_add().i32_const(STR_DATA_BASE).i32_add().i32_load8_u().f64_convert_i32_s().local_set(VA)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_NUM).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().local_get(VA).f64_store()
    br_dispatch(77)

    # 78: OP_OBJ_KEYS (obj -> Array of key strings via stdlib_obj_iter)
    f.end()
    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s()
    f.i32_const(0).call(FN_STDLIB_OBJ_ITER).local_set(IDX)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_ARR).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().local_get(IDX).f64_convert_i32_s().f64_store()
    br_dispatch(78)

    # 79: OP_ARR_JOIN (arr, sep_str -> joined string)
    f.end()
    pop_a()  # VA = sep_str_id
    f.local_get(VA).i32_trunc_f64_s().local_set(TA)  # TA = sep_id
    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ARGC)
    f.i32_const(ARR_LEN_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().local_set(TB)
    f.i32_const(ARR_OFF_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().local_set(PSYM)
    f.i32_const(0x2F60).i32_const(0).call(FN_STR_ALLOC).local_set(IDX)  # acc = ""
    f.i32_const(0).local_set(K)
    f.block().loop()
    f.local_get(K).local_get(TB).i32_ge_s().br_if(1)
    f.local_get(K).i32_const(0).i32_gt_s().if_()
    f.local_get(IDX).local_get(TA).call(FN_STR_CONCAT).local_set(IDX)
    f.end()
    f.i32_const(ARR_ETAG_BASE).local_get(PSYM).local_get(K).i32_add().i32_add().i32_load8_u()
    f.i32_const(ARR_EVAL_BASE).local_get(PSYM).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_load()
    f.call(FN_LEAF_TO_STRING).local_set(ARGC)
    f.local_get(IDX).local_get(ARGC).call(FN_STR_CONCAT).local_set(IDX)
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_STR).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().local_get(IDX).f64_convert_i32_s().f64_store()
    br_dispatch(79)

    # 80: OP_STR_SLICE (str/arr, start, end -> sliced string or array)
    f.end()
    pop_a()  # VA = end
    f.local_get(VA).i32_trunc_f64_s().local_set(TB)
    pop_a()  # VA = start
    f.local_get(VA).i32_trunc_f64_s().local_set(K)
    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ARGC)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_load8_u().i32_const(TAG_ARR).i32_eq().if_()
    f.local_get(ARGC).local_get(K).local_get(TB).call(FN_STDLIB_ARR_SLICE).f64_convert_i32_s().local_set(VA)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_ARR).i32_store8()
    f.else_()
    f.i32_const(STR_OFF_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().i32_const(STR_DATA_BASE).i32_add().local_get(K).i32_add()
    f.local_get(TB).local_get(K).i32_sub().call(FN_STR_ALLOC).f64_convert_i32_s().local_set(VA)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_STR).i32_store8()
    f.end()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().local_get(VA).f64_store()
    br_dispatch(80)

    # 81: OP_INSTOF (obj, ctor_fn -> bool: walks OBJ_PROTO_BASE == FN_PROTO_BASE[ctor])
    f.end()
    pop_a()  # VA = ctor fn_idx
    f.local_get(VA).i32_trunc_f64_s().local_set(ARGC)
    f.i32_const(FN_PROTO_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().local_set(TB)  # target proto
    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
    f.i32_const(0).local_set(IDX)  # result = false
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_load8_u().i32_const(TAG_OBJ).i32_eq()
    f.local_get(TB).i32_const(0).i32_ge_s().i32_and().if_()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(PSYM)
    f.block().loop()
    f.i32_const(OBJ_PROTO_BASE).local_get(PSYM).i32_const(2).i32_shl().i32_add().i32_load().local_tee(PSYM)
    f.i32_const(0).i32_lt_s().br_if(1)
    f.local_get(PSYM).local_get(TB).i32_eq().if_()
    f.i32_const(1).local_set(IDX)
    f.br(2)
    f.end()
    f.br(0)
    f.end().end()
    f.end()
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_BOOL).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().local_get(IDX).f64_convert_i32_s().f64_store()
    br_dispatch(81)

    # 82: OP_STR_TRIM (str -> trimmed str)
    f.end()
    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ARGC)
    f.i32_const(STR_OFF_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().i32_const(STR_DATA_BASE).i32_add().local_set(PSYM)
    f.local_get(PSYM).i32_const(STR_LEN_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().i32_add().local_set(TB)
    f.local_get(PSYM).local_get(TB).call(FN_LEAF_SKIP_WS_PTR).local_set(PSYM)
    f.block().loop()
    f.local_get(TB).local_get(PSYM).i32_le_s().br_if(1)
    f.local_get(TB).i32_const(1).i32_sub().i32_load8_u().call(FN_LEAF_IS_WS).i32_eqz().br_if(1)
    f.local_get(TB).i32_const(1).i32_sub().local_set(TB)
    f.br(0)
    f.end().end()
    f.local_get(PSYM).local_get(TB).local_get(PSYM).i32_sub().call(FN_STR_ALLOC).f64_convert_i32_s().local_set(VA)
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().local_get(VA).f64_store()
    br_dispatch(82)

    # 83: OP_NEW_SYM
    f.end()
    f.i32_const(ST_SYMBOL_ID).i32_load().local_set(IDX)
    f.i32_const(ST_SYMBOL_ID).local_get(IDX).i32_const(1).i32_add().i32_store()
    push_val(lambda: f.i32_const(TAG_SYM), lambda: f.local_get(IDX).f64_convert_i32_s())
    br_dispatch(83)

    # 84: OP_FOR_OF_INIT (pushes index 0 above arr on stack)
    f.end()
    push_val(lambda: f.i32_const(TAG_NUM), lambda: f.f64_const(0.0))
    br_dispatch(84)

    # 85: OP_FOR_OF_NEXT <u8 sym> <u16 exit_pc>
    f.end()
    read_u8()  # IDX = sym
    f.local_get(IDX).local_set(PSYM)
    read_u16()  # IDX = exit_pc
    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)  # idx slot
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(K)
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(1).i32_sub().i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ARGC)
    f.i32_const(ARR_LEN_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().local_set(TB)
    f.local_get(K).local_get(TB).i32_ge_s().if_()
    f.local_get(SP).i32_const(2).i32_sub().local_set(SP)
    f.local_get(IDX).local_set(PC)
    f.else_()
    f.i32_const(ARR_OFF_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().local_get(K).i32_add().local_set(ARGC)
    f.i32_const(VAR_TAG_BASE).local_get(PSYM).i32_add()
    f.i32_const(ARR_ETAG_BASE).local_get(ARGC).i32_add().i32_load8_u().i32_store8()
    f.i32_const(VAR_VAL_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add()
    f.i32_const(ARR_EVAL_BASE).local_get(ARGC).i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().local_get(K).i32_const(1).i32_add().f64_convert_i32_s().f64_store()
    f.end()
    br_dispatch(85)

    # 86: OP_SET_ADD (set_arr, val -> adds if not present, leaves set_arr on stack)
    f.end()
    pop_a()  # TA, VA = val
    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ARGC)
    f.i32_const(ARR_LEN_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().local_set(TB)
    f.i32_const(ARR_OFF_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().local_set(PSYM)
    f.i32_const(0).local_set(K)
    f.block()  # done_add
    f.block().loop()
    f.local_get(K).local_get(TB).i32_ge_s().br_if(1)
    f.i32_const(ARR_ETAG_BASE).local_get(PSYM).local_get(K).i32_add().i32_add().i32_load8_u()
    f.i32_const(ARR_EVAL_BASE).local_get(PSYM).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_load()
    f.local_get(TA).local_get(VA).call(FN_LEAF_STRICT_EQ).br_if(2)
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()
    f.i32_const(ARR_ETAG_BASE).local_get(PSYM).local_get(TB).i32_add().i32_add().local_get(TA).i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(PSYM).local_get(TB).i32_add().i32_const(3).i32_shl().i32_add().local_get(VA).f64_store()
    f.i32_const(ARR_LEN_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().local_get(TB).i32_const(1).i32_add().i32_store()
    f.i32_const(ST_ARR_ELEM_N).i32_const(ST_ARR_ELEM_N).i32_load().i32_const(1).i32_add().i32_store()
    f.end()
    br_dispatch(86)

    # 87: OP_SET_HAS (set_arr, val -> bool)
    f.end()
    pop_a()  # TA, VA = val
    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ARGC)
    f.i32_const(ARR_LEN_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().local_set(TB)
    f.i32_const(ARR_OFF_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().local_set(PSYM)
    f.i32_const(0).local_set(IDX)
    f.i32_const(0).local_set(K)
    f.block().loop()
    f.local_get(K).local_get(TB).i32_ge_s().br_if(1)
    f.i32_const(ARR_ETAG_BASE).local_get(PSYM).local_get(K).i32_add().i32_add().i32_load8_u()
    f.i32_const(ARR_EVAL_BASE).local_get(PSYM).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_load()
    f.local_get(TA).local_get(VA).call(FN_LEAF_STRICT_EQ).if_()
    f.i32_const(1).local_set(IDX)
    f.br(2)
    f.end()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_BOOL).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().local_get(IDX).f64_convert_i32_s().f64_store()
    br_dispatch(87)

    # 88: OP_PUSH_BIGINT <u16 const_idx>
    f.end()
    read_u16()
    push_val(
        lambda: f.i32_const(TAG_BIGINT),
        lambda: f.i32_const(CONST_BASE).local_get(IDX).i32_const(3).i32_shl().i32_add().f64_load(),
    )
    br_dispatch(88)

    # 89: OP_ARR_SPREAD (dst_arr, src_arr -> appends all elems of src_arr to dst_arr, leaves dst_arr)
    f.end()
    pop_a()  # VA = src_arr_id
    f.local_get(VA).i32_trunc_f64_s().local_set(IDX)
    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ARGC)  # dst_arr
    f.i32_const(ARR_LEN_BASE).local_get(IDX).i32_const(2).i32_shl().i32_add().i32_load().local_set(TB)  # src_len
    f.i32_const(ARR_OFF_BASE).local_get(IDX).i32_const(2).i32_shl().i32_add().i32_load().local_set(PSYM)  # src_off
    f.i32_const(0).local_set(K)
    f.block().loop()
    f.local_get(K).local_get(TB).i32_ge_s().br_if(1)
    f.i32_const(ARR_LEN_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().local_set(TA)  # dst_len
    f.i32_const(ARR_OFF_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().local_get(TA).i32_add().local_set(IDX)
    f.i32_const(ARR_ETAG_BASE).local_get(IDX).i32_add()
    f.i32_const(ARR_ETAG_BASE).local_get(PSYM).local_get(K).i32_add().i32_add().i32_load8_u().i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(IDX).i32_const(3).i32_shl().i32_add()
    f.i32_const(ARR_EVAL_BASE).local_get(PSYM).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.i32_const(ARR_LEN_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().local_get(TA).i32_const(1).i32_add().i32_store()
    f.i32_const(ST_ARR_ELEM_N).i32_const(ST_ARR_ELEM_N).i32_load().i32_const(1).i32_add().i32_store()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()
    br_dispatch(89)

    # 90: OP_STR_SPLIT (str, sep_1char -> Array of substrings)
    f.end()
    pop_a()  # VA = sep str_id
    f.i32_const(STR_OFF_BASE).local_get(VA).i32_trunc_f64_s().i32_const(2).i32_shl().i32_add().i32_load().i32_const(STR_DATA_BASE).i32_add().i32_load8_u().local_set(TA)  # sep byte
    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ARGC)  # src str_id
    f.i32_const(STR_OFF_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().i32_const(STR_DATA_BASE).i32_add().local_set(PSYM)  # start
    f.local_get(PSYM).i32_const(STR_LEN_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().i32_add().local_set(TB)  # end
    # Allocate result array
    f.i32_const(ST_ARR_COUNT).i32_load().local_set(ARGC)
    f.i32_const(ST_ARR_COUNT).local_get(ARGC).i32_const(1).i32_add().i32_store()
    f.i32_const(ARR_LEN_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_const(0).i32_store()
    f.i32_const(ARR_OFF_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_const(ST_ARR_ELEM_N).i32_load().i32_store()
    f.local_get(PSYM).local_set(K)  # cur
    f.block().loop()
    f.local_get(K).local_get(TB).i32_gt_s().br_if(1)
    f.local_get(K).local_get(TB).i32_eq()
    f.local_get(K).local_get(TB).i32_lt_s().if_(I32).local_get(K).i32_load8_u().local_get(TA).i32_eq().else_().i32_const(0).end().i32_or().if_()
    f.local_get(PSYM).local_get(K).local_get(PSYM).i32_sub().call(FN_STR_ALLOC).f64_convert_i32_s().local_set(VA)
    f.i32_const(ARR_LEN_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().local_set(IDX)
    f.i32_const(ARR_OFF_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().local_get(IDX).i32_add().local_set(PSYM)
    f.i32_const(ARR_ETAG_BASE).local_get(PSYM).i32_add().i32_const(TAG_STR).i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add().local_get(VA).f64_store()
    f.i32_const(ARR_LEN_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().local_get(IDX).i32_const(1).i32_add().i32_store()
    f.i32_const(ST_ARR_ELEM_N).i32_const(ST_ARR_ELEM_N).i32_load().i32_const(1).i32_add().i32_store()
    f.local_get(K).i32_const(1).i32_add().local_set(PSYM)
    f.end()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_ARR).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().local_get(ARGC).f64_convert_i32_s().f64_store()
    br_dispatch(90)

    # 91: OP_JSON_PARSE (str -> number/bool/null/string)
    f.end()
    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ARGC)
    f.i32_const(STR_OFF_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().i32_const(STR_DATA_BASE).i32_add().local_set(PSYM)
    f.local_get(PSYM).i32_const(STR_LEN_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().i32_add().local_set(TB)
    f.local_get(PSYM).local_get(TB).call(FN_LEAF_SKIP_WS_PTR).local_tee(PSYM).i32_load8_u().local_set(TA)
    # Quoted string "..."
    f.local_get(TA).i32_const(34).i32_eq().if_()
    f.local_get(PSYM).i32_const(1).i32_add().local_get(TB).local_get(PSYM).i32_sub().i32_const(2).i32_sub().call(FN_STR_ALLOC).f64_convert_i32_s().local_set(VA)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_STR).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().local_get(VA).f64_store()
    f.else_()
    # true / false / null / number
    f.local_get(TA).i32_const(116).i32_eq().if_()  # 't'
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_BOOL).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_const(1.0).f64_store()
    f.else_()
    f.local_get(TA).i32_const(102).i32_eq().if_()  # 'f'
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_BOOL).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_const(0.0).f64_store()
    f.else_()
    f.local_get(TA).i32_const(110).i32_eq().if_()  # 'n'
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_NULL).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_const(0.0).f64_store()
    f.else_()
    f.local_get(ARGC).call(FN_LEAF_STR_TO_NUM).local_set(VA)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_NUM).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().local_get(VA).f64_store()
    f.end().end().end().end()
    br_dispatch(91)

    # 92: OP_ARR_SORT (arr -> in-place insertion sort ascending via stdlib_arr_sort)
    f.end()
    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s()
    f.call(FN_STDLIB_ARR_SORT).drop()
    br_dispatch(92)

    # 93: OP_IN (key_str, obj -> bool via intern_ident + leaf_proto_lookup!)
    f.end()
    pop_a()  # VA = obj_id
    f.local_get(VA).i32_trunc_f64_s().local_set(ARGC)
    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(IDX)  # str_id
    f.i32_const(STR_OFF_BASE).local_get(IDX).i32_const(2).i32_shl().i32_add().i32_load().i32_const(STR_DATA_BASE).i32_add()
    f.i32_const(STR_LEN_BASE).local_get(IDX).i32_const(2).i32_shl().i32_add().i32_load()
    f.call(FN_INTERN_IDENT).local_set(PSYM)
    f.local_get(ARGC).local_get(PSYM).call(FN_LEAF_PROTO_LOOKUP).i32_const(0).i32_ge_s().f64_convert_i32_s().local_set(VA)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_BOOL).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().local_get(VA).f64_store()
    br_dispatch(93)

    # 94: OP_OBJ_VALUES (obj -> Array of property values via stdlib_obj_iter)
    f.end()
    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s()
    f.i32_const(1).call(FN_STDLIB_OBJ_ITER).local_set(IDX)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_ARR).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().local_get(IDX).f64_convert_i32_s().f64_store()
    br_dispatch(94)

    # 95: OP_STR_CASE <u8 to_upper> (str -> str)
    f.end()
    read_u8()  # IDX = to_upper
    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s()
    f.local_get(IDX).call(FN_STDLIB_STR_CASE).local_set(ARGC)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_STR).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().local_get(ARGC).f64_convert_i32_s().f64_store()
    br_dispatch(95)

    # 96: OP_STR_MATCH <u8 mode> (str, needle -> bool)
    f.end()
    read_u8()  # IDX = mode (0=startsWith, 1=endsWith, 2=includes)
    pop_a()    # VA = needle str_id
    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s()
    f.local_get(VA).i32_trunc_f64_s().local_get(IDX).call(FN_STDLIB_STR_MATCH).local_set(ARGC)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_BOOL).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().local_get(ARGC).f64_convert_i32_s().f64_store()
    br_dispatch(96)

    # 97: OP_HOF_NEXT <u8 is_reduce> <u16 exit_pc> (stack: [arr, fn, acc/out, idx])
    f.end()
    read_u8()  # IDX = is_reduce
    f.local_get(IDX).local_set(TA)
    read_u16()  # IDX = exit_pc
    f.local_get(SP).i32_const(4).i32_sub().local_set(RESI)  # arr_slot
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ARGC)  # arr_id
    f.i32_const(VAL_STACK_BASE).local_get(SP).i32_const(1).i32_sub().i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(K)  # idx
    f.i32_const(ARR_LEN_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().local_set(TB)
    f.local_get(K).local_get(TB).i32_ge_s().if_()
    # Done: move acc/out (sp-2) into arr_slot (sp-4), set SP = sp-3, jump to exit_pc
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add()
    f.i32_const(TAG_STACK_BASE).local_get(SP).i32_const(2).i32_sub().i32_add().i32_load8_u().i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add()
    f.i32_const(VAL_STACK_BASE).local_get(SP).i32_const(2).i32_sub().i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.local_get(RESI).i32_const(1).i32_add().local_set(SP)
    f.local_get(IDX).local_set(PC)
    f.else_()
    # Advance idx = k + 1
    f.i32_const(VAL_STACK_BASE).local_get(SP).i32_const(1).i32_sub().i32_const(3).i32_shl().i32_add().local_get(K).i32_const(1).i32_add().f64_convert_i32_s().f64_store()
    # Push fn (sp-3)
    push_val(
        lambda: f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_const(1).i32_add().i32_add().i32_load8_u(),
        lambda: f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(1).i32_add().i32_const(3).i32_shl().i32_add().f64_load(),
    )
    # If reduce, push acc (RESI + 2)
    f.local_get(TA).if_()
    push_val(
        lambda: f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_const(2).i32_add().i32_add().i32_load8_u(),
        lambda: f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(2).i32_add().i32_const(3).i32_shl().i32_add().f64_load(),
    )
    f.end()
    # Push arr[k]
    f.i32_const(ARR_OFF_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().local_get(K).i32_add().local_set(PSYM)
    push_val(
        lambda: f.i32_const(ARR_ETAG_BASE).local_get(PSYM).i32_add().i32_load8_u(),
        lambda: f.i32_const(ARR_EVAL_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add().f64_load(),
    )
    f.end()
    br_dispatch(97)

    # 98: OP_HOF_COLLECT <u8 kind> (0=map, 1=filter, 2=reduce, 3=some, 4=every, 5=find)
    f.end()
    read_u8()  # IDX = kind
    pop_a()    # TA, VA = res
    f.local_get(SP).i32_const(2).i32_sub().local_set(RESI)  # acc/out slot
    f.local_get(IDX).i32_const(2).i32_eq().if_()  # reduce: acc = res
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().local_get(TA).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().local_get(VA).f64_store()
    f.else_()
    f.local_get(IDX).i32_const(3).i32_eq().if_()  # some: if truthy(res), acc = true
    f.local_get(TA).local_get(VA).call(FN_RT_IS_TRUTHY).if_()
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_BOOL).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_const(1.0).f64_store()
    f.end()
    f.else_()
    f.local_get(IDX).i32_const(4).i32_eq().if_()  # every: if !truthy(res), acc = false
    f.local_get(TA).local_get(VA).call(FN_RT_IS_TRUTHY).i32_eqz().if_()
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_BOOL).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_const(0.0).f64_store()
    f.end()
    f.else_()
    f.local_get(IDX).i32_const(5).i32_eq().if_()  # find: if acc==undef && truthy(res), acc = arr[idx-1]
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_load8_u().i32_const(TAG_UNDEF).i32_eq()
    f.local_get(TA).local_get(VA).call(FN_RT_IS_TRUTHY).i32_and().if_()
    f.i32_const(VAL_STACK_BASE).local_get(SP).i32_const(4).i32_sub().i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ARGC)
    f.i32_const(VAL_STACK_BASE).local_get(SP).i32_const(1).i32_sub().i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().i32_const(1).i32_sub().local_set(K)
    f.i32_const(ARR_OFF_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().local_get(K).i32_add().local_set(PSYM)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(ARR_ETAG_BASE).local_get(PSYM).i32_add().i32_load8_u().i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().i32_const(ARR_EVAL_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.end()
    f.else_()
    # map (0) or filter (1): append to out_arr
    f.local_get(IDX).i32_eqz().local_get(TA).local_get(VA).call(FN_RT_IS_TRUTHY).i32_or().if_()
    f.local_get(IDX).if_()  # filter: load arr[idx-1] into TA, VA
    f.i32_const(VAL_STACK_BASE).local_get(SP).i32_const(4).i32_sub().i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ARGC)
    f.i32_const(VAL_STACK_BASE).local_get(SP).i32_const(1).i32_sub().i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().i32_const(1).i32_sub().local_set(K)
    f.i32_const(ARR_OFF_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().local_get(K).i32_add().local_set(PSYM)
    f.i32_const(ARR_ETAG_BASE).local_get(PSYM).i32_add().i32_load8_u().local_set(TA)
    f.i32_const(ARR_EVAL_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add().f64_load().local_set(VA)
    f.end()
    # Push (TA, VA) into out_arr = VAL_STACK_BASE[RESI]
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ARGC)
    f.i32_const(ARR_LEN_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().local_set(TB)
    f.i32_const(ARR_OFF_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().local_get(TB).i32_add().local_set(PSYM)
    f.i32_const(ARR_ETAG_BASE).local_get(PSYM).i32_add().local_get(TA).i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add().local_get(VA).f64_store()
    f.i32_const(ARR_LEN_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().local_get(TB).i32_const(1).i32_add().i32_store()
    f.i32_const(ST_ARR_ELEM_N).i32_const(ST_ARR_ELEM_N).i32_load().i32_const(1).i32_add().i32_store()
    f.end()
    f.end().end().end().end()
    br_dispatch(98)

    # 99: OP_OBJ_ASSIGN (dst, src -> dst)
    f.end()
    pop_a()  # VA = src_id
    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s()
    f.local_get(VA).i32_trunc_f64_s().call(FN_STDLIB_OBJ_ASSIGN).drop()
    br_dispatch(99)

    # 100: OP_OBJ_ENTRIES (obj -> Array of [k, v] pairs via stdlib_obj_iter(obj, 2))
    f.end()
    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s()
    f.i32_const(2).call(FN_STDLIB_OBJ_ITER).local_set(IDX)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_ARR).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().local_get(IDX).f64_convert_i32_s().f64_store()
    br_dispatch(100)

    # 101: OP_STR_REPLACE (str, from, to -> new str)
    f.end()
    pop_a()  # VA = to
    f.local_get(VA).i32_trunc_f64_s().local_set(TB)
    pop_a()  # VA = from
    f.local_get(VA).i32_trunc_f64_s().local_set(ARGC)
    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s()
    f.local_get(ARGC).local_get(TB).call(FN_STDLIB_STR_REPLACE).local_set(IDX)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_STR).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().local_get(IDX).f64_convert_i32_s().f64_store()
    br_dispatch(101)

    # 102: OP_IS_NAN (x -> bool: ToNumber(x) !== ToNumber(x))
    f.end()
    pop_a()
    f.local_get(TA).local_get(VA).call(FN_LEAF_TO_NUMBER).local_tee(VA)
    f.local_get(VA).f64_ne().f64_convert_i32_s().local_set(VA)
    push_val(lambda: f.i32_const(TAG_BOOL), lambda: f.local_get(VA))
    br_dispatch(102)

    # 103: OP_IS_FINITE (x -> bool: !isNaN && val != Inf && val != -Inf)
    f.end()
    pop_a()
    f.local_get(TA).local_get(VA).call(FN_LEAF_TO_NUMBER).local_set(VA)
    f.local_get(VA).local_get(VA).f64_eq()
    f.local_get(VA).f64_const(float("inf")).f64_ne().i32_and()
    f.local_get(VA).f64_const(float("-inf")).f64_ne().i32_and().f64_convert_i32_s().local_set(VA)
    push_val(lambda: f.i32_const(TAG_BOOL), lambda: f.local_get(VA))
    br_dispatch(103)

    # 104: OP_ARR_REVERSE (arr -> reverses in-place, leaves arr on stack)
    f.end()
    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s()
    f.call(FN_STDLIB_ARR_REVERSE).drop()
    br_dispatch(104)

    # 105: OP_BIT_NOT (~x)
    f.end()
    pop_a()
    f.local_get(TA).local_get(VA).call(FN_LEAF_TO_NUMBER).i32_trunc_f64_s().i32_const(-1).i32_xor().f64_convert_i32_s().local_set(VA)
    push_val(lambda: f.i32_const(TAG_NUM), lambda: f.local_get(VA))
    br_dispatch(105)

    # 106..111: OP_BAND, OP_BOR, OP_BXOR, OP_SHL, OP_SHR, OP_USHR
    for op_id, emit_bit in [
        (106, lambda: f.i32_and()),
        (107, lambda: f.i32_or()),
        (108, lambda: f.i32_xor()),
        (109, lambda: f.i32_shl()),
        (110, lambda: f.i32_shr_s()),
        (111, lambda: f.i32_shr_u()),
    ]:
        f.end()
        load_bin_f64()
        f.local_get(VA).i32_trunc_f64_s().local_get(VB).i32_trunc_f64_s()
        emit_bit()
        if op_id == 111:
            f.op(0xB8).local_set(VA)  # f64.convert_i32_u (unsigned >>>)
        else:
            f.f64_convert_i32_s().local_set(VA)
        f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_NUM).i32_store8()
        f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().local_get(VA).f64_store()
        br_dispatch(op_id)

    # 112: OP_POW (a ** b)
    f.end()
    load_bin_f64()
    f.local_get(VB).i32_trunc_f64_s().local_set(K)
    f.f64_const(1.0).local_set(VB)
    f.local_get(K).i32_const(0).i32_lt_s().if_()
    f.f64_const(1.0).local_get(VA).f64_div().local_set(VA)
    f.i32_const(0).local_get(K).i32_sub().local_set(K)
    f.end()
    f.block().loop()
    f.local_get(K).i32_eqz().br_if(1)
    f.local_get(VB).local_get(VA).f64_mul().local_set(VB)
    f.local_get(K).i32_const(1).i32_sub().local_set(K)
    f.br(0)
    f.end().end()
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_NUM).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().local_get(VB).f64_store()
    br_dispatch(112)

    # 113: OP_JMP_NNULL <u16 target>: if top is not null/undef (tag > TAG_NULL), jump; else pop
    f.end()
    read_u16()
    f.i32_const(TAG_STACK_BASE).local_get(SP).i32_const(1).i32_sub().i32_add().i32_load8_u()
    f.i32_const(TAG_NULL).i32_gt_s().if_()
    f.local_get(IDX).local_set(PC)
    f.else_()
    f.local_get(SP).i32_const(1).i32_sub().local_set(SP)
    f.end()
    br_dispatch(113)

    # 114: OP_ARR_CONCAT (a, b -> new array)
    f.end()
    pop_a()  # VA = b_id
    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s()
    f.local_get(VA).i32_trunc_f64_s().call(FN_STDLIB_ARR_CONCAT).local_set(IDX)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_ARR).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().local_get(IDX).f64_convert_i32_s().f64_store()
    br_dispatch(114)

    # 115: OP_OBJ_CREATE (proto -> new obj with prototype = proto or -1 if null)
    f.end()
    pop_a()
    f.local_get(TA).i32_const(TAG_OBJ).i32_eq().if_(I32)
    f.local_get(VA).i32_trunc_f64_s()
    f.else_()
    f.i32_const(-1)
    f.end().call(FN_LEAF_ALLOC_OBJ).local_set(IDX)
    push_val(lambda: f.i32_const(TAG_OBJ), lambda: f.local_get(IDX).f64_convert_i32_s())
    br_dispatch(115)

    # 116: OP_DEL_PROP <u8 sym_id> (obj -> bool)
    f.end()
    read_u8()  # IDX = sym_id
    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ARGC)
    f.i32_const(OBJ_LEN_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().local_set(TB)
    f.local_get(ARGC).i32_const(4).i32_shl().local_set(PSYM)
    f.i32_const(0).local_set(K)
    f.block().loop()
    f.local_get(K).local_get(TB).i32_ge_s().br_if(1)
    f.i32_const(OBJ_PKEY_BASE).local_get(PSYM).local_get(K).i32_add().i32_add().i32_load8_u().local_get(IDX).i32_eq().if_()
    # Shift [K+1 .. TB-1] left by 1
    f.block().loop()
    f.local_get(K).i32_const(1).i32_add().local_get(TB).i32_ge_s().br_if(1)
    f.i32_const(OBJ_PKEY_BASE).local_get(PSYM).local_get(K).i32_add().i32_add()
    f.i32_const(OBJ_PKEY_BASE).local_get(PSYM).local_get(K).i32_add().i32_const(1).i32_add().i32_add().i32_load8_u().i32_store8()
    f.i32_const(OBJ_PTAG_BASE).local_get(PSYM).local_get(K).i32_add().i32_add()
    f.i32_const(OBJ_PTAG_BASE).local_get(PSYM).local_get(K).i32_add().i32_const(1).i32_add().i32_add().i32_load8_u().i32_store8()
    f.i32_const(OBJ_PVAL_BASE).local_get(PSYM).local_get(K).i32_add().i32_const(3).i32_shl().i32_add()
    f.i32_const(OBJ_PVAL_BASE).local_get(PSYM).local_get(K).i32_add().i32_const(1).i32_add().i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()
    f.i32_const(OBJ_LEN_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().local_get(TB).i32_const(1).i32_sub().i32_store()
    f.br(2)
    f.end()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_BOOL).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_const(1.0).f64_store()
    br_dispatch(116)

    # 117: OP_ARR_SHIFT (arr -> removes & returns first element, or undefined)
    f.end()
    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ARGC)
    f.i32_const(ARR_LEN_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().local_tee(TB).i32_eqz().if_()
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_UNDEF).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_const(0.0).f64_store()
    f.else_()
    f.i32_const(ARR_OFF_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().local_set(PSYM)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(ARR_ETAG_BASE).local_get(PSYM).i32_add().i32_load8_u().i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().i32_const(ARR_EVAL_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.i32_const(ARR_OFF_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().local_get(PSYM).i32_const(1).i32_add().i32_store()
    f.i32_const(ARR_LEN_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().local_get(TB).i32_const(1).i32_sub().i32_store()
    f.end()
    br_dispatch(117)

    # 118: OP_STR_REPEAT (str, count -> repeated string)
    f.end()
    pop_a()  # VA = count
    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s()
    f.local_get(VA).i32_trunc_f64_s().call(FN_STDLIB_STR_REPEAT).local_set(IDX)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_STR).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().local_get(IDX).f64_convert_i32_s().f64_store()
    br_dispatch(118)

    # $default (unknown opcode)
    f.end()
    f.i32_const(-4).ret()

    f.end()  # $dispatch
    f.end()  # $halt
    f.i32_const(0)
    return f


def build_eval() -> WasmFunc:
    f = WasmFunc([I32, I32], [I32], [(2, I32)])
    SRC, LEN, RC, I = 0, 1, 2, 3

    f.i32_const(ST_CUR_TOK).i32_const(0).i32_store()
    f.i32_const(ST_BC_LEN).i32_const(0).i32_store()
    f.i32_const(ST_CONST_COUNT).i32_const(0).i32_store()
    f.i32_const(ST_SYM_COUNT).i32_const(0).i32_store()
    f.i32_const(ST_STR_COUNT).i32_const(0).i32_store()
    f.i32_const(ST_STR_PTR).i32_const(0).i32_store()
    f.i32_const(ST_ARR_COUNT).i32_const(0).i32_store()
    f.i32_const(ST_ARR_ELEM_N).i32_const(0).i32_store()
    f.i32_const(ST_OBJ_COUNT).i32_const(0).i32_store()
    f.i32_const(ST_IN_FN).i32_const(0).i32_store()
    f.i32_const(ST_LOC_COUNT).i32_const(0).i32_store()
    f.i32_const(ST_FN_COUNT).i32_const(0).i32_store()
    f.i32_const(ST_OUTER_LOC).i32_const(0).i32_store()
    f.i32_const(ST_CLOS_COUNT).i32_const(0).i32_store()
    f.i32_const(ST_PROM_COUNT).i32_const(0).i32_store()
    f.i32_const(ST_JOB_HEAD).i32_const(0).i32_store()
    f.i32_const(ST_JOB_TAIL).i32_const(0).i32_store()
    f.i32_const(ST_F32_COUNT).i32_const(0).i32_store()
    f.i32_const(ST_F32_PTR).i32_const(0).i32_store()
    f.i32_const(ST_SYMBOL_ID).i32_const(0).i32_store()
    f.i32_const(0xFE60).i32_const(0).i32_store8()

    # Pre-register static strings as str_id 0..8:
    # 0="undefined"(9), 1="object"(6), 2="boolean"(7), 3="number"(6), 4="string"(6),
    # 5="null"(4), 6="true"(4), 7="false"(5), 8="NaN"(3)
    for off, ln in [(0, 9), (9, 6), (15, 7), (22, 6), (28, 6), (34, 4), (38, 4), (42, 5), (47, 3), (50, 6)]:
        f.i32_const(TYPEOF_DATA + off).i32_const(ln).call(FN_STR_ALLOC).drop()

    # Clear VAR_TAG_BASE (256 bytes) and init FN_PROTO_BASE (64 i32s = -1)
    f.i32_const(0).local_set(I)
    f.block()
    f.loop()
    f.local_get(I).i32_const(256).i32_ge_s().br_if(1)
    f.i32_const(VAR_TAG_BASE).local_get(I).i32_add().i32_const(TAG_UNDEF).i32_store8()
    f.local_get(I).i32_const(64).i32_lt_s().if_()
    f.i32_const(FN_PROTO_BASE).local_get(I).i32_const(2).i32_shl().i32_add().i32_const(-1).i32_store()
    f.end()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.local_get(SRC).local_get(LEN).call(FN_LEX).i32_const(0).i32_lt_s().if_()
    f.i32_const(-1).ret()
    f.end()

    # Parse statements until EOF
    f.block()
    f.loop()
    f.i32_const(ST_CUR_TOK).i32_load().i32_const(TOK_KIND_BASE).i32_add().i32_load8_u()
    f.i32_const(TK_EOF).i32_eq().br_if(1)
    f.call(FN_PARSE_STMT).local_tee(RC).if_()
    f.local_get(RC).ret()
    f.end()
    f.br(0)
    f.end().end()

    f.i32_const(ST_BC_LEN).i32_load().i32_const(BC_BASE).i32_add().i32_const(OP_HALT).i32_store8()
    f.call(FN_VM_EXEC)
    return f


