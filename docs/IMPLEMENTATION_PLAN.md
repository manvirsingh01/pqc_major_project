# Implementation plan and acceptance gates

Build in this order. Each phase has an explicit gate — do not start the
next phase until the current one's gate is met and demonstrably run (not
just "should work"). This mirrors how the original prototype actually
progressed (host → ESP32 self-test → Wi-Fi → physical capture → ports →
sweep), which is the order that caught real problems early.

## Phase 0 — host crypto and protocol
**Build:** vendor `mlkem-native` and `mldsa-native` at pinned commits into
`third_party/`, record them in `dependencies.lock`. Write
`shared/crypto_adapter.{h,c}` wrapping ML-KEM-512 and ML-DSA-44 behind one
fixed API. Build `build/libpqc.so`; bind it in `host/crypto.py` via ctypes.
Write `host/protocol.py` (wire protocol from ARCHITECTURE.md).
**Gate:** upstream known-answer vectors pass for both algorithms on the
host; `make test` is green.

## Phase 1 — host demo: gateway, device, firmware signing
**Build:** `host/gateway.py`, `host/device.py`, `host/signer.py`,
`host/firmware_verify.py`. A full session: device hello → gateway reply →
key confirmation → one protected sensor record → protected ACK. Sign a
firmware candidate, verify it, verify that a tampered image is rejected.
**Gate:** `make demo` runs two host peers over a local socket end to end:
session established, record exchanged, signed image accepted, tampered
image rejected. `make test` still green.

## Phase 2 — host benchmark pilot
**Build:** `scripts/run_storage.py` run-folder convention,
`scripts/analyse_results.py`. A host pilot: 10 warm-ups + 100 measured
iterations × 3 independent processes for KEM keygen/encaps/decaps and
ML-DSA keygen/sign/verify, plus the P-256 classical reference.
**Gate:** `make benchmark` produces a `results/raw/<run>/` with every
null-able field explicitly null where unmeasured (never fabricated), and
`results/processed/host-pilot.csv` summarizes it correctly, warm-ups
excluded from the timed stats.

## Phase 3 — ESP32 self-test firmware + QEMU
**Build:** `firmware/` ESP-IDF project: `crypto_adapter` component wired to
the shared adapter + `random_esp.c`; `main/main.c` running Stage A (primitive
only) and Stage D (firmware verify) against committed public fixtures
(`firmware/main/fixture.h`, generated only deliberately via
`scripts/generate_fixture.py`); `scripts/run_qemu.py`.
**Gate:** compiled self-test image boots in Espressif QEMU, at least one
timed operation and both firmware-verification decisions (valid accepted,
modified rejected) recorded, environment tagged `simulation`.

## Phase 4 — ESP32 Wi-Fi session + physical hardware
**Build:** `firmware/components/protocol/protocol.c` (must byte-match
`host/protocol.py` — add `scripts/check_c_interop.py`), Stage B (sensor
task concurrency) and Stage C (fresh authenticated session). Write
`hardware-lab/esp32` CLI (ports/build/flash/capture/configure/gateway/
install-pqc/install-classical/bench-pqc/bench-classical/install-full/
check-full/system-check), per HARDWARE_ESP32_GUIDE.md.
**Gate:** flash a real ESP32, `hardware-lab/esp32 check-full` passes a
fresh boot end to end over real Wi-Fi against the host gateway, environment
tagged `hardware`. This is the first physical-hardware milestone — do not
claim it before an actual board has actually run it.

## Phase 5 — Arduino Uno classical baseline
**Build:** `hardware-lab/uno-r3` CLI and PlatformIO project using micro-ecc
for ECDSA P-256, per HARDWARE_UNO_GUIDE.md. Explicitly do **not** attempt a
PQC port — instead compute and record the exact SRAM deficit
(buffer-bytes-needed − 2,048) as a quantified `FAIL_MEMORY`/`UNSUPPORTED`
campaign entry.
**Gate:** `hardware-lab/uno-r3 bench-classical` runs on a real Uno and
produces a `results/raw/hw_unor3_classical_*/` capture; the PQC-infeasibility
entry exists in the campaign config with its numeric justification, not
just a comment.

## Phase 6 — simulated multi-board sweep (Renode/SimAVR)
**Build:** `sim/renode/*.repl` platform files for the board catalogue in
SIMULATION_GUIDE.md, `scripts/run_renode.py`. Port the firmware's
platform-shim layer (RNG, timer, logging) to at least three materially
different simulated profiles across different architectures/resource
tiers (not five at once — one board, confirm it works, then expand).
**Gate:** at least one Cortex-M profile and one RV32 profile boot the
shared crypto adapter under Renode and report Stage-A timed operations,
environment tagged `simulation`; a deliberately shrunk RAM/flash profile
demonstrates a recorded `FAIL_MEMORY` boundary.

## Phase 7 — energy instrumentation
**Build:** power-marker GPIO toggling around each primitive in firmware;
`scripts/integrate_energy.py` implementing the trapezoidal join from
BENCHMARK_METHODOLOGY. Wire this up for the ESP32 (and the Uno if an
external meter is available).
**Gate:** a real `trace.csv` + `energy_manifest.json` integrate into a
joules figure for at least one full ESP32 stage; simulated boards instead
get a clearly-labeled `estimated` energy figure from cycle counts ×
datasheet current, never written to the same field as a measured value.

## Phase 8 — full campaign, evaluation, and report
**Build:** `experiments/hardware/campaign.json`, `scripts/campaign_method.py`
(freeze/report/check-factor), `scripts/evaluate_campaign.py` (Pareto /
budget evaluator from BENCHMARK_METHODOLOGY). Run the real three-power-cycle
campaign on ESP32 (full profile) and Uno (classical), plus the simulated
sweep's recorded boundaries.
**Gate:** `evaluate_campaign.py` produces a decision
(`PASS`/`FAIL_*`/`UNSUPPORTED`/`INSUFFICIENT_EVIDENCE`) per configuration
with its exact failing budget named — not a bare "fail." The project report
states the smallest tested PASS configuration per role (KEM use, firmware
verification, signing) and its adjacent failure, exactly as
BENCHMARK_METHODOLOGY requires, with every limitation from
PROJECT_RULES.md still visible in the final text.

## Optional, build last if at all
Browser console (`host/web_server.py` + `web/`) for local demo/benchmark
convenience; MQTT bridge live-broker validation; Zephyr/Pico source
integrations for boards you might later buy for real; ML-KEM-768/ML-DSA-65+
parameter sets; OTA activation and hardware-rooted rollback. None of these
block the research question above and none should be started before Phase
8's gate is met.
