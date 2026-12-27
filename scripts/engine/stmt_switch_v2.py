from .wasm_emit import WasmFunc
from .layout import *


def emit_switch_stmt(f: WasmFunc, TK, CUR, SYM, P1, P2, BC, LPC, ARGC, PSYM, peek_tk, advance):
    """
    Drop-in replacement for the TK_SWITCH block in compiler_stmt.py.
    Supports:
      1. Comma expressions (prec = 0) in switch (expr) and case expr:.
      2. OP_PUSH_UNDEF; OP_SET_RES when ST_IN_FN == 0.
      3. default: appearing before case: clauses: all case tests are evaluated
         in source order before jumping to default:, while preserving fallthrough
         in source order.
      4. break; patching to end of switch + OP_POP of discriminant.
    """
    def emit_u8(val_code_fn):
        f.i32_const(ST_BC_LEN).i32_const(BC_BASE)
        val_code_fn()
        f.call(FN_LEAF_EMIT_U8).drop()

    def emit_u8_const(v: int):
        emit_u8(lambda: f.i32_const(v))

    def emit_u16_placeholder(save_local: int):
        f.i32_const(ST_BC_LEN).i32_const(BC_BASE).i32_const(0).call(FN_LEAF_EMIT_U8).local_set(save_local)
        emit_u8_const(0)

    def emit_u16_local(val_local: int):
        emit_u8(lambda: f.local_get(val_local).i32_const(0xFF).i32_and())
        emit_u8(lambda: f.local_get(val_local).i32_const(8).i32_shr_u().i32_const(0xFF).i32_and())

    def patch_u16(patch_local: int):
        f.local_get(patch_local).i32_const(BC_BASE).i32_const(ST_BC_LEN).i32_load().call(FN_LEAF_PATCH_U16).drop()

    # switch (expr) { case v: stmts... default: stmts... }
    f.local_get(TK).i32_const(TK_SWITCH).i32_eq().if_()
    advance()
    peek_tk()
    f.local_get(TK).i32_const(TK_LPAREN).i32_ne().if_().i32_const(-2).ret().end()
    advance()
    f.i32_const(0).call(FN_PARSE_EXPR).if_().i32_const(-2).ret().end()
    f.i32_const(ST_IN_FN).i32_load().i32_eqz().if_()
    emit_u8_const(OP_PUSH_UNDEF)
    emit_u8_const(OP_SET_RES)
    f.end()
    peek_tk()
    f.local_get(TK).i32_const(TK_RPAREN).i32_ne().if_().i32_const(-2).ret().end()
    advance()
    peek_tk()
    f.local_get(TK).i32_const(TK_LBRACE).i32_ne().if_().i32_const(-2).ret().end()
    advance()
    # Lexical block scope for switch CaseBlock (pre-scan lexical decls so case/default probes see inner bindings!)
    f.i32_const(ST_IN_FN).i32_load().i32_eqz().if_()
    f.call(FN_LEX_PUSH_SCOPE).drop()
    f.i32_const(ST_CUR_TOK).i32_load().i32_const(1).call(FN_LEX_PRESCAN_BLOCK).drop()
    f.end()
    f.i32_const(ST_BRK_COUNT).i32_const(0).i32_store()
    f.i32_const(-1).local_set(LPC)   # fallthrough jump patch pos (-1 if none)
    f.i32_const(-1).local_set(PSYM)  # default: body PC (-1 if none)
    f.block().loop()
    peek_tk()
    f.local_get(TK).i32_const(TK_RBRACE).i32_eq().br_if(1)
    f.local_get(TK).i32_const(TK_CASE).i32_eq().if_()
    advance()
    emit_u8_const(OP_DUP)
    f.i32_const(0).call(FN_PARSE_EXPR).if_().i32_const(-2).ret().end()
    peek_tk()
    f.local_get(TK).i32_const(TK_COLON).i32_ne().if_().i32_const(-2).ret().end()
    advance()
    emit_u8_const(OP_SEQ)
    emit_u8_const(OP_JMP_FALSE_POP)
    emit_u16_placeholder(P1)
    # Patch previous clause's fallthrough jump right into this case's body
    f.local_get(LPC).i32_const(0).i32_ge_s().if_()
    patch_u16(LPC)
    f.end()
    f.block().loop()
    peek_tk()
    f.local_get(TK).i32_const(TK_CASE).i32_eq()
    f.local_get(TK).i32_const(TK_DEFAULT).i32_eq().i32_or()
    f.local_get(TK).i32_const(TK_RBRACE).i32_eq().i32_or().br_if(1)
    f.call(FN_PARSE_STMT).if_().i32_const(-2).ret().end()
    f.br(0)
    f.end().end()
    emit_u8_const(OP_JMP)
    emit_u16_placeholder(LPC)
    patch_u16(P1)
    f.br(1)
    f.end()
    f.local_get(TK).i32_const(TK_DEFAULT).i32_eq().if_()
    advance()
    peek_tk()
    f.local_get(TK).i32_const(TK_COLON).i32_ne().if_().i32_const(-2).ret().end()
    advance()
    # Reject duplicate default: clauses
    f.local_get(PSYM).i32_const(0).i32_ge_s().if_().i32_const(-2).ret().end()
    # Skip default: body during the case-test chain
    emit_u8_const(OP_JMP)
    emit_u16_placeholder(P1)
    # Record default: body entry PC
    f.i32_const(ST_BC_LEN).i32_load().local_set(PSYM)
    # Patch previous clause's fallthrough jump right into default:'s body
    f.local_get(LPC).i32_const(0).i32_ge_s().if_()
    patch_u16(LPC)
    f.end()
    f.block().loop()
    peek_tk()
    f.local_get(TK).i32_const(TK_CASE).i32_eq()
    f.local_get(TK).i32_const(TK_DEFAULT).i32_eq().i32_or()
    f.local_get(TK).i32_const(TK_RBRACE).i32_eq().i32_or().br_if(1)
    f.call(FN_PARSE_STMT).if_().i32_const(-2).ret().end()
    f.br(0)
    f.end().end()
    emit_u8_const(OP_JMP)
    emit_u16_placeholder(LPC)
    patch_u16(P1)
    f.br(1)
    f.end()
    f.i32_const(-2).ret()
    f.end().end()
    advance()  # consume '}'
    f.i32_const(ST_IN_FN).i32_load().i32_eqz().if_()
    f.call(FN_LEX_POP_SCOPE).drop()
    f.end()
    # End of case-test chain: if default: was seen, jump to its body
    f.local_get(PSYM).i32_const(0).i32_ge_s().if_()
    emit_u8_const(OP_JMP)
    emit_u16_local(PSYM)
    f.end()
    # Patch last clause's fallthrough jump to end of switch (after default jump)
    f.local_get(LPC).i32_const(0).i32_ge_s().if_()
    patch_u16(LPC)
    f.end()
    # Patch all break jumps to here, then pop switch discriminant
    f.i32_const(0).local_set(ARGC)
    f.block().loop()
    f.local_get(ARGC).i32_const(ST_BRK_COUNT).i32_load().i32_ge_s().br_if(1)
    f.i32_const(BRK_PATCH_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().local_set(P2)
    patch_u16(P2)
    f.local_get(ARGC).i32_const(1).i32_add().local_set(ARGC)
    f.br(0)
    f.end().end()
    f.i32_const(ST_BRK_COUNT).i32_const(0).i32_store()
    emit_u8_const(OP_POP)
    f.i32_const(0).ret()
    f.end()
