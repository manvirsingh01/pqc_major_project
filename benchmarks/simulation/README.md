# Simulated benchmark suite

**Everything here is SIMULATION.** Simulator time and simulated memory, never physical timing, energy or a hardware minimum.

The suite benchmarks every simulated device, with PQC and classical side by side, and keeps every byte the simulated microcontrollers printed.

| Device | Simulator | Clock model | What runs |
|---|---|---|---|
| ESP32 | Espressif QEMU `-icount shift=2` | instructions × 4 ns (≈250 MHz at IPC 1) | Stage A primitives, D firmware verify, B primitives + 1 Hz sensor task |
| ESP32 networked | Espressif QEMU `-icount shift=2` | instructions × 4 ns; idle waits for the real-time host gateway follow host time | Stage C 100 sessions, Stage E 1000 sessions + 10 interruptions |
| Cortex-M4 64 MHz, 256 KiB | Renode | instructions at IPC 1 | A + D, 3 boots |
| Cortex-M0+ 48 MHz, 32 KiB | Renode | instructions at IPC 1 | per-role images; signing does not fit 32 KiB (recorded), also run at 64 KiB |
| RV32IMAC 160 MHz, 400 KiB | Renode | instructions at IPC 1 | A + D, 3 boots |
| Arduino Uno R3 | simavr | AVR core cycles | classical only; PQC UNSUPPORTED (`experiments/boundaries/unor3-pqc.json`) |

The Renode profiles are fabricated (a core, a clock and a RAM size), not real boards.

## Run

```sh
make bench-sim          # full suite, ~15 min (python3 scripts/sim_benchmark_suite.py run)
make bench-sim-smoke    # 2-minute pipeline check into build/suite-smoke/ (touches nothing here)
python3 scripts/sim_benchmark_suite.py run --only renode-cm4-256k      # one device
make dashboard          # live progress and every result: Benchmarks tab
```

- **Definition.** The suite is defined in `suite.json` (devices, repetitions, boots). The ESP32 image has its repetitions compiled in (10 warm-ups + 100 iterations).
- **Order.** Virtual-time simulators (Renode, simavr, QEMU icount) run in parallel. The networked ESP32 runs alone at the end, because it talks to a real-time host gateway.

## Output: `results/<suite>_<UTC>_<id>/`

| File | Contents |
|---|---|
| `devices/<device>/<run>/` | byte-for-byte copy of each run folder: `transcript.log` (every UART line), `records.jsonl`, `events.csv`, `manifest.json`, `summary.json`, `renode.log` / `gateway_events.jsonl` |
| `records.csv` | every RESULT line from every run, one row per iteration (warm-ups flagged); extra fields kept as JSON |
| `events.csv` | every INFO line (boot, start/done, schedule, errors, sensor, ...) |
| `summary.csv` | per device × configuration × stage × operation: n, failures, 95 % failure bound, min/median/mean/p95/p99/max, stdev, CV, per-boot medians, cycles, stack median/max, heap |
| `comparison.csv` | PQC vs P-256 per device (device-side and responder-side key agreement, keygen, sign, verify, peak stack) |
| `memory.csv` | per run: RAM size, static RAM, peak stack, image size, outcome, ELF hash |
| `progress.jsonl` | what ran when (the dashboard follows it live) |
| `plan.json`, `suite_manifest.json`, `REPORT.md` | definition, host, every run with its outcome; human-readable summary |

The original run folders stay in `results/raw/` and are never modified. Suite folders are created exclusively and their files are never rewritten.

## Known simulator issues fixed while building this (2026-12-04)

1. **QEMU timing followed the host.** In wall-clock mode QEMU's CCOUNT follows host time, so ESP32 numbers measured the host's JIT: ML-KEM keygen showed 2.27 M "cycles" on the first iteration and 168 k after warm-up. `-icount` makes the time deterministic.
   - On the real ESP32, every operation takes 1.3–1.46× the icount figure. The old wall-clock mode was off by 8–10×.
   - icount runs are labelled `esp32-qemu-icount` and are never pooled with wall-clock runs.
   - icount is now the default for the networked image too. In wall mode it missed a sensor deadline (40 ms) under host load; under icount all gates pass with 0 misses.
2. **Probes read after the correctness check.** `shared/bench.c` read cycles and stack *after* the correctness check, so `ECDH-P256 shared` cycles included the peer's check ECDH (exactly 2× its time). `t_ns` was always correct. This is fixed, and `tests/test_bench_probe.py` guards it.
   - Suite `sim-full-benchmark_20261204T140454Z_57e25ca8` was stopped for this and is kept as the pre-fix record.
   - Hardware runs flashed before the fix carry the 2× cycles.
3. **Renode RISC-V hangs.** Renode 1.17.1's RISC-V model hangs when a memory region is not a multiple of 4 KiB, so RV32 RAM sizes use 4 KiB steps.
   - Separately, a stack overflow below RAM aborts the simulated machine but leaves Renode alive. The runner now detects both cases instead of waiting.
