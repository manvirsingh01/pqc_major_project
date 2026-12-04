# Simulating multiple different microcontrollers

Two real boards (ESP32, Uno) can't by themselves answer "how small can this
go" — that needs sweeping across many different architectures and memory
sizes. This project does that with simulators, and keeps every simulated
result clearly labeled `simulation`, never mixed into a hardware table.

## Two simulator backends

| Backend | Use for | Why |
|---|---|---|
| **Espressif QEMU** | The real compiled ESP32 image, functional cross-check against the physical board | Boots the actual `idf.py build` output; see HARDWARE_ESP32_GUIDE |
| **Renode** (renode.io, open source) | Every *other* simulated board profile — including boards you don't own | Ships ready platforms for many Cortex-M parts, nRF52, RISC-V boards, and lets you **fabricate a platform** (`.repl` file) with an arbitrary memory map, so "a hypothetical 64 KiB RAM / 256 KiB flash Cortex-M4 at 48 MHz" is a config file, not new silicon. Deterministic, instruction-count-based timing (more reproducible across platforms than wall clock). Fully scriptable headless (`renode --console -e "..."`), so the CLI drives it with no GUI. |

AVR support in Renode is partial; if a specific AVR profile needs more
fidelity than Renode gives, fall back to **SimAVR** behind the same backend
interface. Record which simulator backed which result in the output schema
— this is not optional metadata, it's provenance.

## Board catalogue for the simulated sweep

Feasibility ratings: **P** = strong primitive/endpoint candidate pending
port+measurement. **C** = constrained — serial-only, endpoint-only first,
reduce memory before adding networking. **B** = boundary/negative-control —
current application is not a plausible unchanged fit (like the Uno).

| Board / MCU | Arch | SRAM | Flash | Rating |
|---|---|---:|---:|---|
| ESP32-C3-DevKitM | RV32 single-core | 400 KB | module-dependent | P |
| ESP32-S3-DevKitC | Xtensa LX7 dual-core | 512 KB | module-dependent | P |
| Raspberry Pi Pico / Pico W | RP2040, dual M0+ | 264 KB | 2 MB | P |
| Raspberry Pi Pico 2 W | RP2350 (M33 or RV32) | 520 KB | 4 MB | P |
| nRF52840 DK | M4F | 256 KiB | 1 MiB | P |
| nRF52833 DK | M4F | 128 KiB | 512 KiB | C |
| nRF52832 DK | M4F | 64 KiB | 512 KiB | C |
| NUCLEO-F411RE | M4F | 128 KB | 512 KB | C |
| NUCLEO-L432KC | M4F | 64 KiB | 256 KiB | C |
| NUCLEO-H743ZI | M7 | 512 KiB+ | 2 MiB | P |
| Teensy 4.1 | M7 (i.MX RT1062) | 1,024 KB | 8 MB | P |
| Arduino Nano 33 IoT | SAMD21 M0+ | 32 KB | 256 KB | B |
| XIAO SAMD21 | M0+ | 32 KB | 256 KB | B |
| Arduino Uno R3 (cross-check) | AVR 8-bit | 2 KB | 32 KB | B — matches your real Uno |

This table is a starting set, not a purchase list: build and run one board
per architecture/resource tier first, then add nearby boundary
configurations once you see where PASS turns into FAIL.

Do not invent a family-wide RAM number from a chip's marketing name — record
the exact SKU/module suffix and its actual linker-visible RAM before
admitting a board to the campaign. A development kit can be physically
large while the MCU on it is tiny; board size says nothing about the
silicon's memory.

## Renode workflow

1. Write or copy a `.repl` platform description under `sim/renode/<board>.repl`
   (CPU core, clock, RAM region size, flash region size, a UART for capture).
2. Write a `.resc` script that loads the platform, loads the compiled ELF
   for that architecture, and starts execution headless.
3. Drive it from the CLI:
   ```sh
   python scripts/run_renode.py --platform sim/renode/nrf52840.repl --elf build/nrf52840/firmware.elf
   ```
   The runner captures UART output the same way `collect_serial.py` does for
   real hardware, parses the same `RESULT <json>` lines, and writes to
   `results/raw/sim_<board>_<timestamp>_<id>/` — same schema as a hardware
   run, `environment` field set to `simulation`.
4. Fabricating a smaller/larger memory profile is editing the `.repl`'s RAM/
   flash region sizes and re-running — this is the actual mechanism for the
   "make it as small as possible" sweep: shrink the fabricated RAM/flash
   until the firmware fails to link or fails at runtime, and record that
   boundary per BENCHMARK_METHODOLOGY's `FAIL_MEMORY` classification.

## What simulation can and cannot establish

Simulation is for: functional correctness (does this operation produce the
right answer on this architecture), control flow under memory pressure,
protocol error handling, and a first finding of where a build simply
doesn't fit (`FAIL_MEMORY` / `UNSUPPORTED` at link or boot time). It is
**not** evidence of physical timing, physical energy, or radio behavior —
a Renode/QEMU timing number is reported as `estimated`/`simulation` and
never substituted for a physical capture when deciding a minimum
configuration under BENCHMARK_METHODOLOGY. An artificial RAM limit inside a
simulator also does not reproduce every characteristic of physically
smaller silicon (static allocations, RTOS memory, memory-bank boundaries) —
report simulated-boundary results and physical-device results in separate
columns, never merged.

## Entropy in simulation

A simulation RNG — deterministic test vectors, or whatever the simulator's
default entropy source is — is never evidence of physical entropy quality.
Any board's port must still fail configuration rather than silently fall
back to a weak source if no reviewed RNG is wired up; this applies even in
simulation, where it's tempting to skip it because "it's not real anyway."
