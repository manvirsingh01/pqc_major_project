"""Arduino Uno R3 classical baseline under simavr (Phase 5, simulated).

  python3 scripts/run_simavr.py [--iterations 100] [--warmups 10] [--timeout 3600]
                                [--raw-root DIR] [--output CSV]

1. builds sim/avr/uno_classical.c + third_party/micro-ecc for atmega328p with
   avr-gcc (-Os, the Arduino default) into build/avr/;
2. checks the image fits the Uno: flash <= 32,256 B (32 KiB minus the 512 B
   Optiboot bootloader), static RAM well below 2,048 B, and no malloc linked;
3. runs `simavr -m atmega328p -f 16000000`, reads UART0 until
   `classical_complete`, and writes results/raw/sim_unor3-simavr_classical_<ts>_<id>/
   plus results/processed/unor3-simavr-classical.csv.

Everything is environment=simulation. simavr counts AVR instruction cycles, so
`cycles` is a cycle-model count and `t_ns` is cycles x 62.5 ns of SIMULATED time:
never a physical Uno timing and never a hardware table entry. The physical Phase 5
gate (`hardware-lab/uno-r3 bench-classical` on a real board) is not met by this.
PQC is not attempted on this board; see scripts/uno_pqc_boundary.py.
"""
from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
import platform
import re
import select
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analyse_results  # noqa: E402
import run_storage  # noqa: E402

ROOT = run_storage.ROOT
SRC = ROOT / "sim" / "avr" / "uno_classical.c"
UECC = ROOT / "third_party" / "micro-ecc"
BUILD = ROOT / "build" / "avr"
MCU, F_CPU = "atmega328p", 16_000_000
FLASH_USABLE = 32 * 1024 - 512  # Optiboot occupies the top 512 B on a real Uno
SRAM = 2048
UECC_DEFS = ["-DuECC_SUPPORTS_secp160r1=0", "-DuECC_SUPPORTS_secp192r1=0", "-DuECC_SUPPORTS_secp224r1=0",
             "-DuECC_SUPPORTS_secp256k1=0", "-DuECC_SUPPORT_COMPRESSED_POINT=0"]


def tool(name: str) -> str:
    """PATH first, then the project-local PlatformIO packages (macOS setup)."""
    hit = shutil.which(name)
    if hit:
        return hit
    pio = os.environ.get("PLATFORMIO_CORE_DIR", str(ROOT / ".toolchains" / "platformio"))
    hits = sorted(glob.glob(f"{pio}/packages/*/bin/{name}"))
    if not hits:
        raise SystemExit(f"{name} not found (PATH or {pio}/packages)")
    return hits[0]


def build(warmups: int, iterations: int, simulator: bool = True) -> tuple[Path, dict]:
    BUILD.mkdir(parents=True, exist_ok=True)
    elf = BUILD / "uno_classical.elf"
    cc = tool("avr-gcc")
    flags = ["-mmcu=" + MCU, f"-DF_CPU={F_CPU}UL", "-Os", "-std=gnu11", "-Wall",
             "-ffunction-sections", "-fdata-sections", "-Wl,--gc-sections",
             f"-DWARMUPS={warmups}", f"-DITERATIONS={iterations}", *(["-DPQC_SIMAVR"] if simulator else []), *UECC_DEFS]
    cmd = [cc, *flags, f"-I{UECC}", "-o", str(elf), str(SRC), str(UECC / "uECC.c")]
    subprocess.run(cmd, check=True)
    version = subprocess.run([cc, "--version"], capture_output=True, text=True).stdout.splitlines()[0]
    return elf, {"compiler": version, "flags": flags, "command": shlex.join(cmd)}


def sections(elf: Path) -> dict:
    out = subprocess.run([tool("avr-size"), "-A", str(elf)], capture_output=True, text=True, check=True).stdout
    sizes = {m[1]: int(m[2]) for m in re.finditer(r"^(\.\w+)\s+(\d+)", out, re.M)}
    text, data, bss = sizes.get(".text", 0), sizes.get(".data", 0), sizes.get(".bss", 0)
    syms = subprocess.run([tool("avr-nm"), str(elf)], capture_output=True, text=True, check=True).stdout
    return {"text": text, "data": data, "bss": bss, "flash_bytes": text + data, "static_ram_bytes": data + bss,
            "flash_usable": FLASH_USABLE, "sram_bytes": SRAM,
            "fits_flash": text + data <= FLASH_USABLE, "malloc_linked": bool(re.search(r"\bmalloc\b", syms))}


def run_sim(elf: Path, timeout: float) -> tuple[list[str], str, list[str]]:
    cmd = [tool("simavr"), "-m", MCU, "-f", str(F_CPU), str(elf)]
    lines: list[str] = []
    complete = timed_out = False
    deadline = time.monotonic() + timeout
    p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    buf = b""
    try:
        while True:
            if time.monotonic() >= deadline:
                timed_out = True
                break
            r, _, _ = select.select([p.stdout], [], [], 1.0)
            if not r:
                if p.poll() is not None:
                    break
                continue
            chunk = os.read(p.stdout.fileno(), 65536)
            if not chunk:
                break  # simulator exited (the firmware sleeps with interrupts off when done)
            buf += chunk
            *done, buf = buf.split(b"\n")
            for raw in done:
                line = clean(raw.decode("utf-8", errors="replace"))
                lines.append(line)
                if line.startswith("RESULT ") and sum(x.startswith("RESULT ") for x in lines) % 110 == 0:
                    print("  ", line[:110], flush=True)
                complete |= '"event":"classical_complete"' in line
    except KeyboardInterrupt:
        timed_out = True
    finally:
        if p.poll() is None:
            p.kill()
        p.wait()
    if buf:
        lines.append(clean(buf.decode("utf-8", errors="replace")))
    status = "complete" if complete else "interrupted" if timed_out else "failed"  # all kept
    return lines, status, cmd


def clean(line: str) -> str:
    """simavr may wrap UART text in colour codes or a prefix; keep the firmware's own line."""
    line = line.rstrip("\r")
    i = max(line.find("RESULT {"), line.find("INFO {"))
    if i > 0:
        line = line[i:]
    line = re.sub(r"\x1b\[[0-9;]*m", "", line)
    if line.startswith(("RESULT {", "INFO {")) and line.endswith("}."):
        line = line[:-1]  # simavr echoes the '\n' byte as '.' before breaking the line
    return line


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--warmups", type=int, default=10)
    ap.add_argument("--iterations", type=int, default=100)
    ap.add_argument("--timeout", type=float, default=3600)
    ap.add_argument("--raw-root", type=Path, default=run_storage.RAW)
    ap.add_argument("--output", type=Path, default=ROOT / "results" / "processed" / "unor3-simavr-classical.csv")
    a = ap.parse_args(argv)

    elf, bld = build(a.warmups, a.iterations)
    sz = sections(elf)
    try:  # Debian package version; PlatformIO's tool-simavr on macOS has no dpkg
        ver = subprocess.run(["dpkg-query", "-W", "-f=${Version}", "simavr"], capture_output=True, text=True).stdout
    except FileNotFoundError:
        ver = ""
    sim_version = "simavr " + (ver.strip() or "unknown")
    print(f"image: flash {sz['flash_bytes']} / {FLASH_USABLE} B, static RAM {sz['static_ram_bytes']} / {SRAM} B, "
          f"malloc linked: {sz['malloc_linked']}", flush=True)
    t0 = time.monotonic()
    lines, status, cmd = run_sim(elf, a.timeout)
    wall = time.monotonic() - t0

    records, events = run_storage.parse_lines(lines)
    infos = [json.loads(e["detail"]) for e in events if e["kind"] == "info"]
    boot = next((i for i in infos if i.get("event") == "boot"), {})
    tamper = next((i for i in infos if i.get("event") == "tamper_check"), {})
    measured = [r for r in records if r["iter"] >= 0]
    peak_stack = max((r["stack_hwm_bytes"] for r in records if r.get("stack_hwm_bytes") is not None), default=None)
    gate = {
        "fits_flash": sz["fits_flash"],
        "no_heap": not sz["malloc_linked"],
        "all_measured_ok": bool(measured) and all(r["ok"] for r in measured),
        "modified_digest_rejected": tamper.get("modified_digest_rejected") is True,
        "sram_peak_bytes": None if peak_stack is None else sz["static_ram_bytes"] + peak_stack,
    }
    gate["sram_peak_within_2048"] = gate["sram_peak_bytes"] is not None and gate["sram_peak_bytes"] <= SRAM
    passed = all(v for k, v in gate.items() if k != "sram_peak_bytes")
    if status == "complete" and not passed:
        status = "complete_with_failures"

    run = run_storage.create_run("unor3-simavr", "classical", "simulation", root=a.raw_root)
    run.write("transcript.log", "\n".join(lines) + "\n")
    run.write("records.jsonl", run_storage.records_jsonl(records))
    run.write("events.csv", run_storage.events_csv(events))
    run.write_json("manifest.json", {
        "schema": 1, "run_id": run.run_id, "environment": "simulation", "board": "unor3-simavr",
        "profile": "classical", "stages": ["A"], "created_utc": run.created_utc, "status": status,
        "simulator": {"name": "simavr", "version": sim_version, "mcu": MCU, "f_cpu_hz": F_CPU,
                      "command": shlex.join(cmd)},
        "simulation_caveat": "cycles come from simavr's AVR instruction-cycle model and t_ns = cycles x 62.5 ns "
                             "is simulated time; not a physical Uno measurement and never a hardware result",
        "emulation_host": {"os": platform.platform(), "machine": platform.machine()},
        "firmware": {"source": str(SRC.relative_to(ROOT)), "elf_sha256": hashlib.sha256(elf.read_bytes()).hexdigest(),
                     **bld, "sections": sz},
        "boot": boot, "records": len(records), "warmup_records": sum(r["iter"] < 0 for r in records),
        "host_wall_seconds": round(wall, 1), "gate": gate,
        "rng_caveat": "fixed xorshift32 sequence (benchmark fixture per HARDWARE_UNO_GUIDE); not entropy",
        "comparison_caveat": "same micro-ecc source as the ESP32/host builds but a different compiler, word size "
                             "(8-bit AVR asm) and curve subset; compare only with that stated",
        "pqc": "not attempted on this board: see experiments/boundaries/unor3-pqc.json",
        "not_measured": {"heap_peak_bytes": "no allocator linked; not instrumented",
                         "energy_uj": "no power instrument; simulation never yields measured energy"},
    })
    run.write_json("summary.json", {"run_id": run.run_id, "environment": "simulation", "status": status,
                                    "operations": analyse_results.summarize(records)})
    rows = analyse_results.analyse([run.path])
    analyse_results.write_csv(rows, a.output)

    print(f"\nrun folder: {run.path}\nstatus={status}  records={len(records)}  wall={wall:.0f}s")
    print(f"{'alg':12} {'op':8} {'n':>4} {'fail':>4} {'median_cycles':>14} {'median_ms(sim)':>15} {'stack_B':>8}")
    for r in rows:
        ms = None if r["median_us"] in (None, "") else round(float(r["median_us"]) / 1000, 2)
        print(f"{r['alg']:12} {r['op']:8} {r['successes']:>4} {r['failures']:>4} {r['cycles_median']!s:>14} "
              f"{ms!s:>15} {r['stack_hwm_bytes']!s:>8}")
    print("\nenvironment=simulation (simavr): NOT physical Uno timing.")
    print("Uno classical (simulated):", "PASS" if passed and status == "complete" else "FAIL", gate)
    return 0 if passed and status == "complete" else 1


if __name__ == "__main__":
    sys.exit(main())
