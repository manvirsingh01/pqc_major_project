# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A research benchmark answering "how small can an IoT device be and still run PQC reliably?" (proposal: `Untitled document.pdf`). It measures ML-KEM (FIPS 203) and ML-DSA (FIPS 204) against an X25519/Ed25519 baseline on boards from a 20 KB-RAM Cortex-M0+ to an ESP32. Metrics: time, peak stack/heap/flash, energy, message size, reliability, and the minimum workable configuration. README.md has the methodology.

## Commands

```sh
make test                      # C unit tests + fwsign round trip + Python tool tests (run after any change)
make bench                     # host benchmark -> results/raw/host-<time>.jsonl (via tools/collect.py --stdin)
make report                    # tools/analyze.py -> results/report.md, results/summary.csv
build/host/pqcbench -n 5 -f ML-KEM-512,Ed25519   # quick filtered host run (-h for options)
python3 -m unittest discover -s tools/tests -t tools -k TestComm   # one Python test class
.venv/bin/pio run -e nucleo_l073rz                # firmware build (PlatformIO lives in .venv)
.venv/bin/pio run -e <env> -t upload && .venv/bin/python tools/collect.py --port <port> --board <env>
.venv/bin/python tools/sizes.py -e <env>          # per-algorithm flash/RAM deltas -> results/sizes-<env>.json
```

There is no single-test selector for the C tests: `tests/test_main.c` is one binary. Comment out calls in `main()` or add a filter if needed.

## Architecture

The same harness, `lib/benchcore`, is plain C99 and runs on the host (via the Makefile) and on every board (via PlatformIO/Arduino). It talks to the platform only through the `bhal_*` functions declared in `lib/benchcore/include/bench.h`:
- `host/hal_host.c`: macOS/Linux
- `src/hal_arduino.cpp`: one `#if` section each for ESP32, RP2040 and STM32. Adding a board family means adding a section there and an env in `platformio.ini`.

Key design points that span files:
- **Dedicated measured stack.** `bench_main()` asks `bhal_run_on_stack()` to run the whole suite on a stack the HAL allocates, so the bounds are known exactly. Per platform that means a pthread with a custom stack (host), a static FreeRTOS task (ESP32) or a naked-asm stack switch (`arm_call_on_stack`, Cortex-M). `stackmeter.c` paints that stack before each op and scans it afterwards. Anything that changes the call depth between `stackmeter_paint()` and the op shifts results by up to `BENCH_STACK_MARGIN`.
- **Algorithm registry** (`algs.c`): uniform `bench_kem_t`/`bench_sig_t` tables, compiled in or out with `BENCH_<ALG>` macros (`bench_config.h`). X25519 is wrapped as a DHKEM-style KEM so it is comparable op for op. `est_stack` values are host-measured peaks. The harness skips an algorithm (status `skipped: stack_estimate`) when the device's free stack is smaller. If you change the PQ code or the compiler, re-measure on the host and update them.
- **Scenarios** (`scenarios.c`): `ephemeral` and `static` handshakes time only the device's side; the server side runs untimed on the same chip so each session is checked end to end. `tools/comm.py` must compute the same tx/rx byte counts. `analyze.py` cross-checks them and reports any mismatch.
- **Output protocol.** Records are single-line JSON prefixed with `@@` (`out.c`, built without printf because newlib-nano lacks 64-bit and float formatting). Record types: `hello`, `op`, `alg`, `session`, `fw`, `energy_window`, `sample`, `error`, `done`. `tools/pqcbench/records.py` parses them. If you add or rename a field, update `analyze.py` and bump `BENCH_PROTOCOL_VERSION`.
- **Arena.** Key, ciphertext and signature buffers come from one heap arena sized by `bench_arena_need()` to the largest enabled algorithm or scenario, so small boards only pay for what is compiled in.
- **Python tools** (`tools/pqcbench/`, stdlib only except pyserial and optional matplotlib, Python ≥ 3.11 for `tomllib`). `analyze.py` joins runs (latest per board; a run with workload > 0 gets the key `board@loadN`) with `sizes-*.json`, `energy-*.json` and `tools/config/*.toml`. Board keys in `boards.toml` must equal PlatformIO env names, because `BENCH_BOARD` is `${PIOENV}`.

## Conventions and gotchas

- `lib/pqclean` and `lib/monocypher` are vendored and must stay unmodified, except for the one `bench_alloc.h` include in `fips202.c` (see VENDORED.md). PQClean's per-scheme headers share names (`params.h`, `api.h`), so include them as `"ml-kem-512/api.h"`. Never add scheme directories to the include path.
- All firmware builds use `-O2` (the Arduino default `-Os` is unflagged in `platformio.ini`) so differences come from the hardware. Keep host and device flags comparable.
- Timing must never include painting, negative tests, yields or server-side work. Follow the `TIMED`/`DEVICE_STEP` macro pattern.
- STM32 uses an insecure SHAKE DRBG (benchmark only). Keep `bhal_rng_name()` honest about that.
- `results/` is research output and is meant to be committed. `build/`, `.pio/` and `.venv/` are not.
