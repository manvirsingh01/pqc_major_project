# CLAUDE.md

Guidance for Claude Code (or any coding agent) building this repository from
scratch. This project does not exist yet — these docs are the full spec.
Build it in the phase order in `docs/IMPLEMENTATION_PLAN.md`; do not jump
ahead to later phases before earlier ones compile and pass their gate.

## The research question

What is the smallest **tested** IoT hardware configuration that can reliably
run **ML-KEM-512** (key establishment, FIPS 203) and **ML-DSA-44**
(authentication / firmware-signature verification, FIPS 204), under a real
sensor + networking workload, within declared latency/memory/energy/
reliability budgets — compared against the same device's classical crypto
(ECDH/ECDSA P-256)?

The answer must always be a minimum **among tested configurations**, tied to
a specific algorithm, implementation, role and workload — never a general
claim about a chip family. See `docs/PROJECT_RULES.md` for the hard rules
that keep this honest (never invent a measurement, always keep failed runs,
always label host vs. simulation vs. hardware).

## Hardware actually available for physical runs

- **ESP32** (classic WROOM-class DevKit, dual-core Xtensa LX6, 520 KB SRAM) —
  the full track: ML-KEM-512 + ML-DSA-44 (keygen/sign/verify), the wire
  protocol, firmware verification, and a Wi-Fi session against the host
  gateway.
- **Arduino Uno R3** (ATmega328P, 2 KB SRAM / 32 KB flash) — classical-only
  track (ECDSA P-256 via micro-ecc). ML-KEM-512 needs 800+1,632 bytes of
  buffers and ML-DSA-44 a 2,420-byte signature; both exceed the Uno's SRAM
  before stack and working memory even start. **Do not attempt to force PQC
  onto the Uno** — record that infeasibility as a first-class, quantified
  result (see `docs/PROJECT_RULES.md`), and use the Uno purely as the
  classical-crypto baseline and as the small-memory boundary marker in the
  minimum-configuration sweep.

Every other board in `docs/SIMULATION_GUIDE.md`'s catalogue (ESP32-C3/S3,
nRF52840, STM32 Nucleo, RP2040/Pico, etc.) is **simulated only** — that is
how this project answers "how small can it go" without buying every board.
A simulated result is never reported as a hardware result.

## Repo layout to create

```
pqc-iot-lab/
├── CLAUDE.md                      (this file)
├── README.md                      (quickstart — mirrors docs/README.md)
├── Makefile                       (thin wrapper: build/test/demo/web/benchmark)
├── dependencies.lock              (pinned third_party commits)
├── requirements.txt
├── shared/                        (crypto_adapter.{h,c}: one API, every platform)
├── third_party/                   (mlkem-native, mldsa-native — vendored, pinned)
├── host/
│   ├── crypto.py                  (ctypes binding to shared libpqc)
│   ├── protocol.py                (wire protocol, Python reference)
│   ├── gateway.py                 (TCP server, ML-DSA signer, optional MQTT bridge)
│   ├── device.py                  (test device peer)
│   ├── signer.py                  (offline firmware signer)
│   ├── firmware_verify.py         (host-side manifest/image verifier)
│   ├── mqtt_bridge.py
│   └── web_server.py + web/       (optional local console — build after CLI works)
├── firmware/
│   ├── main/                      (ESP32 app: stages A–E state machine)
│   ├── components/
│   │   ├── crypto_adapter/
│   │   ├── protocol/
│   │   └── firmware_verify/
│   ├── sdkconfig.defaults / .network / .study
│   ├── diagram.json + wokwi.toml  (Wokwi)
├── hardware-lab/
│   ├── esp32                      (CLI: build/flash/capture/bench-pqc/bench-classical/gateway/configure/system-check)
│   └── uno-r3                     (CLI: setup/build/flash/check/bench-classical)
├── sim/
│   ├── qemu/                      (Espressif QEMU runner for the real ESP32 image)
│   └── renode/                    (platform .repl/.resc files for every simulated board)
├── scripts/
│   ├── fetch_dependencies.py
│   ├── collect_serial.py
│   ├── run_qemu.py
│   ├── run_renode.py
│   ├── analyse_results.py
│   ├── merge_board_results.py
│   ├── campaign_method.py         (freeze / report / check-factor)
│   ├── evaluate_campaign.py       (Pareto / budget evaluator)
│   └── integrate_energy.py
├── experiments/                   (frozen plans, campaign configs, mosquitto config)
├── tests/                         (vectors, interop, protocol, parser)
├── results/raw/ + results/processed/   (gitignored except samples)
├── reports/
└── docs/                          (this package's other files — keep them, extend them)
```

## Build commands this repo must expose once built

```sh
python3 -m venv .venv && . .venv/bin/activate
python -m pip install -r requirements.txt
python scripts/fetch_dependencies.py --check
make                 # build/libpqc.so from shared/crypto_adapter.c
make test            # upstream vectors + unittests
make demo            # two host peers: handshake, AES-GCM record, signed/tampered firmware
make benchmark        # host pilot -> results/raw/<run>

hardware-lab/esp32 build | flash PORT | capture PORT | bench-pqc PORT | bench-classical PORT
hardware-lab/uno-r3 setup | build | flash PORT | bench-classical PORT

python scripts/run_qemu.py --qemu <path-to-qemu-system-xtensa>
python scripts/run_renode.py --platform sim/renode/<board>.repl --elf <firmware.elf>
```

## Non-negotiable rules (see docs/PROJECT_RULES.md for the full list)

1. Never invent or fill in a measurement. Missing RAM/cycles/energy/sensor
   values are `null`, never estimated silently.
2. Keep host, simulation, and hardware results in separate, explicitly
   labeled result trees. Never blend them into one "performance" number.
3. Failed and interrupted runs are retained, never filtered out.
4. No result claims a minimum viable hardware configuration until the full
   campaign (three independent power cycles, frozen plan, complete stage
   coverage) has run — see `docs/BENCHMARK_METHODOLOGY.md`.
5. Do not rewrite historical files under `results/raw/`.
6. Secrets (`.secrets/`, `firmware/sdkconfig`, Wi-Fi credentials) never go in
   source control.

## Order of work

Follow `docs/IMPLEMENTATION_PLAN.md` phase by phase. Each phase ends with
something you can actually run and show the user, not a pile of unfinished
scaffolding.
