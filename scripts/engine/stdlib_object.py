from .wasm_emit import WasmFunc, I32, F64
from .layout import *

# --- from stdlib_obj_meta.py ---
def build_stdlib_obj_from_entries() -> WasmFunc:
    """stdlib_obj_from_entries(arr_id: i32) -> i32: builds a new JS object from [[key, val], ...] entries."""
    # params: 0=arr_id
    # locals: 1=obj, 2=alen, 3=aoff, 4=i, 5=pid, 6=poff, 7=ksid, 8=sym, 9=vtag, 10=dlen, 11=j, 12=found; f64: 13=vval
    f = WasmFunc([I32], [I32], [(12, I32), (1, F64)])
    ARR, OBJ, ALEN, AOFF, I, PID, POFF, KSID, SYM, VTAG, DLEN, J, FOUND, VVAL = range(14)

    f.i32_const(-1).call(FN_LEAF_ALLOC_OBJ).local_set(OBJ)
    f.i32_const(ARR_LEN_BASE).local_get(ARR).i32_const(2).i32_shl().i32_add().i32_load().local_set(ALEN)
    f.i32_const(ARR_OFF_BASE).local_get(ARR).i32_const(2).i32_shl().i32_add().i32_load().local_set(AOFF)
    f.i32_const(0).local_set(DLEN)
    f.i32_const(0).local_set(I)

    f.block().loop()
    f.local_get(I).local_get(ALEN).i32_ge_s().br_if(1)

    f.i32_const(ARR_ETAG_BASE).local_get(AOFF).local_get(I).i32_add().i32_add().i32_load8_u()
    f.i32_const(TAG_ARR).i32_eq().if_()

    f.i32_const(ARR_EVAL_BASE).local_get(AOFF).local_get(I).i32_add().i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(PID)
    f.i32_const(ARR_OFF_BASE).local_get(PID).i32_const(2).i32_shl().i32_add().i32_load().local_set(POFF)
    f.i32_const(ARR_EVAL_BASE).local_get(POFF).i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(KSID)
    f.i32_const(ARR_ETAG_BASE).local_get(POFF).i32_const(1).i32_add().i32_add().i32_load8_u().local_set(VTAG)
    f.i32_const(ARR_EVAL_BASE).local_get(POFF).i32_const(1).i32_add().i32_const(3).i32_shl().i32_add().f64_load().local_set(VVAL)

    f.i32_const(STR_DATA_BASE)
    f.i32_const(STR_OFF_BASE).local_get(KSID).i32_const(2).i32_shl().i32_add().i32_load().i32_add()
    f.i32_const(STR_LEN_BASE).local_get(KSID).i32_const(2).i32_shl().i32_add().i32_load()
    f.call(FN_INTERN_IDENT).local_set(SYM)

    f.i32_const(-1).local_set(FOUND)
    f.i32_const(0).local_set(J)
    f.block().loop()
    f.local_get(J).local_get(DLEN).i32_ge_s().br_if(1)
    f.i32_const(OBJ_PKEY_BASE).local_get(OBJ).i32_const(4).i32_shl().local_get(J).i32_add().i32_add().i32_load8_u()
    f.local_get(SYM).i32_eq().if_()
    f.local_get(J).local_set(FOUND)
    f.br(2)
    f.end()
    f.local_get(J).i32_const(1).i32_add().local_set(J)
    f.br(0)
    f.end().end()

    f.local_get(FOUND).i32_const(0).i32_lt_s().if_()
    f.local_get(DLEN).local_set(FOUND)
    f.i32_const(OBJ_PKEY_BASE).local_get(OBJ).i32_const(4).i32_shl().local_get(FOUND).i32_add().i32_add().local_get(SYM).i32_store8()
    f.local_get(DLEN).i32_const(1).i32_add().local_set(DLEN)
    f.end()

    f.i32_const(OBJ_PTAG_BASE).local_get(OBJ).i32_const(4).i32_shl().local_get(FOUND).i32_add().i32_add().local_get(VTAG).i32_store8()
    f.i32_const(OBJ_PVAL_BASE).local_get(OBJ).i32_const(4).i32_shl().local_get(FOUND).i32_add().i32_const(3).i32_shl().i32_add().local_get(VVAL).f64_store()

    f.end()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.i32_const(OBJ_LEN_BASE).local_get(OBJ).i32_const(2).i32_shl().i32_add().local_get(DLEN).i32_store()
    f.local_get(OBJ)
    return f


def build_stdlib_str_codepoint_at() -> WasmFunc:
    """stdlib_str_codepoint_at(str_id: i32, idx: i32) -> i32: returns byte at idx or -1 if out of bounds."""
    # params: 0=str_id, 1=idx
    f = WasmFunc([I32, I32], [I32], [])
    SID, IDX = range(2)

    f.local_get(IDX).i32_const(0).i32_lt_s()
    f.local_get(IDX)
    f.i32_const(STR_LEN_BASE).local_get(SID).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_ge_s()
    f.i32_or().if_()
    f.i32_const(-1).ret()
    f.end()

    f.i32_const(STR_DATA_BASE)
    f.i32_const(STR_OFF_BASE).local_get(SID).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_add().local_get(IDX).i32_add().i32_load8_u()
    return f


# --- from stdlib_proto.py ---
# ============================================================
# Object Prototype Get / Set (DOD OBJ_PROTO_BASE i32[64])
# ============================================================


def build_stdlib_obj_get_proto() -> WasmFunc:
    """Object.getPrototypeOf: (obj_id: i32) -> i32 (OBJ_PROTO_BASE[obj_id])."""
    f = WasmFunc([I32], [I32], [])
    f.i32_const(OBJ_PROTO_BASE).local_get(0).i32_const(2).i32_shl().i32_add().i32_load()
    return f


def build_stdlib_obj_set_proto() -> WasmFunc:
    """Object.setPrototypeOf: (obj_id: i32, proto_id: i32) -> i32 (returns obj_id)."""
    f = WasmFunc([I32, I32], [I32], [])
    f.i32_const(OBJ_PROTO_BASE).local_get(0).i32_const(2).i32_shl().i32_add()
    f.local_get(1).i32_store()
    f.local_get(0)
    return f


# --- from stdlib_freeze.py ---
FREEZE_MASK_ADDR = 0x2F914


def build_stdlib_obj_freeze() -> WasmFunc:
    """stdlib_obj_freeze(obj_id: i32) -> i32: mark obj_id (0..63) frozen in 64-bit bitmask at 0x05F4."""
    # params: 0=obj_id
    # locals: 1=word_addr
    f = WasmFunc([I32], [I32], [(1, I32)])
    OBJ_ID, WORD_ADDR = 0, 1

    # word_addr = 0x05F4 + ((obj_id >> 5) << 2)
    f.i32_const(FREEZE_MASK_ADDR)
    f.local_get(OBJ_ID).i32_const(5).i32_shr_u().i32_const(2).i32_shl()
    f.i32_add().local_tee(WORD_ADDR)

    # mem[word_addr] |= (1 << (obj_id & 31))
    f.local_get(WORD_ADDR).i32_load()
    f.i32_const(1).local_get(OBJ_ID).i32_const(31).i32_and().i32_shl()
    f.i32_or()
    f.i32_store()

    f.local_get(OBJ_ID)
    return f


def build_stdlib_obj_is_frozen() -> WasmFunc:
    """stdlib_obj_is_frozen(obj_id: i32) -> i32: return 1 if obj_id (0..63) is frozen, else 0."""
    # params: 0=obj_id
    f = WasmFunc([I32], [I32], [])
    OBJ_ID = 0

    # word = mem[0x05F4 + ((obj_id >> 5) << 2)]
    f.i32_const(FREEZE_MASK_ADDR)
    f.local_get(OBJ_ID).i32_const(5).i32_shr_u().i32_const(2).i32_shl()
    f.i32_add().i32_load()

    # (word & (1 << (obj_id & 31))) != 0
    f.i32_const(1).local_get(OBJ_ID).i32_const(31).i32_and().i32_shl()
    f.i32_and()
    f.i32_const(0).i32_ne()
    return f


# --- from stdlib_seal.py ---
SEAL_MASK_ADDR = 0x2F908


def build_stdlib_obj_seal() -> WasmFunc:
    """stdlib_obj_seal(obj_id: i32) -> i32: mark obj_id (0..63) sealed in 64-bit bitmask at 0x05E8."""
    # params: 0=obj_id
    # locals: 1=word_addr
    f = WasmFunc([I32], [I32], [(1, I32)])
    OBJ_ID, WORD_ADDR = 0, 1

    # word_addr = 0x05E8 + ((obj_id >> 5) << 2)
    f.i32_const(SEAL_MASK_ADDR)
    f.local_get(OBJ_ID).i32_const(5).i32_shr_u().i32_const(2).i32_shl()
    f.i32_add().local_tee(WORD_ADDR)

    # mem[word_addr] |= (1 << (obj_id & 31))
    f.local_get(WORD_ADDR).i32_load()
    f.i32_const(1).local_get(OBJ_ID).i32_const(31).i32_and().i32_shl()
    f.i32_or()
    f.i32_store()

    f.local_get(OBJ_ID)
    return f


def build_stdlib_obj_is_sealed() -> WasmFunc:
    """stdlib_obj_is_sealed(obj_id: i32) -> i32: return 1 if obj_id (0..63) is sealed or frozen, else 0."""
    # params: 0=obj_id
    # locals: 1=word_off
    f = WasmFunc([I32], [I32], [(1, I32)])
    OBJ_ID, WORD_OFF = 0, 1

    # word_off = (obj_id >> 5) << 2
    f.local_get(OBJ_ID).i32_const(5).i32_shr_u().i32_const(2).i32_shl()
    f.local_set(WORD_OFF)

    # combined = mem[0x05E8 + word_off] | mem[0x05F4 + word_off]
    f.i32_const(SEAL_MASK_ADDR).local_get(WORD_OFF).i32_add().i32_load()
    f.i32_const(FREEZE_MASK_ADDR).local_get(WORD_OFF).i32_add().i32_load()
    f.i32_or()

    # (combined & (1 << (obj_id & 31))) != 0
    f.i32_const(1).local_get(OBJ_ID).i32_const(31).i32_and().i32_shl()
    f.i32_and()
    f.i32_const(0).i32_ne()
    return f


# --- from stdlib_extensible.py ---
NON_EXT_MASK_ADDR = 0x2F900


def build_stdlib_obj_prevent_ext() -> WasmFunc:
    """stdlib_obj_prevent_ext(obj_id: i32) -> i32: mark obj_id (0..63) non-extensible in 64-bit bitmask at 0x05E0."""
    # params: 0=obj_id
    # locals: 1=word_addr
    f = WasmFunc([I32], [I32], [(1, I32)])
    OBJ_ID, WORD_ADDR = 0, 1

    # word_addr = 0x05E0 + ((obj_id >> 5) << 2)
    f.i32_const(NON_EXT_MASK_ADDR)
    f.local_get(OBJ_ID).i32_const(5).i32_shr_u().i32_const(2).i32_shl()
    f.i32_add().local_tee(WORD_ADDR)

    # mem[word_addr] |= (1 << (obj_id & 31))
    f.local_get(WORD_ADDR).i32_load()
    f.i32_const(1).local_get(OBJ_ID).i32_const(31).i32_and().i32_shl()
    f.i32_or()
    f.i32_store()

    f.local_get(OBJ_ID)
    return f


def build_stdlib_obj_is_ext() -> WasmFunc:
    """stdlib_obj_is_ext(obj_id: i32) -> i32: return 0 if obj_id (0..63) is non-extensible, sealed, or frozen, else 1."""
    # params: 0=obj_id
    # locals: 1=word_off
    f = WasmFunc([I32], [I32], [(1, I32)])
    OBJ_ID, WORD_OFF = 0, 1

    # word_off = (obj_id >> 5) << 2
    f.local_get(OBJ_ID).i32_const(5).i32_shr_u().i32_const(2).i32_shl()
    f.local_set(WORD_OFF)

    # combined = mem[0x05E0 + word_off] | mem[0x05E8 + word_off] | mem[0x05F4 + word_off]
    f.i32_const(NON_EXT_MASK_ADDR).local_get(WORD_OFF).i32_add().i32_load()
    f.i32_const(SEAL_MASK_ADDR).local_get(WORD_OFF).i32_add().i32_load()
    f.i32_or()
    f.i32_const(FREEZE_MASK_ADDR).local_get(WORD_OFF).i32_add().i32_load()
    f.i32_or()

    # (combined & (1 << (obj_id & 31))) == 0
    f.i32_const(1).local_get(OBJ_ID).i32_const(31).i32_and().i32_shl()
    f.i32_and()
    f.i32_eqz()
    return f


# --- from stdlib_reflect.py ---
# ============================================================
# Reflect.ownKeys & Reflect.has
# ============================================================


def build_stdlib_reflect_own_keys() -> WasmFunc:
    """Reflect.ownKeys: (obj_id: i32) -> i32 (array of own property key strings)."""
    f = WasmFunc([I32], [I32], [])
    f.local_get(0).i32_const(0).call(FN_STDLIB_OBJ_ITER)
    return f


def build_stdlib_reflect_has() -> WasmFunc:
    """Reflect.has: (obj_id: i32, key_str_id: i32) -> i32 (1 if property in obj/proto chain, else 0)."""
    f = WasmFunc([I32, I32], [I32], [])
    f.local_get(0)
    # ptr = STR_DATA_BASE + STR_OFF_BASE[key_str_id]
    f.i32_const(STR_DATA_BASE)
    f.i32_const(STR_OFF_BASE).local_get(1).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_add()
    # len = STR_LEN_BASE[key_str_id]
    f.i32_const(STR_LEN_BASE).local_get(1).i32_const(2).i32_shl().i32_add().i32_load()
    # sym_id = intern_ident(ptr, len)
    f.call(FN_INTERN_IDENT)
    # leaf_proto_lookup(obj_id, sym_id) >= 0
    f.call(FN_LEAF_PROTO_LOOKUP)
    f.i32_const(0).i32_ge_s()
    return f


# --- from stdlib_def_prop.py ---
def build_stdlib_obj_def_prop() -> WasmFunc:
    """stdlib_obj_def_prop(obj_id: i32, key_str_id: i32, desc_obj_id: i32) -> i32: Object.defineProperty (value, get, set)."""
    # params: 0=obj_id, 1=key_str_id, 2=desc_obj_id
    # locals: 3=sym, 4=dlen, 5=i, 6=k, 7=vtag, 8=found, 9=get_fn, 10=set_fn; f64: 11=vval
    f = WasmFunc([I32, I32, I32], [I32], [(8, I32), (1, F64)])
    OBJ, KSID, DESC, SYM, DLEN, I, K, VTAG, FOUND, GET_FN, SET_FN, VVAL = range(12)

    # Intern key_str_id -> sym
    f.i32_const(STR_DATA_BASE)
    f.i32_const(STR_OFF_BASE).local_get(KSID).i32_const(2).i32_shl().i32_add().i32_load().i32_add()
    f.i32_const(STR_LEN_BASE).local_get(KSID).i32_const(2).i32_shl().i32_add().i32_load()
    f.call(FN_INTERN_IDENT).local_set(SYM)

    # Default value: (TAG_UNDEF, 0.0), get_fn=-1, set_fn=-1
    f.i32_const(TAG_UNDEF).local_set(VTAG)
    f.f64_const(0.0).local_set(VVAL)
    f.i32_const(-1).local_set(GET_FN)
    f.i32_const(-1).local_set(SET_FN)

    # Scan desc_obj_id own properties for "value" (len=5,'v'=118), "get" (len=3,'g'=103), "set" (len=3,'s'=115)
    f.i32_const(OBJ_LEN_BASE).local_get(DESC).i32_const(2).i32_shl().i32_add().i32_load().local_set(DLEN)
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(DLEN).i32_ge_s().br_if(1)
    f.i32_const(OBJ_PKEY_BASE).local_get(DESC).i32_const(4).i32_shl().local_get(I).i32_add().i32_add().i32_load8_u().local_set(K)
    f.i32_const(SYM_LEN_BASE).local_get(K).i32_const(2).i32_shl().i32_add().i32_load().i32_const(5).i32_eq().if_()
    f.i32_const(SYM_OFF_BASE).local_get(K).i32_const(2).i32_shl().i32_add().i32_load().i32_load8_u().i32_const(118).i32_eq().if_()
    f.i32_const(OBJ_PTAG_BASE).local_get(DESC).i32_const(4).i32_shl().local_get(I).i32_add().i32_add().i32_load8_u().local_set(VTAG)
    f.i32_const(OBJ_PVAL_BASE).local_get(DESC).i32_const(4).i32_shl().local_get(I).i32_add().i32_const(3).i32_shl().i32_add().f64_load().local_set(VVAL)
    f.end()
    f.end()
    f.i32_const(SYM_LEN_BASE).local_get(K).i32_const(2).i32_shl().i32_add().i32_load().i32_const(3).i32_eq().if_()
    f.i32_const(SYM_OFF_BASE).local_get(K).i32_const(2).i32_shl().i32_add().i32_load().i32_load8_u().i32_const(103).i32_eq().if_()
    f.i32_const(OBJ_PTAG_BASE).local_get(DESC).i32_const(4).i32_shl().local_get(I).i32_add().i32_add().i32_load8_u().i32_const(TAG_FN).i32_eq().if_()
    f.i32_const(OBJ_PVAL_BASE).local_get(DESC).i32_const(4).i32_shl().local_get(I).i32_add().i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(GET_FN)
    f.end().end()
    f.i32_const(SYM_OFF_BASE).local_get(K).i32_const(2).i32_shl().i32_add().i32_load().i32_load8_u().i32_const(115).i32_eq().if_()
    f.i32_const(OBJ_PTAG_BASE).local_get(DESC).i32_const(4).i32_shl().local_get(I).i32_add().i32_add().i32_load8_u().i32_const(TAG_FN).i32_eq().if_()
    f.i32_const(OBJ_PVAL_BASE).local_get(DESC).i32_const(4).i32_shl().local_get(I).i32_add().i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(SET_FN)
    f.end().end()
    f.end()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    # If getter or setter was provided, allocate TAG_ACCESSOR
    f.local_get(GET_FN).i32_const(0).i32_ge_s().local_get(SET_FN).i32_const(0).i32_ge_s().i32_or().if_()
    f.local_get(GET_FN).local_get(SET_FN).call(FN_STDLIB_ACC_NEW).f64_convert_i32_s().local_set(VVAL)
    f.i32_const(TAG_ACCESSOR).local_set(VTAG)
    f.end()

    # Update or append (sym, vtag, vval) on obj_id
    f.i32_const(OBJ_LEN_BASE).local_get(OBJ).i32_const(2).i32_shl().i32_add().i32_load().local_set(DLEN)
    f.i32_const(-1).local_set(FOUND)
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(DLEN).i32_ge_s().br_if(1)
    f.i32_const(OBJ_PKEY_BASE).local_get(OBJ).i32_const(4).i32_shl().local_get(I).i32_add().i32_add().i32_load8_u()
    f.local_get(SYM).i32_eq().if_()
    f.local_get(I).local_set(FOUND)
    f.br(2)
    f.end()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.local_get(FOUND).i32_const(0).i32_lt_s().if_()
    f.local_get(DLEN).local_set(FOUND)
    f.i32_const(OBJ_PKEY_BASE).local_get(OBJ).i32_const(4).i32_shl().local_get(FOUND).i32_add().i32_add().local_get(SYM).i32_store8()
    f.i32_const(OBJ_LEN_BASE).local_get(OBJ).i32_const(2).i32_shl().i32_add().local_get(DLEN).i32_const(1).i32_add().i32_store()
    f.end()

    f.i32_const(OBJ_PTAG_BASE).local_get(OBJ).i32_const(4).i32_shl().local_get(FOUND).i32_add().i32_add().local_get(VTAG).i32_store8()
    f.i32_const(OBJ_PVAL_BASE).local_get(OBJ).i32_const(4).i32_shl().local_get(FOUND).i32_add().i32_const(3).i32_shl().i32_add().local_get(VVAL).f64_store()

    f.local_get(OBJ)
    return f


# --- from stdlib_get_desc.py ---
def build_stdlib_obj_get_desc() -> WasmFunc:
    """stdlib_obj_get_desc(obj_id: i32, key_str_id: i32) -> i32: Object.getOwnPropertyDescriptor."""
    # params: 0=obj_id, 1=key_str_id
    # locals: 2=sym, 3=olen, 4=i, 5=found, 6=vtag, 7=desc, 8=sym_val; f64: 9=vval
    f = WasmFunc([I32, I32], [I32], [(7, I32), (1, F64)])
    OBJ, KSID, SYM, OLEN, I, FOUND, VTAG, DESC, SYM_VAL, VVAL = range(10)

    # Intern key_str_id -> sym
    f.i32_const(STR_DATA_BASE)
    f.i32_const(STR_OFF_BASE).local_get(KSID).i32_const(2).i32_shl().i32_add().i32_load().i32_add()
    f.i32_const(STR_LEN_BASE).local_get(KSID).i32_const(2).i32_shl().i32_add().i32_load()
    f.call(FN_INTERN_IDENT).local_set(SYM)

    # Scan obj_id own properties for sym
    f.i32_const(OBJ_LEN_BASE).local_get(OBJ).i32_const(2).i32_shl().i32_add().i32_load().local_set(OLEN)
    f.i32_const(-1).local_set(FOUND)
    f.i32_const(0).local_set(I)
    f.block().loop()
    f.local_get(I).local_get(OLEN).i32_ge_s().br_if(1)
    f.i32_const(OBJ_PKEY_BASE).local_get(OBJ).i32_const(4).i32_shl().local_get(I).i32_add().i32_add().i32_load8_u()
    f.local_get(SYM).i32_eq().if_()
    f.local_get(I).local_set(FOUND)
    f.br(2)
    f.end()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    # If not found, return -1
    f.local_get(FOUND).i32_const(0).i32_lt_s().if_()
    f.i32_const(-1).ret()
    f.end()

    # Load (vtag, vval)
    f.i32_const(OBJ_PTAG_BASE).local_get(OBJ).i32_const(4).i32_shl().local_get(FOUND).i32_add().i32_add().i32_load8_u().local_set(VTAG)
    f.i32_const(OBJ_PVAL_BASE).local_get(OBJ).i32_const(4).i32_shl().local_get(FOUND).i32_add().i32_const(3).i32_shl().i32_add().f64_load().local_set(VVAL)

    # Allocate descriptor object desc = FN_LEAF_ALLOC_OBJ(-1)
    f.i32_const(-1).call(FN_LEAF_ALLOC_OBJ).local_set(DESC)

    # Write ASCII "value" into scratch 0x0500..0x0504 and intern it
    for idx, ch in enumerate(b"value"):
        f.i32_const(0x0500 + idx).i32_const(ch).i32_store8()
    f.i32_const(0x0500).i32_const(5).call(FN_INTERN_IDENT).local_set(SYM_VAL)

    # Set desc property 0 = (sym_val, vtag, vval) and OBJ_LEN_BASE[desc] = 1
    f.i32_const(OBJ_PKEY_BASE).local_get(DESC).i32_const(4).i32_shl().i32_add().local_get(SYM_VAL).i32_store8()
    f.i32_const(OBJ_PTAG_BASE).local_get(DESC).i32_const(4).i32_shl().i32_add().local_get(VTAG).i32_store8()
    f.i32_const(OBJ_PVAL_BASE).local_get(DESC).i32_const(7).i32_shl().i32_add().local_get(VVAL).f64_store()
    f.i32_const(OBJ_LEN_BASE).local_get(DESC).i32_const(2).i32_shl().i32_add().i32_const(1).i32_store()

    f.local_get(DESC)
    return f


# --- from stdlib_is_proto.py ---
def build_stdlib_is_proto_of() -> WasmFunc:
    """stdlib_is_proto_of(proto_id: i32, obj_id: i32) -> i32: walks OBJ_PROTO_BASE chain from obj_id (max 16 steps)."""
    # params: 0=proto_id, 1=obj_id
    # locals: 2=cur, 3=i
    f = WasmFunc([I32, I32], [I32], [(2, I32)])
    PROTO, OBJ, CUR, I = range(4)

    f.local_get(OBJ).i32_const(0).i32_lt_s().if_()
    f.i32_const(0).ret()
    f.end()

    f.i32_const(OBJ_PROTO_BASE).local_get(OBJ).i32_const(2).i32_shl().i32_add().i32_load().local_set(CUR)
    f.i32_const(0).local_set(I)

    f.block().loop()
    f.local_get(I).i32_const(16).i32_ge_s().br_if(1)
    f.local_get(CUR).i32_const(0).i32_lt_s().if_()
    f.i32_const(0).ret()
    f.end()
    f.local_get(CUR).local_get(PROTO).i32_eq().if_()
    f.i32_const(1).ret()
    f.end()
    f.i32_const(OBJ_PROTO_BASE).local_get(CUR).i32_const(2).i32_shl().i32_add().i32_load().local_set(CUR)
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.i32_const(0)
    return f

# --- merged from stdlib_obj_extra.py ---
def build_stdlib_obj_def_props() -> WasmFunc:
    """stdlib_obj_def_props(obj_id: i32, props_id: i32) -> i32: Object.defineProperties."""
    # params: 0=obj_id, 1=props_id
    # locals: 2=plen, 3=i, 4=sym, 5=dtag, 6=desc_id, 7=ksid
    f = WasmFunc([I32, I32], [I32], [(6, I32)])
    OBJ, PROPS, PLEN, I, SYM, DTAG, DESC, KSID = range(8)

    f.i32_const(OBJ_LEN_BASE).local_get(PROPS).i32_const(2).i32_shl().i32_add().i32_load().local_set(PLEN)
    f.i32_const(0).local_set(I)

    f.block().loop()
    f.local_get(I).local_get(PLEN).i32_ge_s().br_if(1)

    # Read own property (sym, dtag, dval) from props_id
    f.i32_const(OBJ_PKEY_BASE).local_get(PROPS).i32_const(4).i32_shl().local_get(I).i32_add().i32_add().i32_load8_u().local_set(SYM)
    f.i32_const(OBJ_PTAG_BASE).local_get(PROPS).i32_const(4).i32_shl().local_get(I).i32_add().i32_add().i32_load8_u().local_set(DTAG)

    f.local_get(DTAG).i32_const(TAG_OBJ).i32_eq().if_()
    f.i32_const(OBJ_PVAL_BASE).local_get(PROPS).i32_const(4).i32_shl().local_get(I).i32_add().i32_const(3).i32_shl().i32_add().f64_load().i32_trunc_f64_s().local_set(DESC)

    # Convert sym -> key_str_id via FN_STR_ALLOC(SYM_OFF_BASE[sym], SYM_LEN_BASE[sym])
    f.i32_const(SYM_OFF_BASE).local_get(SYM).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(SYM_LEN_BASE).local_get(SYM).i32_const(2).i32_shl().i32_add().i32_load()
    f.call(FN_STR_ALLOC).local_set(KSID)

    # Define property on obj_id using FN_STDLIB_DEF_PROP
    f.local_get(OBJ).local_get(KSID).local_get(DESC).call(FN_STDLIB_DEF_PROP).drop()
    f.end()

    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.local_get(OBJ)
    return f


def build_stdlib_obj_get_descs() -> WasmFunc:
    """stdlib_obj_get_descs(obj_id: i32) -> i32: Object.getOwnPropertyDescriptors."""
    # params: 0=obj_id
    # locals: 1=res, 2=olen, 3=i, 4=sym, 5=ksid, 6=desc, 7=rlen
    f = WasmFunc([I32], [I32], [(7, I32)])
    OBJ, RES, OLEN, I, SYM, KSID, DESC, RLEN = range(8)

    # Allocate result object
    f.i32_const(-1).call(FN_LEAF_ALLOC_OBJ).local_set(RES)
    f.i32_const(OBJ_LEN_BASE).local_get(OBJ).i32_const(2).i32_shl().i32_add().i32_load().local_set(OLEN)
    f.i32_const(0).local_set(RLEN)
    f.i32_const(0).local_set(I)

    f.block().loop()
    f.local_get(I).local_get(OLEN).i32_ge_s().br_if(1)

    # Read own property key sym
    f.i32_const(OBJ_PKEY_BASE).local_get(OBJ).i32_const(4).i32_shl().local_get(I).i32_add().i32_add().i32_load8_u().local_set(SYM)

    # Convert sym -> key_str_id via FN_STR_ALLOC(SYM_OFF_BASE[sym], SYM_LEN_BASE[sym])
    f.i32_const(SYM_OFF_BASE).local_get(SYM).i32_const(2).i32_shl().i32_add().i32_load()
    f.i32_const(SYM_LEN_BASE).local_get(SYM).i32_const(2).i32_shl().i32_add().i32_load()
    f.call(FN_STR_ALLOC).local_set(KSID)

    # Get descriptor via FN_STDLIB_GET_DESC(obj_id, ksid)
    f.local_get(OBJ).local_get(KSID).call(FN_STDLIB_GET_DESC).local_set(DESC)

    f.local_get(DESC).i32_const(0).i32_ge_s().if_()
    f.i32_const(OBJ_PKEY_BASE).local_get(RES).i32_const(4).i32_shl().local_get(RLEN).i32_add().i32_add().local_get(SYM).i32_store8()
    f.i32_const(OBJ_PTAG_BASE).local_get(RES).i32_const(4).i32_shl().local_get(RLEN).i32_add().i32_add().i32_const(TAG_OBJ).i32_store8()
    f.i32_const(OBJ_PVAL_BASE).local_get(RES).i32_const(4).i32_shl().local_get(RLEN).i32_add().i32_const(3).i32_shl().i32_add().local_get(DESC).f64_convert_i32_s().f64_store()
    f.local_get(RLEN).i32_const(1).i32_add().local_set(RLEN)
    f.end()

    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.i32_const(OBJ_LEN_BASE).local_get(RES).i32_const(2).i32_shl().i32_add().local_get(RLEN).i32_store()
    f.local_get(RES)
    return f

# --- merged from stdlib_accessor.py ---
# Standalone defaults so this module can be imported before layout.py is patched.
TAG_ACCESSOR = globals().get("TAG_ACCESSOR", 13)
ST_ACC_COUNT = globals().get("ST_ACC_COUNT", 0xFEEC)
ACC_GET_BASE = globals().get("ACC_GET_BASE", 0x2F600)
ACC_SET_BASE = globals().get("ACC_SET_BASE", 0x2F680)


def build_stdlib_acc_new() -> WasmFunc:
    """stdlib_acc_new(get_fn: i32, set_fn: i32) -> i32.

    Allocates an accessor slot in the DOD Accessor table (max 32 accessors,
    wraps safely) and stores (get_fn, set_fn) where -1 means absent.
    Returns acc_id (0..31).
    """
    # params: 0=GET_FN, 1=SET_FN; locals: 2=AID
    f = WasmFunc([I32, I32], [I32], [(1, I32)])
    GET_FN, SET_FN, AID = 0, 1, 2

    f.i32_const(ST_ACC_COUNT).i32_load().i32_const(31).i32_and().local_set(AID)
    f.i32_const(ST_ACC_COUNT).local_get(AID).i32_const(1).i32_add().i32_store()

    f.i32_const(ACC_GET_BASE).local_get(AID).i32_const(2).i32_shl().i32_add().local_get(GET_FN).i32_store()
    f.i32_const(ACC_SET_BASE).local_get(AID).i32_const(2).i32_shl().i32_add().local_get(SET_FN).i32_store()

    f.local_get(AID)
    return f


# ---------------------------------------------------------------------------
# VM dispatch helpers (to be called from build_vm_exec() in vm.py)
# ---------------------------------------------------------------------------

def _emit_acc_call(f: WasmFunc, L: dict, callee_slot_local: int, fn_local: int,
                   obj_id_local: int, n_args: int):
    """Pushes a VM call frame to invoke a getter or setter with `this = obj`.

    Expects VM stack layout:
      [callee_slot]           = accessor fn (TAG_FN)
      [callee_slot + 1 .. +N] = arg0 .. argN-1
    Updates SP, SSP (BP), CSP, CLOS, THIST, THISV, and PC to enter the accessor.
    When the accessor executes OP_RET, its return value lands at `callee_slot`.
    """
    PC, SP, CSP, SSP = L["PC"], L["SP"], L["CSP"], L["SSP"]
    CLOS, THIST, THISV = L["CLOS"], L["THIST"], L["THISV"]
    K, TB, ARGC = L["K"], L["TB"], L["ARGC"]

    # Save current frame
    f.i32_const(CALL_RET_PC).local_get(CSP).i32_const(2).i32_shl().i32_add().local_get(PC).i32_store()
    f.i32_const(CALL_OLD_BP).local_get(CSP).i32_const(2).i32_shl().i32_add().local_get(SSP).i32_store()
    f.i32_const(CALL_OLD_SP).local_get(CSP).i32_const(2).i32_shl().i32_add().local_get(callee_slot_local).i32_store()
    f.i32_const(CALL_OLD_CLOS).local_get(CSP).i32_add().local_get(CLOS).i32_store8()
    f.i32_const(CALL_IS_NEW).local_get(CSP).i32_add().i32_const(0).i32_store8()
    f.i32_const(CALL_THIS_TAG).local_get(CSP).i32_add().local_get(THIST).i32_store8()
    f.i32_const(CALL_THIS_VAL).local_get(CSP).i32_const(3).i32_shl().i32_add().local_get(THISV).f64_store()
    f.i32_const(0x2FE00).local_get(CSP).i32_add().i32_const(n_args).i32_store8()
    f.i32_const(CALL_FAST_BASE).local_get(CSP).i32_add().i32_const(0).i32_store8()
    f.local_get(CSP).i32_const(1).i32_add().local_set(CSP)

    # Bind `this` = obj (must happen before ARGC is overwritten below)
    f.i32_const(TAG_OBJ).local_set(THIST)
    f.local_get(obj_id_local).f64_convert_i32_s().local_set(THISV)

    # Unwrap closure if fn_local >= 128
    f.local_get(fn_local).local_set(ARGC)
    f.local_get(ARGC).i32_const(128).i32_ge_s().if_()
    f.local_get(ARGC).i32_const(128).i32_sub().local_tee(CLOS)
    f.i32_const(CLOS_FN_BASE).i32_add().i32_load8_u().local_set(ARGC)
    f.end()

    # Set BP = callee_slot + 1, initialize omitted params to TAG_UNDEF
    f.local_get(callee_slot_local).i32_const(1).i32_add().local_set(SSP)
    f.i32_const(FN_ARGC_BASE).local_get(ARGC).i32_add().i32_load8_u().local_set(TB)
    f.i32_const(n_args).local_set(K)
    f.block().loop()
    f.local_get(K).local_get(TB).i32_ge_s().br_if(1)
    f.i32_const(TAG_STACK_BASE).local_get(SSP).local_get(K).i32_add().i32_add().i32_const(TAG_UNDEF).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(SSP).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_const(0.0).f64_store()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()

    # Set SP = BP + max(n_args, fn_argc) and jump to accessor PC
    f.local_get(SSP)
    f.i32_const(n_args).local_get(TB).i32_gt_s().if_(I32)
    f.i32_const(n_args)
    f.else_()
    f.local_get(TB)
    f.end()
    f.i32_add().local_set(SP)
    f.i32_const(FN_PC_BASE).local_get(ARGC).i32_const(1).i32_shl().i32_add().i32_load8_u()
    f.i32_const(FN_PC_BASE + 1).local_get(ARGC).i32_const(1).i32_shl().i32_add().i32_load8_u().i32_const(8).i32_shl().i32_or().local_set(PC)


def emit_vm_acc_get(f: WasmFunc, L: dict, br_dispatch_fn):
    """Insert in OP_GET_PROP (36) inside `if_(TAG_OBJ)` -> `if_(PSYM >= 0)`, before loading OBJ_PTAG_BASE[PSYM].

    Expects:
      RESI = SP - 1 (receiver stack slot)
      ARGC = obj_id
      PSYM = property slot (>= 0, from FN_LEAF_PROTO_LOOKUP)

    If OBJ_PTAG_BASE[PSYM] == TAG_ACCESSOR:
      - Loads acc_id = i32(OBJ_PVAL_BASE[PSYM]), get_fn = ACC_GET_BASE[acc_id].
      - If get_fn >= 0: invokes get_fn with `this = obj` (0 args) and dispatches.
      - Else: stores (TAG_UNDEF, 0.0) at RESI and dispatches.

    Note: `br_dispatch_fn(36)` is called at nesting depth +2 inside this helper
    (so in vm.py inside `if_(TAG_OBJ)` + `if_(PSYM >= 0)`, pass `lambda op: f.br(NUM_OPS - op + 4)`).
    """
    ARGC, IDX, RESI, PSYM, K = L["ARGC"], L["IDX"], L["RESI"], L["PSYM"], L["K"]

    f.i32_const(OBJ_PTAG_BASE).local_get(PSYM).i32_add().i32_load8_u()
    f.i32_const(TAG_ACCESSOR).i32_eq().if_()
    # K = acc_id
    f.i32_const(OBJ_PVAL_BASE).local_get(PSYM).i32_const(3).i32_shl().i32_add()
    f.f64_load().i32_trunc_f64_s().local_set(K)
    # IDX = ACC_GET_BASE[acc_id]
    f.i32_const(ACC_GET_BASE).local_get(K).i32_const(2).i32_shl().i32_add().i32_load().local_tee(IDX)
    f.i32_const(0).i32_ge_s().if_()
    # Slot RESI+0 = get_fn
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_FN).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().local_get(IDX).f64_convert_i32_s().f64_store()
    _emit_acc_call(f, L, RESI, IDX, ARGC, n_args=0)
    br_dispatch_fn(36)
    f.else_()
    # No getter defined -> undefined
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_UNDEF).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().f64_const(0.0).f64_store()
    br_dispatch_fn(36)
    f.end().end()


def emit_vm_acc_set(f: WasmFunc, L: dict, br_dispatch_fn):
    """Insert in OP_SET_PROP (37, keep_obj=False) inside the property-found `if_` branch,
    before overwriting OBJ_PTAG_BASE[PSYM + K].

    Expects:
      RESI     = SP - 1 (receiver stack slot)
      ARGC     = obj_id
      PSYM + K = property slot (PSYM = obj_id << 4, K = prop index)
      (TA, VA) = RHS value to assign

    If OBJ_PTAG_BASE[PSYM + K] == TAG_ACCESSOR:
      - Loads acc_id = i32(OBJ_PVAL_BASE[PSYM + K]), set_fn = ACC_SET_BASE[acc_id].
      - If set_fn >= 0: invokes set_fn with `this = obj` and 1 arg (TA, VA), then dispatches.
      - Else: leaves (TA, VA) at RESI (read-only accessor) and dispatches.

    Note: `br_dispatch_fn(37)` is called at nesting depth +2 inside this helper
    (so in vm.py inside `block`/`block`/`loop`/`if_(key == IDX)`, pass `lambda op: f.br(NUM_OPS - op + 6)`).
    """
    TA, VA, ARGC, IDX, RESI, PSYM, K = L["TA"], L["VA"], L["ARGC"], L["IDX"], L["RESI"], L["PSYM"], L["K"]

    f.i32_const(OBJ_PTAG_BASE).local_get(PSYM).local_get(K).i32_add().i32_add().i32_load8_u()
    f.i32_const(TAG_ACCESSOR).i32_eq().if_()
    # IDX = acc_id
    f.i32_const(OBJ_PVAL_BASE).local_get(PSYM).local_get(K).i32_add().i32_const(3).i32_shl().i32_add()
    f.f64_load().i32_trunc_f64_s().local_set(IDX)
    # IDX = ACC_SET_BASE[acc_id]
    f.i32_const(ACC_SET_BASE).local_get(IDX).i32_const(2).i32_shl().i32_add().i32_load().local_tee(IDX)
    f.i32_const(0).i32_ge_s().if_()
    # Slot RESI+0 = set_fn
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().i32_const(TAG_FN).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().local_get(IDX).f64_convert_i32_s().f64_store()
    # Slot RESI+1 = arg0 (TA, VA)
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_const(1).i32_add().i32_add().local_get(TA).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(1).i32_add().i32_const(3).i32_shl().i32_add().local_get(VA).f64_store()
    _emit_acc_call(f, L, RESI, IDX, ARGC, n_args=1)
    br_dispatch_fn(37)
    f.else_()
    # No setter defined -> no-op, leave assigned value (TA, VA) on stack
    f.i32_const(TAG_STACK_BASE).local_get(RESI).i32_add().local_get(TA).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(RESI).i32_const(3).i32_shl().i32_add().local_get(VA).f64_store()
    br_dispatch_fn(37)
    f.end().end()

# --- merged from stdlib_toprimitive.py ---
# Standalone defaults so this module can be imported before layout.py is patched.
TOPRIM_SCRATCH = globals().get("TOPRIM_SCRATCH", 0x2FC90)
FN_STDLIB_FIND_PRIM_METHOD = globals().get("FN_STDLIB_FIND_PRIM_METHOD", 136)


def build_stdlib_find_prim_method() -> WasmFunc:
    """stdlib_find_prim_method(obj_id: i32, prefer_str: i32) -> i32.

    Looks up the ToPrimitive conversion method on `obj_id` via `FN_LEAF_PROTO_LOOKUP`:
      - prefer_str == 0: tries "valueOf", falls back to "toString"
      - prefer_str != 0: tries "toString", falls back to "valueOf"

    Returns fn_id (or 128 + clos_id for closures) if a `TAG_FN` method is found,
    else -1.
    """
    # params: 0=OBJ, 1=PREFER_STR; locals: 2=SYM, 3=SLOT
    f = WasmFunc([I32, I32], [I32], [(2, I32)])
    OBJ, PREFER_STR, SYM, SLOT = 0, 1, 2, 3

    def emit_try_method(name: str):
        for idx, ch in enumerate(name.encode("ascii")):
            f.i32_const(TOPRIM_SCRATCH + idx).i32_const(ch).i32_store8()
        f.i32_const(TOPRIM_SCRATCH).i32_const(len(name)).call(FN_INTERN_IDENT).local_set(SYM)
        f.local_get(OBJ).local_get(SYM).call(FN_LEAF_PROTO_LOOKUP).local_tee(SLOT)
        f.i32_const(0).i32_ge_s().if_()
        f.i32_const(OBJ_PTAG_BASE).local_get(SLOT).i32_add().i32_load8_u()
        f.i32_const(TAG_FN).i32_eq().if_()
        f.i32_const(OBJ_PVAL_BASE).local_get(SLOT).i32_const(3).i32_shl().i32_add()
        f.f64_load().i32_trunc_f64_s().ret()
        f.end().end()

    f.local_get(PREFER_STR).if_()
    emit_try_method("toString")
    emit_try_method("valueOf")
    f.else_()
    emit_try_method("valueOf")
    emit_try_method("toString")
    f.end()

    f.i32_const(-1)
    return f


# ---------------------------------------------------------------------------
# VM dispatch helper (to be called from build_vm_exec() in vm.py)
# ---------------------------------------------------------------------------

def emit_vm_prim_call(f: WasmFunc, L: dict, callee_slot_local: int,
                      fn_id_local: int, obj_id_local: int, ret_pc_delta: int = -1):
    """Pushes a 0-arg VM call frame to invoke `valueOf` or `toString` with `this = obj_id`.

    Expects `callee_slot_local` to be the stack slot where the return value should land
    (e.g., `SP - 1` for the RHS operand of a binary operator).
    Sets `CALL_RET_PC = PC + ret_pc_delta` (default `-1`, so the VM re-executes the
    1-byte binary opcode once the conversion method returns).
    """
    PC, SP, CSP, SSP = L["PC"], L["SP"], L["CSP"], L["SSP"]
    CLOS, THIST, THISV = L["CLOS"], L["THIST"], L["THISV"]
    K, TB, ARGC = L["K"], L["TB"], L["ARGC"]

    # Write callee into callee_slot_local
    f.i32_const(TAG_STACK_BASE).local_get(callee_slot_local).i32_add().i32_const(TAG_FN).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(callee_slot_local).i32_const(3).i32_shl().i32_add()
    f.local_get(fn_id_local).f64_convert_i32_s().f64_store()

    # Save current frame (ret_pc = PC + ret_pc_delta so binary op re-runs on return)
    f.i32_const(CALL_RET_PC).local_get(CSP).i32_const(2).i32_shl().i32_add()
    f.local_get(PC).i32_const(ret_pc_delta).i32_add().i32_store()
    f.i32_const(CALL_OLD_BP).local_get(CSP).i32_const(2).i32_shl().i32_add().local_get(SSP).i32_store()
    f.i32_const(CALL_OLD_SP).local_get(CSP).i32_const(2).i32_shl().i32_add().local_get(callee_slot_local).i32_store()
    f.i32_const(CALL_OLD_CLOS).local_get(CSP).i32_add().local_get(CLOS).i32_store8()
    f.i32_const(CALL_IS_NEW).local_get(CSP).i32_add().i32_const(0).i32_store8()
    f.i32_const(CALL_THIS_TAG).local_get(CSP).i32_add().local_get(THIST).i32_store8()
    f.i32_const(CALL_THIS_VAL).local_get(CSP).i32_const(3).i32_shl().i32_add().local_get(THISV).f64_store()
    f.i32_const(0x2FE00).local_get(CSP).i32_add().i32_const(0).i32_store8()
    f.i32_const(CALL_FAST_BASE).local_get(CSP).i32_add().i32_const(0).i32_store8()
    f.local_get(CSP).i32_const(1).i32_add().local_set(CSP)

    # Bind `this` = (TAG_OBJ, obj_id)
    f.i32_const(TAG_OBJ).local_set(THIST)
    f.local_get(obj_id_local).f64_convert_i32_s().local_set(THISV)

    # Unwrap closure if fn_id >= 128
    f.local_get(fn_id_local).local_set(ARGC)
    f.local_get(ARGC).i32_const(128).i32_ge_s().if_()
    f.local_get(ARGC).i32_const(128).i32_sub().local_tee(CLOS)
    f.i32_const(CLOS_FN_BASE).i32_add().i32_load8_u().local_set(ARGC)
    f.end()

    # Set BP = callee_slot + 1, initialize declared params to TAG_UNDEF
    f.local_get(callee_slot_local).i32_const(1).i32_add().local_set(SSP)
    f.i32_const(FN_ARGC_BASE).local_get(ARGC).i32_add().i32_load8_u().local_set(TB)
    f.i32_const(0).local_set(K)
    f.block().loop()
    f.local_get(K).local_get(TB).i32_ge_s().br_if(1)
    f.i32_const(TAG_STACK_BASE).local_get(SSP).local_get(K).i32_add().i32_add().i32_const(TAG_UNDEF).i32_store8()
    f.i32_const(VAL_STACK_BASE).local_get(SSP).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_const(0.0).f64_store()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()

    # Set SP = BP + fn_argc and jump to method PC
    f.local_get(SSP).local_get(TB).i32_add().local_set(SP)
    f.i32_const(FN_PC_BASE).local_get(ARGC).i32_const(1).i32_shl().i32_add().i32_load8_u()
    f.i32_const(FN_PC_BASE + 1).local_get(ARGC).i32_const(1).i32_shl().i32_add().i32_load8_u().i32_const(8).i32_shl().i32_or().local_set(PC)

# --- merged from stdlib_obj_integrity.py ---
NON_EXT_MASK_ADDR = 0x2F900
SEAL_MASK_ADDR = 0x2F908
FREEZE_MASK_ADDR = 0x2F914


def build_stdlib_obj_can_mutate() -> WasmFunc:
    """stdlib_obj_can_mutate(obj_id: i32, is_existing: i32) -> i32:
    Returns 0 (deny) if:
      - obj_id is frozen (0x05F4), OR
      - is_existing == 0 (adding a new property) and obj_id is sealed (0x05E8) or non-extensible (0x05E0).
    Returns 1 (allow) otherwise.
    """
    # params: 0=obj_id, 1=is_existing
    # locals: 2=word_off, 3=bit
    f = WasmFunc([I32, I32], [I32], [(2, I32)])
    OBJ_ID, IS_EXISTING, WORD_OFF, BIT = 0, 1, 2, 3

    # Out-of-range obj_id (< 0 or >= 64): allow
    f.local_get(OBJ_ID).i32_const(0).i32_lt_s()
    f.local_get(OBJ_ID).i32_const(64).i32_ge_s()
    f.i32_or().if_()
    f.i32_const(1).ret()
    f.end()

    # word_off = (obj_id >> 5) << 2
    f.local_get(OBJ_ID).i32_const(5).i32_shr_u().i32_const(2).i32_shl()
    f.local_set(WORD_OFF)

    # bit = 1 << (obj_id & 31)
    f.i32_const(1).local_get(OBJ_ID).i32_const(31).i32_and().i32_shl()
    f.local_set(BIT)

    # If frozen -> deny (0)
    f.i32_const(FREEZE_MASK_ADDR).local_get(WORD_OFF).i32_add().i32_load()
    f.local_get(BIT).i32_and().if_()
    f.i32_const(0).ret()
    f.end()

    # If adding a new property (is_existing == 0), check sealed | non-extensible
    f.local_get(IS_EXISTING).i32_eqz().if_()
    f.i32_const(NON_EXT_MASK_ADDR).local_get(WORD_OFF).i32_add().i32_load()
    f.i32_const(SEAL_MASK_ADDR).local_get(WORD_OFF).i32_add().i32_load()
    f.i32_or()
    f.local_get(BIT).i32_and().if_()
    f.i32_const(0).ret()
    f.end()
    f.end()

    # Otherwise allow (1)
    f.i32_const(1)
    return f


def build_stdlib_obj_can_delete() -> WasmFunc:
    """stdlib_obj_can_delete(obj_id: i32) -> i32:
    Returns 0 (deny) if obj_id is frozen (0x05F4) or sealed (0x05E8).
    Returns 1 (allow) otherwise.
    """
    # params: 0=obj_id
    # locals: 1=word_off
    f = WasmFunc([I32], [I32], [(1, I32)])
    OBJ_ID, WORD_OFF = 0, 1

    # Out-of-range obj_id (< 0 or >= 64): allow
    f.local_get(OBJ_ID).i32_const(0).i32_lt_s()
    f.local_get(OBJ_ID).i32_const(64).i32_ge_s()
    f.i32_or().if_()
    f.i32_const(1).ret()
    f.end()

    # word_off = (obj_id >> 5) << 2
    f.local_get(OBJ_ID).i32_const(5).i32_shr_u().i32_const(2).i32_shl()
    f.local_set(WORD_OFF)

    # combined = mem[0x05E8 + word_off] | mem[0x05F4 + word_off]
    f.i32_const(SEAL_MASK_ADDR).local_get(WORD_OFF).i32_add().i32_load()
    f.i32_const(FREEZE_MASK_ADDR).local_get(WORD_OFF).i32_add().i32_load()
    f.i32_or()

    # return (combined & (1 << (obj_id & 31))) == 0
    f.i32_const(1).local_get(OBJ_ID).i32_const(31).i32_and().i32_shl()
    f.i32_and()
    f.i32_eqz()
    return f

# --- merged from stdlib_reflect_ext.py ---
def build_stdlib_reflect_get() -> WasmFunc:
    """Reflect.get: (obj_id: i32, key_str_id: i32) -> i32.

    Looks up key_str_id on obj_id (walking prototype chain via FN_LEAF_PROTO_LOOKUP),
    stores (tag, val) into (RES_TAG, RES_VAL) (or (TAG_UNDEF, 0.0) if not found),
    and returns 0.
    """
    # params: 0=obj_id, 1=key_str_id
    # locals: 2=slot
    f = WasmFunc([I32, I32], [I32], [(1, I32)])
    OBJ, KSID, SLOT = 0, 1, 2

    # slot = leaf_proto_lookup(obj_id, intern_ident(STR_DATA_BASE + STR_OFF_BASE[ksid], STR_LEN_BASE[ksid]))
    f.local_get(OBJ)
    f.i32_const(STR_DATA_BASE)
    f.i32_const(STR_OFF_BASE).local_get(KSID).i32_const(2).i32_shl().i32_add().i32_load().i32_add()
    f.i32_const(STR_LEN_BASE).local_get(KSID).i32_const(2).i32_shl().i32_add().i32_load()
    f.call(FN_INTERN_IDENT)
    f.call(FN_LEAF_PROTO_LOOKUP).local_tee(SLOT)

    f.i32_const(0).i32_ge_s().if_()
    f.i32_const(RES_TAG)
    f.i32_const(OBJ_PTAG_BASE).local_get(SLOT).i32_add().i32_load8_u()
    f.i32_store()
    f.i32_const(RES_VAL)
    f.i32_const(OBJ_PVAL_BASE).local_get(SLOT).i32_const(3).i32_shl().i32_add().f64_load()
    f.f64_store()
    f.else_()
    f.i32_const(RES_TAG).i32_const(TAG_UNDEF).i32_store()
    f.i32_const(RES_VAL).f64_const(0.0).f64_store()
    f.end()

    f.i32_const(0)
    return f


def build_stdlib_reflect_set() -> WasmFunc:
    """Reflect.set: (obj_id: i32, key_str_id: i32, vtag: i32, vval: f64) -> i32.

    Interns key_str_id, checks FN_STDLIB_OBJ_CAN_MUTATE(obj_id, is_existing),
    updates or appends the own property on obj_id, and returns 1 if succeeded else 0.
    """
    # params: 0=obj_id, 1=key_str_id, 2=vtag, 3=vval
    # locals: 4=sym, 5=olen, 6=base, 7=i
    f = WasmFunc([I32, I32, I32, F64], [I32], [(4, I32)])
    OBJ, KSID, VTAG, VVAL, SYM, OLEN, BASE, I = range(8)

    # sym = intern_ident(STR_DATA_BASE + STR_OFF_BASE[ksid], STR_LEN_BASE[ksid])
    f.i32_const(STR_DATA_BASE)
    f.i32_const(STR_OFF_BASE).local_get(KSID).i32_const(2).i32_shl().i32_add().i32_load().i32_add()
    f.i32_const(STR_LEN_BASE).local_get(KSID).i32_const(2).i32_shl().i32_add().i32_load()
    f.call(FN_INTERN_IDENT).local_set(SYM)

    f.i32_const(OBJ_LEN_BASE).local_get(OBJ).i32_const(2).i32_shl().i32_add().i32_load().local_set(OLEN)
    f.local_get(OBJ).i32_const(4).i32_shl().local_set(BASE)
    f.i32_const(0).local_set(I)

    # Scan existing own properties
    f.block().loop()
    f.local_get(I).local_get(OLEN).i32_ge_s().br_if(1)
    f.i32_const(OBJ_PKEY_BASE).local_get(BASE).local_get(I).i32_add().i32_add().i32_load8_u()
    f.local_get(SYM).i32_eq().if_()
    f.local_get(OBJ).i32_const(1).call(FN_STDLIB_OBJ_CAN_MUTATE).i32_eqz().if_()
    f.i32_const(0).ret()
    f.end()
    f.i32_const(OBJ_PTAG_BASE).local_get(BASE).local_get(I).i32_add().i32_add().local_get(VTAG).i32_store8()
    f.i32_const(OBJ_PVAL_BASE).local_get(BASE).local_get(I).i32_add().i32_const(3).i32_shl().i32_add().local_get(VVAL).f64_store()
    f.i32_const(1).ret()
    f.end()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    # Append new own property
    f.local_get(OBJ).i32_const(0).call(FN_STDLIB_OBJ_CAN_MUTATE).i32_eqz().if_()
    f.i32_const(0).ret()
    f.end()
    f.local_get(OLEN).i32_const(16).i32_ge_s().if_()
    f.i32_const(0).ret()
    f.end()

    f.i32_const(OBJ_PKEY_BASE).local_get(BASE).local_get(OLEN).i32_add().i32_add().local_get(SYM).i32_store8()
    f.i32_const(OBJ_PTAG_BASE).local_get(BASE).local_get(OLEN).i32_add().i32_add().local_get(VTAG).i32_store8()
    f.i32_const(OBJ_PVAL_BASE).local_get(BASE).local_get(OLEN).i32_add().i32_const(3).i32_shl().i32_add().local_get(VVAL).f64_store()
    f.i32_const(OBJ_LEN_BASE).local_get(OBJ).i32_const(2).i32_shl().i32_add().local_get(OLEN).i32_const(1).i32_add().i32_store()

    f.i32_const(1)
    return f


def build_stdlib_reflect_del() -> WasmFunc:
    """Reflect.deleteProperty: (obj_id: i32, key_str_id: i32) -> i32.

    Interns key_str_id, checks FN_STDLIB_OBJ_CAN_DELETE(obj_id), deletes own
    property if present (shifting remaining slots left), and returns 1 if allowed else 0.
    """
    # params: 0=obj_id, 1=key_str_id
    # locals: 2=sym, 3=olen, 4=base, 5=i
    f = WasmFunc([I32, I32], [I32], [(4, I32)])
    OBJ, KSID, SYM, OLEN, BASE, I = range(6)

    # sym = intern_ident(STR_DATA_BASE + STR_OFF_BASE[ksid], STR_LEN_BASE[ksid])
    f.i32_const(STR_DATA_BASE)
    f.i32_const(STR_OFF_BASE).local_get(KSID).i32_const(2).i32_shl().i32_add().i32_load().i32_add()
    f.i32_const(STR_LEN_BASE).local_get(KSID).i32_const(2).i32_shl().i32_add().i32_load()
    f.call(FN_INTERN_IDENT).local_set(SYM)

    f.local_get(OBJ).call(FN_STDLIB_OBJ_CAN_DELETE).i32_eqz().if_()
    f.i32_const(0).ret()
    f.end()

    f.i32_const(OBJ_LEN_BASE).local_get(OBJ).i32_const(2).i32_shl().i32_add().i32_load().local_set(OLEN)
    f.local_get(OBJ).i32_const(4).i32_shl().local_set(BASE)
    f.i32_const(0).local_set(I)

    f.block().loop()
    f.local_get(I).local_get(OLEN).i32_ge_s().br_if(1)
    f.i32_const(OBJ_PKEY_BASE).local_get(BASE).local_get(I).i32_add().i32_add().i32_load8_u()
    f.local_get(SYM).i32_eq().if_()
    # Shift [I+1 .. OLEN-1] left by 1
    f.block().loop()
    f.local_get(I).i32_const(1).i32_add().local_get(OLEN).i32_ge_s().br_if(1)
    f.i32_const(OBJ_PKEY_BASE).local_get(BASE).local_get(I).i32_add().i32_add()
    f.i32_const(OBJ_PKEY_BASE).local_get(BASE).local_get(I).i32_add().i32_const(1).i32_add().i32_add().i32_load8_u().i32_store8()
    f.i32_const(OBJ_PTAG_BASE).local_get(BASE).local_get(I).i32_add().i32_add()
    f.i32_const(OBJ_PTAG_BASE).local_get(BASE).local_get(I).i32_add().i32_const(1).i32_add().i32_add().i32_load8_u().i32_store8()
    f.i32_const(OBJ_PVAL_BASE).local_get(BASE).local_get(I).i32_add().i32_const(3).i32_shl().i32_add()
    f.i32_const(OBJ_PVAL_BASE).local_get(BASE).local_get(I).i32_add().i32_const(1).i32_add().i32_const(3).i32_shl().i32_add().f64_load().f64_store()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()
    f.i32_const(OBJ_LEN_BASE).local_get(OBJ).i32_const(2).i32_shl().i32_add().local_get(OLEN).i32_const(1).i32_sub().i32_store()
    f.i32_const(1).ret()
    f.end()
    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end().end()

    f.i32_const(1)
    return f

# --- merged from stdlib_obj_syms.py ---
def build_stdlib_obj_get_own_syms() -> WasmFunc:
    """stdlib_obj_get_own_syms(obj_id: i32) -> i32: returns a newly allocated empty DOD array (arr_id)."""
    # params: 0=obj_id; locals: 1=nid, 2=doff
    f = WasmFunc([I32], [I32], [(2, I32)])
    OBJ, NID, DOFF = 0, 1, 2

    # Allocate empty DOD array: len = 0, off = current ST_ARR_ELEM_N
    f.i32_const(ST_ARR_COUNT).i32_load().local_set(NID)
    f.i32_const(ST_ARR_ELEM_N).i32_load().local_set(DOFF)
    f.i32_const(ARR_LEN_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().i32_const(0).i32_store()
    f.i32_const(ARR_OFF_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(DOFF).i32_store()
    f.i32_const(ST_ARR_COUNT).local_get(NID).i32_const(1).i32_add().i32_store()

    f.local_get(NID)
    return f

# --- merged from stdlib_error.py ---


def build_stdlib_new_error() -> WasmFunc:
    """stdlib_new_error(err_kind: i32, msg_tag: i32, msg_val: f64) -> i32 (obj_id).

    Allocates a JS Error object `{ name: <ErrorName>, message: <msg_str> }`:
      - `err_kind`: 0="Error", 1="TypeError", 2="RangeError",
                    3="ReferenceError", 4="SyntaxError", 5="URIError"
                    (any other value defaults to "Error").
      - `message`: `FN_LEAF_TO_STRING(msg_tag, msg_val)` if `msg_tag != TAG_UNDEF`,
                   else `""` (empty string).
    """
    # params: 0=KIND, 1=MTAG, 2=MVAL(f64)
    # locals: 3=OBJ, 4=BASE, 5=SYM, 6=SID
    f = WasmFunc([I32, I32, F64], [I32], [(4, I32)])
    KIND, MTAG, MVAL, OBJ, BASE, SYM, SID = 0, 1, 2, 3, 4, 5, 6

    def write_scratch(text: str):
        for idx, ch in enumerate(text.encode("ascii")):
            f.i32_const(ERR_SCRATCH + idx).i32_const(ch).i32_store8()

    def alloc_str_literal(text: str):
        write_scratch(text)
        f.i32_const(ERR_SCRATCH).i32_const(len(text)).call(FN_STR_ALLOC).local_set(SID)

    def intern_literal(text: str):
        write_scratch(text)
        f.i32_const(ERR_SCRATCH).i32_const(len(text)).call(FN_INTERN_IDENT).local_set(SYM)

    # Allocate new object with null prototype (-1)
    f.i32_const(-1).call(FN_LEAF_ALLOC_OBJ).local_set(OBJ)
    f.local_get(OBJ).i32_const(4).i32_shl().local_set(BASE)  # obj_id * 16

    # Allocate error name string based on err_kind (default: "Error")
    f.local_get(KIND).i32_const(1).i32_eq().if_()
    alloc_str_literal("TypeError")
    f.else_()
    f.local_get(KIND).i32_const(2).i32_eq().if_()
    alloc_str_literal("RangeError")
    f.else_()
    f.local_get(KIND).i32_const(3).i32_eq().if_()
    alloc_str_literal("ReferenceError")
    f.else_()
    f.local_get(KIND).i32_const(4).i32_eq().if_()
    alloc_str_literal("SyntaxError")
    f.else_()
    f.local_get(KIND).i32_const(5).i32_eq().if_()
    alloc_str_literal("URIError")
    f.else_()
    alloc_str_literal("Error")
    f.end().end().end().end().end()

    # Property 0: "name" = (TAG_STR, SID)
    intern_literal("name")
    f.i32_const(OBJ_PKEY_BASE).local_get(BASE).i32_add().local_get(SYM).i32_store8()
    f.i32_const(OBJ_PTAG_BASE).local_get(BASE).i32_add().i32_const(TAG_STR).i32_store8()
    f.i32_const(OBJ_PVAL_BASE).local_get(BASE).i32_const(3).i32_shl().i32_add()
    f.local_get(SID).f64_convert_i32_s().f64_store()

    # Allocate message string: ToString(msg) if msg_tag != TAG_UNDEF else ""
    f.local_get(MTAG).i32_const(TAG_UNDEF).i32_ne().if_()
    f.local_get(MTAG).local_get(MVAL).call(FN_LEAF_TO_STRING).local_set(SID)
    f.else_()
    f.i32_const(ERR_SCRATCH).i32_const(0).call(FN_STR_ALLOC).local_set(SID)
    f.end()

    # Property 1: "message" = (TAG_STR, SID)
    intern_literal("message")
    f.i32_const(OBJ_PKEY_BASE).local_get(BASE).i32_const(1).i32_add().i32_add().local_get(SYM).i32_store8()
    f.i32_const(OBJ_PTAG_BASE).local_get(BASE).i32_const(1).i32_add().i32_add().i32_const(TAG_STR).i32_store8()
    f.i32_const(OBJ_PVAL_BASE).local_get(BASE).i32_const(1).i32_add().i32_const(3).i32_shl().i32_add()
    f.local_get(SID).f64_convert_i32_s().f64_store()

    # OBJ_LEN[obj] = 2
    f.i32_const(OBJ_LEN_BASE).local_get(OBJ).i32_const(2).i32_shl().i32_add().i32_const(2).i32_store()

    f.local_get(OBJ)
    return f

# --- merged from stdlib_err_is_error.py ---
# Standalone fallback so this module can be imported before layout.py is patched.
ERR_SCRATCH = globals().get("ERR_SCRATCH", 0x2F720)


def build_stdlib_is_error() -> WasmFunc:
    """stdlib_is_error(tag: i32, val_i32: i32) -> i32 (1 if Error, else 0).

    Returns 1 if `tag == TAG_OBJ` and the object has both own `"name"` and
    `"message"` properties (as created by `FN_STDLIB_NEW_ERROR`), else 0.
    """
    # params: 0=TAG, 1=VAL
    # locals: 2=N, 3=BASE, 4=SYM_NAME, 5=SYM_MSG, 6=I, 7=K, 8=HAS_NAME, 9=HAS_MSG
    f = WasmFunc([I32, I32], [I32], [(8, I32)])
    TAG, VAL, N, BASE, SYM_NAME, SYM_MSG, I, K, HAS_NAME, HAS_MSG = range(10)

    def intern_literal(text: str, dst: int):
        for idx, ch in enumerate(text.encode("ascii")):
            f.i32_const(ERR_SCRATCH + idx).i32_const(ch).i32_store8()
        f.i32_const(ERR_SCRATCH).i32_const(len(text)).call(FN_INTERN_IDENT).local_set(dst)

    # Must be TAG_OBJ
    f.local_get(TAG).i32_const(TAG_OBJ).i32_ne().if_()
    f.i32_const(0).ret()
    f.end()

    # Bounds check obj_id in [0, 512)
    f.local_get(VAL).i32_const(0).i32_lt_s().local_get(VAL).i32_const(512).i32_ge_s().i32_or().if_()
    f.i32_const(0).ret()
    f.end()

    # Load own property count; must be >= 2 to contain both "name" and "message"
    f.i32_const(OBJ_LEN_BASE).local_get(VAL).i32_const(2).i32_shl().i32_add().i32_load().local_set(N)
    f.local_get(N).i32_const(2).i32_lt_s().if_()
    f.i32_const(0).ret()
    f.end()

    # Intern "name" and "message"
    intern_literal("name", SYM_NAME)
    intern_literal("message", SYM_MSG)

    f.local_get(VAL).i32_const(4).i32_shl().local_set(BASE)  # obj_id * 16
    f.i32_const(0).local_set(I)
    f.i32_const(0).local_set(HAS_NAME)
    f.i32_const(0).local_set(HAS_MSG)

    f.block()
    f.loop()
    f.local_get(I).local_get(N).i32_ge_s().br_if(1)

    f.i32_const(OBJ_PKEY_BASE).local_get(BASE).i32_add().local_get(I).i32_add().i32_load8_u().local_set(K)

    f.local_get(K).local_get(SYM_NAME).i32_eq().if_()
    f.i32_const(1).local_set(HAS_NAME)
    f.end()

    f.local_get(K).local_get(SYM_MSG).i32_eq().if_()
    f.i32_const(1).local_set(HAS_MSG)
    f.end()

    f.local_get(I).i32_const(1).i32_add().local_set(I)
    f.br(0)
    f.end()
    f.end()

    f.local_get(HAS_NAME).local_get(HAS_MSG).i32_and()
    return f

# --- merged from stdlib_clone.py ---

MAX_CLONE_DEPTH = 16


def build_stdlib_deep_clone(fn_self: int) -> WasmFunc:
    """stdlib_deep_clone(tag: i32, val: f64, depth: i32) -> f64.

    Deep-clones DOD values recursively up to ``depth`` levels (clamped to
    ``MAX_CLONE_DEPTH = 16``):
      - If ``depth <= 0``, returns ``val`` unchanged.
      - If ``tag == TAG_ARR``, allocates a new ``TAG_ARR``, reserves its
        element slots (``ST_ARR_COUNT++``, ``ST_ARR_ELEM_N += len``) before
        recursing, and clones each element via ``fn_self(etag, eval, depth - 1)``.
        Returns ``f64(new_arr_id)``.
      - If ``tag == TAG_OBJ``, allocates a new ``TAG_OBJ`` via
        ``FN_LEAF_ALLOC_OBJ(-1)``, sets ``OBJ_LEN_BASE[new_obj] = olen``, and
        copies each property ``(key, tag, fn_self(ptag, pval, depth - 1))``.
        Returns ``f64(new_obj_id)``.
      - For all other tags (primitives, strings, functions, etc.), returns
        ``val`` unchanged.
    """
    # params: 0=tag(i32), 1=val(f64), 2=depth(i32)
    # locals: 3=id, 4=len, 5=off, 6=nid, 7=doff, 8=k, 9=etag, 10=pkey (i32)
    #         11=eval, 12=cval (f64)
    f = WasmFunc([I32, F64, I32], [F64], [(8, I32), (2, F64)])
    TAG, VAL, DEPTH, ID, LEN, OFF, NID, DOFF, K, ETAG, PKEY, EVAL, CVAL = range(13)

    # If depth <= 0, return val unchanged
    f.local_get(DEPTH).i32_const(0).i32_le_s().if_()
    f.local_get(VAL).ret()
    f.end()

    # Clamp depth to MAX_CLONE_DEPTH (16) for bounded Wasm stack depth
    f.local_get(DEPTH).i32_const(MAX_CLONE_DEPTH).i32_gt_s().if_()
    f.i32_const(MAX_CLONE_DEPTH).local_set(DEPTH)
    f.end()

    # Case 1: TAG_ARR
    f.local_get(TAG).i32_const(TAG_ARR).i32_eq().if_()
    f.local_get(VAL).i32_trunc_f64_s().local_set(ID)
    f.i32_const(ARR_LEN_BASE).local_get(ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)
    f.i32_const(ARR_OFF_BASE).local_get(ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(OFF)

    # Allocate new array header & reserve element slice BEFORE recursing
    f.i32_const(ST_ARR_COUNT).i32_load().local_set(NID)
    f.i32_const(ST_ARR_ELEM_N).i32_load().local_set(DOFF)
    f.i32_const(ARR_LEN_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(LEN).i32_store()
    f.i32_const(ARR_OFF_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(DOFF).i32_store()
    f.i32_const(ST_ARR_COUNT).local_get(NID).i32_const(1).i32_add().i32_store()
    f.i32_const(ST_ARR_ELEM_N).local_get(DOFF).local_get(LEN).i32_add().i32_store()

    # Clone each element recursively
    f.i32_const(0).local_set(K)
    f.block().loop()
    f.local_get(K).local_get(LEN).i32_ge_s().br_if(1)
    f.i32_const(ARR_ETAG_BASE).local_get(OFF).local_get(K).i32_add().i32_add().i32_load8_u().local_set(ETAG)
    f.i32_const(ARR_EVAL_BASE).local_get(OFF).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_load().local_set(EVAL)
    f.local_get(ETAG).local_get(EVAL).local_get(DEPTH).i32_const(1).i32_sub().call(fn_self).local_set(CVAL)
    f.i32_const(ARR_ETAG_BASE).local_get(DOFF).local_get(K).i32_add().i32_add().local_get(ETAG).i32_store8()
    f.i32_const(ARR_EVAL_BASE).local_get(DOFF).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().local_get(CVAL).f64_store()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()

    f.local_get(NID).f64_convert_i32_s().ret()
    f.end()

    # Case 2: TAG_OBJ
    f.local_get(TAG).i32_const(TAG_OBJ).i32_eq().if_()
    f.local_get(VAL).i32_trunc_f64_s().local_set(ID)
    f.i32_const(OBJ_LEN_BASE).local_get(ID).i32_const(2).i32_shl().i32_add().i32_load().local_set(LEN)

    # Allocate new object via FN_LEAF_ALLOC_OBJ(-1) and set its property count
    f.i32_const(-1).call(FN_LEAF_ALLOC_OBJ).local_set(NID)
    f.i32_const(OBJ_LEN_BASE).local_get(NID).i32_const(2).i32_shl().i32_add().local_get(LEN).i32_store()

    f.local_get(ID).i32_const(4).i32_shl().local_set(OFF)
    f.local_get(NID).i32_const(4).i32_shl().local_set(DOFF)

    # Clone each property recursively
    f.i32_const(0).local_set(K)
    f.block().loop()
    f.local_get(K).local_get(LEN).i32_ge_s().br_if(1)
    f.i32_const(OBJ_PKEY_BASE).local_get(OFF).local_get(K).i32_add().i32_add().i32_load8_u().local_set(PKEY)
    f.i32_const(OBJ_PTAG_BASE).local_get(OFF).local_get(K).i32_add().i32_add().i32_load8_u().local_set(ETAG)
    f.i32_const(OBJ_PVAL_BASE).local_get(OFF).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().f64_load().local_set(EVAL)
    f.local_get(ETAG).local_get(EVAL).local_get(DEPTH).i32_const(1).i32_sub().call(fn_self).local_set(CVAL)
    f.i32_const(OBJ_PKEY_BASE).local_get(DOFF).local_get(K).i32_add().i32_add().local_get(PKEY).i32_store8()
    f.i32_const(OBJ_PTAG_BASE).local_get(DOFF).local_get(K).i32_add().i32_add().local_get(ETAG).i32_store8()
    f.i32_const(OBJ_PVAL_BASE).local_get(DOFF).local_get(K).i32_add().i32_const(3).i32_shl().i32_add().local_get(CVAL).f64_store()
    f.local_get(K).i32_const(1).i32_add().local_set(K)
    f.br(0)
    f.end().end()

    f.local_get(NID).f64_convert_i32_s().ret()
    f.end()

    # All other tags: return val unchanged
    f.local_get(VAL)
    return f
