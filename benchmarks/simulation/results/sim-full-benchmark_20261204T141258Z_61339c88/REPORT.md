# sim-full-benchmark · sim-full-benchmark_20261204T141258Z_61339c88

**SIMULATION ONLY.** Simulator time and simulated memory; never physical timing, energy or a hardware minimum. Devices, clocks and environments are never pooled.

Started 2026-12-04T14:12:58Z · finished 2026-12-04T17:04:06Z · 18172 iteration records · 234 events · host Linux-7.0.14-sailor.8-arm64-16k-aarch64-with-glibc2.41

## Devices

| device | arch | clock model | stages | runs |
|---|---|---|---|---|
| ESP32 (Espressif QEMU, icount) | Xtensa LX6 | instructions x 4 ns (~250 MHz at IPC 1); CCOUNT reported at 240 MHz | A (primitives) + D (firmware verify) + B (primitives with a 1 Hz sensor task) | 1 |
| ESP32 networked (QEMU, wall clock) | Xtensa LX6 | host wall clock (the gateway is a real-time host process) | C (100 authenticated sessions) + E (1000 sessions, 10 injected interruptions) vs the host gateway | 1 |
| Cortex-M4 64 MHz, 256 KiB (Renode) | ARMv7E-M | instructions at IPC 1 | A + D | 3 |
| Cortex-M0+ 48 MHz, 32 KiB (Renode) | ARMv6-M | instructions at IPC 1 | A + D per role image; sign does not fit 32 KiB (recorded), also run at 64 KiB | 13 |
| RV32IMAC 160 MHz, 400 KiB (Renode) | RV32IMAC | instructions at IPC 1 | A + D | 3 |
| Arduino Uno R3, ATmega328P 16 MHz (simavr) | AVR8 | AVR core cycles (simavr) | A classical only; PQC UNSUPPORTED (experiments/boundaries/unor3-pqc.json) | 1 |

## PQC vs classical (median, simulated ms)

| device | metric | PQC | classical | ratio |
|---|---|---|---|---|
| ESP32 (Espressif QEMU, icount) | key agreement, device side | 8.172 | 67.545 | 0.121 |
| ESP32 (Espressif QEMU, icount) | key agreement, responder side | 3.869 | 67.545 | 0.0573 |
| ESP32 (Espressif QEMU, icount) | signature keygen | 12.945 | 33.7505 | 0.3835 |
| ESP32 (Espressif QEMU, icount) | sign | 27.9095 | 34.082 | 0.8189 |
| ESP32 (Espressif QEMU, icount) | verify | 12.831 | 38.3085 | 0.3349 |
| ESP32 (Espressif QEMU, icount) | peak stack (bytes) | 50944 | 1248 | 40.8205 |
| ESP32 networked (QEMU, wall clock) | key agreement, device side | 0.9545 | 11.204 | 0.0852 |
| ESP32 networked (QEMU, wall clock) | key agreement, responder side | 0.4605 | 11.204 | 0.0411 |
| ESP32 networked (QEMU, wall clock) | signature keygen | 1.233 | 5.644 | 0.2185 |
| ESP32 networked (QEMU, wall clock) | sign | 2.404 | 5.7935 | 0.4149 |
| ESP32 networked (QEMU, wall clock) | verify | 1.091 | 6.262 | 0.1742 |
| ESP32 networked (QEMU, wall clock) | peak stack (bytes) | 50944 | 1248 | 40.8205 |
| Cortex-M4 64 MHz, 256 KiB (Renode) | key agreement, device side | 22.452141 | 28.473375 | 0.7885 |
| Cortex-M4 64 MHz, 256 KiB (Renode) | key agreement, responder side | 10.592438 | 28.473375 | 0.372 |
| Cortex-M4 64 MHz, 256 KiB (Renode) | signature keygen | 33.579625 | 14.227375 | 2.3602 |
| Cortex-M4 64 MHz, 256 KiB (Renode) | sign | 75.482313 | 15.23125 | 4.9558 |
| Cortex-M4 64 MHz, 256 KiB (Renode) | verify | 33.7535 | 18.178062 | 1.8568 |
| Cortex-M4 64 MHz, 256 KiB (Renode) | peak stack (bytes) | 51392 | 1668 | 30.8106 |
| Cortex-M0+ 48 MHz, 32 KiB (Renode) | key agreement, device side | 46.507323 | 294.434385 | 0.158 |
| Cortex-M0+ 48 MHz, 32 KiB (Renode) | key agreement, responder side | 22.404812 | 294.434385 | 0.0761 |
| Cortex-M0+ 48 MHz, 32 KiB (Renode) | signature keygen | 80.795385 | 147.107072 | 0.5492 |
| Cortex-M0+ 48 MHz, 32 KiB (Renode) | sign | 286.418708 | 149.653125 | 1.9139 |
| Cortex-M0+ 48 MHz, 32 KiB (Renode) | verify | 91.156135 | 169.048458 | 0.5392 |
| Cortex-M0+ 48 MHz, 32 KiB (Renode) | peak stack (bytes) | 51536 | 1784 | 28.8879 |
| RV32IMAC 160 MHz, 400 KiB (Renode) | key agreement, device side | 12.381205 | 48.897003999999995 | 0.2532 |
| RV32IMAC 160 MHz, 400 KiB (Renode) | key agreement, responder side | 5.855937 | 48.897003999999995 | 0.1198 |
| RV32IMAC 160 MHz, 400 KiB (Renode) | signature keygen | 19.812362 | 24.433141 | 0.8109 |
| RV32IMAC 160 MHz, 400 KiB (Renode) | sign | 49.468309 | 25.390362 | 1.9483 |
| RV32IMAC 160 MHz, 400 KiB (Renode) | verify | 20.290725 | 29.029141 | 0.699 |
| RV32IMAC 160 MHz, 400 KiB (Renode) | peak stack (bytes) | 51392 | 1580 | 32.5266 |
| Arduino Uno R3, ATmega328P 16 MHz (simavr) | key agreement, device side | — | 6610.435748 | PQC not run on this device |
| Arduino Uno R3, ATmega328P 16 MHz (simavr) | key agreement, responder side | — | 6610.435748 | PQC not run on this device |
| Arduino Uno R3, ATmega328P 16 MHz (simavr) | signature keygen | — | 3303.332374 | PQC not run on this device |
| Arduino Uno R3, ATmega328P 16 MHz (simavr) | sign | — | 3365.353812 | PQC not run on this device |
| Arduino Uno R3, ATmega328P 16 MHz (simavr) | verify | — | — | not run |
| Arduino Uno R3, ATmega328P 16 MHz (simavr) | peak stack (bytes) | — | 722 | values are bytes, not ms |

## Every operation

| device | config | stage | operation | n | fail | median ms | p95 ms | max ms | CV % | cycles | stack max B |
|---|---|---|---|---|---|---|---|---|---|---|---|
| esp32-qemu-icount | selftest | A | ECDH-P256 keygen | 100 | 0 | 33.7505 | 33.773 | 33.804 | 0.0524 | 8100229.0 | 1200 |
| esp32-qemu-icount | selftest | A | ECDH-P256 shared | 100 | 0 | 33.7945 | 33.824 | 33.834 | 0.0509 | 8110813.5 | 1136 |
| esp32-qemu-icount | selftest | A | ECDSA-P256 sign | 100 | 0 | 34.082 | 34.109 | 34.121 | 0.0492 | 8179848.5 | 1248 |
| esp32-qemu-icount | selftest | A | ECDSA-P256 verify | 100 | 0 | 38.3085 | 39.24 | 39.501 | 1.5834 | 9194110.0 | 1200 |
| esp32-qemu-icount | selftest | A | ML-DSA-44 keygen | 100 | 0 | 12.945 | 12.947 | 12.947 | 0.7832 | 3106811.0 | 28448 |
| esp32-qemu-icount | selftest | A | ML-DSA-44 sign | 100 | 0 | 27.9095 | 81.913 | 140.378 | 66.4213 | 6698324.5 | 50944 |
| esp32-qemu-icount | selftest | A | ML-DSA-44 verify | 100 | 0 | 12.831 | 12.832 | 12.832 | 0.0142 | 3079497.0 | 30352 |
| esp32-qemu-icount | selftest | A | ML-KEM-512 decaps | 100 | 0 | 4.807 | 4.809 | 5.201 | 1.615 | 1153753.0 | 16064 |
| esp32-qemu-icount | selftest | A | ML-KEM-512 encaps | 100 | 0 | 3.869 | 3.87 | 4.264 | 2.0056 | 928554.0 | 12576 |
| esp32-qemu-icount | selftest | A | ML-KEM-512 keygen | 100 | 0 | 3.365 | 3.368 | 3.764 | 2.3109 | 807674.5 | 9920 |
| esp32-qemu-icount | selftest | B | ECDH-P256 keygen | 100 | 0 | 33.7545 | 33.783 | 33.79 | 0.052 | 8101092.5 | 1200 |
| esp32-qemu-icount | selftest | B | ECDH-P256 shared | 100 | 0 | 33.795 | 33.824 | 33.844 | 0.0499 | 8110910.0 | 1136 |
| esp32-qemu-icount | selftest | B | ECDSA-P256 sign | 100 | 0 | 34.081 | 34.116 | 34.128 | 0.0487 | 8179430.0 | 1248 |
| esp32-qemu-icount | selftest | B | ECDSA-P256 verify | 100 | 0 | 38.109 | 39.134 | 39.959 | 1.6745 | 9146187.0 | 1200 |
| esp32-qemu-icount | selftest | B | ML-DSA-44 keygen | 100 | 0 | 12.944 | 12.947 | 12.974 | 1.0573 | 3106756.0 | 28544 |
| esp32-qemu-icount | selftest | B | ML-DSA-44 sign | 100 | 0 | 33.184 | 64.282 | 102.815 | 51.1724 | 7964182.5 | 50944 |
| esp32-qemu-icount | selftest | B | ML-DSA-44 verify | 100 | 0 | 12.831 | 12.832 | 12.861 | 0.0421 | 3079541.0 | 30448 |
| esp32-qemu-icount | selftest | B | ML-KEM-512 decaps | 100 | 0 | 4.807 | 4.809 | 5.2 | 0.8228 | 1153726.0 | 16160 |
| esp32-qemu-icount | selftest | B | ML-KEM-512 encaps | 100 | 0 | 3.868 | 3.869 | 4.263 | 1.0226 | 928454.5 | 12576 |
| esp32-qemu-icount | selftest | B | ML-KEM-512 keygen | 100 | 0 | 3.365 | 3.368 | 3.758 | 1.1674 | 807744.0 | 9920 |
| esp32-qemu-icount | selftest | B | sensor-1Hz job_response | 33 | 0 | 0.024 | 0.024 | 0.024 | 0.0 | None | None |
| esp32-qemu-icount | selftest | D | ML-DSA-44+SHA-256 fw_verify_tampered | 100 | 0 | 20.585 | 20.588 | 20.589 | 0.0078 | 4942832.0 | 31760 |
| esp32-qemu-icount | selftest | D | ML-DSA-44+SHA-256 fw_verify_valid | 100 | 0 | 20.586 | 20.589 | 20.589 | 0.0082 | 4942710.0 | 31760 |
| esp32-qemu-net | net | A | ECDH-P256 keygen | 100 | 0 | 5.644 | 6.136 | 8.909 | 7.9373 | 1355545.0 | 1200 |
| esp32-qemu-net | net | A | ECDH-P256 shared | 100 | 0 | 5.56 | 5.963 | 8.414 | 6.3688 | 1335145.0 | 1136 |
| esp32-qemu-net | net | A | ECDSA-P256 sign | 100 | 0 | 5.7935 | 6.16 | 14.865 | 16.8964 | 1391245.0 | 1248 |
| esp32-qemu-net | net | A | ECDSA-P256 verify | 100 | 0 | 6.262 | 7.53 | 13.2 | 12.704 | 1503605.0 | 1184 |
| esp32-qemu-net | net | A | ML-DSA-44 keygen | 100 | 0 | 1.233 | 1.288 | 1.348 | 2.601 | 296525.0 | 28448 |
| esp32-qemu-net | net | A | ML-DSA-44 sign | 100 | 0 | 2.404 | 5.884 | 8.153 | 54.1124 | 577505.0 | 50944 |
| esp32-qemu-net | net | A | ML-DSA-44 verify | 100 | 0 | 1.091 | 1.146 | 1.167 | 2.4204 | 262505.0 | 30352 |
| esp32-qemu-net | net | A | ML-KEM-512 decaps | 100 | 0 | 0.4415 | 0.481 | 0.492 | 4.7255 | 106555.0 | 16064 |
| esp32-qemu-net | net | A | ML-KEM-512 encaps | 100 | 0 | 0.4605 | 0.508 | 0.537 | 5.4519 | 111285.0 | 12576 |
| esp32-qemu-net | net | A | ML-KEM-512 keygen | 100 | 0 | 0.513 | 0.615 | 0.681 | 8.6528 | 123730.0 | 9920 |
| esp32-qemu-net | net | B | ECDH-P256 keygen | 100 | 0 | 6.7475 | 7.021 | 10.227 | 5.9983 | 1620345.0 | 1200 |
| esp32-qemu-net | net | B | ECDH-P256 shared | 100 | 0 | 6.6895 | 6.979 | 48.53 | 59.1261 | 1606315.0 | 1136 |
| esp32-qemu-net | net | B | ECDSA-P256 sign | 100 | 0 | 6.881 | 7.228 | 8.855 | 4.6615 | 1652395.0 | 1248 |
| esp32-qemu-net | net | B | ECDSA-P256 verify | 100 | 0 | 7.535 | 7.882 | 10.132 | 5.5771 | 1809295.0 | 1232 |
| esp32-qemu-net | net | B | ML-DSA-44 keygen | 100 | 0 | 1.2565 | 1.318 | 1.363 | 2.4578 | 302145.0 | 28448 |
| esp32-qemu-net | net | B | ML-DSA-44 sign | 100 | 0 | 2.4635 | 6.049 | 11.921 | 55.7856 | 591865.0 | 50944 |
| esp32-qemu-net | net | B | ML-DSA-44 verify | 100 | 0 | 1.106 | 1.149 | 1.293 | 2.4431 | 266120.0 | 30352 |
| esp32-qemu-net | net | B | ML-KEM-512 decaps | 100 | 0 | 0.4505 | 0.487 | 0.516 | 3.9286 | 108755.0 | 16064 |
| esp32-qemu-net | net | B | ML-KEM-512 encaps | 100 | 0 | 0.4565 | 0.532 | 0.573 | 6.4665 | 110615.0 | 12576 |
| esp32-qemu-net | net | B | ML-KEM-512 keygen | 100 | 0 | 0.527 | 0.628 | 0.663 | 7.6465 | 127015.0 | 9920 |
| esp32-qemu-net | net | B | sensor-1Hz job_response | 5 | 0 | 0.306 | 0.929 | 0.929 | 72.1133 | None | None |
| esp32-qemu-net | net | C | ML-KEM-512+ML-DSA-44 session | 100 | 0 | 8.3675 | 9.045 | 9.539 | 5.4457 | 2011575.0 | 31296 |
| esp32-qemu-net | net | D | ML-DSA-44+SHA-256 fw_verify_tampered | 100 | 0 | 10.0175 | 13.245 | 89.979 | 72.0547 | 2406580.5 | 31760 |
| esp32-qemu-net | net | D | ML-DSA-44+SHA-256 fw_verify_valid | 100 | 0 | 10.0435 | 15.088 | 49.567 | 44.7315 | 2412725.0 | 31760 |
| esp32-qemu-net | net | E | ML-KEM-512+ML-DSA-44 session | 1000 | 0 | 8.327 | 9.058 | 32.568 | 11.4399 | 2002545.0 | 31296 |
| esp32-qemu-net | net | E | ML-KEM-512+ML-DSA-44 session_interrupt_injected | 10 | 0 | 2.379 | 3.457 | 3.457 | 21.1921 | 592255.0 | 10432 |
| renode-cm0p-32k | classical@32k | A | ECDH-P256 keygen | 300 | 0 | 147.107072 | 147.1745 | 147.223 | 0.0312 | 7061877.5 | 1648 |
| renode-cm0p-32k | classical@32k | A | ECDH-P256 shared | 300 | 0 | 147.327313 | 147.402 | 147.478646 | 0.0327 | 7072410.5 | 1592 |
| renode-cm0p-32k | classical@32k | A | ECDSA-P256 sign | 300 | 0 | 149.653125 | 149.73652 | 149.816021 | 0.0355 | 7184058.0 | 1688 |
| renode-cm0p-32k | classical@32k | A | ECDSA-P256 verify | 300 | 0 | 169.048458 | 174.3125 | 177.180896 | 1.9212 | 8115025.0 | 1784 |
| renode-cm0p-32k | kem@32k | A | ML-KEM-512 decaps | 300 | 0 | 28.287823 | 28.295 | 30.174 | 1.2992 | 1358502.0 | 16544 |
| renode-cm0p-32k | kem@32k | A | ML-KEM-512 encaps | 300 | 0 | 22.404812 | 22.411875 | 24.29025 | 1.6391 | 1076118.0 | 13040 |
| renode-cm0p-32k | kem@32k | A | ML-KEM-512 keygen | 300 | 0 | 18.2195 | 18.226625 | 20.104875 | 2.0139 | 875220.0 | 10368 |
| renode-cm0p-32k | sign@64k | A | ML-DSA-44 keygen | 300 | 0 | 80.795385 | 80.8 | 80.80325 | 0.6495 | 3878892.0 | 28872 |
| renode-cm0p-32k | sign@64k | A | ML-DSA-44 sign | 300 | 0 | 286.418708 | 778.738792 | 1503.834959 | 60.2822 | 13748839.0 | 51536 |
| renode-cm0p-32k | sign@64k | A | ML-DSA-44 verify | 300 | 0 | 91.156135 | 91.1625 | 91.167125 | 0.0042 | 4376193.5 | 30848 |
| renode-cm0p-32k | verify@32k | D | ML-DSA-44+SHA-256 fw_verify_tampered | 300 | 0 | 261.732021 | 261.732895 | 261.733146 | 0.0002 | 12566280.0 | 32384 |
| renode-cm0p-32k | verify@32k | D | ML-DSA-44+SHA-256 fw_verify_valid | 300 | 0 | 261.731823 | 261.732645 | 261.733271 | 0.0002 | 12566131.0 | 32384 |
| renode-cm4-256k | all@256k | A | ECDH-P256 keygen | 300 | 0 | 14.227375 | 14.255125 | 14.280891 | 0.1166 | 910664.0 | 1552 |
| renode-cm4-256k | all@256k | A | ECDH-P256 shared | 300 | 0 | 14.246 | 14.27375 | 14.28725 | 0.1153 | 911856.0 | 1512 |
| renode-cm4-256k | all@256k | A | ECDSA-P256 sign | 300 | 0 | 15.23125 | 15.266625 | 15.288125 | 0.1384 | 974912.0 | 1600 |
| renode-cm4-256k | all@256k | A | ECDSA-P256 verify | 300 | 0 | 18.178062 | 18.67325 | 19.0 | 1.5564 | 1163508.0 | 1668 |
| renode-cm4-256k | all@256k | A | ML-DSA-44 keygen | 300 | 0 | 33.579625 | 33.5825 | 33.5855 | 0.8539 | 2149208.0 | 28840 |
| renode-cm4-256k | all@256k | A | ML-DSA-44 sign | 300 | 0 | 75.482313 | 210.340765 | 365.301391 | 62.4607 | 4830980.0 | 51392 |
| renode-cm4-256k | all@256k | A | ML-DSA-44 verify | 300 | 0 | 33.7535 | 33.755141 | 33.756375 | 0.0032 | 2160336.5 | 30784 |
| renode-cm4-256k | all@256k | A | ML-KEM-512 decaps | 300 | 0 | 13.274141 | 13.278375 | 14.294125 | 1.3752 | 849656.5 | 16504 |
| renode-cm4-256k | all@256k | A | ML-KEM-512 encaps | 300 | 0 | 10.592438 | 10.596625 | 11.61225 | 1.7222 | 678028.0 | 13000 |
| renode-cm4-256k | all@256k | A | ML-KEM-512 keygen | 300 | 0 | 9.178 | 9.18225 | 10.197875 | 1.9867 | 587504.0 | 10352 |
| renode-cm4-256k | all@256k | D | ML-DSA-44+SHA-256 fw_verify_tampered | 300 | 0 | 108.599 | 108.599141 | 108.599141 | 0.0001 | 6951760.0 | 32264 |
| renode-cm4-256k | all@256k | D | ML-DSA-44+SHA-256 fw_verify_valid | 300 | 0 | 108.599 | 108.599141 | 108.599141 | 0.0001 | 6951640.0 | 32264 |
| renode-rv32-400k | all@400k | A | ECDH-P256 keygen | 300 | 0 | 24.433141 | 24.477544 | 24.51935 | 0.1083 | 3909375.5 | 1484 |
| renode-rv32-400k | all@400k | A | ECDH-P256 shared | 300 | 0 | 24.463863 | 24.503519 | 24.527044 | 0.0984 | 3914291.0 | 1436 |
| renode-rv32-400k | all@400k | A | ECDSA-P256 sign | 300 | 0 | 25.390362 | 25.441563 | 25.479312 | 0.1231 | 4062531.0 | 1532 |
| renode-rv32-400k | all@400k | A | ECDSA-P256 verify | 300 | 0 | 29.029141 | 29.710563 | 30.433919 | 1.6045 | 4644735.5 | 1580 |
| renode-rv32-400k | all@400k | A | ML-DSA-44 keygen | 300 | 0 | 19.812362 | 19.813063 | 19.8136 | 0.7981 | 3170052.0 | 28864 |
| renode-rv32-400k | all@400k | A | ML-DSA-44 sign | 300 | 0 | 49.468309 | 132.733906 | 271.055468 | 61.7783 | 7915003.5 | 51392 |
| renode-rv32-400k | all@400k | A | ML-DSA-44 verify | 300 | 0 | 20.290725 | 20.291325 | 20.291825 | 0.0018 | 3246590.0 | 30800 |
| renode-rv32-400k | all@400k | A | ML-KEM-512 decaps | 300 | 0 | 7.280493 | 7.282556 | 7.837756 | 1.369 | 1164952.0 | 16464 |
| renode-rv32-400k | all@400k | A | ML-KEM-512 encaps | 300 | 0 | 5.855937 | 5.858 | 6.4132 | 1.7009 | 937024.0 | 12992 |
| renode-rv32-400k | all@400k | A | ML-KEM-512 keygen | 300 | 0 | 5.100712 | 5.102775 | 5.657975 | 1.9519 | 816188.0 | 10320 |
| renode-rv32-400k | all@400k | D | ML-DSA-44+SHA-256 fw_verify_tampered | 300 | 0 | 63.365456 | 63.365457 | 63.365457 | 0.0 | 10140141.0 | 32288 |
| renode-rv32-400k | all@400k | D | ML-DSA-44+SHA-256 fw_verify_valid | 300 | 0 | 63.365437 | 63.365438 | 63.365438 | 0.0 | 10140002.0 | 32288 |
| unor3-simavr | classical | A | ECDH-P256 keygen | 100 | 0 | 3303.332374 | 3305.154312 | 3306.334437 | 0.033 | 52853318.0 | 704 |
| unor3-simavr | classical | A | ECDH-P256 shared | 100 | 0 | 3307.103374 | 3309.392062 | 3310.426062 | 0.0361 | 52913654.0 | 664 |
| unor3-simavr | classical | A | ECDSA-P256 sign | 54 | 0 | 3365.353812 | 3367.624437 | 3369.514937 | 0.0435 | 53845661.0 | 722 |

## Memory per run

| device | config | boot | outcome | RAM B | static B | peak stack B |
|---|---|---|---|---|---|---|
| esp32-qemu-icount | selftest | 1 | ok | None | None | 50944 |
| renode-rv32-400k | all@400k | 1 | ok | 409600 | 9908 | 51392 |
| renode-rv32-400k | all@400k | 2 | ok | 409600 | 9908 | 51392 |
| renode-rv32-400k | all@400k | 3 | ok | 409600 | 9908 | 51392 |
| renode-cm4-256k | all@256k | 1 | ok | 262144 | 9912 | 51392 |
| renode-cm4-256k | all@256k | 2 | ok | 262144 | 9912 | 51392 |
| renode-cm4-256k | all@256k | 3 | ok | 262144 | 9912 | 51392 |
| renode-cm0p-32k | kem@32k | 1 | ok | 32768 | 3296 | 16544 |
| renode-cm0p-32k | kem@32k | 2 | ok | 32768 | 3296 | 16512 |
| renode-cm0p-32k | kem@32k | 3 | ok | 32768 | 3296 | 16512 |
| renode-cm0p-32k | verify@32k | 1 | ok | 32768 | 32 | 32384 |
| renode-cm0p-32k | verify@32k | 2 | ok | 32768 | 32 | 32384 |
| renode-cm0p-32k | verify@32k | 3 | ok | 32768 | 32 | 32384 |
| renode-cm0p-32k | classical@32k | 1 | ok | 32768 | 352 | 1748 |
| renode-cm0p-32k | classical@32k | 2 | ok | 32768 | 352 | 1748 |
| renode-cm0p-32k | classical@32k | 3 | ok | 32768 | 352 | 1784 |
| renode-cm0p-32k | sign@32k | 1 | FAIL_MEMORY_runtime | 32768 | 6320 | None |
| renode-cm0p-32k | sign@64k | 1 | ok | 65536 | 6320 | 51536 |
| renode-cm0p-32k | sign@64k | 2 | ok | 65536 | 6320 | 51536 |
| renode-cm0p-32k | sign@64k | 3 | ok | 65536 | 6320 | 51536 |
| unor3-simavr | classical | 1 | exit 1 | 2048 | 1072 | 722 |
| esp32-qemu-net | net | 1 | ok | None | None | 50944 |

Uno R3 PQC: UNSUPPORTED, see experiments/boundaries/unor3-pqc.json (never built, per PROJECT_RULES).
