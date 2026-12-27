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
FREEZE_MASK_ADDR = 0x05F4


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
SEAL_MASK_ADDR = 0x05E8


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
NON_EXT_MASK_ADDR = 0x05E0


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
