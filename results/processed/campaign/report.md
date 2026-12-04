# Simulation campaign report: simulation-campaign-v1

Plan `c8a853cb3524c5bd…` frozen 2026-12-04T11:53:41+00:00. Environment: **simulation only** (fabricated Renode profiles, ESP32 in Espressif QEMU, Uno in simavr). Boots are separate simulator processes, not power cycles.

> **No row in this report is a hardware minimum.** PROJECT_RULES #4 reserves that claim for a frozen physical campaign with three power cycles per board, which has not been run. Simulated times are instruction/cycle-model times, never physical timings.

## Smallest tested PASS per role (simulated, per Renode profile)

| role | profile | smallest PASS | peak RAM | adjacent failure | its failing budget |
|---|---|---|---|---|---|
| all | renode-cm0p-32k | 61 KiB | 61424 | 60 KiB FAIL_MEMORY | ram_bytes <= 61440: stack reached the 64-byte guard band above .bss |
| all | renode-cm4-256k | 60 KiB | 61248 | 59 KiB FAIL_MEMORY | ram_bytes <= 60416: stack reached the 64-byte guard band above .bss |
| all | renode-rv32-400k | 60 KiB | 61236 | 56 KiB FAIL_MEMORY | ram_bytes <= 57344: stack reached the 64-byte guard band above .bss |
| classical | renode-cm0p-32k | 2 KiB | 1964 | 1 KiB FAIL_MEMORY | ram_bytes <= 1024: stack grew below the RAM origin 0x20000000: 27 unmapped addresses down to 0x1fffff84 in re |
| classical | renode-cm4-256k | 2 KiB | 1892 | 1 KiB FAIL_MEMORY | ram_bytes <= 1024: stack grew below the RAM origin 0x20000000: 30 unmapped addresses down to 0x1fffff78 in re |
| classical | renode-rv32-400k | 4 KiB | 1816 | none tested | :  |
| kem | renode-cm0p-32k | 20 KiB | 19720 | 19 KiB FAIL_MEMORY | ram_bytes <= 19456: stack reached the 64-byte guard band above .bss |
| kem | renode-cm4-256k | 20 KiB | 19672 | 19 KiB FAIL_MEMORY | ram_bytes <= 19456: stack reached the 64-byte guard band above .bss |
| kem | renode-rv32-400k | 20 KiB | 19644 | 16 KiB FAIL_MEMORY | ram_bytes <= 16384: stack reached the 64-byte guard band above .bss |
| sign | renode-cm0p-32k | 57 KiB | 57768 | 56 KiB FAIL_MEMORY | ram_bytes <= 57344: stack reached the 64-byte guard band above .bss |
| sign | renode-cm4-256k | 57 KiB | 57600 | 56 KiB FAIL_MEMORY | ram_bytes <= 57344: stack reached the 64-byte guard band above .bss |
| sign | renode-rv32-400k | 60 KiB | 57596 | 56 KiB FAIL_MEMORY | ram_bytes <= 57344: stack reached the 64-byte guard band above .bss |
| verify | renode-cm0p-32k | 32 KiB | 32360 | 31 KiB FAIL_MEMORY | ram_bytes <= 31744: stack grew below the RAM origin 0x20000000: 55 unmapped addresses down to 0x1fffff14 in re |
| verify | renode-cm4-256k | 32 KiB | 32256 | 31 KiB FAIL_MEMORY | ram_bytes <= 31744: stack grew below the RAM origin 0x20000000: 24 unmapped addresses down to 0x1fffff90 in re |
| verify | renode-rv32-400k | 32 KiB | 32268 | 28 KiB FAIL_MEMORY | ram_bytes <= 28672: stack grew below the RAM origin 0x80000000: 807 unmapped addresses down to 0x7ffff37f in r |

## Every configuration

| configuration | kind | decision | failing budget(s) | boots |
|---|---|---|---|---|
| renode-cm4-256k/kem/256k | nominal | **PASS** |  | 3 |
| renode-cm4-256k/kem/20k | boundary_min_ok | **PASS** |  | 3 |
| renode-cm4-256k/kem/19k | boundary_max_fail | **FAIL_MEMORY** | ram_bytes <= 19456 (stack reached the 64-byte guard band above .bss) | 1 |
| renode-cm4-256k/verify/256k | nominal | **PASS** |  | 3 |
| renode-cm4-256k/verify/32k | boundary_min_ok | **PASS** |  | 3 |
| renode-cm4-256k/verify/31k | boundary_max_fail | **FAIL_MEMORY** | ram_bytes <= 31744 (stack grew below the RAM origin 0x20000000: 24 unmapped addresses down) | 1 |
| renode-cm4-256k/sign/256k | nominal | **PASS** |  | 3 |
| renode-cm4-256k/sign/57k | boundary_min_ok | **PASS** |  | 3 |
| renode-cm4-256k/sign/56k | boundary_max_fail | **FAIL_MEMORY** | ram_bytes <= 57344 (stack reached the 64-byte guard band above .bss) | 1 |
| renode-cm4-256k/classical/256k | nominal | **PASS** |  | 3 |
| renode-cm4-256k/classical/2k | boundary_min_ok | **PASS** |  | 3 |
| renode-cm4-256k/classical/1k | boundary_max_fail | **FAIL_MEMORY** | ram_bytes <= 1024 (stack grew below the RAM origin 0x20000000: 30 unmapped addresses down) | 1 |
| renode-cm0p-32k/kem/32k | nominal | **PASS** |  | 3 |
| renode-cm0p-32k/kem/20k | boundary_min_ok | **PASS** |  | 3 |
| renode-cm0p-32k/kem/19k | boundary_max_fail | **FAIL_MEMORY** | ram_bytes <= 19456 (stack reached the 64-byte guard band above .bss) | 1 |
| renode-cm0p-32k/verify/32k | nominal | **PASS** |  | 3 |
| renode-cm0p-32k/verify/31k | boundary_max_fail | **FAIL_MEMORY** | ram_bytes <= 31744 (stack grew below the RAM origin 0x20000000: 55 unmapped addresses down) | 1 |
| renode-cm0p-32k/sign/32k | nominal | **FAIL_MEMORY** | ram_bytes <= 32768 (stack reached the 64-byte guard band above .bss) | 1 |
| renode-cm0p-32k/sign/57k | boundary_min_ok | **PASS** |  | 3 |
| renode-cm0p-32k/sign/56k | boundary_max_fail | **FAIL_MEMORY** | ram_bytes <= 57344 (stack reached the 64-byte guard band above .bss) | 1 |
| renode-cm0p-32k/classical/32k | nominal | **PASS** |  | 3 |
| renode-cm0p-32k/classical/2k | boundary_min_ok | **PASS** |  | 3 |
| renode-cm0p-32k/classical/1k | boundary_max_fail | **FAIL_MEMORY** | ram_bytes <= 1024 (stack grew below the RAM origin 0x20000000: 27 unmapped addresses down) | 1 |
| renode-rv32-400k/kem/400k | nominal | **PASS** |  | 3 |
| renode-rv32-400k/kem/20k | boundary_min_ok | **PASS** |  | 3 |
| renode-rv32-400k/kem/16k | boundary_max_fail | **FAIL_MEMORY** | ram_bytes <= 16384 (stack reached the 64-byte guard band above .bss) | 1 |
| renode-rv32-400k/verify/400k | nominal | **PASS** |  | 3 |
| renode-rv32-400k/verify/32k | boundary_min_ok | **PASS** |  | 3 |
| renode-rv32-400k/verify/28k | boundary_max_fail | **FAIL_MEMORY** | ram_bytes <= 28672 (stack grew below the RAM origin 0x80000000: 807 unmapped addresses dow) | 1 |
| renode-rv32-400k/sign/400k | nominal | **PASS** |  | 3 |
| renode-rv32-400k/sign/60k | boundary_min_ok | **PASS** |  | 3 |
| renode-rv32-400k/sign/56k | boundary_max_fail | **FAIL_MEMORY** | ram_bytes <= 57344 (stack reached the 64-byte guard band above .bss) | 1 |
| renode-rv32-400k/classical/400k | nominal | **PASS** |  | 3 |
| renode-rv32-400k/classical/4k | boundary_min_ok | **PASS** |  | 3 |
| renode-cm4-256k/all/256k | nominal | **PASS** |  | 3 |
| renode-cm4-256k/all/60k | boundary_min_ok | **PASS** |  | 3 |
| renode-cm4-256k/all/59k | boundary_max_fail | **FAIL_MEMORY** | ram_bytes <= 60416 (stack reached the 64-byte guard band above .bss) | 1 |
| renode-cm0p-32k/all/32k | nominal | **FAIL_MEMORY** | ram_bytes <= 32768 (stack reached the 64-byte guard band above .bss) | 1 |
| renode-cm0p-32k/all/61k | boundary_min_ok | **PASS** |  | 3 |
| renode-cm0p-32k/all/60k | boundary_max_fail | **FAIL_MEMORY** | ram_bytes <= 61440 (stack reached the 64-byte guard band above .bss) | 1 |
| renode-rv32-400k/all/400k | nominal | **PASS** |  | 3 |
| renode-rv32-400k/all/60k | boundary_min_ok | **PASS** |  | 3 |
| renode-rv32-400k/all/56k | boundary_max_fail | **FAIL_MEMORY** | ram_bytes <= 57344 (stack reached the 64-byte guard band above .bss) | 1 |
| esp32-qemu/kem | nominal | **PASS** |  | 3 |
| esp32-qemu/sign | nominal | **PASS** |  | 3 |
| esp32-qemu/verify | nominal | **PASS** |  | 3 |
| esp32-qemu/classical | nominal | **PASS** |  | 3 |
| unor3-simavr/classical | nominal | **PASS** |  | 3 |
| unor3/kem | nominal | **UNSUPPORTED** | ram_bytes <= 2048 (ML-KEM-512 keygen: adapter buffers alone need >= 2432 B, deficit >= 38) | 0 |
| unor3/verify | nominal | **UNSUPPORTED** | ram_bytes <= 2048 (ML-DSA-44 verify: adapter buffers alone need >= 3732 B, deficit >= 168) | 0 |
| unor3/sign | nominal | **UNSUPPORTED** | ram_bytes <= 2048 (ML-DSA-44 sign: adapter buffers alone need >= 4980 B, deficit >= 2932 ) | 0 |

## Deployment budgets (policy, frozen with the plan)

Declared deployment profile for the SIMULATION campaign (policy chosen by the lab on 2026-12-04, not derived from data): a device must finish its side of a KEM exchange within 1 s per operation, verify a 64 KiB firmware image within 5 s at boot, produce a signature within 2 s, and complete a P-256 operation within 5 s; at most a 5 % one-sided 95 % upper failure bound. Deadlines are checked against SIMULATED time (p95), which is not physical time. Change these only by writing a new draft and freezing it again (new digest).

| operation | p95 budget (ms, simulated) |
|---|---|
| ML-KEM-512/keygen | 1000 |
| ML-KEM-512/encaps | 1000 |
| ML-KEM-512/decaps | 1000 |
| ML-DSA-44+SHA-256/fw_verify_valid | 5000 |
| ML-DSA-44+SHA-256/fw_verify_tampered | 5000 |
| ML-DSA-44/keygen | 2000 |
| ML-DSA-44/sign | 2000 |
| ML-DSA-44/verify | 2000 |
| ECDH-P256/keygen | 5000 |
| ECDH-P256/shared | 5000 |
| ECDSA-P256/sign | 5000 |
| ECDSA-P256/verify | 5000 |

## Limitations (PROJECT_RULES, still in force)

- Simulation only: Renode counts instructions at IPC=1, QEMU timing follows host wall time, simavr models AVR cycles but not power. None of it is physical timing or energy (rule 9).
- Renode platforms are fabricated: a CPU core and memory sizes, no real board's peripherals, wait states, memory banks or RTOS. A simulated RAM boundary is not a silicon boundary (SIMULATION_GUIDE).
- Boundaries are at 1 KiB resolution and were located with short pilot runs; the frozen campaign then re-ran the configurations either side with full repetition counts.
- The RNG in every simulator is a model, not an entropy source.
- Uno PQC rows are UNSUPPORTED (never attempted): the deficit is a lower bound from adapter buffer sizes, not a measured FAIL_MEMORY (rule 8).
- No energy figure here is measured; simulated energy can only be an estimate from scripts/estimate_energy.py with cited datasheet currents.
- The ESP32 rows evaluate the stack inside a 64 KiB task; total chip RAM use is not measured in QEMU.
- Physical gates (Phase 4 Wi-Fi on a real ESP32, Phase 5 on a real Uno, Phase 7 measured energy, Phase 8 three power cycles) remain open.
