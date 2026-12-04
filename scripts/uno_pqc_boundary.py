"""Quantified PQC-infeasibility entry for the Arduino Uno R3 (Phase 5 boundary).

  python3 scripts/uno_pqc_boundary.py [--classical-run DIR] [--esp32-run DIR] [--force]
      -> experiments/boundaries/unor3-pqc.json

No PQC port is attempted on the Uno (docs/HARDWARE_UNO_GUIDE.md). Instead, per role
(KEM use, firmware verification, device signing), this computes the bytes that
must be live at once *through the shared adapter API*, read from the constants in
shared/crypto_adapter.h, and subtracts the ATmega328P's 2,048 B of SRAM.
That is a lower bound: it counts no stack, no working memory and no
protocol state, so the true deficit is larger.

Two optional pieces of context are attached, each with its provenance:
  - the measured classical baseline (simavr run): static RAM + painted-stack peak,
    i.e. what the Uno already spends on P-256;
  - the painted-stack high-water marks of the same PQC operations on ESP32 under
    QEMU (Xtensa, simulation). Different architecture and compiler, so they are
    indicative of working-memory scale only, never an Uno figure.

Classification is UNSUPPORTED (not attempted), with a FAIL_MEMORY argument. This
follows BENCHMARK_METHODOLOGY: a port that was never attempted is not a measured
FAIL_MEMORY, but its arithmetic is stated exactly instead of being skipped.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HEADER = ROOT / "shared" / "crypto_adapter.h"
OUT = ROOT / "experiments" / "boundaries" / "unor3-pqc.json"
RAW = ROOT / "results" / "raw"
SRAM = 2048

# Buffers simultaneously live through the adapter API, per role and operation.
# (ML-KEM's secret key embeds the public key, so decaps needs sk + ct + ss only.)
ROLES = {
    "kem_device": {
        "algorithm": "ML-KEM-512",
        "ops": {
            "keygen": ["PQC_KEM_PUBLICKEYBYTES", "PQC_KEM_SECRETKEYBYTES"],
            "decaps": ["PQC_KEM_SECRETKEYBYTES", "PQC_KEM_CIPHERTEXTBYTES", "PQC_KEM_SHAREDSECRETBYTES"],
            "encaps": ["PQC_KEM_PUBLICKEYBYTES", "PQC_KEM_CIPHERTEXTBYTES", "PQC_KEM_SHAREDSECRETBYTES"],
        },
        "required_ops": ["keygen", "decaps"],  # the device side of the lab protocol
        "esp32_ops": [("ML-KEM-512", "keygen"), ("ML-KEM-512", "decaps"), ("ML-KEM-512", "encaps")],
    },
    "firmware_verification": {
        "algorithm": "ML-DSA-44",
        "ops": {"verify": ["PQC_SIG_PUBLICKEYBYTES", "PQC_SIG_BYTES"]},
        "required_ops": ["verify"],
        "esp32_ops": [("ML-DSA-44", "verify"), ("ML-DSA-44+SHA-256", "fw_verify_valid")],
    },
    "device_signing": {
        "algorithm": "ML-DSA-44",
        "ops": {"sign": ["PQC_SIG_SECRETKEYBYTES", "PQC_SIG_BYTES"]},
        "required_ops": ["sign"],
        "esp32_ops": [("ML-DSA-44", "sign")],
    },
}


def constants() -> dict[str, int]:
    text = HEADER.read_text()
    return {m[1]: int(m[2]) for m in re.finditer(r"#define (PQC_\w+BYTES)\s+(\d+)", text)}


def latest(pattern: str) -> Path | None:
    hits = sorted(RAW.glob(pattern), key=lambda p: p.name.split("_")[-2])
    complete = [p for p in hits if json.loads((p / "manifest.json").read_text()).get("status") == "complete"]
    return complete[-1] if complete else None


def classical_context(run: Path | None) -> dict | None:
    if not run:
        return None
    m = json.loads((run / "manifest.json").read_text())
    sz = m["firmware"]["sections"]
    stacks = [json.loads(l)["stack_hwm_bytes"] for l in (run / "records.jsonl").read_text().splitlines()]
    peak = max(s for s in stacks if s is not None)
    return {
        "source_run": run.name, "environment": m["environment"], "simulator": m["simulator"]["version"],
        "static_ram_bytes": sz["static_ram_bytes"], "peak_stack_bytes": peak,
        "peak_sram_bytes": sz["static_ram_bytes"] + peak, "flash_bytes": sz["flash_bytes"],
        "sram_free_at_peak_bytes": SRAM - sz["static_ram_bytes"] - peak,
        "note": "measured P-256 baseline under simavr (simulation); painted-stack scan relative to RAMEND",
    }


def esp32_context(run: Path | None) -> dict | None:
    if not run:
        return None
    s = json.loads((run / "summary.json").read_text())
    ops = {f"{o['alg']}/{o['op']}": o["stack_hwm_bytes"] for o in s["operations"] if o["stage"] in ("A", "D")}
    return {"source_run": run.name, "environment": "simulation", "board": "esp32-qemu (Xtensa LX6)",
            "stack_hwm_bytes": ops,
            "note": "painted-stack peaks from Espressif QEMU; other ISA and compiler, so indicative of the "
                    "working-memory scale only, NOT an Uno figure"}


def build(classical: Path | None, esp32: Path | None) -> dict:
    c = constants()
    roles = {}
    for name, spec in ROLES.items():
        ops = {}
        for op, names in spec["ops"].items():
            need = sum(c[n] for n in names)
            ops[op] = {"buffers": {n: c[n] for n in names}, "buffer_bytes": need,
                       "deficit_bytes": need - SRAM, "fits_buffers_only": need <= SRAM}
        worst = max(spec["required_ops"], key=lambda o: ops[o]["buffer_bytes"])
        roles[name] = {
            "algorithm": spec["algorithm"], "ops": ops, "required_ops": spec["required_ops"],
            "binding_op": worst, "min_buffer_bytes": ops[worst]["buffer_bytes"],
            "deficit_bytes_lower_bound": ops[worst]["buffer_bytes"] - SRAM,
            "classification": "UNSUPPORTED",
            "memory_verdict": "FAIL_MEMORY" if ops[worst]["buffer_bytes"] > SRAM else "UNDETERMINED",
        }
    esp = esp32_context(esp32)
    if esp:
        for name, spec in ROLES.items():
            roles[name]["esp32_qemu_stack_hwm_bytes"] = {
                f"{a}/{o}": esp["stack_hwm_bytes"].get(f"{a}/{o}") for a, o in spec["esp32_ops"]}
    return {
        "schema": 1,
        "board": "unor3", "mcu": "ATmega328P", "sram_bytes": SRAM, "flash_bytes": 32768,
        "configuration": "ML-KEM-512 + ML-DSA-44 through shared/crypto_adapter.h",
        "classification": "UNSUPPORTED",
        "reason": "no PQC port attempted (HARDWARE_UNO_GUIDE); the adapter's own input/output buffers for every "
                  "required role exceed the chip's total SRAM before any stack, working memory or protocol "
                  "state is counted",
        "method": "lower bound = sum of simultaneously live adapter buffers (shared/crypto_adapter.h); "
                  "deficit = bound - 2048",
        "adapter_header_sha256": hashlib.sha256(HEADER.read_bytes()).hexdigest(),
        "roles": roles,
        "combined_application_deficit_bytes_lower_bound": max(r["deficit_bytes_lower_bound"] for r in roles.values()),
        "classical_baseline_context": classical_context(classical),
        "esp32_working_memory_context": esp,
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "limits": [
            "lower bound only: real deficit is larger (stack, Keccak state, polynomial vectors)",
            "not a measured FAIL_MEMORY: nothing was built or run for PQC on this chip",
            "says nothing about a hypothetical reduced-memory PQC implementation",
        ],
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--classical-run", type=Path, help="default: latest complete sim_unor3-simavr_classical_*")
    ap.add_argument("--esp32-run", type=Path, help="default: latest complete sim_esp32-qemu_selftest_*")
    ap.add_argument("--output", type=Path, default=OUT)
    ap.add_argument("--force", action="store_true", help="replace an existing entry")
    a = ap.parse_args(argv)
    entry = build(a.classical_run or latest("sim_unor3-simavr_classical_*"),
                  a.esp32_run or latest("sim_esp32-qemu_selftest_*"))
    if a.output.exists() and not a.force:
        print(f"{a.output} exists; refusing to replace it without --force", file=sys.stderr)
        return 1
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(json.dumps(entry, indent=2) + "\n")
    print(f"wrote {a.output}")
    for name, r in entry["roles"].items():
        print(f"  {name:22} {r['algorithm']:10} {r['binding_op']:7} needs >= {r['min_buffer_bytes']:5} B "
              f"-> deficit >= {r['deficit_bytes_lower_bound']:5} B  ({r['classification']}, {r['memory_verdict']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
