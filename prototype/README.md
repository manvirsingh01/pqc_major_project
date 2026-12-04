# How small can an IoT device be and still run PQC?

A benchmark suite that measures post-quantum cryptography (PQC) on resource-constrained IoT
hardware, from a 32 MHz Cortex-M0+ with 20 KB of RAM up to a 240 MHz ESP32. It measures
key establishment (**ML-KEM**, FIPS 203) and signatures (**ML-DSA**, FIPS 204) for the
two IoT use cases in the proposal (`Untitled document.pdf`):

- **secure wireless communication**: an authenticated key-exchange handshake, in two variants;
- **firmware verification**: hash a firmware image in flash, then verify its signature.

Every result is compared with classical cryptography (X25519 / Ed25519) on the same device,
built with the same compiler flags.

## Metrics and how each is measured

| Metric | Method |
|---|---|
| Execution time | Per operation (keygen, encaps/decaps, sign/verify), plus per handshake and per firmware check. Uses the CPU cycle counter where the chip has one (DWT on Cortex-M3/M4, CCOUNT on ESP32), otherwise a 1 MHz timer (Cortex-M0+). Reports mean, sd, min and max over N iterations, after a warm-up. |
| Memory use | **Peak stack**: the harness runs on a stack it allocates, paints it with a pattern before each operation and finds the deepest overwritten word afterwards. **Heap**: PQClean's SHAKE contexts are routed through a tracking allocator. **Buffers**: key, ciphertext and signature sizes. **Flash**: `tools/sizes.py` builds once per algorithm and subtracts a baseline build without it. |
| Energy | **Measured**: an energy firmware variant runs each operation back to back for 2 s with a marker GPIO held high. `tools/energy.py` integrates a PPK2 or Joulescope current trace over those windows. **Estimated**: time × datasheet current, used until you have traces and labelled as an estimate in the report. |
| Communication overhead | Device-reported handshake byte counts, plus `tools/comm.py`'s model of fragmentation, airtime, radio energy and LoRaWAN duty-cycle limits over BLE, 802.15.4/6LoWPAN, LoRaWAN SF7/SF12 and Wi-Fi. |
| Reliability | Every timed iteration is checked: shared secrets must match and signatures must verify. Negative tests check that a modified ciphertext yields a different key and that a modified signature or message is rejected. Load variants repeat the run under 30 % background CPU load (timer interrupt or RTOS task). |
| Minimum workable configuration | `tools/analyze.py` checks every board against `tools/config/limits.toml`: 100 % success, time limits, and RAM and flash budgets that leave room for the application. It then reports the smallest board that qualifies for each use case, and why the smaller boards fail. |

## Layout

```
lib/pqclean/       vendored PQClean "clean" ML-KEM-512/768/1024, ML-DSA-44/65/87 (see VENDORED.md)
lib/monocypher/    vendored Monocypher: X25519, Ed25519 (classical baseline)
lib/benchcore/     portable C harness: registry, timing, stack/heap metering, scenarios, output
src/               Arduino entry point + per-family HAL (ESP32, RP2040, STM32)
host/              host HAL + CLI runner (macOS/Linux)
tests/             C unit tests, fwsign round-trip test
tools/             collect / sizes / energy / comm / analyze (Python ≥ 3.11), fwsign (C)
tools/config/      boards.toml (specs), limits.toml (pass criteria), links.toml (radio models)
results/           raw runs (results/raw/*.jsonl), sizes-*.json, energy-*.json, report.md
```

## Quick start (no hardware)

```sh
make test          # C unit tests (sizes vs FIPS 203/204, round trips, stack meter), fwsign, Python tests
make bench         # full benchmark on this computer -> results/raw/host-<time>.jsonl
make report        # -> results/report.md, results/summary.csv
python3 tools/comm.py --link lorawan_sf12 --link ble_dle   # handshake cost over radios
```

Host builds run the benchmark on a pthread whose stack the harness allocates, so stack metering
works the same way as on devices.

## Running on devices

```sh
python3 -m venv .venv && .venv/bin/pip install -r tools/requirements.txt
.venv/bin/pio run -e nucleo_f446re -t upload
.venv/bin/python tools/collect.py --port /dev/cu.usbmodemXXXX --board nucleo_f446re
.venv/bin/python tools/sizes.py -e nucleo_f446re        # per-algorithm flash/RAM (no board needed)
.venv/bin/python tools/analyze.py --plots
```

The firmware runs once at boot and prints one JSON record per line, prefixed with `@@`. Send `r`
over serial to run it again; `collect.py` does this itself if it hears nothing. Pass `--reset` to
reset ESP32 boards through RTS.

| Env | Board | Core / clock | RAM / flash |
|---|---|---|---|
| `esp32dev` | ESP32 DevKitC | Xtensa LX6, 240 MHz | 520 KB / 4 MB |
| `esp32c3` | ESP32-C3 DevKitM-1 | RISC-V, 160 MHz | 400 KB / 4 MB |
| `pico` | Raspberry Pi Pico | Cortex-M0+, 133 MHz | 264 KB / 2 MB |
| `nucleo_f446re` | STM32F446RE | Cortex-M4F, 180 MHz | 128 KB / 512 KB |
| `nucleo_l476rg` | STM32L476RG | Cortex-M4F, 80 MHz | 128 KB / 1 MB |
| `nucleo_g071rb` | STM32G071RB | Cortex-M0+, 64 MHz | 36 KB / 128 KB |
| `nucleo_l073rz` | STM32L073RZ | Cortex-M0+, 32 MHz | 20 KB / 192 KB |

Variants: `esp32dev_energy` (energy windows), `esp32dev_load30` and `nucleo_f446re_load30`
(30 % background load). Any build option in `lib/benchcore/include/bench_config.h` can be set
per environment in `platformio.ini`.

An algorithm whose measured stack need (from the host build) exceeds the stack available on a
board is reported as `skipped: stack_estimate` instead of crashing the board. That result is
itself data for the minimum-configuration question. Build with `-D BENCH_IGNORE_STACK_ESTIMATES=1`
to try anyway; the stack meter then flags an overflow.

### Energy measurement

1. Flash an energy variant (`-D BENCH_ENERGY_MS=2000`). The marker GPIO is set per env (`BENCH_MARKER_PIN`).
2. Power the board from a PPK2 (source-meter mode) or a Joulescope, and wire the marker pin to the logic input (PPK2 D0).
3. Record current while `collect.py` captures the run, then export the trace as CSV.
4. Run `python3 tools/energy.py --trace trace.csv --log results/raw/<run>.jsonl --voltage 3.3`
   (add `--preset joulescope` or the column options for other exports).

On Nucleo boards, measure through the IDD jumper (see the board user manual) so the ST-Link is not included.

### Firmware signing tool

```sh
build/host/fwsign keygen ML-DSA-44 keys/vendor
build/host/fwsign sign ML-DSA-44 keys/vendor.sk firmware.bin firmware.manifest
build/host/fwsign verify keys/vendor.pk firmware.bin firmware.manifest
```

The tool uses the same digest (SHAKE256, 64 bytes) and the same verification as the device-side
firmware scenario.

## Scenario definitions

- **ephemeral** (mutual authentication, like TLS 1.3). The device generates an ephemeral KEM key
  and sends it with an ML-DSA signature. The server replies with the ciphertext and its own
  signature over the transcript. The device verifies that signature, decapsulates and derives the
  key. Device work: KEM keypair + sign + verify + decaps.
- **static** (server KEM key pre-provisioned, like KEMTLS). The device encapsulates to the server's
  key, signs and derives the key. The server proves it holds the key with a 32-byte confirmation
  tag. Device work: encaps + sign.

Public keys are pre-provisioned; no certificate chain is sent. `tools/comm.py --certs N` models
the bytes that certificates would add. Only the device's computation is timed. The server side
runs untimed on the same chip, so each session is verified end to end.

## Limitations to keep in mind

- The algorithms are PQClean's portable C reference code. Optimised implementations (for example
  pqm4's assembly for Cortex-M4) are much faster and use less stack. Adding one means a new
  registry entry in `lib/benchcore/src/algs.c`.
- STM32 boards have no TRNG enabled in this HAL. They use a SHAKE256 DRBG seeded from the chip
  UID and timing jitter, which is fine for timing but **not secure**. The `hello` record says so.
- The energy figures for boards without a trace are estimates from datasheet currents.
- The radio figures are a first-order model, not over-the-air measurements.
