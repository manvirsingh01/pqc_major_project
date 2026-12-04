# sim-full-benchmark · sim-full-benchmark_20261204T172235Z_397f7ae8

**SIMULATION ONLY.** Simulator time and simulated memory; never physical timing, energy or a hardware minimum. Devices, clocks and environments are never pooled.

Started 2026-12-04T17:22:35Z · finished 2026-12-04T17:35:57Z · 18356 iteration records · 235 events · host Linux-7.0.14-sailor.8-arm64-16k-aarch64-with-glibc2.41

## Devices

| device | arch | clock model | stages | runs |
|---|---|---|---|---|
| ESP32 (Espressif QEMU, icount) | Xtensa LX6 | instructions x 4 ns (~250 MHz at IPC 1); CCOUNT reported at 240 MHz | A (primitives) + D (firmware verify) + B (primitives with a 1 Hz sensor task) | 1 |
| ESP32 networked (QEMU, icount) | Xtensa LX6 | instructions x 4 ns on the device; while it idles waiting for the real-time host gateway, virtual time follows host time | C (100 authenticated sessions) + E (1000 sessions, 10 injected interruptions) vs the host gateway | 1 |
| Cortex-M4 64 MHz, 256 KiB (Renode) | ARMv7E-M | instructions at IPC 1 | A + D | 3 |
| Cortex-M0+ 48 MHz, 32 KiB (Renode) | ARMv6-M | instructions at IPC 1 | A + D per role image; sign does not fit 32 KiB (recorded), also run at 64 KiB | 13 |
| RV32IMAC 160 MHz, 400 KiB (Renode) | RV32IMAC | instructions at IPC 1 | A + D | 3 |
| Arduino Uno R3, ATmega328P 16 MHz (simavr) | AVR8 | AVR core cycles (simavr) | A classical only; PQC UNSUPPORTED (experiments/boundaries/unor3-pqc.json) | 1 |

## PQC vs classical (median, simulated ms)

| device | metric | PQC | classical | ratio |
|---|---|---|---|---|
| ESP32 (Espressif QEMU, icount) | key agreement, device side | 8.172 | 67.548 | 0.121 |
| ESP32 (Espressif QEMU, icount) | key agreement, responder side | 3.868 | 67.548 | 0.0573 |
| ESP32 (Espressif QEMU, icount) | signature keygen | 12.9445 | 33.75 | 0.3835 |
| ESP32 (Espressif QEMU, icount) | sign | 29.051 | 34.076 | 0.8525 |
| ESP32 (Espressif QEMU, icount) | verify | 12.831 | 38.198 | 0.3359 |
| ESP32 (Espressif QEMU, icount) | peak stack (bytes) | 51040 | 1248 | 40.8974 |
| ESP32 networked (QEMU, icount) | key agreement, device side | 8.172 | 67.548 | 0.121 |
| ESP32 networked (QEMU, icount) | key agreement, responder side | 3.868 | 67.548 | 0.0573 |
| ESP32 networked (QEMU, icount) | signature keygen | 12.945 | 33.75 | 0.3836 |
| ESP32 networked (QEMU, icount) | sign | 33.7255 | 34.0825 | 0.9895 |
| ESP32 networked (QEMU, icount) | verify | 12.831 | 38.1925 | 0.336 |
| ESP32 networked (QEMU, icount) | peak stack (bytes) | 50944 | 1280 | 39.8 |
| Cortex-M4 64 MHz, 256 KiB (Renode) | key agreement, device side | 22.451375 | 28.472687999999998 | 0.7885 |
| Cortex-M4 64 MHz, 256 KiB (Renode) | key agreement, responder side | 10.592 | 28.472687999999998 | 0.372 |
| Cortex-M4 64 MHz, 256 KiB (Renode) | signature keygen | 33.579875 | 14.227 | 2.3603 |
| Cortex-M4 64 MHz, 256 KiB (Renode) | sign | 73.654633 | 15.234687 | 4.8347 |
| Cortex-M4 64 MHz, 256 KiB (Renode) | verify | 33.7535 | 18.191688 | 1.8554 |
| Cortex-M4 64 MHz, 256 KiB (Renode) | peak stack (bytes) | 51392 | 1668 | 30.8106 |
| Cortex-M0+ 48 MHz, 32 KiB (Renode) | key agreement, device side | 46.506562 | 294.427093 | 0.158 |
| Cortex-M0+ 48 MHz, 32 KiB (Renode) | key agreement, responder side | 22.404511 | 294.427093 | 0.0761 |
| Cortex-M0+ 48 MHz, 32 KiB (Renode) | signature keygen | 80.795187 | 147.10501 | 0.5492 |
| Cortex-M0+ 48 MHz, 32 KiB (Renode) | sign | 288.239135 | 149.646895 | 1.9261 |
| Cortex-M0+ 48 MHz, 32 KiB (Renode) | verify | 91.156261 | 168.367063 | 0.5414 |
| Cortex-M0+ 48 MHz, 32 KiB (Renode) | peak stack (bytes) | 51536 | 1748 | 29.4828 |
| RV32IMAC 160 MHz, 400 KiB (Renode) | key agreement, device side | 12.381232 | 48.898978 | 0.2532 |
| RV32IMAC 160 MHz, 400 KiB (Renode) | key agreement, responder side | 5.85595 | 48.898978 | 0.1198 |
| RV32IMAC 160 MHz, 400 KiB (Renode) | signature keygen | 19.812413 | 24.434618 | 0.8108 |
| RV32IMAC 160 MHz, 400 KiB (Renode) | sign | 51.50125 | 25.389172 | 2.0285 |
| RV32IMAC 160 MHz, 400 KiB (Renode) | verify | 20.290759 | 29.033357 | 0.6989 |
| RV32IMAC 160 MHz, 400 KiB (Renode) | peak stack (bytes) | 51392 | 1580 | 32.5266 |
| Arduino Uno R3, ATmega328P 16 MHz (simavr) | key agreement, device side | — | 6610.435061 | PQC not run on this device |
| Arduino Uno R3, ATmega328P 16 MHz (simavr) | key agreement, responder side | — | 6610.435061 | PQC not run on this device |
| Arduino Uno R3, ATmega328P 16 MHz (simavr) | signature keygen | — | 3303.332374 | PQC not run on this device |
| Arduino Uno R3, ATmega328P 16 MHz (simavr) | sign | — | 3365.443594 | PQC not run on this device |
| Arduino Uno R3, ATmega328P 16 MHz (simavr) | verify | — | 3847.40225 | PQC not run on this device |
| Arduino Uno R3, ATmega328P 16 MHz (simavr) | peak stack (bytes) | — | 894 | values are bytes, not ms |

## Every operation

| device | config | stage | operation | n | fail | median ms | p95 ms | max ms | CV % | cycles | stack max B |
|---|---|---|---|---|---|---|---|---|---|---|---|
| esp32-qemu-icount | selftest | A | ECDH-P256 keygen | 100 | 0 | 33.75 | 33.779 | 33.796 | 0.0518 | 8100199.5 | 1200 |
| esp32-qemu-icount | selftest | A | ECDH-P256 shared | 100 | 0 | 33.798 | 33.831 | 33.852 | 0.0533 | 8111551.5 | 1136 |
| esp32-qemu-icount | selftest | A | ECDSA-P256 sign | 100 | 0 | 34.076 | 34.1 | 34.124 | 0.0519 | 8178192.0 | 1248 |
| esp32-qemu-icount | selftest | A | ECDSA-P256 verify | 100 | 0 | 38.198 | 39.207 | 39.997 | 1.7868 | 9167568.0 | 1200 |
| esp32-qemu-icount | selftest | A | ML-DSA-44 keygen | 100 | 0 | 12.9445 | 12.946 | 12.947 | 0.7275 | 3106791.5 | 28448 |
| esp32-qemu-icount | selftest | A | ML-DSA-44 sign | 100 | 0 | 29.051 | 77.881 | 98.303 | 54.4634 | 6972257.0 | 50944 |
| esp32-qemu-icount | selftest | A | ML-DSA-44 verify | 100 | 0 | 12.831 | 12.832 | 12.832 | 0.0125 | 3079531.0 | 30352 |
| esp32-qemu-icount | selftest | A | ML-KEM-512 decaps | 100 | 0 | 4.807 | 4.809 | 5.205 | 1.6215 | 1153803.5 | 16064 |
| esp32-qemu-icount | selftest | A | ML-KEM-512 encaps | 100 | 0 | 3.868 | 3.87 | 4.267 | 2.0162 | 928511.5 | 12576 |
| esp32-qemu-icount | selftest | A | ML-KEM-512 keygen | 100 | 0 | 3.365 | 3.368 | 3.763 | 2.2987 | 807799.5 | 9920 |
| esp32-qemu-icount | selftest | B | ECDH-P256 keygen | 100 | 0 | 33.7505 | 33.78 | 33.794 | 0.0516 | 8100080.5 | 1200 |
| esp32-qemu-icount | selftest | B | ECDH-P256 shared | 100 | 0 | 33.7945 | 33.828 | 33.851 | 0.0555 | 8110760.0 | 1136 |
| esp32-qemu-icount | selftest | B | ECDSA-P256 sign | 100 | 0 | 34.08 | 34.107 | 34.125 | 0.048 | 8179257.5 | 1248 |
| esp32-qemu-icount | selftest | B | ECDSA-P256 verify | 100 | 0 | 38.106 | 39.295 | 40.214 | 1.801 | 9145409.0 | 1200 |
| esp32-qemu-icount | selftest | B | ML-DSA-44 keygen | 100 | 0 | 12.944 | 12.946 | 12.974 | 1.2089 | 3106749.0 | 28448 |
| esp32-qemu-icount | selftest | B | ML-DSA-44 sign | 100 | 0 | 28.774 | 73.656 | 96.346 | 54.6796 | 6905846.5 | 51040 |
| esp32-qemu-icount | selftest | B | ML-DSA-44 verify | 100 | 0 | 12.8305 | 12.832 | 12.856 | 0.0259 | 3079399.0 | 30352 |
| esp32-qemu-icount | selftest | B | ML-KEM-512 decaps | 100 | 0 | 4.807 | 4.809 | 5.202 | 1.6139 | 1153808.5 | 16064 |
| esp32-qemu-icount | selftest | B | ML-KEM-512 encaps | 100 | 0 | 3.868 | 3.87 | 4.265 | 2.0062 | 928517.0 | 12576 |
| esp32-qemu-icount | selftest | B | ML-KEM-512 keygen | 100 | 0 | 3.365 | 3.368 | 3.764 | 2.3165 | 807760.0 | 9920 |
| esp32-qemu-icount | selftest | B | sensor-1Hz job_response | 33 | 0 | 0.024 | 0.024 | 0.024 | 0.0 | None | None |
| esp32-qemu-icount | selftest | D | ML-DSA-44+SHA-256 fw_verify_tampered | 100 | 0 | 20.586 | 20.589 | 20.589 | 0.0082 | 4942833.0 | 31760 |
| esp32-qemu-icount | selftest | D | ML-DSA-44+SHA-256 fw_verify_valid | 100 | 0 | 20.586 | 20.589 | 20.589 | 0.0083 | 4942720.0 | 31760 |
| esp32-qemu-net | net | A | ECDH-P256 keygen | 100 | 0 | 33.75 | 33.779 | 33.797 | 0.0543 | 8100103.0 | 1200 |
| esp32-qemu-net | net | A | ECDH-P256 shared | 100 | 0 | 33.798 | 33.83 | 33.834 | 0.0557 | 8111629.0 | 1136 |
| esp32-qemu-net | net | A | ECDSA-P256 sign | 100 | 0 | 34.0825 | 34.109 | 34.114 | 0.0431 | 8179895.5 | 1248 |
| esp32-qemu-net | net | A | ECDSA-P256 verify | 100 | 0 | 38.1925 | 39.221 | 39.625 | 1.8671 | 9166300.5 | 1200 |
| esp32-qemu-net | net | A | ML-DSA-44 keygen | 100 | 0 | 12.945 | 12.946 | 12.947 | 0.9617 | 3106807.5 | 28448 |
| esp32-qemu-net | net | A | ML-DSA-44 sign | 100 | 0 | 33.7255 | 66.606 | 97.182 | 45.8927 | 8094144.5 | 50944 |
| esp32-qemu-net | net | A | ML-DSA-44 verify | 100 | 0 | 12.831 | 12.832 | 12.832 | 0.0139 | 3079472.0 | 30352 |
| esp32-qemu-net | net | A | ML-KEM-512 decaps | 100 | 0 | 4.807 | 4.809 | 5.206 | 1.4138 | 1153757.0 | 16064 |
| esp32-qemu-net | net | A | ML-KEM-512 encaps | 100 | 0 | 3.868 | 3.87 | 4.265 | 1.7491 | 928516.5 | 12576 |
| esp32-qemu-net | net | A | ML-KEM-512 keygen | 100 | 0 | 3.365 | 3.368 | 3.764 | 2.0099 | 807768.5 | 9920 |
| esp32-qemu-net | net | B | ECDH-P256 keygen | 100 | 0 | 33.751 | 33.781 | 33.795 | 0.0488 | 8100300.5 | 1200 |
| esp32-qemu-net | net | B | ECDH-P256 shared | 100 | 0 | 33.795 | 33.819 | 33.827 | 0.047 | 8110952.0 | 1232 |
| esp32-qemu-net | net | B | ECDSA-P256 sign | 100 | 0 | 34.079 | 34.11 | 34.125 | 0.046 | 8179181.0 | 1248 |
| esp32-qemu-net | net | B | ECDSA-P256 verify | 100 | 0 | 38.133 | 39.322 | 39.506 | 1.8008 | 9151994.5 | 1280 |
| esp32-qemu-net | net | B | ML-DSA-44 keygen | 100 | 0 | 12.945 | 12.946 | 12.947 | 0.8336 | 3106833.0 | 28448 |
| esp32-qemu-net | net | B | ML-DSA-44 sign | 100 | 0 | 28.833 | 79.256 | 129.028 | 59.1103 | 6919953.5 | 50944 |
| esp32-qemu-net | net | B | ML-DSA-44 verify | 100 | 0 | 12.831 | 12.832 | 12.859 | 0.034 | 3079511.5 | 30448 |
| esp32-qemu-net | net | B | ML-KEM-512 decaps | 100 | 0 | 4.807 | 4.809 | 5.202 | 1.1557 | 1153792.5 | 16064 |
| esp32-qemu-net | net | B | ML-KEM-512 encaps | 100 | 0 | 3.869 | 3.87 | 4.263 | 1.4327 | 928527.0 | 12576 |
| esp32-qemu-net | net | B | ML-KEM-512 keygen | 100 | 0 | 3.3655 | 3.368 | 3.762 | 1.6535 | 807762.5 | 9920 |
| esp32-qemu-net | net | B | sensor-1Hz job_response | 33 | 0 | 0.029 | 0.03 | 0.03 | 3.0407 | None | None |
| esp32-qemu-net | net | C | ML-KEM-512+ML-DSA-44 session | 100 | 0 | 24.536 | 25.151 | 25.563 | 0.9716 | 5893771.5 | 31296 |
| esp32-qemu-net | net | D | ML-DSA-44+SHA-256 fw_verify_tampered | 100 | 0 | 20.621 | 20.624 | 20.624 | 0.0089 | 4951250.0 | 31760 |
| esp32-qemu-net | net | D | ML-DSA-44+SHA-256 fw_verify_valid | 100 | 0 | 20.621 | 20.624 | 20.624 | 0.0084 | 4951127.0 | 31760 |
| esp32-qemu-net | net | E | ML-KEM-512+ML-DSA-44 session | 1000 | 0 | 24.5305 | 25.027 | 25.689 | 0.8458 | 5892157.5 | 31296 |
| esp32-qemu-net | net | E | ML-KEM-512+ML-DSA-44 session_interrupt_injected | 10 | 0 | 4.375 | 4.874 | 4.874 | 4.0765 | 1053417.5 | 10432 |
| renode-cm0p-32k | classical@32k | A | ECDH-P256 keygen | 300 | 0 | 147.10501 | 147.183625 | 147.267896 | 0.0308 | 7061763.0 | 1648 |
| renode-cm0p-32k | classical@32k | A | ECDH-P256 shared | 300 | 0 | 147.322083 | 147.397625 | 147.461125 | 0.0321 | 7072168.0 | 1592 |
| renode-cm0p-32k | classical@32k | A | ECDSA-P256 sign | 300 | 0 | 149.646895 | 149.731375 | 149.774875 | 0.0373 | 7183747.0 | 1688 |
| renode-cm0p-32k | classical@32k | A | ECDSA-P256 verify | 300 | 0 | 168.367063 | 173.829271 | 176.08 | 1.8878 | 8082339.0 | 1748 |
| renode-cm0p-32k | kem@32k | A | ML-KEM-512 decaps | 300 | 0 | 28.287437 | 28.293375 | 30.169875 | 0.8508 | 1358478.0 | 16544 |
| renode-cm0p-32k | kem@32k | A | ML-KEM-512 encaps | 300 | 0 | 22.404511 | 22.410625 | 24.2865 | 1.074 | 1076106.0 | 13040 |
| renode-cm0p-32k | kem@32k | A | ML-KEM-512 keygen | 300 | 0 | 18.219125 | 18.225375 | 20.10125 | 1.3201 | 875196.0 | 10368 |
| renode-cm0p-32k | sign@64k | A | ML-DSA-44 keygen | 300 | 0 | 80.795187 | 80.80025 | 80.80525 | 0.6303 | 3878871.5 | 28872 |
| renode-cm0p-32k | sign@64k | A | ML-DSA-44 sign | 300 | 0 | 288.239135 | 818.657542 | 2027.24675 | 65.401 | 13836207.5 | 51536 |
| renode-cm0p-32k | sign@64k | A | ML-DSA-44 verify | 300 | 0 | 91.156261 | 91.16275 | 91.16575 | 0.0043 | 4376215.0 | 30848 |
| renode-cm0p-32k | verify@32k | D | ML-DSA-44+SHA-256 fw_verify_tampered | 300 | 0 | 261.732021 | 261.732895 | 261.733146 | 0.0002 | 12566280.0 | 32384 |
| renode-cm0p-32k | verify@32k | D | ML-DSA-44+SHA-256 fw_verify_valid | 300 | 0 | 261.731823 | 261.732645 | 261.733271 | 0.0002 | 12566131.0 | 32384 |
| renode-cm4-256k | all@256k | A | ECDH-P256 keygen | 300 | 0 | 14.227 | 14.256 | 14.277391 | 0.1182 | 910640.0 | 1552 |
| renode-cm4-256k | all@256k | A | ECDH-P256 shared | 300 | 0 | 14.245688 | 14.274375 | 14.291875 | 0.1202 | 911836.0 | 1512 |
| renode-cm4-256k | all@256k | A | ECDSA-P256 sign | 300 | 0 | 15.234687 | 15.26975 | 15.302375 | 0.1434 | 975128.0 | 1600 |
| renode-cm4-256k | all@256k | A | ECDSA-P256 verify | 300 | 0 | 18.191688 | 18.605125 | 18.969125 | 1.5382 | 1164380.0 | 1668 |
| renode-cm4-256k | all@256k | A | ML-DSA-44 keygen | 300 | 0 | 33.579875 | 33.582375 | 33.583875 | 0.752 | 2149224.0 | 28840 |
| renode-cm4-256k | all@256k | A | ML-DSA-44 sign | 300 | 0 | 73.654633 | 205.14875 | 312.871157 | 57.804 | 4714008.5 | 51392 |
| renode-cm4-256k | all@256k | A | ML-DSA-44 verify | 300 | 0 | 33.7535 | 33.755375 | 33.756 | 0.0034 | 2160340.5 | 30784 |
| renode-cm4-256k | all@256k | A | ML-KEM-512 decaps | 300 | 0 | 13.27375 | 13.27775 | 14.29425 | 1.3066 | 849632.0 | 16504 |
| renode-cm4-256k | all@256k | A | ML-KEM-512 encaps | 300 | 0 | 10.592 | 10.596 | 11.612641 | 1.6365 | 678000.0 | 13000 |
| renode-cm4-256k | all@256k | A | ML-KEM-512 keygen | 300 | 0 | 9.177625 | 9.1815 | 10.198125 | 1.8878 | 587480.0 | 10352 |
| renode-cm4-256k | all@256k | D | ML-DSA-44+SHA-256 fw_verify_tampered | 300 | 0 | 108.599 | 108.599141 | 108.599141 | 0.0001 | 6951760.0 | 32264 |
| renode-cm4-256k | all@256k | D | ML-DSA-44+SHA-256 fw_verify_valid | 300 | 0 | 108.599 | 108.599141 | 108.599141 | 0.0001 | 6951640.0 | 32264 |
| renode-rv32-400k | all@400k | A | ECDH-P256 keygen | 300 | 0 | 24.434618 | 24.477381 | 24.50305 | 0.109 | 3909612.0 | 1484 |
| renode-rv32-400k | all@400k | A | ECDH-P256 shared | 300 | 0 | 24.46436 | 24.506463 | 24.53685 | 0.1042 | 3914370.5 | 1436 |
| renode-rv32-400k | all@400k | A | ECDSA-P256 sign | 300 | 0 | 25.389172 | 25.441675 | 25.46555 | 0.1143 | 4062340.5 | 1532 |
| renode-rv32-400k | all@400k | A | ECDSA-P256 verify | 300 | 0 | 29.033357 | 29.817238 | 30.307856 | 1.7253 | 4645410.0 | 1580 |
| renode-rv32-400k | all@400k | A | ML-DSA-44 keygen | 300 | 0 | 19.812413 | 19.813069 | 19.813706 | 0.983 | 3170060.0 | 28864 |
| renode-rv32-400k | all@400k | A | ML-DSA-44 sign | 300 | 0 | 51.50125 | 133.177837 | 255.418794 | 58.6635 | 8240274.0 | 51392 |
| renode-rv32-400k | all@400k | A | ML-DSA-44 verify | 300 | 0 | 20.290759 | 20.291325 | 20.291794 | 0.0019 | 3246595.5 | 30800 |
| renode-rv32-400k | all@400k | A | ML-KEM-512 decaps | 300 | 0 | 7.280507 | 7.282832 | 7.837432 | 1.4937 | 1164954.0 | 16464 |
| renode-rv32-400k | all@400k | A | ML-KEM-512 encaps | 300 | 0 | 5.85595 | 5.858275 | 6.412875 | 1.8557 | 937026.0 | 12992 |
| renode-rv32-400k | all@400k | A | ML-KEM-512 keygen | 300 | 0 | 5.100725 | 5.10305 | 5.65765 | 2.1292 | 816190.0 | 10320 |
| renode-rv32-400k | all@400k | D | ML-DSA-44+SHA-256 fw_verify_tampered | 300 | 0 | 63.365456 | 63.365457 | 63.365457 | 0.0 | 10140141.0 | 32288 |
| renode-rv32-400k | all@400k | D | ML-DSA-44+SHA-256 fw_verify_valid | 300 | 0 | 63.365437 | 63.365438 | 63.365438 | 0.0 | 10140002.0 | 32288 |
| unor3-simavr | classical | A | ECDH-P256 keygen | 100 | 0 | 3303.332374 | 3305.154312 | 3306.334437 | 0.033 | 52853318.0 | 704 |
| unor3-simavr | classical | A | ECDH-P256 shared | 100 | 0 | 3307.102687 | 3309.392062 | 3310.426062 | 0.0361 | 52913643.0 | 664 |
| unor3-simavr | classical | A | ECDSA-P256 sign | 100 | 0 | 3365.443594 | 3367.520125 | 3369.514937 | 0.0428 | 53847097.5 | 722 |
| unor3-simavr | classical | A | ECDSA-P256 verify | 100 | 0 | 3847.40225 | 3847.405625 | 3847.405625 | 0.0 | 61558436.0 | 894 |

## Memory per run

| device | config | boot | outcome | RAM B | static B | peak stack B |
|---|---|---|---|---|---|---|
| esp32-qemu-icount | selftest | 1 | ok | None | None | 51040 |
| renode-rv32-400k | all@400k | 1 | ok | 409600 | 9908 | 51392 |
| renode-rv32-400k | all@400k | 2 | ok | 409600 | 9908 | 51392 |
| renode-rv32-400k | all@400k | 3 | ok | 409600 | 9908 | 51392 |
| renode-cm4-256k | all@256k | 1 | ok | 262144 | 9912 | 51392 |
| renode-cm4-256k | all@256k | 2 | ok | 262144 | 9912 | 51392 |
| renode-cm4-256k | all@256k | 3 | ok | 262144 | 9912 | 51392 |
| unor3-simavr | classical | 1 | ok | 2048 | 1072 | 894 |
| renode-cm0p-32k | kem@32k | 1 | ok | 32768 | 3296 | 16544 |
| renode-cm0p-32k | kem@32k | 2 | ok | 32768 | 3296 | 16512 |
| renode-cm0p-32k | kem@32k | 3 | ok | 32768 | 3296 | 16544 |
| renode-cm0p-32k | verify@32k | 1 | ok | 32768 | 32 | 32384 |
| renode-cm0p-32k | verify@32k | 2 | ok | 32768 | 32 | 32384 |
| renode-cm0p-32k | verify@32k | 3 | ok | 32768 | 32 | 32384 |
| renode-cm0p-32k | classical@32k | 1 | ok | 32768 | 352 | 1748 |
| renode-cm0p-32k | classical@32k | 2 | ok | 32768 | 352 | 1748 |
| renode-cm0p-32k | classical@32k | 3 | ok | 32768 | 352 | 1748 |
| renode-cm0p-32k | sign@32k | 1 | FAIL_MEMORY_runtime | 32768 | 6320 | None |
| renode-cm0p-32k | sign@64k | 1 | ok | 65536 | 6320 | 51536 |
| renode-cm0p-32k | sign@64k | 2 | ok | 65536 | 6320 | 51536 |
| renode-cm0p-32k | sign@64k | 3 | ok | 65536 | 6320 | 51536 |
| esp32-qemu-net | net | 1 | ok | None | None | 50944 |

Uno R3 PQC: UNSUPPORTED, see experiments/boundaries/unor3-pqc.json (never built, per PROJECT_RULES).
