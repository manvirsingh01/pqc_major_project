# Arduino Uno R3 hardware guide (the "boundary" board)

ATmega328P, AVR 8-bit, 2 KB SRAM / 32 KB flash. This board's role in the
project is **the small-memory boundary marker and the classical-crypto
baseline** — not a second PQC target.

## Why PQC is not attempted here

The shared ML-KEM-512 keypair interface needs 800 + 1,632 = 2,432 bytes of
output buffers alone, before stack or any working memory. ML-DSA-44 needs a
2,420-byte signature buffer. Both exceed the Uno's entire 2,048 bytes of
SRAM on their own. This is a **useful negative result**, not a project gap:
record it in the campaign evaluation as `UNSUPPORTED`/`FAIL_MEMORY` with the
exact byte deficit quantified, rather than silently skipping the board.

(If a genuinely reduced-memory experimental ML-KEM/ML-DSA port later
becomes available, it can be wired in as an optional extra target behind the
same CLI — but don't build or attempt a half-working port as part of the
core project; the honest "it doesn't fit, here's by how much" result is the
useful one for the research question.)

## Setup

```sh
PYTHON=.venv/bin/python hardware-lab/uno-r3 setup     # fetches PlatformIO, AVR platform, micro-ecc into project-local dirs
hardware-lab/uno-r3 ports
hardware-lab/uno-r3 build
PORT=/dev/ttyACM0        # or /dev/cu.usbmodem...
hardware-lab/uno-r3 flash "$PORT"
hardware-lab/uno-r3 check "$PORT"
```

## What it measures

```sh
hardware-lab/uno-r3 bench-classical "$PORT"
hardware-lab/uno-r3 summary
```

10 warm-ups + 100 measured iterations of ECDSA P-256 key generation,
signing a 32-byte zero digest, and verification, via micro-ecc, timed with
`micros()` outside of serial output. A final check must reject a modified
digest. Inputs use a fixed pseudorandom sequence so the workload repeats
across runs — keys/signatures here are benchmark fixtures, not security
material. Note explicitly in any comparison against ESP32: different
library, different RNG, different signature encoding — don't present raw
numbers as apples-to-apples without that caveat.

## Reading results

Each capture writes to `results/raw/hw_unor3_classical_*/`: serial
transcript, `records.jsonl`, `events.csv`, `manifest.json`, `summary.json`.
Negative iteration numbers are warm-ups. A complete run ends with a
`classical_complete` event and a zero exit status; interrupted/failed runs
keep their partial evidence. `hardware-lab/uno-r3 summary` merges into
`results/processed/by-board/unor3.csv` / `unor3-classical.csv`. Serial
timing alone gives no energy or peak-stack measurement for this board —
if an energy number is ever wanted here, it needs the same external
instrument + GPIO-marker setup as the ESP32 guide.
