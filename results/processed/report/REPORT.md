# PQC on constrained devices: results report

Question: what is the smallest configuration that reliably runs ML-KEM-512 + ML-DSA-44, compared with a P-256 baseline?

**Read this first.** Everything below except the host table and any `hardware` section is **simulation**: simulator time and simulated memory, on fabricated Renode profiles, Espressif QEMU and simavr. None of it is a physical timing, an energy figure, or a hardware minimum (PROJECT_RULES). Environments are never pooled into one number.

## 1. Operation latency (median, ms)

![latency](fig_latency.png)

| operation | ESP32 (QEMU, 240 MHz) | Cortex-M4 64 MHz (Renode) | Cortex-M0+ 48 MHz (Renode) | RV32IMAC 160 MHz (Renode) | ATmega328P 16 MHz (simavr) |
|---|---|---|---|---|---|
| ML-KEM-512 keygen | 0.494 | 9.2 | 18.2 | 5.1 | — |
| ML-KEM-512 encaps | 0.437 | 10.6 | 22.4 | 5.9 | — |
| ML-KEM-512 decaps | 0.440 | 13.3 | 28.3 | 7.3 | — |
| ML-DSA-44 keygen | 1.2 | 33.6 | — | 19.8 | — |
| ML-DSA-44 sign | 2.4 | 74.0 | — | 49.2 | — |
| ML-DSA-44 verify | 1.1 | 33.8 | — | 20.3 | — |
| ML-DSA-44+SHA-256 fw_verify_valid | 9.8 | 109 | — | 63.4 | — |
| ECDH-P256 keygen | 5.6 | 14.2 | 147 | 24.4 | 3,303 |
| ECDH-P256 shared | 5.5 | 14.2 | 147 | 24.5 | 3,307 |
| ECDSA-P256 sign | 5.8 | 15.2 | 150 | 25.4 | 3,365 |
| ECDSA-P256 verify | 6.2 | 18.2 | 168 | 29.1 | 3,847 |

Columns are simulated environments; `—` = not run on that platform (the Uno never builds PQC; the 32 KiB Cortex-M0+ nominal image cannot hold ML-DSA). 

Host pilot (environment `host`, measured on the development machine, different units of reality from the columns above):

| operation | median ms | p95 ms |
|---|---|---|
| ML-KEM-512 keygen | 0.021 | 0.022 |
| ML-KEM-512 encaps | 0.022 | 0.023 |
| ML-KEM-512 decaps | 0.012 | 0.013 |
| ML-DSA-44 keygen | 0.055 | 0.058 |
| ML-DSA-44 sign | 0.127 | 0.305 |
| ML-DSA-44 verify | 0.046 | 0.049 |
| ECDH-P256 keygen | 0.138 | 0.150 |
| ECDH-P256 shared | 0.140 | 0.159 |
| ECDSA-P256 sign | 0.162 | 0.181 |
| ECDSA-P256 verify | 0.149 | 0.159 |

## 2. Memory: smallest passing RAM per role (Renode pilot sweep)

![boundaries](fig_ram_boundaries.png)

![ram split](fig_ram_split.png)

| profile | role | passes at KiB | fails at KiB | resolution | static B | peak stack B |
|---|---|---|---|---|---|---|
| cm4-256k | kem | 20 | 19 | 1 | 3296 | 16340 |
| cm4-256k | verify | 32 | 31 | 1 | 32 | 32224 |
| cm4-256k | sign | 57 | 56 | 1 | 6320 | 51244 |
| cm4-256k | classical | 2 | 1 | 1 | 352 | 1540 |
| cm0p-32k | kem | 20 | 19 | 1 | 3296 | 16392 |
| cm0p-32k | verify | 32 | 31 | 1 | 32 | 32296 |
| cm0p-32k | sign | 57 | 56 | 1 | 6320 | 51416 |
| cm0p-32k | classical | 2 | 1 | 1 | 352 | 1612 |
| rv32-400k | kem | 20 | 16 | 4 | 3292 | 16352 |
| rv32-400k | verify | 32 | 28 | 4 | 28 | 32240 |
| rv32-400k | sign | 60 | 56 | 4 | 6316 | 51280 |
| rv32-400k | classical | 4 | — (smallest testable size passed) | 4 | 348 | 1468 |
| cm4-256k | all | 60 | 59 | 1 | 9912 | 51336 |
| cm0p-32k | all | 61 | 60 | 1 | 9912 | 51512 |
| rv32-400k | all | 60 | 56 | 4 | 9908 | 51328 |

## 3. Arduino Uno R3 (ATmega328P, 2 KiB SRAM)

P-256 baseline runs in simavr; PQC is **UNSUPPORTED** (never attempted, per the rules). Lower-bound deficits from the adapter's buffer sizes:

| role | needs ≥ B | deficit ≥ B |
|---|---|---|
| kem_device | 2432 | 384 |
| firmware_verification | 3732 | 1684 |
| device_signing | 4980 | 2932 |

## 4. Networked ESP32 (QEMU, emulated Ethernet, in-process gateway)

| stage | op | attempts | failures | failure upper95 | median ms | p95 ms |
|---|---|---|---|---|---|---|
| C | ML-KEM-512+ML-DSA-44 session | 100 | 0 | 0.0295 | 7.5 | 7.9 |
| E | ML-KEM-512+ML-DSA-44 session | 1000 | 0 | 0.0030 | 7.5 | 8.0 |
| E | ML-KEM-512+ML-DSA-44 session_interrupt_injected | 10 | 0 | 0.2589 | 2.3 | 3.5 |

## 5. Frozen-plan simulation campaign

Plan `/Users/manvirsingh/Developer/pqc/experiments/simulation/campaign-frozen.json` (sha256 `c8a853cb3524c5bd…`), frozen 2026-12-04T11:53:41+00:00. Only runs created after the freeze with the pinned ELF count.

![campaign](fig_campaign.png)

| configuration | decision | failing budget |
|---|---|---|
| renode-cm4-256k/kem/256k | PASS |  |
| renode-cm4-256k/kem/20k | PASS |  |
| renode-cm4-256k/kem/19k | FAIL_MEMORY | ram_bytes <= 19456 (stack reached the 64-byte guard band above .bss) |
| renode-cm4-256k/verify/256k | PASS |  |
| renode-cm4-256k/verify/32k | PASS |  |
| renode-cm4-256k/verify/31k | FAIL_MEMORY | ram_bytes <= 31744 (stack grew below the RAM origin 0x20000000: 24 unmapped addresses down to 0x1fffff90 in renode.log) |
| renode-cm4-256k/sign/256k | PASS |  |
| renode-cm4-256k/sign/57k | PASS |  |
| renode-cm4-256k/sign/56k | FAIL_MEMORY | ram_bytes <= 57344 (stack reached the 64-byte guard band above .bss) |
| renode-cm4-256k/classical/256k | PASS |  |
| renode-cm4-256k/classical/2k | PASS |  |
| renode-cm4-256k/classical/1k | FAIL_MEMORY | ram_bytes <= 1024 (stack grew below the RAM origin 0x20000000: 30 unmapped addresses down to 0x1fffff78 in renode.log) |
| renode-cm0p-32k/kem/32k | PASS |  |
| renode-cm0p-32k/kem/20k | PASS |  |
| renode-cm0p-32k/kem/19k | FAIL_MEMORY | ram_bytes <= 19456 (stack reached the 64-byte guard band above .bss) |
| renode-cm0p-32k/verify/32k | PASS |  |
| renode-cm0p-32k/verify/31k | FAIL_MEMORY | ram_bytes <= 31744 (stack grew below the RAM origin 0x20000000: 55 unmapped addresses down to 0x1fffff14 in renode.log) |
| renode-cm0p-32k/sign/32k | FAIL_MEMORY | ram_bytes <= 32768 (stack reached the 64-byte guard band above .bss) |
| renode-cm0p-32k/sign/57k | PASS |  |
| renode-cm0p-32k/sign/56k | FAIL_MEMORY | ram_bytes <= 57344 (stack reached the 64-byte guard band above .bss) |
| renode-cm0p-32k/classical/32k | PASS |  |
| renode-cm0p-32k/classical/2k | PASS |  |
| renode-cm0p-32k/classical/1k | FAIL_MEMORY | ram_bytes <= 1024 (stack grew below the RAM origin 0x20000000: 27 unmapped addresses down to 0x1fffff84 in renode.log) |
| renode-rv32-400k/kem/400k | PASS |  |
| renode-rv32-400k/kem/20k | PASS |  |
| renode-rv32-400k/kem/16k | FAIL_MEMORY | ram_bytes <= 16384 (stack reached the 64-byte guard band above .bss) |
| renode-rv32-400k/verify/400k | PASS |  |
| renode-rv32-400k/verify/32k | PASS |  |
| renode-rv32-400k/verify/28k | FAIL_MEMORY | ram_bytes <= 28672 (stack grew below the RAM origin 0x80000000: 807 unmapped addresses down to 0x7ffff37f in renode.log) |
| renode-rv32-400k/sign/400k | PASS |  |
| renode-rv32-400k/sign/60k | PASS |  |
| renode-rv32-400k/sign/56k | FAIL_MEMORY | ram_bytes <= 57344 (stack reached the 64-byte guard band above .bss) |
| renode-rv32-400k/classical/400k | PASS |  |
| renode-rv32-400k/classical/4k | PASS |  |
| renode-cm4-256k/all/256k | PASS |  |
| renode-cm4-256k/all/60k | PASS |  |
| renode-cm4-256k/all/59k | FAIL_MEMORY | ram_bytes <= 60416 (stack reached the 64-byte guard band above .bss) |
| renode-cm0p-32k/all/32k | FAIL_MEMORY | ram_bytes <= 32768 (stack reached the 64-byte guard band above .bss) |
| renode-cm0p-32k/all/61k | PASS |  |
| renode-cm0p-32k/all/60k | FAIL_MEMORY | ram_bytes <= 61440 (stack reached the 64-byte guard band above .bss) |
| renode-rv32-400k/all/400k | PASS |  |
| renode-rv32-400k/all/60k | PASS |  |
| renode-rv32-400k/all/56k | FAIL_MEMORY | ram_bytes <= 57344 (stack reached the 64-byte guard band above .bss) |
| esp32-qemu/kem | PASS |  |
| esp32-qemu/sign | PASS |  |
| esp32-qemu/verify | PASS |  |
| esp32-qemu/classical | PASS |  |
| unor3-simavr/classical | PASS |  |
| unor3/kem | UNSUPPORTED | ram_bytes <= 2048 (ML-KEM-512 keygen: adapter buffers alone need >= 2432 B, deficit >= 384 B before any stack or working memory) |
| unor3/verify | UNSUPPORTED | ram_bytes <= 2048 (ML-DSA-44 verify: adapter buffers alone need >= 3732 B, deficit >= 1684 B before any stack or working memory) |
| unor3/sign | UNSUPPORTED | ram_bytes <= 2048 (ML-DSA-44 sign: adapter buffers alone need >= 4980 B, deficit >= 2932 B before any stack or working memory) |

Smallest passing configuration per board and role (simulation, frozen plan):

| board | role | smallest PASS | adjacent failure |
|---|---|---|---|
| renode-cm0p-32k | all | renode-cm0p-32k/all/61k | renode-cm0p-32k/all/60k FAIL_MEMORY |
| renode-cm4-256k | all | renode-cm4-256k/all/60k | renode-cm4-256k/all/59k FAIL_MEMORY |
| renode-rv32-400k | all | renode-rv32-400k/all/60k | renode-rv32-400k/all/56k FAIL_MEMORY |
| renode-cm0p-32k | classical | renode-cm0p-32k/classical/2k | renode-cm0p-32k/classical/1k FAIL_MEMORY |
| renode-cm4-256k | classical | renode-cm4-256k/classical/2k | renode-cm4-256k/classical/1k FAIL_MEMORY |
| renode-rv32-400k | classical | renode-rv32-400k/classical/4k | —  |
| renode-cm0p-32k | kem | renode-cm0p-32k/kem/20k | renode-cm0p-32k/kem/19k FAIL_MEMORY |
| renode-cm4-256k | kem | renode-cm4-256k/kem/20k | renode-cm4-256k/kem/19k FAIL_MEMORY |
| renode-rv32-400k | kem | renode-rv32-400k/kem/20k | renode-rv32-400k/kem/16k FAIL_MEMORY |
| renode-cm0p-32k | sign | renode-cm0p-32k/sign/57k | renode-cm0p-32k/sign/56k FAIL_MEMORY |
| renode-cm4-256k | sign | renode-cm4-256k/sign/57k | renode-cm4-256k/sign/56k FAIL_MEMORY |
| renode-rv32-400k | sign | renode-rv32-400k/sign/60k | renode-rv32-400k/sign/56k FAIL_MEMORY |
| renode-cm0p-32k | verify | renode-cm0p-32k/verify/32k | renode-cm0p-32k/verify/31k FAIL_MEMORY |
| renode-cm4-256k | verify | renode-cm4-256k/verify/32k | renode-cm4-256k/verify/31k FAIL_MEMORY |
| renode-rv32-400k | verify | renode-rv32-400k/verify/32k | renode-rv32-400k/verify/28k FAIL_MEMORY |

## 6. Hardware

Environment `hardware`: a physical ESP32 ran the self-test image (one boot per run; resets are not power cycles).

| op | attempts | failures | median ms | p95 ms |
|---|---|---|---|---|
| A ML-KEM-512 keygen | 100 | 0 | 4.5 | 4.5 |
| A ML-KEM-512 encaps | 100 | 0 | 5.1 | 5.1 |
| A ML-KEM-512 decaps | 100 | 0 | 6.4 | 6.4 |
| A ML-DSA-44 keygen | 100 | 0 | 16.8 | 16.8 |
| A ML-DSA-44 sign | 100 | 0 | 38.1 | 85.8 |
| A ML-DSA-44 verify | 100 | 0 | 16.8 | 16.8 |
| A ECDH-P256 keygen | 100 | 0 | 44.9 | 44.9 |
| A ECDH-P256 shared | 100 | 0 | 45.1 | 45.1 |
| A ECDSA-P256 sign | 100 | 0 | 45.4 | 45.5 |
| A ECDSA-P256 verify | 100 | 0 | 51.3 | 52.8 |
| D ML-DSA-44+SHA-256 fw_verify_valid | 100 | 0 | 30.1 | 30.1 |
| D ML-DSA-44+SHA-256 fw_verify_tampered | 100 | 0 | 30.1 | 30.1 |
| B ML-KEM-512 keygen | 100 | 0 | 4.5 | 4.5 |
| B ML-KEM-512 encaps | 100 | 0 | 5.1 | 5.1 |
| B ML-KEM-512 decaps | 100 | 0 | 6.4 | 6.4 |
| B ML-DSA-44 keygen | 100 | 0 | 16.8 | 16.8 |
| B ML-DSA-44 sign | 100 | 0 | 40.2 | 106 |
| B ML-DSA-44 verify | 100 | 0 | 16.9 | 16.9 |
| B ECDH-P256 keygen | 100 | 0 | 44.9 | 44.9 |
| B ECDH-P256 shared | 100 | 0 | 45.1 | 45.1 |
| B ECDSA-P256 sign | 100 | 0 | 45.4 | 45.5 |
| B ECDSA-P256 verify | 100 | 0 | 51.5 | 52.5 |
| B sensor-1Hz job_response | 49 | 0 | 0.033 | 0.034 |

## 7. Complete simulated benchmark suite

Latest complete suite: `benchmarks/simulation/results/sim-full-benchmark_20261204T172235Z_397f7ae8/` (every UART line, event and iteration of every simulated device; full tables in its REPORT.md and the dashboard's Benchmarks tab). ESP32 here uses QEMU `-icount` (instruction-count time), unlike the wall-clock ESP32 column in section 1.

| device | metric | PQC | P-256 | PQC ÷ P-256 |
|---|---|---|---|---|
| ESP32 (Espressif QEMU, icount) | key agreement, device side | 8.172 ms | 67.548 ms | 0.121× |
| ESP32 (Espressif QEMU, icount) | key agreement, responder side | 3.868 ms | 67.548 ms | 0.0573× |
| ESP32 (Espressif QEMU, icount) | signature keygen | 12.944 ms | 33.750 ms | 0.3835× |
| ESP32 (Espressif QEMU, icount) | sign | 29.051 ms | 34.076 ms | 0.8525× |
| ESP32 (Espressif QEMU, icount) | verify | 12.831 ms | 38.198 ms | 0.3359× |
| ESP32 (Espressif QEMU, icount) | peak stack (bytes) | 51,040.000 B | 1,248.000 B | 40.8974× |
| ESP32 networked (QEMU, icount) | key agreement, device side | 8.172 ms | 67.548 ms | 0.121× |
| ESP32 networked (QEMU, icount) | key agreement, responder side | 3.868 ms | 67.548 ms | 0.0573× |
| ESP32 networked (QEMU, icount) | signature keygen | 12.945 ms | 33.750 ms | 0.3836× |
| ESP32 networked (QEMU, icount) | sign | 33.725 ms | 34.083 ms | 0.9895× |
| ESP32 networked (QEMU, icount) | verify | 12.831 ms | 38.193 ms | 0.336× |
| ESP32 networked (QEMU, icount) | peak stack (bytes) | 50,944.000 B | 1,280.000 B | 39.8× |
| Cortex-M4 64 MHz, 256 KiB (Renode) | key agreement, device side | 22.451 ms | 28.473 ms | 0.7885× |
| Cortex-M4 64 MHz, 256 KiB (Renode) | key agreement, responder side | 10.592 ms | 28.473 ms | 0.372× |
| Cortex-M4 64 MHz, 256 KiB (Renode) | signature keygen | 33.580 ms | 14.227 ms | 2.3603× |
| Cortex-M4 64 MHz, 256 KiB (Renode) | sign | 73.655 ms | 15.235 ms | 4.8347× |
| Cortex-M4 64 MHz, 256 KiB (Renode) | verify | 33.754 ms | 18.192 ms | 1.8554× |
| Cortex-M4 64 MHz, 256 KiB (Renode) | peak stack (bytes) | 51,392.000 B | 1,668.000 B | 30.8106× |
| Cortex-M0+ 48 MHz, 32 KiB (Renode) | key agreement, device side | 46.507 ms | 294.427 ms | 0.158× |
| Cortex-M0+ 48 MHz, 32 KiB (Renode) | key agreement, responder side | 22.405 ms | 294.427 ms | 0.0761× |
| Cortex-M0+ 48 MHz, 32 KiB (Renode) | signature keygen | 80.795 ms | 147.105 ms | 0.5492× |
| Cortex-M0+ 48 MHz, 32 KiB (Renode) | sign | 288.239 ms | 149.647 ms | 1.9261× |
| Cortex-M0+ 48 MHz, 32 KiB (Renode) | verify | 91.156 ms | 168.367 ms | 0.5414× |
| Cortex-M0+ 48 MHz, 32 KiB (Renode) | peak stack (bytes) | 51,536.000 B | 1,748.000 B | 29.4828× |
| RV32IMAC 160 MHz, 400 KiB (Renode) | key agreement, device side | 12.381 ms | 48.899 ms | 0.2532× |
| RV32IMAC 160 MHz, 400 KiB (Renode) | key agreement, responder side | 5.856 ms | 48.899 ms | 0.1198× |
| RV32IMAC 160 MHz, 400 KiB (Renode) | signature keygen | 19.812 ms | 24.435 ms | 0.8108× |
| RV32IMAC 160 MHz, 400 KiB (Renode) | sign | 51.501 ms | 25.389 ms | 2.0285× |
| RV32IMAC 160 MHz, 400 KiB (Renode) | verify | 20.291 ms | 29.033 ms | 0.6989× |
| RV32IMAC 160 MHz, 400 KiB (Renode) | peak stack (bytes) | 51,392.000 B | 1,580.000 B | 32.5266× |
| Arduino Uno R3, ATmega328P 16 MHz (simavr) | key agreement, device side | — | 6,610.435 ms | PQC not run on this device |
| Arduino Uno R3, ATmega328P 16 MHz (simavr) | key agreement, responder side | — | 6,610.435 ms | PQC not run on this device |
| Arduino Uno R3, ATmega328P 16 MHz (simavr) | signature keygen | — | 3,303.332 ms | PQC not run on this device |
| Arduino Uno R3, ATmega328P 16 MHz (simavr) | sign | — | 3,365.444 ms | PQC not run on this device |
| Arduino Uno R3, ATmega328P 16 MHz (simavr) | verify | — | 3,847.402 ms | PQC not run on this device |
| Arduino Uno R3, ATmega328P 16 MHz (simavr) | peak stack (bytes) | — | 894.000 B | values are bytes, not ms |

## Limitations

- Renode profiles are fabricated (core + MHz + RAM), timing assumes IPC = 1; QEMU does not model cache/flash wait states; simavr is cycle-accurate for the core only.
- Energy: no numbers. `experiments/energy/datasheet_currents.json` has no cited currents yet, and `energy_uj` is reserved for measured traces.
- ESP32 QEMU roles are judged on their crypto operations only. QEMU follows host wall time, so the Stage B 1 Hz sensor gate is host-load sensitive: campaign boot 2 of 3 missed one sensor deadline (worst response 15.6 ms); see that run's manifest `stage_b_sensor`.
- Simulator boots are separate processes, not power cycles; the campaign cannot establish a hardware minimum.
