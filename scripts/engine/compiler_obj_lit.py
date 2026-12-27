"""Object Literal Getters & Setters: `{ get prop() { ... }, set prop(v) { ... } }`.

Standalone compiler + VM helper module. Does not modify existing engine files.

Wiring instructions:
1. scripts/engine/layout.py:
   Add opcode after OP_NEW_PROXY = 172:
     OP_INIT_ACC = 173  # + u8 sym_id + u8 is_setter (0=get, 1=set); pops fn, keeps obj on stack

2. scripts/engine/compiler_expr.py:
   Import:
     from .expr_obj_lit_ext import emit_parse_obj_accessor
   Inside `build_parse_expr()` in the `TK_LBRACE` object literal branch, right after
   reading `SYM` and calling `advance(); peek_tk()`:
     C = dict(MINP=MINP, TK=TK, CUR=CUR, PREC=PREC, OP=OP, P1=P1, P2=P2, BC=BC, CIDX=CIDX, SYM=SYM)
     emit_parse_obj_accessor(f, C, emit_u8, emit_u8_const, emit_u16_placeholder, patch_u16, peek_tk, advance)
     f.local_get(PREC).i32_eqz().if_()
     # ... existing TK_COLON / shorthand + OP_INIT_PROP code ...
     f.end()

3. scripts/engine/vm.py:
   Import:
     from .expr_obj_lit_ext import emit_vm_init_acc
   Bump `NUM_OPS = 174` (opcodes 0..173) and add opcode 173 after `OP_NEW_PROXY` (172):
     # 173: OP_INIT_ACC <u8 sym_id> <u8 is_setter>
     f.end()
     emit_vm_init_acc(f, L, read_u8, pop_a)
     br_dispatch(173)
"""

from .wasm_emit import WasmFunc, I32
from .layout import *

# Standalone fallbacks so this module imports cleanly before layout.py is patched.
OP_INIT_ACC = globals().get("OP_INIT_ACC", 173)
TAG_ACCESSOR = globals().get("TAG_ACCESSOR", 13)
ACC_GET_BASE = globals().get("ACC_GET_BASE", 0x2F600)
ACC_SET_BASE = globals().get("ACC_SET_BASE", 0x2F680)
FN_STDLIB_ACC_NEW = globals().get("FN_STDLIB_ACC_NEW", 130)


def emit_parse_obj_accessor(
    f: WasmFunc,
    C: dict,
    emit_u8,
    emit_u8_const,
    emit_u16_placeholder,
    patch_u16,
    peek_tk,
    advance,
):
    """Parse `{ get prop() { ... } }` or `{ set prop(v) { ... } }` inside an object literal.

    Expects on entry:
      - `SYM` holds the sym_id of the identifier just consumed.
      - `TK` / `CUR` hold the peeked next token.

    Sets `PREC = 0` if this is NOT an accessor (e.g. `{ get: 1 }`, `{ get }`, `{ x: 1 }`).
    If it IS an accessor (`SYM` is `"get"` or `"set"` and `TK == TK_IDENT`):
      - Compiles the getter/setter body as an anonymous function (supporting closures
        via `OUTER_LOC_SYM` / `OP_MAKE_CLOS`, matching `TK_FUNCTION` in `compiler_expr.py`).
      - Emits `OP_INIT_ACC <u8 prop_sym> <u8 is_setter>` (0=getter, 1=setter).
      - Leaves `PREC != 0` so the caller skips normal `OP_INIT_PROP` handling.
    """
    TK, CUR, PREC = C["TK"], C["CUR"], C["PREC"]
    OP, P1, P2, BC, CIDX, SYM = C["OP"], C["P1"], C["P2"], C["BC"], C["CIDX"], C["SYM"]

    # PREC = 0 (not an accessor), 1 (getter), 2 (setter)
    f.i32_const(0).local_set(PREC)

    # Check: next token is TK_IDENT and SYM has length 3 ending in "et"
    f.local_get(TK).i32_const(TK_IDENT).i32_eq()
    f.i32_const(SYM_LEN_BASE).local_get(SYM).i32_const(2).i32_shl().i32_add().i32_load().i32_const(3).i32_eq().i32_and().if_()
    f.i32_const(SYM_OFF_BASE).local_get(SYM).i32_const(2).i32_shl().i32_add().i32_load().local_set(BC)
    f.local_get(BC).i32_const(1).i32_add().i32_load8_u().i32_const(101).i32_eq()   # 'e'
    f.local_get(BC).i32_const(2).i32_add().i32_load8_u().i32_const(116).i32_eq().i32_and().if_()  # 't'
    f.local_get(BC).i32_load8_u().i32_const(103).i32_eq().if_()  # 'g' -> get
    f.i32_const(1).local_set(PREC)
    f.else_()
    f.local_get(BC).i32_load8_u().i32_const(115).i32_eq().if_()  # 's' -> set
    f.i32_const(2).local_set(PREC)
    f.end()
    f.end()
    f.end()
    f.end()

    # If PREC != 0, compile the accessor function and emit OP_INIT_ACC
    f.local_get(PREC).if_()
    # Property name sym_id is at CUR; pack (prop_sym << 2) | kind into PREC (guaranteed != 0)
    f.i32_const(TOK_AUX_BASE).local_get(CUR).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(2).i32_shl().local_get(PREC).i32_or().local_set(PREC)
    advance()  # consume property name

    peek_tk()
    f.local_get(TK).i32_const(TK_LPAREN).i32_ne().if_().i32_const(-2).ret().end()
    advance()  # consume '('

    # Save outer scope into OUTER_LOC_SYM if nested inside a function (P2 = outer_in_fn)
    f.i32_const(ST_IN_FN).i32_load().local_tee(P2).if_()
    f.i32_const(ST_LOC_COUNT).i32_load().local_set(BC)
    f.i32_const(ST_OUTER_LOC).local_get(BC).i32_store()
    f.i32_const(0).local_set(OP)
    f.block().loop()
    f.local_get(OP).local_get(BC).i32_ge_s().br_if(1)
    f.i32_const(OUTER_LOC_SYM).local_get(OP).i32_add()
    f.i32_const(LOC_SYM_BASE).local_get(OP).i32_add().i32_load8_u().i32_store8()
    f.local_get(OP).i32_const(1).i32_add().local_set(OP)
    f.br(0)
    f.end().end()
    f.end()

    # Allocate new function slot CIDX
    f.i32_const(ST_FN_COUNT).i32_load().local_tee(CIDX)
    f.i32_const(1).i32_add()
    f.i32_const(ST_FN_COUNT).local_get(CIDX).i32_const(1).i32_add().i32_store()
    f.drop()
    f.i32_const(0).local_set(OP)  # argc
    f.i32_const(ST_IN_FN).i32_const(1).i32_store()

    # Parse parameter list: () for getter, (v) for setter
    peek_tk()
    f.local_get(TK).i32_const(TK_RPAREN).i32_ne().if_()
    f.block().loop()
    peek_tk()
    f.local_get(TK).i32_const(TK_IDENT).i32_ne().if_().i32_const(-2).ret().end()
    f.i32_const(TOK_AUX_BASE).local_get(CUR).i32_const(2).i32_shl().i32_add().i32_load().local_set(SYM)
    advance()
    f.i32_const(LOC_SYM_BASE).local_get(OP).i32_add().local_get(SYM).i32_store8()
    f.local_get(OP).i32_const(1).i32_add().local_set(OP)
    peek_tk()
    f.local_get(TK).i32_const(TK_COMMA).i32_ne().br_if(1)
    advance()
    f.br(0)
    f.end().end()
    f.end()

    f.i32_const(ST_LOC_COUNT).local_get(OP).i32_store()
    peek_tk()
    f.local_get(TK).i32_const(TK_RPAREN).i32_ne().if_().i32_const(-2).ret().end()
    advance()  # consume ')'

    # Jump over function body, record entry PC, compile `{ ... }` body
    emit_u8_const(OP_JMP)
    emit_u16_placeholder(P1)
    f.local_get(CIDX).i32_const(ST_BC_LEN).i32_load().call(FN_LEAF_SET_FN_PC).drop()
    f.call(FN_PARSE_STMT).if_().i32_const(-2).ret().end()
    f.i32_const(FN_ARGC_BASE).local_get(CIDX).i32_add().i32_const(ST_LOC_COUNT).i32_load().i32_store8()
    emit_u8_const(OP_PUSH_UNDEF)
    emit_u8_const(OP_RET)
    patch_u16(P1)

    # Restore outer scope if nested, and emit OP_MAKE_CLOS or OP_PUSH_FN
    f.local_get(P2).if_()
    f.i32_const(ST_OUTER_LOC).i32_load().local_set(BC)
    f.i32_const(ST_LOC_COUNT).local_get(BC).i32_store()
    f.i32_const(0).local_set(OP)
    f.block().loop()
    f.local_get(OP).local_get(BC).i32_ge_s().br_if(1)
    f.i32_const(LOC_SYM_BASE).local_get(OP).i32_add()
    f.i32_const(OUTER_LOC_SYM).local_get(OP).i32_add().i32_load8_u().i32_store8()
    f.local_get(OP).i32_const(1).i32_add().local_set(OP)
    f.br(0)
    f.end().end()
    f.i32_const(ST_OUTER_LOC).i32_const(0).i32_store()
    emit_u8_const(OP_MAKE_CLOS)
    emit_u8(lambda: f.local_get(CIDX))
    emit_u8(lambda: f.local_get(BC))
    f.else_()
    f.i32_const(ST_IN_FN).i32_const(0).i32_store()
    emit_u8_const(OP_PUSH_FN)
    emit_u8(lambda: f.local_get(CIDX))
    f.end()

    # Attach accessor to object literal on stack: OP_INIT_ACC <prop_sym> <is_setter>
    emit_u8_const(OP_INIT_ACC)
    emit_u8(lambda: f.local_get(PREC).i32_const(2).i32_shr_u())
    emit_u8(lambda: f.local_get(PREC).i32_const(3).i32_and().i32_const(1).i32_sub())
    f.end()


def emit_vm_init_acc(f: WasmFunc, L: dict, read_u8, pop_a):
    """VM handler for OP_INIT_ACC <u8 sym_id> <u8 is_setter>.

    Stack: [..., obj (TAG_OBJ), fn (TAG_FN)] -> [..., obj (TAG_OBJ)]
    If `obj` already has a `TAG_ACCESSOR` property for `sym_id`, merges the new
    getter or setter into that accessor slot. Otherwise allocates a new accessor
    via `FN_STDLIB_ACC_NEW` and stores it on `obj`.
    """
    PC, SP = L["PC"], L["SP"]
    TA, VA, TB = L["TA"], L["VA"], L["TB"]
    ARGC, IDX, RESI, PSYM, K = L["ARGC"], L["IDX"], L["RESI"], L["PSYM"], L["K"]

    # Read operands: IDX = sym_id, TB = is_setter (0=get, 1=set)
    read_u8()
    f.i32_const(BC_BASE).local_get(PC).i32_add().i32_load8_u().local_set(TB)
    f.local_get(PC).i32_const(1).i32_add().local_set(PC)

    # Pop fn (TAG_FN) -> TA = fn_id (i32)
    pop_a()
    f.local_get(VA).i32_trunc_f64_s().local_set(TA)

    # Peek obj at SP - 1 -> ARGC = obj_id
    f.i32_const(VAL_STACK_BASE).local_get(SP).i32_const(1).i32_sub().i32_const(3).i32_shl().i32_add()
    f.f64_load().i32_trunc_f64_s().local_set(ARGC)

    # RESI = obj.len, PSYM = obj_id << 4, K = 0
    f.i32_const(OBJ_LEN_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().local_set(RESI)
    f.local_get(ARGC).i32_const(4).i32_shl().local_set(PSYM)
    f.i32_const(0).local_set(K)

    def _alloc_acc():
        """Emit call to FN_STDLIB_ACC_NEW(get_fn, set_fn) -> i32 acc_id on WASM stack."""
        f.local_get(TB).if_(I32)
        f.i32_const(-1).local_get(TA).call(FN_STDLIB_ACC_NEW)
        f.else_()
        f.local_get(TA).i32_const(-1).call(FN_STDLIB_ACC_NEW)
        f.end()

    f.block()  # $done
    f.block()  # $not_found
    f.loop()
    f.local_get(K).local_get(RESI).i32_ge_s().br_if(1)
    f.i32_const(OBJ_PKEY_BASE).local_get(PSYM).local_get(K).i32_add().i32_add().i32_load8_u()
    f.local_get(IDX).i32_eq().if_()
    # Existing property found at slot PSYM + K
    f.i32_const(OBJ_PTAG_BASE).local_get(PSYM).local_get(K).i32_add().i32_add().i32_load8_u()
    f.i32_const(TAG_ACCESSOR).i32_eq().if_()
    # Merge into existing accessor slot: K = acc_id
    f.i32_const(OBJ_PVAL_BASE).local_get(PSYM).local_get(K).i32_add().i32_const(3).i32_shl().i32_add()
    f.f64_load().i32_trunc_f64_s().local_set(K)
    f.local_get(TB).if_()
    f.i32_const(ACC_SET_BASE).local_get(K).i32_const(2).i32_shl().i32_add().local_get(TA).i32_store()
    f.else_()
    f.i32_const(ACC_GET_BASE).local_get(K).i32_const(2).i32_shl().i32_add().local_get(TA).i32_store()
    f.end()
    f.else_()
    # Overwrite non-accessor property with a new TAG_ACCESSOR
    f.i32_const(OBJ_PTAG_BASE).local_get(PSYM).local_get(K).i32_add().i32_add().i32_const(TAG_ACCESSOR).i32_store8()
    f.i32_const(OBJ_PVAL_BASE).local_get(PSYM).local_get(K).i32_add().i32_const(3).i32_shl().i32_add()
    _alloc_acc()
    f.f64_convert_i32_s().f64_store()
    f.end()
    f.br(3)  # -> $done
    f.end()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()  # end loop, end $not_found

    # Append new TAG_ACCESSOR property at slot RESI
    _alloc_acc()
    f.local_set(K)
    f.i32_const(OBJ_PKEY_BASE).local_get(PSYM).local_get(RESI).i32_add().i32_add().local_get(IDX).i32_store8()
    f.i32_const(OBJ_PTAG_BASE).local_get(PSYM).local_get(RESI).i32_add().i32_add().i32_const(TAG_ACCESSOR).i32_store8()
    f.i32_const(OBJ_PVAL_BASE).local_get(PSYM).local_get(RESI).i32_add().i32_const(3).i32_shl().i32_add()
    f.local_get(K).f64_convert_i32_s().f64_store()
    f.i32_const(OBJ_LEN_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add()
    f.local_get(RESI).i32_const(1).i32_add().i32_store()
    f.end()  # end $done

# --- merged from expr_obj_computed.py ---
# Standalone fallback so this module imports cleanly before layout.py is patched.
OP_INIT_PROP_DYN = globals().get("OP_INIT_PROP_DYN", 175)


def emit_parse_obj_computed(
    f: WasmFunc,
    C: dict,
    emit_u8_const,
    peek_tk,
    advance,
):
    """Parse `{ [keyExpr]: valExpr }` inside an object literal.

    Expects on entry:
      - `TK == TK_LBRACKET` (the `[` token has not yet been consumed).
      - The object literal being constructed is on top of the VM stack.

    Consumes `[`, compiles `keyExpr`, consumes `]`, consumes `:`, compiles `valExpr`,
    and emits `OP_INIT_PROP_DYN`.
    """
    TK = C["TK"]

    advance()  # consume '['
    f.i32_const(1).call(FN_PARSE_EXPR).if_().i32_const(-2).ret().end()
    peek_tk()
    f.local_get(TK).i32_const(TK_RBRACKET).i32_ne().if_().i32_const(-2).ret().end()
    advance()  # consume ']'
    peek_tk()
    f.local_get(TK).i32_const(TK_COLON).i32_ne().if_().i32_const(-2).ret().end()
    advance()  # consume ':'
    f.i32_const(1).call(FN_PARSE_EXPR).if_().i32_const(-2).ret().end()
    emit_u8_const(OP_INIT_PROP_DYN)


def emit_parse_obj_method(
    f: WasmFunc,
    C: dict,
    emit_u8,
    emit_u8_const,
    emit_u16_placeholder,
    patch_u16,
    peek_tk,
    advance,
):
    """Parse `{ foo(a, b) { ... } }` method shorthand inside an object literal.

    Expects on entry:
      - `SYM` holds the sym_id of the method name just consumed.
      - `TK == TK_LPAREN` (the `(` token has not yet been consumed).
      - `PREC` is free (0 after `emit_parse_obj_accessor`).

    Compiles the method as an anonymous function (supporting closures via
    `OUTER_LOC_SYM` / `OP_MAKE_CLOS`, matching `expr_obj_lit_ext.py`), then
    emits `OP_INIT_PROP <method_sym_id>`.
    """
    TK, CUR, PREC = C["TK"], C["CUR"], C["PREC"]
    OP, P1, P2, BC, CIDX, SYM = C["OP"], C["P1"], C["P2"], C["BC"], C["CIDX"], C["SYM"]

    # Preserve method name sym_id in PREC before parameter parsing overwrites SYM
    f.local_get(SYM).local_set(PREC)
    advance()  # consume '('

    # Save outer scope into OUTER_LOC_SYM if nested inside a function (P2 = outer_in_fn)
    f.i32_const(ST_IN_FN).i32_load().local_tee(P2).if_()
    f.i32_const(ST_LOC_COUNT).i32_load().local_set(BC)
    f.i32_const(ST_OUTER_LOC).local_get(BC).i32_store()
    f.i32_const(0).local_set(OP)
    f.block().loop()
    f.local_get(OP).local_get(BC).i32_ge_s().br_if(1)
    f.i32_const(OUTER_LOC_SYM).local_get(OP).i32_add()
    f.i32_const(LOC_SYM_BASE).local_get(OP).i32_add().i32_load8_u().i32_store8()
    f.local_get(OP).i32_const(1).i32_add().local_set(OP)
    f.br(0)
    f.end().end()
    f.end()

    # Allocate new function slot CIDX
    f.i32_const(ST_FN_COUNT).i32_load().local_tee(CIDX)
    f.i32_const(1).i32_add()
    f.i32_const(ST_FN_COUNT).local_get(CIDX).i32_const(1).i32_add().i32_store()
    f.drop()
    f.i32_const(0).local_set(OP)  # argc
    f.i32_const(ST_IN_FN).i32_const(1).i32_store()

    # Parse parameter list: (a, b, ...)
    peek_tk()
    f.local_get(TK).i32_const(TK_RPAREN).i32_ne().if_()
    f.block().loop()
    peek_tk()
    f.local_get(TK).i32_const(TK_IDENT).i32_ne().if_().i32_const(-2).ret().end()
    f.i32_const(TOK_AUX_BASE).local_get(CUR).i32_const(2).i32_shl().i32_add().i32_load().local_set(SYM)
    advance()
    f.i32_const(LOC_SYM_BASE).local_get(OP).i32_add().local_get(SYM).i32_store8()
    f.local_get(OP).i32_const(1).i32_add().local_set(OP)
    peek_tk()
    f.local_get(TK).i32_const(TK_COMMA).i32_ne().br_if(1)
    advance()
    f.br(0)
    f.end().end()
    f.end()

    f.i32_const(ST_LOC_COUNT).local_get(OP).i32_store()
    peek_tk()
    f.local_get(TK).i32_const(TK_RPAREN).i32_ne().if_().i32_const(-2).ret().end()
    advance()  # consume ')'

    # Jump over function body, record entry PC, compile `{ ... }` body
    emit_u8_const(OP_JMP)
    emit_u16_placeholder(P1)
    f.local_get(CIDX).i32_const(ST_BC_LEN).i32_load().call(FN_LEAF_SET_FN_PC).drop()
    f.call(FN_PARSE_STMT).if_().i32_const(-2).ret().end()
    f.i32_const(FN_ARGC_BASE).local_get(CIDX).i32_add().i32_const(ST_LOC_COUNT).i32_load().i32_store8()
    emit_u8_const(OP_PUSH_UNDEF)
    emit_u8_const(OP_RET)
    patch_u16(P1)

    # Restore outer scope if nested, and emit OP_MAKE_CLOS or OP_PUSH_FN
    f.local_get(P2).if_()
    f.i32_const(ST_OUTER_LOC).i32_load().local_set(BC)
    f.i32_const(ST_LOC_COUNT).local_get(BC).i32_store()
    f.i32_const(0).local_set(OP)
    f.block().loop()
    f.local_get(OP).local_get(BC).i32_ge_s().br_if(1)
    f.i32_const(LOC_SYM_BASE).local_get(OP).i32_add()
    f.i32_const(OUTER_LOC_SYM).local_get(OP).i32_add().i32_load8_u().i32_store8()
    f.local_get(OP).i32_const(1).i32_add().local_set(OP)
    f.br(0)
    f.end().end()
    f.i32_const(ST_OUTER_LOC).i32_const(0).i32_store()
    emit_u8_const(OP_MAKE_CLOS)
    emit_u8(lambda: f.local_get(CIDX))
    emit_u8(lambda: f.local_get(BC))
    f.else_()
    f.i32_const(ST_IN_FN).i32_const(0).i32_store()
    emit_u8_const(OP_PUSH_FN)
    emit_u8(lambda: f.local_get(CIDX))
    f.end()

    # Attach method to object literal on stack: OP_INIT_PROP <method_sym_id>
    emit_u8_const(OP_INIT_PROP)
    emit_u8(lambda: f.local_get(PREC))


def emit_vm_init_prop_dyn(f: WasmFunc, L: dict, pop_a):
    """VM handler for OP_INIT_PROP_DYN.

    Stack: [..., obj (TAG_OBJ), key_str (TAG_STR), val] -> [..., obj (TAG_OBJ)]
    Pops `val` and `key_str`, interns `key_str` via `FN_INTERN_IDENT`, sets the
    property on `obj` (overwriting if present, otherwise appending), and leaves
    `obj` on top of the stack.
    """
    SP = L["SP"]
    TA, VA, TB = L["TA"], L["VA"], L["TB"]
    ARGC, IDX, RESI, PSYM, K = L["ARGC"], L["IDX"], L["RESI"], L["PSYM"], L["K"]

    # Pop val -> (TA, VA)
    pop_a()

    # Pop key_str (or TAG_SYM) -> IDX = str_id
    f.local_get(SP).i32_const(1).i32_sub().local_tee(SP)
    f.i32_const(TAG_STACK_BASE).i32_add().i32_load8_u().local_set(TB)
    f.i32_const(VAL_STACK_BASE).local_get(SP).i32_const(3).i32_shl().i32_add()
    f.f64_load().i32_trunc_f64_s().local_set(IDX)
    f.local_get(TB).i32_const(TAG_SYM).i32_eq().if_()
    f.local_get(IDX).call(FN_STDLIB_SYM_KEY_FOR).local_tee(K)
    f.i32_const(0).i32_ge_s().if_()
    f.local_get(K).local_set(IDX)
    f.end().end()

    # Intern key_str -> IDX = sym_id
    f.i32_const(STR_OFF_BASE).local_get(IDX).i32_const(2).i32_shl().i32_add().i32_load().i32_const(STR_DATA_BASE).i32_add()
    f.i32_const(STR_LEN_BASE).local_get(IDX).i32_const(2).i32_shl().i32_add().i32_load()
    f.call(FN_INTERN_IDENT).local_set(IDX)

    # Peek obj at SP - 1 -> ARGC = obj_id
    f.local_get(SP).i32_const(1).i32_sub().local_set(RESI)
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(ARGC)

    # Set obj[IDX] = (TA, VA) (same pattern as OP_INIT_PROP)
    f.i32_const(OBJ_LEN_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().i32_load().local_set(TB)
    f.local_get(ARGC).i32_const(4).i32_shl().local_set(PSYM)
    f.i32_const(0).local_set(K)
    f.block()  # $done
    f.block()  # $not_found
    f.loop()
    f.local_get(K).local_get(TB).i32_ge_s().br_if(1)
    f.i32_const(OBJ_PKEY_BASE).local_get(PSYM).local_get(K).i32_add().i32_add().i32_load8_u()
    f.local_get(IDX).i32_eq().if_()
    f.i32_const(OBJ_PTAG_BASE).local_get(PSYM).local_get(K).i32_add().i32_add().local_get(TA).i32_store8()
    f.i32_const(OBJ_PVAL_BASE).local_get(PSYM).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().local_get(VA).f64_store()
    f.br(3)  # -> $done
    f.end()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()  # end loop, end $not_found

    # Append new property at slot TB
    f.i32_const(OBJ_PKEY_BASE).local_get(PSYM).local_get(TB).i32_add().i32_add().local_get(IDX).i32_store8()
    f.i32_const(OBJ_PTAG_BASE).local_get(PSYM).local_get(TB).i32_add().i32_add().local_get(TA).i32_store8()
    f.i32_const(OBJ_PVAL_BASE).local_get(PSYM).local_get(TB).i32_add().i32_const(3).i32_shl().i32_add().local_get(VA).f64_store()
    f.i32_const(OBJ_LEN_BASE).local_get(ARGC).i32_const(2).i32_shl().i32_add().local_get(TB).i32_const(1).i32_add().i32_store()
    f.end()  # end $done
