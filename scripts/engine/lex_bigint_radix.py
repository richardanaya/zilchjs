from .wasm_emit import WasmFunc
from .layout import TOK_NUM_BASE, TK_NUM, TK_BIGINT


def emit_lex_num_or_bigint(
    f: WasmFunc,
    emit_tok,
    I: int,
    END: int,
    TOKN: int,
    VAL: int,
    br_depth: int,
):
    """Store parsed numeric value VAL and emit TK_BIGINT if followed by 'n' (110),
    else emit TK_NUM, then branch to the main lexer loop at `br_depth`.

    Usage in lexer.py:
      - In 0x/0X, 0b/0B, 0o/0O radix branches: br_depth=3
      - In decimal branch: br_depth=1
    """
    f.i32_const(TOK_NUM_BASE).local_get(TOKN).i32_const(3).i32_shl().i32_add().local_get(VAL).f64_store()
    # Optional 'n' (110) suffix -> TK_BIGINT
    f.local_get(I).local_get(END).i32_lt_s().if_()
    f.local_get(I).i32_load8_u().i32_const(110).i32_eq().if_()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    emit_tok(TK_BIGINT)
    f.br(br_depth + 2)
    f.end().end()
    emit_tok(TK_NUM)
    f.br(br_depth)
