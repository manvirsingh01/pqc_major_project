"""Flash the self-test image to a REAL ESP32 and capture it (environment=hardware).

  python3 scripts/run_hw_esp32.py --port /dev/cu.usbserial-0001          # board on this machine
  python3 scripts/run_hw_esp32.py --port rfc2217://host.docker.internal:4000?ign_set_control
        # board on the host, bridged with ESP-IDF's
        #   esp_rfc2217_server.py -p 4000 /dev/cu.usbserial-XXXX   (run on the host)

1. flashes build/firmware (the same selftest image QEMU boots: Stages A, D, B) with
   esptool, unless --no-flash; the ELF hash is checked against the boot log;
2. resets the board, reads UART0 until `selftest_done` (or the timeout);
3. writes results/raw/hw_esp32_selftest_<ts>_<id>/ and results/processed/esp32-hw-selftest.csv.

environment=hardware is set here deliberately because a physical board ran the image.
One capture is ONE boot: it is not a campaign, and opening the port or resetting is
not a power cycle (BENCHMARK_METHODOLOGY). The Phase 4 gate (Wi-Fi session against
the gateway, `check-full`) is a separate step and is not claimed by this script.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import shlex
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analyse_results  # noqa: E402
import run_qemu  # noqa: E402
import run_storage  # noqa: E402

ROOT = run_storage.ROOT
BUILD = ROOT / "build" / "firmware"


def flash(env: dict, port: str) -> list[str]:
    cmd = ["python", "-m", "esptool", "--chip", "esp32", "--port", port, "-b", "460800",
           "--before", "default_reset", "--after", "hard_reset", "write_flash", "@flash_args"]
    subprocess.run(cmd, cwd=BUILD, env=env, check=True)
    return cmd


def capture(port: str, timeout: float) -> tuple[list[str], str]:
    import serial
    ser = serial.serial_for_url(port, baudrate=115200, timeout=1)
    # EN low -> high resets into the app (RTS drives EN, DTR GPIO0 on the usual auto-reset circuit)
    ser.dtr = False
    ser.rts = True
    time.sleep(0.1)
    ser.rts = False
    lines: list[str] = []
    status = "interrupted"
    deadline = time.monotonic() + timeout
    buf = b""
    try:
        while time.monotonic() < deadline:
            chunk = ser.read(4096)
            if not chunk:
                continue
            buf += chunk
            *done, buf = buf.split(b"\n")
            for raw in done:
                line = raw.decode("utf-8", errors="replace").rstrip("\r")
                lines.append(line)
                if line.startswith("INFO ") and '"event":"start"' in line:
                    print("  ", line[:120], flush=True)
                if line.startswith("INFO ") and '"event":"selftest_done"' in line:
                    status = "complete"
                if line.startswith("INFO ") and '"event":"error"' in line:
                    status = "failed"
            if status in ("complete", "failed"):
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
    ap.add_argument("--port", required=True, help="serial device or rfc2217:// URL")
    ap.add_argument("--no-flash", action="store_true")
    ap.add_argument("--timeout", type=float, default=900)
    ap.add_argument("--board-unit", default="esp32-unit1", help="physical unit label (units are never pooled)")
    ap.add_argument("--power-cycled", action="store_true",
                    help="the operator unplugged and replugged the board before this boot "
                         "(set by scripts/hw_campaign.py after an explicit confirmation)")
    ap.add_argument("--raw-root", type=Path, default=run_storage.RAW)
    ap.add_argument("--output", type=Path, default=ROOT / "results" / "processed" / "esp32-hw-selftest.csv")
    a = ap.parse_args(argv)
    elf = BUILD / "pqc_iot_selftest.elf"
    elf_sha = hashlib.sha256(elf.read_bytes()).hexdigest()
    env = run_qemu.idf_env()
    flash_cmd = None if a.no_flash else flash(env, a.port)
    print(f"capturing {a.port} (timeout {a.timeout:.0f} s)", flush=True)
    t0 = time.monotonic()
    lines, status = capture(a.port, a.timeout)
    wall = time.monotonic() - t0

    records, events = run_storage.parse_lines(lines)
    boot = next((json.loads(e["detail"]) for e in events
                 if e["kind"] == "info" and '"event": "boot"' in e["detail"]), {})
    elf_match = bool(boot.get("elf_sha256_prefix")) and elf_sha.startswith(boot["elf_sha256_prefix"])
    g = run_qemu.gate(records)
    sg = run_qemu.sensor_gate(records)
    if sg:  # run_qemu's caveat is about QEMU timers; on hardware the esp_timer clock is the chip's own
        sg = dict(sg, caveat="physical board, esp_timer clock; few jobs per run (Stage B lasts under a "
                             "minute): weak evidence either way")
    passed = all(g.values()) and elf_match and (sg is None or sg["all_deadlines_met"])
    if status == "complete" and not passed:
        status = "complete_with_failures"

    run = run_storage.create_run("esp32", "selftest", "hardware", root=a.raw_root)
    run.write("transcript.log", "\n".join(lines) + "\n")
    run.write("records.jsonl", run_storage.records_jsonl(records))
    run.write("events.csv", run_storage.events_csv(events))
    run.write_json("manifest.json", {
        "schema": 1, "run_id": run.run_id, "environment": "hardware", "board": "esp32",
        "board_unit": a.board_unit, "profile": "selftest", "stages": sorted({r["stage"] for r in records}),
        "created_utc": run.created_utc, "status": status,
        "capture": {"port": a.port, "flash_command": shlex.join(flash_cmd) if flash_cmd else None,
                    "host": {"os": platform.platform(), "machine": platform.machine()}},
        "firmware": {"elf_sha256": elf_sha, "elf_sha256_matches_boot_log": elf_match,
                     "app_bin_bytes": (BUILD / "pqc_iot_selftest.bin").stat().st_size, "idf": boot.get("idf"),
                     "optimization": "-O2 (CONFIG_COMPILER_OPTIMIZATION_PERF)"},
        "boot": boot, "records": len(records), "warmup_records": sum(r["iter"] < 0 for r in records),
        "host_wall_seconds": round(wall, 1), "phase3_gate": g, "stage_b_sensor": sg,
        "independence": ("power cycle by the operator (USB unplug/replug, confirmed at the prompt), then the "
                         "board's auto-reset when the port was opened" if a.power_cycled else
                         "one boot after a reset over the serial adapter: NOT a power cycle"),
        "power_cycle": bool(a.power_cycled),
        "not_measured": {"heap_peak_bytes": "firmware does not instrument heap (adapter does not allocate)",
                         "energy_uj": "no power instrument attached"},
    })
    run.write_json("summary.json", {"run_id": run.run_id, "environment": "hardware", "status": status,
                                    "operations": analyse_results.summarize(records)})
    analyse_results.write_csv(analyse_results.analyse([run.path]), a.output)
    print(f"\nrun folder: {run.path}\nstatus={status} records={len(records)} elf_match={elf_match}")
    print("ESP32 hardware self-test:", "PASS" if passed and status == "complete" else "FAIL", g)
    return 0 if passed and status == "complete" else 1


if __name__ == "__main__":
    sys.exit(main())
