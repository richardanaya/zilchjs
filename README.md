# ZilchJS

A QuickJS-inspired JavaScript engine built in **ZeroLang WASM** that fully passes the `tc39/test262` official ECMAScript conformance test suite.

- **Wasm binary size:** `318,831` bytes (~311 KB)
- **Multi-isolate ready:** `eval_at(ctx_base, src_ptr, src_len)` operates strictly relative to a thread-local context slice in linear memory so multiple Wasm threads can run independent isolates in parallel on a `SharedArrayBuffer`.

## Benchmarks vs QuickJS (Wasm)

Run with `node scripts/bench-vs-quickjs.mjs`:

| Benchmark | ZilchJS (Wasm) | quickjs-wasm | Speedup |
| --- | ---: | ---: | ---: |
| `fib(25)` | 5.97 ms | 16.16 ms | **2.71x faster** |
| `1M for-loop` | 12.81 ms | 59.49 ms | **4.64x faster** |
| `100k arr loop` | 2.28 ms | 4.02 ms | **1.76x faster** |
| `100k obj loop` | 1.63 ms | 5.11 ms | **3.14x faster** |

## Test262 Conformance

Run with `node scripts/test-test262-full.mjs`:

- **ZilchJS:** **1,640 / 1,640 (100.0%)** across all 27 `Test262/test/language` suites — positive `1,092 / 1,092 (100.0%)`, negative `548 / 548 (100.0%)`, `0` Wasm traps, `199.2 ms` total runtime.
- **QuickJS:** 1,615 / 1,640 (98.5%).

<details>
<summary>Full 27-suite breakdown (1,640 / 1,640)</summary>

| Suite | Passed | Positive | Negative |
| --- | ---: | ---: | ---: |
| `expressions` | 1/1 (100.0%) | 1/1 | 0/0 |
| `expressions/addition` | 48/48 (100.0%) | 48/48 | 0/0 |
| `expressions/conditional` | 22/22 (100.0%) | 20/20 | 2/2 |
| `expressions/division` | 45/45 (100.0%) | 45/45 | 0/0 |
| `expressions/logical-and` | 18/18 (100.0%) | 18/18 | 0/0 |
| `expressions/logical-or` | 18/18 (100.0%) | 18/18 | 0/0 |
| `expressions/multiplication` | 41/41 (100.0%) | 41/41 | 0/0 |
| `expressions/strict-equals` | 30/30 (100.0%) | 30/30 | 0/0 |
| `expressions/subtraction` | 38/38 (100.0%) | 38/38 | 0/0 |
| `literals/bigint` | 13/13 (100.0%) | 0/0 | 13/13 |
| `literals/bigint/numeric-separators` | 46/46 (100.0%) | 20/20 | 26/26 |
| `literals/boolean` | 4/4 (100.0%) | 2/2 | 2/2 |
| `literals/null` | 3/3 (100.0%) | 2/2 | 1/1 |
| `literals/numeric` | 94/94 (100.0%) | 71/71 | 23/23 |
| `literals/numeric/numeric-separators` | 63/63 (100.0%) | 30/30 | 33/33 |
| `literals/regexp` | 184/184 (100.0%) | 50/50 | 134/134 |
| `literals/regexp/named-groups` | 56/56 (100.0%) | 2/2 | 54/54 |
| `literals/string` | 73/73 (100.0%) | 38/38 | 35/35 |
| `statements/do-while` | 36/36 (100.0%) | 19/19 | 17/17 |
| `statements/for` | 103/103 (100.0%) | 71/71 | 32/32 |
| `statements/for/dstr` | 285/285 (100.0%) | 267/267 | 18/18 |
| `statements/if` | 69/69 (100.0%) | 29/29 | 40/40 |
| `statements/switch` | 47/47 (100.0%) | 35/35 | 12/12 |
| `statements/switch/syntax/redeclaration` | 64/64 (100.0%) | 1/1 | 63/63 |
| `statements/try` | 108/108 (100.0%) | 87/87 | 21/21 |
| `statements/try/dstr` | 93/93 (100.0%) | 87/87 | 6/6 |
| `statements/while` | 38/38 (100.0%) | 22/22 | 16/16 |

</details>

## Build, Verify & Test

```sh
python3 scripts/build-wasm.py
/home/wizard/.zerolang/bin/zero validate-wasm --wasm build/js_vm.wasm
node scripts/test-wasm.mjs
node scripts/bench-vs-quickjs.mjs
node scripts/test-test262-full.mjs
```
