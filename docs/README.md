# PQC IoT Lab

What is the smallest IoT device that can reliably run post-quantum
cryptography (ML-KEM-512 for key establishment, ML-DSA-44 for firmware
authentication) for secure wireless communication and firmware
verification — and how does it compare to the same device's existing
classical crypto?

This repository does not exist yet. The `docs/` folder is the complete
build spec for Claude Code (or any coding agent) to build it from scratch,
CLI-first, in the phase order in `docs/IMPLEMENTATION_PLAN.md`.

- **Hardware you actually have:** ESP32 (full PQC + Wi-Fi + firmware-verify
  track) and Arduino Uno R3 (classical-crypto baseline + documented
  PQC-infeasibility boundary — see `docs/HARDWARE_UNO_GUIDE.md`).
- **Everything else is simulated** (Renode/SimAVR/QEMU) across a catalogue
  of other architectures and memory sizes, to answer "how small can it go"
  without buying every board — see `docs/SIMULATION_GUIDE.md`.
- **No GUI required.** Every result is reachable from a CLI
  (`make ...`, `hardware-lab/esp32 ...`, `hardware-lab/uno-r3 ...`,
  `scripts/run_renode.py ...`). A browser console is optional and last.

Read in this order: `CLAUDE.md` → `docs/ARCHITECTURE.md` →
`docs/BENCHMARK_METHODOLOGY.md` → `docs/PROJECT_RULES.md` →
`docs/HARDWARE_ESP32_GUIDE.md` / `docs/HARDWARE_UNO_GUIDE.md` →
`docs/SIMULATION_GUIDE.md` → `docs/IMPLEMENTATION_PLAN.md`.
