#!/usr/bin/env python3
"""
Packs each standalone pure leaf into a 1-page wasm32-core module,
proves it with `zero verify-wasm-leaf`, and writes manifest.json (zerolang-manifest-v2).
"""
import hashlib
import json
import os
import subprocess
import tempfile

from engine.wasm_emit import uleb, I32, F64
from engine.leaves import (
    build_leaf_is_ws, build_leaf_is_digit, build_leaf_is_ident_start,
    build_leaf_is_ident_part, build_leaf_is_truthy, build_leaf_emit_u8, build_leaf_patch_u16,
    build_leaf_find_local, build_leaf_find_upval, build_leaf_proto_lookup,
    build_leaf_alloc_obj, build_leaf_set_fn_pc, build_intern_ident,
    build_str_alloc, build_str_concat, build_str_eq, build_gc_mark,
)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ZERO = "/home/wizard/.zerolang/bin/zero"

def section(sec_id: int, payload: bytes) -> bytes:
    return bytes([sec_id]) + uleb(len(payload)) + payload

def pack_single_leaf(name: str, fn) -> bytes:
    ps, rs = fn.params, fn.results
    type_sec = b"\x01\x60" + uleb(len(ps)) + bytes(ps) + uleb(len(rs)) + bytes(rs)
    func_sec = b"\x01\x00"
    mem_sec  = b"\x01\x01\x01\x01"  # 1 page (within zerolang-wasm32-leaf-v1 ceiling)
    nb = name.encode()
    exp_sec  = b"\x02\x06memory\x02\x00" + uleb(len(nb)) + nb + b"\x00\x00"
    body = fn.encode_body()
    code_sec = b"\x01" + uleb(len(body)) + body
    return (
        b"\x00asm\x01\x00\x00\x00"
        + section(1, type_sec)
        + section(3, func_sec)
        + section(5, mem_sec)
        + section(7, exp_sec)
        + section(10, code_sec)
    )

def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        h.update(f.read())
    return "sha256:" + h.hexdigest()

def main():
    leaves = [
        ("leaf_is_ws",          build_leaf_is_ws()),
        ("leaf_is_digit",       build_leaf_is_digit()),
        ("leaf_is_ident_start", build_leaf_is_ident_start()),
        ("leaf_is_ident_part",  build_leaf_is_ident_part()),
        ("leaf_is_truthy",      build_leaf_is_truthy()),
        ("leaf_emit_u8",        build_leaf_emit_u8()),
        ("leaf_patch_u16",      build_leaf_patch_u16()),
        ("leaf_find_local",     build_leaf_find_local()),
        ("leaf_find_upval",     build_leaf_find_upval()),
        ("leaf_proto_lookup",   build_leaf_proto_lookup()),
        ("leaf_alloc_obj",      build_leaf_alloc_obj()),
        ("leaf_set_fn_pc",      build_leaf_set_fn_pc()),
        ("intern_ident",        build_intern_ident()),
        ("str_alloc",           build_str_alloc()),
        ("str_concat",          build_str_concat()),
        ("str_eq",              build_str_eq()),
        ("gc_mark",             build_gc_mark()),
    ]

    verified = []
    failed = []
    with tempfile.TemporaryDirectory() as td:
        for name, fn in leaves:
            wasm = pack_single_leaf(name, fn)
            p = os.path.join(td, f"{name}.wasm")
            with open(p, "wb") as f:
                f.write(wasm)
            res = subprocess.run([ZERO, "verify-wasm-leaf", "--wasm", p], capture_output=True, text=True)
            data = json.loads(res.stdout)
            if data.get("ok"):
                verified.append({"name": name, "bytes": len(fn.encode_body()), "sha256": data["leaf"]["sha256"]})
            else:
                failed.append({"name": name, "code": data.get("code"), "message": data.get("message")})

    print(f"zero verify-wasm-leaf: {len(verified)}/{len(leaves)} leaves proved")
    for f in failed:
        print(f"  NOTE {f['name']}: {f['code']} - {f['message']}")

    manifest = {
        "schema": "zerolang-manifest-v2",
        "target": "wasm32-core",
        "abi": "zerolang-wasm32-leaf-v1",
        "bundle_digest": sha256_file(os.path.join(ROOT, "build", "js_vm.wasm")),
        "mt_worker_digest": sha256_file(os.path.join(ROOT, "build", "js_mt_worker.wasm")),
        "tests_digest": sha256_file(os.path.join(ROOT, "tests", "public.json")),
        "intent_digest": sha256_file(os.path.join(ROOT, "intent.md")),
        "project_digest": sha256_file(os.path.join(ROOT, "project.json")),
        "verified_leaves": verified,
    }
    out = os.path.join(ROOT, "manifest.json")
    with open(out, "w") as mf:
        json.dump(manifest, mf, indent=2)
        mf.write("\n")
    print(f"Wrote {out}")

if __name__ == "__main__":
    main()
