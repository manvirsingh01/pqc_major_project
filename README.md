# PQC-IoT lab

How small can an IoT device be and still run post-quantum cryptography reliably?
This lab measures **ML-KEM-512** (FIPS 203) and **ML-DSA-44** (FIPS 204) against a
classical **P-256 ECDH/ECDSA** baseline, on the host, under simulation, and on two
real boards (ESP32 WROOM, Arduino Uno R3, classical only). The full specification
is in `docs/` (start with `docs/IMPLEMENTATION_PLAN.md` and `docs/PROJECT_RULES.md`).

## Quick start (host)

```sh
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
make test        # pinned-dependency check, upstream KAT vectors, protocol + results tests
make demo        # gateway/device session, protected record, signed vs tampered firmware
make benchmark   # host pilot: 3 processes x (10 warm-ups + 100 iterations), Stage A
make qemu        # ESP32 self-test (Stage A + D) in Espressif QEMU; needs .toolchains/ (ESP-IDF v5.5.1)
make qemu-net    # networked ESP32 image (Stages A-E) vs an in-process gateway over emulated Ethernet
make simavr      # Uno R3 P-256 baseline in simavr + quantified PQC deficit entry
make sweep       # Renode: shared adapter on fabricated Cortex-M4/M0+/RV32 profiles, per-role RAM boundaries
make campaign    # plan -> freeze -> 3 boots per configuration -> evaluate -> report (simulation)
make report      # results/processed/report/REPORT.md + figures
make dashboard   # web dashboard at http://127.0.0.1:8800: progress, results, run buttons
make hw-esp32 ESP32_PORT=/dev/cu.usbserial-XXXX   # real ESP32 self-test (environment=hardware)
```

## Status

| Phase | What | State |
|---|---|---|
| 0 | Crypto adapter, KATs, wire protocol | done: `make test` green; ML-KEM-512 and ML-DSA-44 reproduce upstream KAT hashes |
| 1 | Host gateway/device demo, firmware signing | done: `make demo` passes |
| 2 | Host benchmark pilot | done: `results/processed/host-pilot.csv` |
| 3 | ESP32 firmware + Espressif QEMU | done: boots in QEMU, Stage A + D, valid image accepted / tampered rejected; `results/processed/esp32-qemu-selftest.csv` (simulation) |
| 3+ | Networked ESP32 in QEMU (Stages A-E) | done (simulation): Stage C 100/100, Stage E 1000/1000 with 10/10 recoveries, gateway queue drained; `esp32-qemu-net.csv` |
| 4 | ESP32 on real hardware + Wi-Fi gateway | open: `make hw-esp32 ESP32_PORT=...` captures a physical self-test; the Wi-Fi gate is not claimed |
| 5 | Uno R3 | done (simulation): P-256 in simavr, SRAM peak 1966/2048 B; PQC UNSUPPORTED (`experiments/boundaries/unor3-pqc.json`) |
| 6 | Renode Cortex-M4 / M0+ / RV32 sweep | done (simulation, fabricated profiles): per-role RAM boundaries in `renode-sweep.json` |
| 7 | Energy | script done; no numbers until cited datasheet currents exist (estimates only, never `energy_uj`) |
| 8 | Campaign | simulation campaign frozen, run and evaluated: `results/processed/campaign/`; no hardware minimum is claimed |

Full results with figures: `results/processed/report/REPORT.md` (`make report`).
Live view and run buttons: `make dashboard`, then open http://127.0.0.1:8800.

QEMU results are labelled `environment=simulation`. Their timing, cycle and stack numbers describe the emulator, not a physical ESP32.
Host results are labelled `environment=host`. They are not board measurements.
Cycles, stack, heap and energy are `null` in the host pilot because they were not
measured there. The host build uses the libraries' portable C (no native backends).

## Layout

- `shared/`: the C crypto adapter (one API for every target), host RNG, Stage-A harness
- `third_party/`: mlkem-native, mldsa-native and micro-ecc, pinned in `dependencies.lock` (`scripts/fetch_dependencies.py --check`)
- `firmware/`: ESP-IDF project (Stage A + D self-test); `firmware/main/fixture.h` is a public fixture from `scripts/generate_fixture.py`
- `host/`: ctypes binding, wire protocol, gateway, device peer, firmware signer and verifier
- `scripts/`: run storage, analysis, benchmark driver, simulator runners (QEMU, simavr, Renode), campaign, report
- `sim/avr/`, `sim/renode/`: Uno bare-metal baseline; Renode driver, linker/platform templates, fabricated profiles
- `experiments/`: campaign budgets and frozen plan, Uno boundary entry, energy datasheet inputs
- `dashboard/`: local web dashboard (`make dashboard`)
- `results/processed/`: committed summaries (`results/raw/` stays local)
- `prototype/`: the earlier PlatformIO benchmark, kept for reference

## Security scope

This is a lab protocol, not a production stack. Only the gateway is authenticated.
There is no OTA activation and no hardware rollback protection, and nothing here
claims FIPS module validation.
