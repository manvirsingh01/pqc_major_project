"""Flash and static-RAM cost of each algorithm on each board.

Builds the firmware once with no algorithms (the harness baseline) and once
per algorithm with only that algorithm enabled, and records PlatformIO's
"RAM:" / "Flash:" usage. The difference from the baseline is the
algorithm's footprint (code + constants + its share of static data). Code
the baseline already contains is not counted again: on STM32 the HAL's
DRBG already links SHAKE256 (Keccak), so ML-KEM/ML-DSA deltas there exclude
it, while on ESP32/RP2040 they include it. A build that does not link
("region ... overflowed") is recorded as not fitting.

  python3 tools/sizes.py -e nucleo_f446re -e nucleo_l073rz
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ALGS = ["X25519", "ED25519", "ML_KEM_512", "ML_KEM_768", "ML_KEM_1024",
        "ML_DSA_44", "ML_DSA_65", "ML_DSA_87"]
DISPLAY = {"X25519": "X25519", "ED25519": "Ed25519", "ML_KEM_512": "ML-KEM-512",
           "ML_KEM_768": "ML-KEM-768", "ML_KEM_1024": "ML-KEM-1024", "ML_DSA_44": "ML-DSA-44",
           "ML_DSA_65": "ML-DSA-65", "ML_DSA_87": "ML-DSA-87"}
USAGE_RE = re.compile(r"^(RAM|Flash):.*used (\d+) bytes from (\d+) bytes", re.M)
OVERFLOW_RE = re.compile(r"overflowed|will not fit|region .* overflowed", re.I)


def find_pio() -> str:
    here = Path(__file__).resolve().parents[2] / ".venv" / "bin" / "pio"
    if here.exists():
        return str(here)
    p = shutil.which("pio") or shutil.which("platformio")
    if not p:
        raise SystemExit("PlatformIO not found: pip install platformio (or use the repo's .venv)")
    return p


# PlatformIO wipes its build directory whenever the build flags change, so
# size builds use their own directory and leave normal builds alone. Do not
# run this concurrently with other `pio run` invocations of this project.
SIZES_BUILD_DIR = Path(__file__).resolve().parents[2] / ".pio" / "sizes"


def build(pio: str, env: str, flags: str) -> dict:
    e = dict(os.environ, PLATFORMIO_BUILD_FLAGS=flags, PLATFORMIO_BUILD_DIR=str(SIZES_BUILD_DIR))
    p = subprocess.run([pio, "run", "-e", env], capture_output=True, text=True, env=e)
    out = p.stdout + p.stderr
    usage = {m.group(1).lower(): (int(m.group(2)), int(m.group(3))) for m in USAGE_RE.finditer(out)}
    if p.returncode != 0:
        status = "does_not_fit" if OVERFLOW_RE.search(out) else "build_failed"
        tail = "\n".join(out.strip().splitlines()[-15:])
        return {"status": status, "log_tail": tail}
    return {"status": "ok", "flash": usage.get("flash", (0, 0))[0], "flash_total": usage.get("flash", (0, 0))[1],
            "ram": usage.get("ram", (0, 0))[0], "ram_total": usage.get("ram", (0, 0))[1]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("-e", "--env", action="append", required=True, help="PlatformIO env (repeatable)")
    ap.add_argument("--alg", action="append", choices=ALGS, help="only these algorithms")
    ap.add_argument("--out-dir", type=Path, default=Path("results"))
    a = ap.parse_args(argv)
    pio = find_pio()
    base_flags = "-DBENCH_DEFAULT_ENABLE=0 -DBENCH_SCENARIOS=0"
    for env in a.env:
        print(f"[{env}] baseline", file=sys.stderr)
        base = build(pio, env, base_flags)
        if base["status"] != "ok":
            print(f"[{env}] baseline failed:\n{base.get('log_tail', '')}", file=sys.stderr)
            continue
        result = {"env": env, "baseline": base, "algs": {}}
        for alg in a.alg or ALGS:
            r = build(pio, env, f"{base_flags} -DBENCH_{alg}=1")
            if r["status"] == "ok":
                r["flash_delta"] = r["flash"] - base["flash"]
                r["ram_delta"] = r["ram"] - base["ram"]
                print(f"[{env}] {DISPLAY[alg]:12} flash +{r['flash_delta']:7} B  static RAM +{r['ram_delta']:6} B",
                      file=sys.stderr)
            else:
                print(f"[{env}] {DISPLAY[alg]:12} {r['status']}", file=sys.stderr)
            result["algs"][DISPLAY[alg]] = r
        a.out_dir.mkdir(parents=True, exist_ok=True)
        path = a.out_dir / f"sizes-{env}.json"
        path.write_text(json.dumps(result, indent=1))
        print(f"wrote {path}", file=sys.stderr)
    return 0
