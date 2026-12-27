import struct

def uleb(v: int) -> bytes:
    out = bytearray()
    while True:
        b = v & 0x7F
        v >>= 7
        if v:
            out.append(b | 0x80)
        else:
            out.append(b)
            break
    return bytes(out)

def sleb(v: int) -> bytes:
    out = bytearray()
    while True:
        b = v & 0x7F
        v >>= 7
        if (v == 0 and (b & 0x40) == 0) or (v == -1 and (b & 0x40) != 0):
            out.append(b)
            break
        out.append(b | 0x80)
    return bytes(out)

I32, I64, F32, F64, VOID = 0x7F, 0x7E, 0x7D, 0x7C, 0x40

class WasmFunc:
    def __init__(self, params, results, locals_spec):
        self.params = params
        self.results = results
        self.locals_spec = locals_spec
        self.code = bytearray()

    def op(self, *bs):
        self.code.extend(bs)
        return self

    def i32_const(self, v): return self.op(0x41).op(*sleb(v))
    def i64_const(self, v): return self.op(0x42).op(*sleb(v))
    def f64_const(self, v): return self.op(0x44).op(*struct.pack("<d", float(v)))
    def local_get(self, i): return self.op(0x20).op(*uleb(i))
    def local_set(self, i): return self.op(0x21).op(*uleb(i))
    def local_tee(self, i): return self.op(0x22).op(*uleb(i))
    def call(self, idx):    return self.op(0x10).op(*uleb(idx))
    def br(self, d):        return self.op(0x0C).op(*uleb(d))
    def br_if(self, d):     return self.op(0x0D).op(*uleb(d))
    def br_table(self, targets, default):
        self.op(0x0E).op(*uleb(len(targets)))
        for t in targets:
            self.op(*uleb(t))
        return self.op(*uleb(default))
    def block(self, bt=VOID): return self.op(0x02, bt)
    def loop(self, bt=VOID):  return self.op(0x03, bt)
    def if_(self, bt=VOID):   return self.op(0x04, bt)
    def else_(self):          return self.op(0x05)
    def end(self):            return self.op(0x0B)
    def ret(self):            return self.op(0x0F)
    def drop(self):           return self.op(0x1A)

    def i32_load(self, off=0, align=2):    return self.op(0x28, align).op(*uleb(off))
    def i64_load(self, off=0, align=3):    return self.op(0x29, align).op(*uleb(off))
    def f32_load(self, off=0, align=2):    return self.op(0x2A, align).op(*uleb(off))
    def f64_load(self, off=0, align=3):    return self.op(0x2B, align).op(*uleb(off))
    def i32_load8_u(self, off=0, align=0): return self.op(0x2D, align).op(*uleb(off))
    def i32_load16_u(self, off=0, align=1): return self.op(0x2F, align).op(*uleb(off))
    def i32_store(self, off=0, align=2):   return self.op(0x36, align).op(*uleb(off))
    def i64_store(self, off=0, align=3):   return self.op(0x37, align).op(*uleb(off))
    def f32_store(self, off=0, align=2):   return self.op(0x38, align).op(*uleb(off))
    def f64_store(self, off=0, align=3):   return self.op(0x39, align).op(*uleb(off))
    def i32_store8(self, off=0, align=0):  return self.op(0x3A, align).op(*uleb(off))
    def i32_store16(self, off=0, align=1): return self.op(0x3B, align).op(*uleb(off))
    def memory_size(self):                 return self.op(0x3F, 0x00)
    def memory_grow(self):                 return self.op(0x40, 0x00)

    # WASM Threads / Atomics (0xFE prefix)
    def atomic_notify(self, off=0, align=2):       return self.op(0xFE, 0x00, align).op(*uleb(off))
    def atomic_wait32(self, off=0, align=2):       return self.op(0xFE, 0x01, align).op(*uleb(off))
    def atomic_fence(self):                        return self.op(0xFE, 0x03, 0x00)
    def i32_atomic_load(self, off=0, align=2):     return self.op(0xFE, 0x10, align).op(*uleb(off))
    def i32_atomic_store(self, off=0, align=2):    return self.op(0xFE, 0x17, align).op(*uleb(off))
    def i32_atomic_rmw_add(self, off=0, align=2):  return self.op(0xFE, 0x1E, align).op(*uleb(off))
    def i32_atomic_rmw_or(self, off=0, align=2):   return self.op(0xFE, 0x33, align).op(*uleb(off))
    def i32_atomic_rmw_cmpxchg(self, off=0, align=2): return self.op(0xFE, 0x48, align).op(*uleb(off))

    def i32_eqz(self):  return self.op(0x45)
    def i32_eq(self):   return self.op(0x46)
    def i32_ne(self):   return self.op(0x47)
    def i32_lt_s(self): return self.op(0x48)
    def i32_lt_u(self): return self.op(0x49)
    def i32_gt_s(self): return self.op(0x4A)
    def i32_gt_u(self): return self.op(0x4B)
    def i32_le_s(self): return self.op(0x4C)
    def i32_le_u(self): return self.op(0x4D)
    def i32_ge_s(self): return self.op(0x4E)
    def i32_ge_u(self): return self.op(0x4F)
    def i32_add(self):  return self.op(0x6A)
    def i32_sub(self):  return self.op(0x6B)
    def i32_mul(self):  return self.op(0x6C)
    def i32_div_s(self): return self.op(0x6D)
    def i32_div_u(self): return self.op(0x6E)
    def i32_rem_s(self): return self.op(0x6F)
    def i32_and(self):  return self.op(0x71)
    def i32_or(self):   return self.op(0x72)
    def i32_xor(self):  return self.op(0x73)
    def i32_shl(self):  return self.op(0x74)
    def i32_shr_s(self): return self.op(0x75)
    def i32_shr_u(self): return self.op(0x76)
    def i64_eqz(self):  return self.op(0x50)
    def i64_eq(self):   return self.op(0x51)
    def i64_ne(self):   return self.op(0x52)
    def i64_lt_u(self): return self.op(0x54)
    def i64_gt_u(self): return self.op(0x56)
    def i64_le_u(self): return self.op(0x58)
    def i64_ge_u(self): return self.op(0x5A)
    def i64_add(self):  return self.op(0x7C)
    def i64_sub(self):  return self.op(0x7D)
    def i64_mul(self):  return self.op(0x7E)
    def i64_div_u(self): return self.op(0x80)
    def i64_rem_u(self): return self.op(0x82)
    def i64_and(self):  return self.op(0x83)
    def i64_or(self):   return self.op(0x84)
    def i64_shl(self):  return self.op(0x86)
    def i64_shr_u(self): return self.op(0x88)
    def i32_wrap_i64(self):     return self.op(0xA7)
    def i64_extend_i32_s(self): return self.op(0xAC)
    def i64_extend_i32_u(self): return self.op(0xAD)
    def i64_trunc_f64_s(self):  return self.op(0xB0)
    def f64_convert_i64_u(self): return self.op(0xBA)

    def f64_eq(self):  return self.op(0x61)
    def f64_ne(self):  return self.op(0x62)
    def f64_lt(self):  return self.op(0x63)
    def f64_gt(self):  return self.op(0x64)
    def f64_le(self):  return self.op(0x65)
    def f64_ge(self):  return self.op(0x66)
    def f64_abs(self):   return self.op(0x99)
    def f64_neg(self):   return self.op(0x9A)
    def f64_ceil(self):  return self.op(0x9B)
    def f64_floor(self): return self.op(0x9C)
    def f64_trunc(self): return self.op(0x9D)
    def f64_sqrt(self):  return self.op(0x9F)
    def f64_add(self):   return self.op(0xA0)
    def f64_sub(self):   return self.op(0xA1)
    def f64_mul(self):   return self.op(0xA2)
    def f64_div(self):   return self.op(0xA3)
    def f64_min(self):   return self.op(0xA4)
    def f64_max(self):   return self.op(0xA5)
    def f64_convert_i32_s(self): return self.op(0xB7)
    def f32_demote_f64(self):    return self.op(0xB6)
    def f64_promote_f32(self):   return self.op(0xBB)
    def i32_trunc_f64_s(self):   return self.op(0xAA)

    def encode_body(self) -> bytes:
        hdr = bytearray()
        hdr.extend(uleb(len(self.locals_spec)))
        for cnt, ty in self.locals_spec:
            hdr.extend(uleb(cnt))
            hdr.append(ty)
        return bytes(hdr) + bytes(self.code) + b"\x0B"

