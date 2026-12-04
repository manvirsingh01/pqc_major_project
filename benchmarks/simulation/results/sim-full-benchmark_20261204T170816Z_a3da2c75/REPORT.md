# sim-full-benchmark · sim-full-benchmark_20261204T170816Z_a3da2c75

**SIMULATION ONLY.** Simulator time and simulated memory; never physical timing, energy or a hardware minimum. Devices, clocks and environments are never pooled.

Started 2026-12-04T17:08:16Z · finished 2026-12-04T17:20:58Z · 18328 iteration records · 235 events · host Linux-7.0.14-sailor.8-arm64-16k-aarch64-with-glibc2.41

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
| ESP32 (Espressif QEMU, icount) | key agreement, device side | 8.172 | 67.5445 | 0.121 |
| ESP32 (Espressif QEMU, icount) | key agreement, responder side | 3.868 | 67.5445 | 0.0573 |
| ESP32 (Espressif QEMU, icount) | signature keygen | 12.9445 | 33.7535 | 0.3835 |
| ESP32 (Espressif QEMU, icount) | sign | 29.2695 | 34.0795 | 0.8589 |
| ESP32 (Espressif QEMU, icount) | verify | 12.831 | 38.323 | 0.3348 |
| ESP32 (Espressif QEMU, icount) | peak stack (bytes) | 51040 | 1248 | 40.8974 |
| ESP32 networked (QEMU, wall clock) | key agreement, device side | 0.9684999999999999 | 11.157 | 0.0868 |
| ESP32 networked (QEMU, wall clock) | key agreement, responder side | 0.4625 | 11.157 | 0.0415 |
| ESP32 networked (QEMU, wall clock) | signature keygen | 1.25 | 5.626 | 0.2222 |
| ESP32 networked (QEMU, wall clock) | sign | 2.384 | 5.782 | 0.4123 |
| ESP32 networked (QEMU, wall clock) | verify | 1.0975 | 6.2665 | 0.1751 |
| ESP32 networked (QEMU, wall clock) | peak stack (bytes) | 50944 | 1248 | 40.8205 |
| Cortex-M4 64 MHz, 256 KiB (Renode) | key agreement, device side | 22.45125 | 28.4725 | 0.7885 |
| Cortex-M4 64 MHz, 256 KiB (Renode) | key agreement, responder side | 10.592 | 28.4725 | 0.372 |
| Cortex-M4 64 MHz, 256 KiB (Renode) | signature keygen | 33.579571 | 14.22625 | 2.3604 |
| Cortex-M4 64 MHz, 256 KiB (Renode) | sign | 78.944008 | 15.237125 | 5.181 |
| Cortex-M4 64 MHz, 256 KiB (Renode) | verify | 33.753625 | 18.260508 | 1.8484 |
| Cortex-M4 64 MHz, 256 KiB (Renode) | peak stack (bytes) | 51392 | 1668 | 30.8106 |
| Cortex-M0+ 48 MHz, 32 KiB (Renode) | key agreement, device side | 46.507251 | 294.437022 | 0.158 |
| Cortex-M0+ 48 MHz, 32 KiB (Renode) | key agreement, responder side | 22.404875 | 294.437022 | 0.0761 |
| Cortex-M0+ 48 MHz, 32 KiB (Renode) | signature keygen | 80.795135 | 147.105636 | 0.5492 |
| Cortex-M0+ 48 MHz, 32 KiB (Renode) | sign | 272.933771 | 149.647375 | 1.8238 |
| Cortex-M0+ 48 MHz, 32 KiB (Renode) | verify | 91.156198 | 167.865261 | 0.543 |
| Cortex-M0+ 48 MHz, 32 KiB (Renode) | peak stack (bytes) | 51536 | 1748 | 29.4828 |
| RV32IMAC 160 MHz, 400 KiB (Renode) | key agreement, device side | 12.381481 | 48.898196999999996 | 0.2532 |
| RV32IMAC 160 MHz, 400 KiB (Renode) | key agreement, responder side | 5.856075 | 48.898196999999996 | 0.1198 |
| RV32IMAC 160 MHz, 400 KiB (Renode) | signature keygen | 19.812403 | 24.433663 | 0.8109 |
| RV32IMAC 160 MHz, 400 KiB (Renode) | sign | 51.501593 | 25.386578 | 2.0287 |
| RV32IMAC 160 MHz, 400 KiB (Renode) | verify | 20.290716 | 28.973662 | 0.7003 |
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
| esp32-qemu-icount | selftest | A | ECDH-P256 keygen | 100 | 0 | 33.7535 | 33.779 | 33.797 | 0.0479 | 8100918.5 | 1200 |
| esp32-qemu-icount | selftest | A | ECDH-P256 shared | 100 | 0 | 33.791 | 33.819 | 33.825 | 0.0498 | 8109900.5 | 1136 |
| esp32-qemu-icount | selftest | A | ECDSA-P256 sign | 100 | 0 | 34.0795 | 34.11 | 34.116 | 0.0564 | 8179235.0 | 1248 |
| esp32-qemu-icount | selftest | A | ECDSA-P256 verify | 100 | 0 | 38.323 | 39.233 | 40.016 | 1.7983 | 9197685.0 | 1200 |
| esp32-qemu-icount | selftest | A | ML-DSA-44 keygen | 100 | 0 | 12.9445 | 12.946 | 12.947 | 0.9233 | 3106756.5 | 28448 |
| esp32-qemu-icount | selftest | A | ML-DSA-44 sign | 100 | 0 | 29.2695 | 70.748 | 169.282 | 61.9716 | 7024772.0 | 50944 |
| esp32-qemu-icount | selftest | A | ML-DSA-44 verify | 100 | 0 | 12.831 | 12.832 | 12.832 | 0.0133 | 3079496.5 | 30352 |
| esp32-qemu-icount | selftest | A | ML-KEM-512 decaps | 100 | 0 | 4.807 | 4.809 | 5.203 | 1.7958 | 1153762.5 | 16064 |
| esp32-qemu-icount | selftest | A | ML-KEM-512 encaps | 100 | 0 | 3.868 | 3.87 | 4.263 | 2.2217 | 928523.5 | 12576 |
| esp32-qemu-icount | selftest | A | ML-KEM-512 keygen | 100 | 0 | 3.365 | 3.369 | 3.764 | 2.5747 | 807676.0 | 9920 |
| esp32-qemu-icount | selftest | B | ECDH-P256 keygen | 100 | 0 | 33.752 | 33.777 | 33.808 | 0.0518 | 8100579.5 | 1200 |
| esp32-qemu-icount | selftest | B | ECDH-P256 shared | 100 | 0 | 33.79 | 33.828 | 33.851 | 0.061 | 8109739.5 | 1136 |
| esp32-qemu-icount | selftest | B | ECDSA-P256 sign | 100 | 0 | 34.083 | 34.114 | 34.123 | 0.0526 | 8179917.0 | 1248 |
| esp32-qemu-icount | selftest | B | ECDSA-P256 verify | 100 | 0 | 38.056 | 39.317 | 40.219 | 2.0481 | 9133552.5 | 1200 |
| esp32-qemu-icount | selftest | B | ML-DSA-44 keygen | 100 | 0 | 12.944 | 12.946 | 12.973 | 0.9622 | 3106741.5 | 28544 |
| esp32-qemu-icount | selftest | B | ML-DSA-44 sign | 100 | 0 | 29.56 | 96.129 | 214.243 | 74.74 | 7094487.5 | 51040 |
| esp32-qemu-icount | selftest | B | ML-DSA-44 verify | 100 | 0 | 12.831 | 12.832 | 12.832 | 0.0134 | 3079464.5 | 30352 |
| esp32-qemu-icount | selftest | B | ML-KEM-512 decaps | 100 | 0 | 4.807 | 4.832 | 5.206 | 1.8016 | 1153779.0 | 16160 |
| esp32-qemu-icount | selftest | B | ML-KEM-512 encaps | 100 | 0 | 3.869 | 3.899 | 4.266 | 2.2291 | 928512.0 | 12576 |
| esp32-qemu-icount | selftest | B | ML-KEM-512 keygen | 100 | 0 | 3.365 | 3.368 | 3.764 | 2.5656 | 807793.0 | 9920 |
| esp32-qemu-icount | selftest | B | sensor-1Hz job_response | 33 | 0 | 0.024 | 0.024 | 0.024 | 0.0 | None | None |
| esp32-qemu-icount | selftest | D | ML-DSA-44+SHA-256 fw_verify_tampered | 100 | 0 | 20.5855 | 20.589 | 20.589 | 0.0081 | 4942812.0 | 31760 |
| esp32-qemu-icount | selftest | D | ML-DSA-44+SHA-256 fw_verify_valid | 100 | 0 | 20.586 | 20.588 | 20.589 | 0.0079 | 4942709.0 | 31760 |
| esp32-qemu-net | net | A | ECDH-P256 keygen | 100 | 0 | 5.626 | 5.998 | 13.318 | 13.6451 | 1351080.0 | 1200 |
| esp32-qemu-net | net | A | ECDH-P256 shared | 100 | 0 | 5.531 | 5.904 | 8.282 | 5.971 | 1328155.0 | 1136 |
| esp32-qemu-net | net | A | ECDSA-P256 sign | 100 | 0 | 5.782 | 6.145 | 7.746 | 4.2587 | 1388395.0 | 1248 |
| esp32-qemu-net | net | A | ECDSA-P256 verify | 100 | 0 | 6.2665 | 6.698 | 14.173 | 13.1983 | 1505575.0 | 1232 |
| esp32-qemu-net | net | A | ML-DSA-44 keygen | 100 | 0 | 1.25 | 1.329 | 1.453 | 3.6431 | 300605.0 | 28448 |
| esp32-qemu-net | net | A | ML-DSA-44 sign | 100 | 0 | 2.384 | 5.645 | 8.59 | 50.8986 | 572735.0 | 50944 |
| esp32-qemu-net | net | A | ML-DSA-44 verify | 100 | 0 | 1.0975 | 1.145 | 1.194 | 2.6411 | 264135.0 | 30352 |
| esp32-qemu-net | net | A | ML-KEM-512 decaps | 100 | 0 | 0.451 | 0.487 | 0.511 | 5.1465 | 108725.0 | 16064 |
| esp32-qemu-net | net | A | ML-KEM-512 encaps | 100 | 0 | 0.4625 | 0.518 | 0.576 | 6.3976 | 111580.0 | 12576 |
| esp32-qemu-net | net | A | ML-KEM-512 keygen | 100 | 0 | 0.5175 | 0.634 | 0.736 | 9.7924 | 125165.0 | 9920 |
| esp32-qemu-net | net | B | ECDH-P256 keygen | 100 | 0 | 5.703 | 6.125 | 7.818 | 4.9036 | 1370265.0 | 1200 |
| esp32-qemu-net | net | B | ECDH-P256 shared | 100 | 0 | 5.661 | 6.12 | 6.484 | 3.3213 | 1359550.0 | 1136 |
| esp32-qemu-net | net | B | ECDSA-P256 sign | 100 | 0 | 5.848 | 6.108 | 8.265 | 5.5656 | 1404990.0 | 1248 |
| esp32-qemu-net | net | B | ECDSA-P256 verify | 100 | 0 | 6.4335 | 6.807 | 12.242 | 9.6944 | 1544880.0 | 1200 |
| esp32-qemu-net | net | B | ML-DSA-44 keygen | 100 | 0 | 1.253 | 1.362 | 1.433 | 3.8056 | 301195.5 | 28448 |
| esp32-qemu-net | net | B | ML-DSA-44 sign | 100 | 0 | 2.531 | 6.975 | 12.347 | 62.2139 | 608105.5 | 50944 |
| esp32-qemu-net | net | B | ML-DSA-44 verify | 100 | 0 | 1.0995 | 1.216 | 1.304 | 4.1132 | 265165.5 | 30448 |
| esp32-qemu-net | net | B | ML-KEM-512 decaps | 100 | 0 | 0.462 | 0.509 | 0.571 | 6.1333 | 111345.5 | 16064 |
| esp32-qemu-net | net | B | ML-KEM-512 encaps | 100 | 0 | 0.468 | 0.522 | 0.581 | 6.286 | 112909.5 | 12576 |
| esp32-qemu-net | net | B | ML-KEM-512 keygen | 100 | 0 | 0.5375 | 0.632 | 0.658 | 7.7252 | 129965.5 | 9920 |
| esp32-qemu-net | net | B | sensor-1Hz job_response | 5 | 1 | 0.377 | 1.003 | 1.003 | 62.1749 | None | None |
| esp32-qemu-net | net | C | ML-KEM-512+ML-DSA-44 session | 100 | 0 | 7.4885 | 8.044 | 8.801 | 4.892 | 1800180.0 | 31296 |
| esp32-qemu-net | net | D | ML-DSA-44+SHA-256 fw_verify_tampered | 100 | 0 | 9.899 | 10.946 | 43.042 | 32.3063 | 2378650.0 | 31760 |
| esp32-qemu-net | net | D | ML-DSA-44+SHA-256 fw_verify_valid | 100 | 0 | 9.902 | 10.906 | 15.259 | 6.5016 | 2378835.5 | 31760 |
| esp32-qemu-net | net | E | ML-KEM-512+ML-DSA-44 session | 1000 | 0 | 7.4885 | 8.021 | 32.832 | 15.4364 | 1801000.0 | 31296 |
| esp32-qemu-net | net | E | ML-KEM-512+ML-DSA-44 session_interrupt_injected | 10 | 0 | 2.5075 | 2.779 | 2.779 | 13.4985 | 618620.0 | 10240 |
| renode-cm0p-32k | classical@32k | A | ECDH-P256 keygen | 300 | 0 | 147.105636 | 147.175271 | 147.25625 | 0.0299 | 7061799.5 | 1648 |
| renode-cm0p-32k | classical@32k | A | ECDH-P256 shared | 300 | 0 | 147.331386 | 147.40577 | 147.454521 | 0.0309 | 7072596.5 | 1592 |
| renode-cm0p-32k | classical@32k | A | ECDSA-P256 sign | 300 | 0 | 149.647375 | 149.736875 | 149.804396 | 0.0373 | 7183779.0 | 1688 |
| renode-cm0p-32k | classical@32k | A | ECDSA-P256 verify | 300 | 0 | 167.865261 | 172.878 | 175.495145 | 1.6806 | 8058231.5 | 1748 |
| renode-cm0p-32k | kem@32k | A | ML-KEM-512 decaps | 300 | 0 | 28.287813 | 28.293875 | 30.16925 | 1.1915 | 1358508.0 | 16544 |
| renode-cm0p-32k | kem@32k | A | ML-KEM-512 encaps | 300 | 0 | 22.404875 | 22.411625 | 24.28725 | 1.5034 | 1076121.5 | 13040 |
| renode-cm0p-32k | kem@32k | A | ML-KEM-512 keygen | 300 | 0 | 18.219438 | 18.226021 | 20.10175 | 1.8476 | 875226.0 | 10368 |
| renode-cm0p-32k | sign@64k | A | ML-DSA-44 keygen | 300 | 0 | 80.795135 | 80.800396 | 80.802875 | 0.6018 | 3878880.0 | 28872 |
| renode-cm0p-32k | sign@64k | A | ML-DSA-44 sign | 300 | 0 | 272.933771 | 791.480791 | 1040.553188 | 61.2374 | 13101529.0 | 51536 |
| renode-cm0p-32k | sign@64k | A | ML-DSA-44 verify | 300 | 0 | 91.156198 | 91.162375 | 91.16725 | 0.0046 | 4376214.0 | 30848 |
| renode-cm0p-32k | verify@32k | D | ML-DSA-44+SHA-256 fw_verify_tampered | 300 | 0 | 261.732021 | 261.732895 | 261.733146 | 0.0002 | 12566280.0 | 32384 |
| renode-cm0p-32k | verify@32k | D | ML-DSA-44+SHA-256 fw_verify_valid | 300 | 0 | 261.731823 | 261.732645 | 261.733271 | 0.0002 | 12566131.0 | 32384 |
| renode-cm4-256k | all@256k | A | ECDH-P256 keygen | 300 | 0 | 14.22625 | 14.251125 | 14.276625 | 0.1123 | 910588.0 | 1552 |
| renode-cm4-256k | all@256k | A | ECDH-P256 shared | 300 | 0 | 14.24625 | 14.27575 | 14.290375 | 0.1179 | 911868.0 | 1512 |
| renode-cm4-256k | all@256k | A | ECDSA-P256 sign | 300 | 0 | 15.237125 | 15.271875 | 15.293125 | 0.1395 | 975292.0 | 1600 |
| renode-cm4-256k | all@256k | A | ECDSA-P256 verify | 300 | 0 | 18.260508 | 18.67689 | 18.88425 | 1.4417 | 1168788.5 | 1668 |
| renode-cm4-256k | all@256k | A | ML-DSA-44 keygen | 300 | 0 | 33.579571 | 33.582125 | 33.5835 | 0.9313 | 2149201.0 | 28840 |
| renode-cm4-256k | all@256k | A | ML-DSA-44 sign | 300 | 0 | 78.944008 | 225.103391 | 436.404781 | 62.255 | 5052528.5 | 51392 |
| renode-cm4-256k | all@256k | A | ML-DSA-44 verify | 300 | 0 | 33.753625 | 33.755375 | 33.756125 | 0.0035 | 2160344.0 | 30784 |
| renode-cm4-256k | all@256k | A | ML-KEM-512 decaps | 300 | 0 | 13.27375 | 13.278125 | 14.293875 | 1.5002 | 849632.0 | 16504 |
| renode-cm4-256k | all@256k | A | ML-KEM-512 encaps | 300 | 0 | 10.592 | 10.5965 | 11.61225 | 1.8784 | 678000.0 | 13000 |
| renode-cm4-256k | all@256k | A | ML-KEM-512 keygen | 300 | 0 | 9.1775 | 9.182 | 10.19775 | 2.1668 | 587480.0 | 10352 |
| renode-cm4-256k | all@256k | D | ML-DSA-44+SHA-256 fw_verify_tampered | 300 | 0 | 108.599 | 108.599141 | 108.599141 | 0.0001 | 6951760.0 | 32264 |
| renode-cm4-256k | all@256k | D | ML-DSA-44+SHA-256 fw_verify_valid | 300 | 0 | 108.599 | 108.599141 | 108.599141 | 0.0001 | 6951640.0 | 32264 |
| renode-rv32-400k | all@400k | A | ECDH-P256 keygen | 300 | 0 | 24.433663 | 24.474663 | 24.500444 | 0.0976 | 3909459.0 | 1484 |
| renode-rv32-400k | all@400k | A | ECDH-P256 shared | 300 | 0 | 24.464534 | 24.501844 | 24.528419 | 0.0929 | 3914398.5 | 1436 |
| renode-rv32-400k | all@400k | A | ECDSA-P256 sign | 300 | 0 | 25.386578 | 25.437569 | 25.466787 | 0.1074 | 4061925.5 | 1532 |
| renode-rv32-400k | all@400k | A | ECDSA-P256 verify | 300 | 0 | 28.973662 | 29.717963 | 30.101294 | 1.5816 | 4635859.0 | 1580 |
| renode-rv32-400k | all@400k | A | ML-DSA-44 keygen | 300 | 0 | 19.812403 | 19.8131 | 19.813825 | 0.776 | 3170058.5 | 28864 |
| renode-rv32-400k | all@400k | A | ML-DSA-44 sign | 300 | 0 | 51.501593 | 143.406625 | 241.892856 | 60.8869 | 8240329.0 | 51392 |
| renode-rv32-400k | all@400k | A | ML-DSA-44 verify | 300 | 0 | 20.290716 | 20.291306 | 20.2919 | 0.0018 | 3246588.5 | 30800 |
| renode-rv32-400k | all@400k | A | ML-KEM-512 decaps | 300 | 0 | 7.280631 | 7.283131 | 7.836906 | 1.3683 | 1164974.0 | 16464 |
| renode-rv32-400k | all@400k | A | ML-KEM-512 encaps | 300 | 0 | 5.856075 | 5.858575 | 6.41235 | 1.7001 | 937046.0 | 12992 |
| renode-rv32-400k | all@400k | A | ML-KEM-512 keygen | 300 | 0 | 5.10085 | 5.10335 | 5.657125 | 1.9509 | 816210.0 | 10320 |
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
| unor3-simavr | classical | 1 | ok | 2048 | 1072 | 894 |
| renode-cm4-256k | all@256k | 1 | ok | 262144 | 9912 | 51392 |
| renode-cm4-256k | all@256k | 2 | ok | 262144 | 9912 | 51392 |
| renode-cm4-256k | all@256k | 3 | ok | 262144 | 9912 | 51392 |
| renode-cm0p-32k | kem@32k | 1 | ok | 32768 | 3296 | 16544 |
| renode-cm0p-32k | kem@32k | 2 | ok | 32768 | 3296 | 16544 |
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
| esp32-qemu-net | net | 1 | gate failed (exit 1) | None | None | 50944 |

Uno R3 PQC: UNSUPPORTED, see experiments/boundaries/unor3-pqc.json (never built, per PROJECT_RULES).
