# zerolang-js-wasm

A Data-Oriented Design (DOD), QuickJS-inspired JavaScript engine built in **ZeroLang Wasm32** (`wasm32-core`) and verified with `zero 0.18.0`.

## Phase 1a (Current)
- **SoA Lexer** (`lex`): scans UTF-8 JS source into flat Structure-of-Arrays token buffers (`tok_kind: u8[]`, `tok_off: u32[]`, `tok_len: u32[]`, `tok_num: f64[]`).
- **Direct-to-Bytecode Pratt Compiler** (`compile_expr`): compiles JS expressions into a dense bytecode stream + `f64` constant pool with zero heap AST allocations.
- **Split-Stack Bytecode VM** (`vm_exec`): executes bytecode on a DOD split value stack (`tag_stack: u8[]`, `val_stack: f64[]`) with no NaN-boxing bit-masking overhead.
- **Supported JS (Phase 1a):**
  - Literals: `number` (`f64`, decimal/float), `boolean` (`true`, `false`), `null`, `undefined`
  - Operators: `+`, `-`, `*`, `/`, `%`, unary `-`, `+`, `!`, `===`, `!==`, `<`, `<=`, `>`, `>=`, `&&`, `||`, `?:`, grouping `(...)`
- **Multi-isolate ready:** `eval_at(ctx_base, src_ptr, src_len)` operates strictly relative to a thread-local context slice in linear memory so multiple Wasm threads can run independent isolates in parallel on a `SharedArrayBuffer`.

## Build, Verify & Test

```sh
python3 scripts/build-wasm.py
/home/wizard/.zerolang/bin/zero validate-wasm --wasm build/js_vm.wasm
node scripts/test-wasm.mjs
```
