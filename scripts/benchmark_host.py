"""Host benchmark pilot (`make benchmark`), Phase 2.

Runs build/pqc_bench as N independent processes (default 3), each
10 warm-ups + 100 measured iterations of Stage A, stores each process as its
own run folder under results/raw/, and writes results/processed/host-pilot.csv
(per-process rows plus a pooled row labelled pooled_N_runs).

environment=host. Separate host processes are NOT power cycles: these are a
pilot of the pipeline and the code's relative cost, not board measurements.
Cycles, stack high-water, heap peak and energy are not measured on the host
and are written as null.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shlex
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analyse_results  # noqa: E402
import run_storage  # noqa: E402

ROOT = run_storage.ROOT
BIN = ROOT / "build" / "pqc_bench"

NOT_MEASURED = {
    "cycles": "host build has no cycle counter instrumentation; elapsed x frequency is not a cycle count",
    "stack_hwm_bytes": "no stack painting in the host pilot",
    "heap_peak_bytes": "no heap tracking in the host pilot (the adapter itself does not allocate)",
    "energy_uj": "no power instrument on the host",
    "ram_bytes": "not measured",
}


def _cmd(args) -> str | None:
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=10).stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def host_info() -> dict:
    cpu = _cmd(["sysctl", "-n", "machdep.cpu.brand_string"]) if sys.platform == "darwin" else None
    if cpu is None and Path("/proc/cpuinfo").exists():
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                cpu = line.split(":", 1)[1].strip()
                break
    cc = os.environ.get("CC", "cc")
    return {"os": platform.platform(), "machine": platform.machine(), "cpu": cpu,
            "compiler": (_cmd([cc, "--version"]) or "").splitlines()[0] if _cmd([cc, "--version"]) else None,
            "python": platform.python_version()}


def board_name() -> str:
    return f"{platform.system().lower()}-{platform.machine().lower()}"


def run_once(warmups: int, iterations: int, info: dict, profile: str, raw_root: Path) -> Path:
    cmd = [str(BIN), "--warmups", str(warmups), "--iterations", str(iterations)]
    run = run_storage.create_run(board_name(), profile, "host", root=raw_root)
    status, exit_code, stdout, err = "failed", None, "", None
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=3600)
        exit_code, stdout = p.returncode, p.stdout
        if p.stderr:
            err = p.stderr[-2000:]
    except subprocess.TimeoutExpired as e:
        stdout = (e.stdout or b"").decode() if isinstance(e.stdout, bytes) else (e.stdout or "")
        status, err = "interrupted", "timeout"
    except KeyboardInterrupt:
        status, err = "interrupted", "KeyboardInterrupt"
    lines = stdout.splitlines()
    records, events = run_storage.parse_lines(lines)
    done = any(e["kind"] == "info" and '"event": "done"' in e["detail"] for e in events)
    start = next((json.loads(e["detail"]) for e in events if e["kind"] == "info"), {})
    if exit_code == 0 and done:
        status = "complete"
    elif exit_code is not None and done:
        status = "complete_with_failures"
    elif status != "interrupted":
        status = "failed"
    run.write("transcript.log", stdout)
    run.write("records.jsonl", run_storage.records_jsonl(records))
    run.write("events.csv", run_storage.events_csv(events))
    manifest = {
        "schema": 1, "run_id": run.run_id, "environment": "host", "board": run.board,
        "profile": profile, "stage": "A", "created_utc": run.created_utc, "status": status,
        "exit_code": exit_code, "error": err, "command": shlex.join(cmd),
        "binary_sha256": hashlib.sha256(BIN.read_bytes()).hexdigest(),
        "warmups": warmups, "iterations": iterations,
        "records": len(records), "warmup_records": sum(r["iter"] < 0 for r in records),
        "clock": start.get("clock"), "crypto": start.get("crypto"), "host": info,
        "crypto_build": {"backend": "portable C (mlkem-native/mldsa-native native backends off)",
                         "cflags": "-O3 -std=c11 (Makefile OPT)"},
        "independence": "separate OS processes on one host; not power cycles",
        "not_measured": NOT_MEASURED,
    }
    run.write_json("manifest.json", manifest)
    run.write_json("summary.json", {"run_id": run.run_id, "environment": "host", "status": status,
                                    "operations": analyse_results.summarize(records)})
    return run.path


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--processes", type=int, default=3)
    ap.add_argument("--warmups", type=int, default=10)
    ap.add_argument("--iterations", type=int, default=100)
    ap.add_argument("--profile", default="stageA-pilot")
    ap.add_argument("--raw-root", type=Path, default=run_storage.RAW,
                    help="where run folders go (use a scratch dir for smoke tests)")
    ap.add_argument("--output", type=Path, default=ROOT / "results" / "processed" / "host-pilot.csv")
    a = ap.parse_args(argv)
    if a.warmups < 10 or a.iterations < 100:
        print("note: below the methodology pilot floor (10 warm-ups + 100 iterations); "
              "results are for smoke testing only", file=sys.stderr)
    if not BIN.exists():
        raise SystemExit(f"{BIN} missing: run `make build/pqc_bench`")
    info = host_info()
    runs = []
    for i in range(a.processes):
        path = run_once(a.warmups, a.iterations, info, a.profile, a.raw_root)
        m = json.loads((path / "manifest.json").read_text())
        print(f"[{i + 1}/{a.processes}] {path}  status={m['status']}  records={m['records']}")
        runs.append(path)
    rows = analyse_results.analyse(runs, pool=True)
    analyse_results.write_csv(rows, a.output)
    print(f"wrote {a.output.relative_to(ROOT) if a.output.is_relative_to(ROOT) else a.output} ({len(rows)} rows)")
    pooled = [r for r in rows if r["scope"].startswith("pooled")] or rows
    print(f"\n{'alg':12} {'op':8} {'n':>5} {'fail':>4} {'median_us':>11} {'p95_us':>11}")
    for r in pooled:
        print(f"{r['alg']:12} {r['op']:8} {r['successes']:>5} {r['failures']:>4} "
              f"{r['median_us']:>11} {r['p95_us']:>11}")
    print("\nenvironment=host (not hardware, not simulation). cycles/stack/heap/energy: null (not measured).")
    return 0 if all(json.loads((p / 'manifest.json').read_text())["status"] == "complete" for p in runs) else 1


if __name__ == "__main__":
    sys.exit(main())
