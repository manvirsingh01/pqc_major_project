"""Flash the classical baseline to a REAL Arduino Uno R3 and capture it (environment=hardware).

  python3 scripts/run_hw_uno.py --port /dev/cu.usbmodem1101 [--iterations 100] [--warmups 10]
                                [--no-flash] [--raw-root DIR] [--output CSV]

1. builds sim/avr/uno_classical.c + micro-ecc exactly as scripts/run_simavr.py does
   (same source, flags and fit checks), converts it to Intel HEX and flashes it through
   the Optiboot bootloader with avrdude (`-c arduino`), unless --no-flash;
2. resets the board by toggling DTR, reads UART0 at 115200 until `classical_complete`;
3. writes results/raw/hw_unor3_classical_<ts>_<id>/ and results/processed/unor3-hw-classical.csv.

environment=hardware because a physical ATmega328P ran the image. `cycles` is the chip's
own Timer1 count at clk/1; `t_ns` = cycles x 62.5 ns assumes the nominal 16 MHz clock (the
Uno R3 clocks the 328P from a ceramic resonator, typically within +-0.5 %; not calibrated
here). One capture is ONE boot after a DTR reset: not a power cycle, not a campaign.
PQC is never attempted on this board (HARDWARE_UNO_GUIDE); see scripts/uno_pqc_boundary.py.
"""
from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
import platform
import shlex
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analyse_results  # noqa: E402
import run_simavr  # noqa: E402
import run_storage  # noqa: E402

ROOT = run_storage.ROOT


def avrdude() -> tuple[str, list[str]]:
    """PATH first, then PlatformIO's tool-avrdude package (binary + conf at the package root)."""
    import shutil
    hit = shutil.which("avrdude")
    if hit:
        return hit, []
    pio = os.environ.get("PLATFORMIO_CORE_DIR", str(ROOT / ".toolchains" / "platformio"))
    hits = sorted(glob.glob(f"{pio}/packages/tool-avrdude*/avrdude"))
    if not hits:
        raise SystemExit("avrdude not found: PLATFORMIO_CORE_DIR=.toolchains/platformio "
                         ".venv/bin/pio pkg install -g -t platformio/tool-avrdude")
    conf = Path(hits[0]).with_name("avrdude.conf")
    return hits[0], (["-C", str(conf)] if conf.exists() else [])


def port_identity(port: str) -> dict:
    from serial.tools import list_ports
    for p in list_ports.comports():
        if p.device == port:
            return {"device": p.device, "vid": None if p.vid is None else f"{p.vid:04x}",
                    "pid": None if p.pid is None else f"{p.pid:04x}", "usb_serial": p.serial_number,
                    "product": p.product, "manufacturer": p.manufacturer}
    return {"device": port}


def flash(elf: Path, port: str) -> tuple[list[str], str]:
    hexf = elf.with_suffix(".hex")
    subprocess.run([run_simavr.tool("avr-objcopy"), "-O", "ihex", "-R", ".eeprom", str(elf), str(hexf)], check=True)
    exe, conf = avrdude()
    cmd = [exe, *conf, "-p", "atmega328p", "-c", "arduino", "-P", port, "-b", "115200", "-D",
           "-U", f"flash:w:{hexf}:i"]
    subprocess.run(cmd, check=True)
    ver = subprocess.run([exe, "-?"], capture_output=True, text=True)
    version = next((l.strip() for l in (ver.stdout + ver.stderr).splitlines() if "version" in l.lower()), "unknown")
    return cmd, version


def capture(port: str, timeout: float, expect: int) -> tuple[list[str], str]:
    import serial
    ser = serial.Serial(port, 115200, timeout=1)
    ser.dtr = False          # the 16U2's DTR line is AC-coupled to RESET: a fresh edge resets the 328P
    time.sleep(0.25)
    ser.reset_input_buffer()
    ser.dtr = True
    lines: list[str] = []
    status = "interrupted"
    deadline = time.monotonic() + timeout
    buf = b""
    n = 0
    try:
        while time.monotonic() < deadline:
            chunk = ser.read(4096)
            if not chunk:
                continue
            buf += chunk
            *done, buf = buf.split(b"\n")
            for raw in done:
                line = raw.decode("utf-8", errors="replace").rstrip("\r")
                i = max(line.find("RESULT {"), line.find("INFO {"))
                if i > 0:
                    line = line[i:]  # drop bootloader noise before the first line
                lines.append(line)
                if line.startswith("RESULT "):
                    n += 1
                    if n % 10 == 0 or n == 1:
                        print(f"  [{n}/{expect}] {line[:100]}", flush=True)
                elif line.startswith("INFO "):
                    print("  ", line[:160], flush=True)
                if '"event":"classical_complete"' in line:
                    status = "complete"
            if status == "complete":
                break
    except KeyboardInterrupt:
        status = "interrupted"
    finally:
        ser.close()
    if buf:
        lines.append(buf.decode("utf-8", errors="replace"))
    return lines, status


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--port", required=True)
    ap.add_argument("--warmups", type=int, default=10)
    ap.add_argument("--iterations", type=int, default=100)
    ap.add_argument("--no-flash", action="store_true")
    ap.add_argument("--timeout", type=float, default=None, help="default: scaled to the iteration count")
    ap.add_argument("--board-unit", default=None, help="physical unit label; default unor3-<USB serial>")
    ap.add_argument("--power-cycled", action="store_true",
                    help="the operator unplugged and replugged the board before this boot "
                         "(set by scripts/hw_campaign.py after an explicit confirmation)")
    ap.add_argument("--raw-root", type=Path, default=run_storage.RAW)
    ap.add_argument("--output", type=Path, default=ROOT / "results" / "processed" / "unor3-hw-classical.csv")
    a = ap.parse_args(argv)

    ident = port_identity(a.port)
    unit = a.board_unit or f"unor3-{ident.get('usb_serial') or 'unknown'}"
    elf, bld = run_simavr.build(a.warmups, a.iterations, simulator=False)  # keep the real-UART TXC flush
    sz = run_simavr.sections(elf)
    elf_sha = hashlib.sha256(elf.read_bytes()).hexdigest()
    print(f"image: flash {sz['flash_bytes']} / {run_simavr.FLASH_USABLE} B, static RAM "
          f"{sz['static_ram_bytes']} / {run_simavr.SRAM} B, malloc linked: {sz['malloc_linked']}", flush=True)
    if not sz["fits_flash"]:
        raise SystemExit("image does not fit the Uno's flash")
    flash_cmd, avrdude_version = (None, None) if a.no_flash else flash(elf, a.port)

    expect = 4 * (a.warmups + a.iterations)
    timeout = a.timeout or 120 + expect * 12  # ~3.5 s/op nominal, 3x margin (shared also runs its check)
    print(f"capturing {a.port} ({unit}), {expect} records expected, timeout {timeout:.0f} s", flush=True)
    t0 = time.monotonic()
    lines, status = capture(a.port, timeout, expect)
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
        "all_records_received": len(records) == expect,
        "all_measured_ok": bool(measured) and all(r["ok"] for r in measured),
        "modified_digest_rejected": tamper.get("modified_digest_rejected") is True,
        "sram_peak_bytes": None if peak_stack is None else sz["static_ram_bytes"] + peak_stack,
    }
    gate["sram_peak_within_2048"] = gate["sram_peak_bytes"] is not None and gate["sram_peak_bytes"] <= run_simavr.SRAM
    passed = all(v for k, v in gate.items() if k != "sram_peak_bytes")
    if status == "complete" and not passed:
        status = "complete_with_failures"

    run = run_storage.create_run("unor3", "classical", "hardware", root=a.raw_root)
    run.write("transcript.log", "\n".join(lines) + "\n")
    run.write("records.jsonl", run_storage.records_jsonl(records))
    run.write("events.csv", run_storage.events_csv(events))
    run.write_json("manifest.json", {
        "schema": 1, "run_id": run.run_id, "environment": "hardware", "board": "unor3", "board_unit": unit,
        "profile": "classical", "stages": ["A"], "created_utc": run.created_utc, "status": status,
        "capture": {"port": ident, "baud": 115200, "reset": "DTR toggle (auto-reset capacitor)",
                    "flash_command": shlex.join(flash_cmd) if flash_cmd else None, "avrdude": avrdude_version,
                    "host": {"os": platform.platform(), "machine": platform.machine()}},
        "timing": {"source": "ATmega328P Timer1 at clk/1 + overflow counter (on-chip cycles)",
                   "t_ns": "cycles x 62.5 ns at nominal 16 MHz; resonator tolerance (~+-0.5 %) not calibrated"},
        "firmware": {"source": str(run_simavr.SRC.relative_to(ROOT)), "elf_sha256": elf_sha, **bld, "sections": sz},
        "boot": boot, "records": len(records), "warmup_records": sum(r["iter"] < 0 for r in records),
        "host_wall_seconds": round(wall, 1), "gate": gate,
        "independence": ("power cycle by the operator (USB unplug/replug, confirmed at the prompt), then the "
                         "board's auto-reset when the port was opened" if a.power_cycled else
                         "one boot after a DTR reset over USB: NOT a power cycle"),
        "power_cycle": bool(a.power_cycled),
        "rng_caveat": "fixed xorshift32 sequence (benchmark fixture per HARDWARE_UNO_GUIDE); not entropy",
        "comparison_caveat": "micro-ecc with AVR asm, secp256r1 only, raw 64-byte signatures; different library, "
                             "RNG and encoding from the ESP32/host P-256 rows: not apples-to-apples",
        "pqc": "not attempted on this board: see experiments/boundaries/unor3-pqc.json",
        "not_measured": {"heap_peak_bytes": "no allocator linked; not instrumented",
                         "energy_uj": "no power instrument attached"},
    })
    run.write_json("summary.json", {"run_id": run.run_id, "environment": "hardware", "status": status,
                                    "operations": analyse_results.summarize(records)})
    rows = analyse_results.analyse([run.path])
    analyse_results.write_csv(rows, a.output)

    print(f"\nrun folder: {run.path}\nstatus={status}  records={len(records)}  wall={wall:.0f}s")
    print(f"{'alg':12} {'op':8} {'n':>4} {'fail':>4} {'median_cycles':>14} {'median_ms':>10} {'p95_ms':>9} {'stack_B':>8}")
    for r in rows:
        ms = lambda k: None if r[k] in (None, "") else round(float(r[k]) / 1000, 2)  # noqa: E731
        print(f"{r['alg']:12} {r['op']:8} {r['successes']:>4} {r['failures']:>4} {r['cycles_median']!s:>14} "
              f"{ms('median_us')!s:>10} {ms('p95_us')!s:>9} {r['stack_hwm_bytes']!s:>8}")
    print("\nUno R3 classical (hardware):", "PASS" if passed and status == "complete" else "FAIL", gate)
    return 0 if passed and status == "complete" else 1


if __name__ == "__main__":
    sys.exit(main())
