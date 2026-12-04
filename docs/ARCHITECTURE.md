# System architecture

## Why this shape

One crypto implementation, one wire protocol, compiled for every target
(host, ESP32, simulated boards) from the same source. This is what lets a
host pilot, a QEMU/Renode run, and a physical ESP32 capture all be compared
honestly later — they're the same code under different clocks.

## Components

| Component | Responsibility | Lives in |
|---|---|---|
| Crypto adapter | Fixed C API wrapping pinned ML-KEM-512 / ML-DSA-44 implementations | `shared/crypto_adapter.{h,c}` |
| Host runtime | ctypes binding + reference protocol + gateway + device peer | `host/` |
| ESP32 firmware | FreeRTOS self-test, stages A–E, Wi-Fi session, firmware verify | `firmware/` |
| Firmware signing | Offline manifest signer / verifier, host + MCU | `host/signer.py`, `firmware/components/firmware_verify/` |
| Hardware CLIs | Flash, capture, benchmark — one script per board, zero arguments prints usage | `hardware-lab/` |
| Simulators | QEMU (real ESP32 image) + Renode/SimAVR (fabricated other-board profiles) | `sim/` |
| Results pipeline | Parse serial/JSONL → CSV → campaign evaluation | `scripts/` |
| Optional browser console | Local-only demo/benchmark UI (build last, CLI is primary) | `host/web_server.py`, `web/` |

## Crypto: one implementation everywhere

`shared/crypto_adapter.c` wraps the pinned upstream portable C from
`third_party/mlkem-native` and `third_party/mldsa-native`, commits pinned in
`dependencies.lock`, parameter sets fixed with
`-DMLK_CONFIG_PARAMETER_SET=512 -DMLD_CONFIG_PARAMETER_SET=44`. The same
adapter compiles for:
- the host, as `build/libpqc.so`, loaded via `ctypes` in `host/crypto.py`
  (Python has no PQC fallback — `make` must run before any host code runs)
- the ESP32, as `firmware/components/crypto_adapter`, plus `random_esp.c`
  for entropy
- any simulated board profile, reusing the same adapter and a per-platform
  `randombytes`/timer/logging shim

Entropy is per-platform and never faked: `shared/random_host.c` reads
`/dev/urandom`; every port must supply a reviewed RNG and fail rather than
fall back to a weak substitute. A test-vector deterministic generator must
be a separate build setting from live keys, never silently shared.

Byte sizes (ML-KEM-512 / ML-DSA-44, for buffer sizing and wire-size math):

| Object | Bytes |
|---|---:|
| ML-KEM-512 public key | 800 |
| ML-KEM-512 expanded secret key | 1,632 |
| ML-KEM-512 ciphertext | 768 |
| ML-KEM-512 shared secret | 32 |
| ML-DSA-44 public key | 1,312 |
| ML-DSA-44 expanded secret key | 2,560 |
| ML-DSA-44 signature | 2,420 |

(Larger parameter sets — ML-KEM-768/1024, ML-DSA-65/87 — are a Phase-6
extension once the 512/44 baseline is solid; see IMPLEMENTATION_PLAN.)

## Wire protocol (implemented twice, must stay byte-compatible)

Python reference: `host/protocol.py`. C: `firmware/components/protocol/protocol.c`.
`scripts/check_c_interop.py` checks one against the other over host sockets.

- All multibyte integers network-endian. Frame header: version u8, type u8,
  session ID 16 bytes, payload length u32. Payload cap: 4,096 bytes.
  Types: hello=1, reply=2, device confirmation=3, gateway confirmation=4,
  protected record=5. Suite `0x0001` fixes
  ML-KEM-512 / ML-DSA-44 / HKDF-SHA256 / AES-256-GCM.
- **Device hello:** protocol version, offered suite, device nonce (32 B),
  ephemeral ML-KEM public key (800 B).
- **Gateway reply:** selected suite, gateway nonce (32 B), KEM ciphertext
  (768 B), ML-DSA signature (2,420 B) over the transcript
  `"PQC-IOT-v1\0device\0gateway\0" || hello || reply_without_signature`
  (pure ML-DSA, context `pqc-iot-v1`).
- **Device validation:** verify the gateway's signature against the
  provisioned gateway public key, then decapsulate.
- **Key derivation:** HKDF-SHA256, salt = SHA-256(transcript), separate
  labeled keys for device→gateway, gateway→device, and confirmation.
- **Key confirmation:** both sides exchange and verify a transcript-bound,
  role-bound confirmation MAC before any application data moves.
- **Protected records:** AES-256-GCM, per-direction key, nonce =
  `zero_u32 || sequence_u64`, AAD = `session_id || direction_u8 || type_u8 ||
  sequence_u64`. Strict monotonic sequence check rejects replay; a failed
  authentication never advances the receive counter.
- **Session cleanup:** ephemeral keys and shared secrets wiped (C side) on
  exit or failure. (Python immutable `bytes` objects cannot promise
  zeroization — host tools are a lab peer, not a production implementation.)

Sizes: the full handshake is 4,208 bytes across four 22-byte-header frames,
before TCP/IP/Wi-Fi overhead. Each protected record adds 46 application
bytes (22 header + 8 sequence + 16 GCM tag) to its payload.

This authenticates the **gateway to the device only**. Device identity is
metadata, not an authenticated claim — flag this explicitly in any report;
a production system needs a reviewed protocol and provisioned device
identity.

## Firmware verification (independent of the session protocol)

1. Host signer (`host/signer.py`) hashes the candidate image with SHA-256,
   builds a binary manifest (format id, target, version, length, digest,
   signer key id), signs the manifest with ML-DSA-44.
2. Verifier (`host/firmware_verify.py`, and the MCU equivalent in
   `firmware/components/firmware_verify/`, which streams the image in ≤1 KiB
   chunks so no image-sized RAM buffer is needed) checks the manifest
   signature against the trusted public key, enforces target/version policy,
   recomputes and compares the digest.
3. **Verification only produces a decision.** It does not activate an image,
   touch secure boot, or persist a rollback counter — OTA staging/activation
   and hardware-backed rollback protection are explicitly out of scope until
   a later phase, and must never be implied as "done" by a passing verify.

## Gateway, concurrency, and the optional MQTT bridge

`host/gateway.py` is the TCP server: bounded concurrent workers, excess
connections rejected, 10-second socket timeouts. The encrypted gateway ACK
means **queue acceptance**, not broker delivery — those are different trust
and delivery boundaries and must be reported separately. With the optional
Paho bridge (`host/mqtt_bridge.py`), accepted telemetry enters a bounded
volatile queue, published at MQTT QoS 1; broker delivery is confirmed by a
separately recorded PUBACK, and a live-subscriber check is the only way to
rule out QoS-1 duplicate delivery.

```
Lab controller → ESP32 endpoint → Trusted gateway → MQTT broker (optional)
      run manifest      sensor + PQC +      session/network log     PUBACK +
      serial capture    protected TCP                               subscriber log
```

## Results pipeline

`scripts/run_storage.py`-style run folders:
`results/raw/{hw|sim|host}_<board>_<profile>_<timestamp>_<id>/`, holding the
serial transcript (if any), `records.jsonl`, `events.csv`, `manifest.json`,
`summary.json`. `scripts/analyse_results.py` / `merge_board_results.py` /
`campaign_method.py` (freeze / report / check-factor) produce
`results/processed/`. `scripts/evaluate_campaign.py` applies declared
budgets from `experiments/hardware/campaign.json` and emits a Pareto-ranked
decision (see `docs/BENCHMARK_METHODOLOGY.md` §Recommendation model).

## What is explicitly NOT built in the first working version

Device-side authentication, OTA activation, hardware-rooted rollback,
ML-KEM-768/ML-DSA-65+, a maintained/reviewed production protocol stack, and
any claim of FIPS module validation. Build these only as later, clearly
labeled phases — never let an earlier doc's absence of these features turn
into an implicit claim that they exist.
