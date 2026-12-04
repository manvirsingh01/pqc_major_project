"""PQC lab site: every result, every document, every command (with run buttons).

  make dashboard                               # http://127.0.0.1:8800
  python3 dashboard/server.py --port 8800      # same
  python3 dashboard/server.py --host 0.0.0.0   # only inside a sandbox whose port you publish

Standard library only. It can START processes, so:
  - it binds to localhost by default;
  - it runs only the commands in COMMANDS below, with typed, validated parameters
    (integers, names from fixed lists, a serial-port pattern); never free-form shell;
  - it serves files only from docs/, experiments/, results/ and a few top-level docs,
    never outside the repository.
It never writes under results/ itself: the commands it starts do that, exactly as from a terminal.
Job output goes to build/dashboard-jobs/.
"""
from __future__ import annotations

import argparse
import csv
import json
import mimetypes
import re
import subprocess
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "results" / "raw"
PROC = ROOT / "results" / "processed"
JOBS_DIR = ROOT / "build" / "dashboard-jobs"
PAGE = Path(__file__).resolve().parent / "index.html"
PY = str(ROOT / ".venv" / "bin" / "python") if (ROOT / ".venv" / "bin" / "python").exists() else sys.executable
TEXT_LIMIT = 3_000_000
SUITES = ROOT / "benchmarks" / "simulation" / "results"
SERVE_ROOTS = [ROOT / "docs", ROOT / "experiments", ROOT / "results", ROOT / "sim" / "renode" / "profiles.json",
               ROOT / "benchmarks"]
TOP_DOCS = ["README.md", "CLAUDE.md"]
DEVICE_IDS = "all|esp32-qemu-icount|esp32-qemu-net|renode-cm4-256k|renode-cm0p-32k|renode-rv32-400k|unor3-simavr"


def _profiles() -> list[str]:
    try:
        return sorted(k for k in json.loads((ROOT / "sim/renode/profiles.json").read_text()) if not k.startswith("_"))
    except (OSError, json.JSONDecodeError):
        return []


# ---------------------------------------------------------------- command catalogue
# param: (name, kind, default, help); kinds: int, choice:<a|b>, port
def make(t):
    return lambda p: ["make", t]


COMMANDS = [
    # group, id, title, what it does, duration, argv builder or None (show only), params, display
    ("Check", "test", "Run all tests", "Checks third_party/ against dependencies.lock, then every unittest "
     "suite (KATs, protocol, storage, analysis, simulators, campaign, report).", "~1 min", make("test"), [], "make test"),
    ("Check", "deps", "Verify pinned dependencies", "Hashes third_party/ against dependencies.lock; changes nothing.",
     "~5 s", lambda p: [PY, "scripts/fetch_dependencies.py", "--check"], [],
     "python3 scripts/fetch_dependencies.py --check"),
    ("Check", "interop", "C protocol interop", "Builds the C device protocol and checks it byte-for-byte against "
     "the Python reference (ctypes + real sockets).", "~1 min", make("interop"), [], "make interop"),
    ("Phase 1", "demo", "Gateway/device demo", "Full handshake, a protected record, a signed firmware image "
     "accepted and a tampered one rejected.", "~10 s", make("demo"), [], "make demo"),
    ("Phase 2 · host benchmark", "benchmark", "Host benchmark (standard)", "Stage A on this computer: 3 processes "
     "x (10 warm-ups + 100 iterations). Writes results/raw/host_* and results/processed/host-pilot.csv.",
     "~2 min", make("benchmark"), [], "make benchmark"),
    ("Phase 2 · host benchmark", "benchmark-custom", "Host benchmark (custom size)", "Same benchmark with your own "
     "process/warm-up/iteration counts. Results are real host runs (environment=host).", "varies",
     lambda p: [PY, "scripts/benchmark_host.py", "--processes", str(p["processes"]), "--warmups",
                str(p["warmups"]), "--iterations", str(p["iterations"])],
     [("processes", "int:1:10", 3, "independent processes"), ("warmups", "int:0:100", 10, "warm-ups (excluded)"),
      ("iterations", "int:1:10000", 100, "measured iterations")],
     "python3 scripts/benchmark_host.py --processes N --warmups N --iterations N"),
    ("Phase 2 · host benchmark", "benchmark-smoke", "Host benchmark smoke run", "1 process, 1 warm-up, 3 "
     "iterations into build/smoke/: checks the pipeline without adding to results/raw.", "~10 s",
     lambda p: [PY, "scripts/benchmark_host.py", "--processes", "1", "--warmups", "1", "--iterations", "3",
                "--raw-root", "build/smoke/raw", "--output", "build/smoke/host-smoke.csv"], [],
     "python3 scripts/benchmark_host.py --processes 1 --warmups 1 --iterations 3 --raw-root build/smoke/raw "
     "--output build/smoke/host-smoke.csv"),
    ("Phase 3 · ESP32 (QEMU)", "qemu", "ESP32 self-test in QEMU", "Builds the ESP-IDF image and boots it in "
     "Espressif QEMU: Stage A primitives, Stage D firmware verify, Stage B sensor co-run. environment=simulation.",
     "~5 min", make("qemu"), [], "make qemu"),
    ("Phase 3 · ESP32 (QEMU)", "qemu-net", "Networked ESP32 in QEMU", "Net image over emulated Ethernet vs the "
     "host gateway: Stage C (100 sessions) and Stage E (1000 sessions + 10 interruptions).", "~15 min",
     make("qemu-net"), [], "make qemu-net"),
    ("Phase 4 · ESP32 hardware", "hw-esp32", "Real ESP32 self-test", "Flashes the self-test image to a physical "
     "ESP32 and captures one boot (environment=hardware). Find the port with `ls /dev/cu.*`.", "~5 min",
     lambda p: ["make", "hw-esp32", f"ESP32_PORT={p['port']}"], [("port", "port", "/dev/cu.usbserial-0001",
                                                                   "serial port or rfc2217:// URL")],
     "make hw-esp32 ESP32_PORT=/dev/cu.usbserial-XXXX"),
    ("Phase 4 · ESP32 hardware", "hw-esp32-net", "Real ESP32 over Wi-Fi (check-full)", "Builds the networked "
     "image with your Wi-Fi from .secrets/esp32-wifi.env (PQC_WIFI_SSID / PQC_WIFI_PASSWORD), flashes it and runs "
     "Stages C + E against the gateway on this computer: the Phase 4 gate.", "~20 min",
     lambda p: ["make", "hw-esp32-net", f"ESP32_PORT={p['port']}"],
     [("port", "port", "/dev/cu.usbserial-0001", "serial port")], "make hw-esp32-net ESP32_PORT=/dev/cu.usbserial-XXXX"),
    ("Phase 5 · Uno hardware", "hw-uno", "Real Uno P-256 baseline", "Flashes the classical firmware to a physical "
     "Arduino Uno R3, captures one run (environment=hardware) and refreshes the PQC deficit entry.", "~30 min",
     lambda p: ["make", "hw-uno", f"UNO_PORT={p['port']}"],
     [("port", "port", "/dev/cu.usbmodem1101", "serial port")], "make hw-uno UNO_PORT=/dev/cu.usbmodemXXXX"),
    ("Phase 8 · hardware campaign", "hw-campaign-plan", "Draft hardware campaign plan", "Pins the hardware images "
     "into experiments/hardware/campaign-draft.json.", "~5 min", make("hw-campaign-plan"), [], "make hw-campaign-plan"),
    ("Phase 8 · hardware campaign", "hw-campaign-freeze", "Freeze hardware plan", "One-time, exclusive write of "
     "campaign-frozen.json.", "~1 s", None, [], "make hw-campaign-freeze"),
    ("Phase 8 · hardware campaign", "hw-campaign-run", "Run hardware campaign", "Three operator power cycles per "
     "image: it asks you to unplug/replug the board, so run it in a terminal.", "hours", None, [],
     "make hw-campaign-run ESP32_PORT=/dev/cu.usbserial-XXXX UNO_PORT=/dev/cu.usbmodemXXXX"),
    ("Phase 8 · hardware campaign", "hw-evaluate", "Evaluate hardware campaign", "Decision per hardware "
     "configuration, requiring PASS on all three power cycles.", "~10 s", make("hw-evaluate"), [], "make hw-evaluate"),
    ("Phase 5 · Uno (simavr)", "simavr", "Uno P-256 baseline", "Builds the ATmega328P firmware, runs it in simavr "
     "(10+100 iterations, ~25 min of simulated 16 MHz time) and refreshes the PQC deficit entry.", "~25 min",
     make("simavr"), [], "make simavr"),
    ("Phase 6 · Renode", "renode", "Renode reference run", "The shared adapter on the fabricated Cortex-M4 "
     "profile, 10+100 iterations.", "~3 min", make("renode"), [], "make renode"),
    ("Phase 6 · Renode", "renode-probe", "One Renode probe", "One image at a chosen RAM size (1 warm-up + 3 "
     "iterations). RV32 sizes must be multiples of 4 KiB.", "~10 s - 2 min",
     lambda p: [PY, "scripts/run_renode.py", "--profile", p["profile"], "--role", p["role"], "--ram-kib",
                str(p["ram_kib"]), "--warmups", "1", "--iterations", "3"],
     [("profile", "choice:" + "|".join(_profiles()), (_profiles() or ["cm4-256k"])[0], "fabricated profile"),
      ("role", "choice:kem|sign|verify|classical|all", "kem", "which operations are linked"),
      ("ram_kib", "int:1:1024", 32, "RAM size in KiB")],
     "python3 scripts/run_renode.py --profile P --role R --ram-kib N"),
    ("Phase 6 · Renode", "sweep", "RAM boundary sweep", "Reference runs + per-role RAM bisection on all profiles "
     "-> results/processed/renode-sweep.json.", "~30 min", make("sweep"), [], "make sweep"),
    ("Phase 7 · energy", "energy", "Energy estimates", "V x I x cycles/f for simulated runs, only from cited "
     "datasheet currents (experiments/energy/datasheet_currents.json). Empty until those are filled in.", "~5 s",
     make("energy"), [], "make energy"),
    ("Phase 8 · campaign", "campaign-plan", "Draft campaign plan", "Builds every image and pins ELF hashes into "
     "experiments/simulation/campaign-draft.json (editable).", "~5 min", make("campaign-plan"), [],
     "make campaign-plan"),
    ("Phase 8 · campaign", "campaign-freeze", "Freeze the plan", "Writes campaign-frozen.json once with its "
     "digest. Refuses if a frozen plan already exists (by design).", "~1 s", None, [],
     "python3 scripts/campaign_method.py freeze experiments/simulation/campaign-draft.json "
     "experiments/simulation/campaign-frozen.json"),
    ("Phase 8 · campaign", "campaign-run", "Capture campaign boots", "3 boots per frozen configuration "
     "(Renode in parallel, then QEMU, then simavr).", "~90 min", make("campaign-run"), [], "make campaign-run"),
    ("Phase 8 · campaign", "evaluate", "Evaluate the campaign", "Judges every configuration against the frozen "
     "budgets using only runs captured after the freeze with the pinned ELF.", "~10 s", make("evaluate"), [],
     "make evaluate"),
    ("Simulated benchmark suite", "bench-sim", "Full simulated benchmark (all devices)", "Every simulated device "
     "(ESP32 QEMU icount + networked, Cortex-M4, Cortex-M0+, RV32, Uno), PQC and classical, 10 warm-ups + 100 "
     "iterations, Renode x3 boots (~15 min). Captures every UART line, event and iteration into a new folder under "
     "benchmarks/simulation/results/. Follow it live in the Benchmarks tab.", "~15 min",
     lambda p: [PY, "scripts/sim_benchmark_suite.py", "run"] + ([] if p["devices"] == "all" else
                                                                 ["--only", p["devices"]]),
     [("devices", "choice:" + DEVICE_IDS, "all", "one device or all")],
     "python3 scripts/sim_benchmark_suite.py run [--only DEVICE]"),
    ("Simulated benchmark suite", "bench-sim-smoke", "Benchmark suite smoke run", "Cortex-M0+ (all role images) "
     "and Uno with 1 warm-up + 2 iterations into build/suite-smoke/: checks the whole pipeline in ~2 min "
     "without touching results/ or benchmarks/.", "~2 min",
     lambda p: [PY, "scripts/sim_benchmark_suite.py", "run", "--only", "renode-cm0p-32k,unor3-simavr",
                "--warmups", "1", "--iterations", "2", "--raw-root", "build/suite-smoke/raw",
                "--out", "build/suite-smoke"], [],
     "python3 scripts/sim_benchmark_suite.py run --only renode-cm0p-32k,unor3-simavr --warmups 1 --iterations 2 "
     "--raw-root build/suite-smoke/raw --out build/suite-smoke"),
    ("Simulated benchmark suite", "bench-sim-aggregate", "Re-aggregate a suite folder", "Rebuilds the CSVs and "
     "REPORT.md of a suite folder from its copied run data (only into a folder that lacks them).", "-", None, [],
     "python3 scripts/sim_benchmark_suite.py aggregate benchmarks/simulation/results/<suite-folder>"),
    ("Report", "report", "Rebuild report + figures", "results/processed/report/REPORT.md and PNG charts.",
     "~10 s", make("report"), [], "make report"),
    ("Reference (terminal only)", "one-test", "One test class", "Run a single test class verbosely.", "~s", None,
     [], ".venv/bin/python -m unittest tests.test_protocol.TestHandshake -v"),
    ("Reference (terminal only)", "rfc2217", "Bridge a USB ESP32 into a sandbox", "On the Mac, then use "
     "ESP32_PORT=rfc2217://host.docker.internal:4000?ign_set_control inside the sandbox.", "-", None, [],
     "esp_rfc2217_server.py -p 4000 /dev/cu.usbserial-XXXX"),
    ("Reference (terminal only)", "fetch", "Re-pin dependencies", "Downloads third_party/ and rewrites the lock: "
     "deliberate only.", "-", None, [], "python3 scripts/fetch_dependencies.py --fetch --update-lock"),
    ("Reference (terminal only)", "fixture", "Regenerate firmware fixture", "Changes the image hash: deliberate "
     "only.", "-", None, [], "python3 scripts/generate_fixture.py --force"),
    ("Reference (terminal only)", "clean", "Remove build outputs", "Deletes build/ (never results/).", "-", None,
     [], "make clean"),
    ("Reference (terminal only)", "dashboard", "This site", "Starts this page.", "-", None, [], "make dashboard"),
]
CMD = {c[1]: c for c in COMMANDS}


def validate(cid: str, given: dict) -> dict:
    out = {}
    for name, kind, default, _ in CMD[cid][6]:
        v = given.get(name, default)
        if kind.startswith("int:"):
            lo, hi = map(int, kind.split(":")[1:])
            v = int(v)
            if not lo <= v <= hi:
                raise ValueError(f"{name} must be {lo}..{hi}")
        elif kind.startswith("choice:"):
            if v not in kind[7:].split("|"):
                raise ValueError(f"{name} must be one of {kind[7:]}")
        elif kind == "port":
            if not re.fullmatch(r"(/dev/[A-Za-z0-9._-]+|rfc2217://[A-Za-z0-9.-]+:\d+(\?[a-z_]+)?|COM\d+)", str(v)):
                raise ValueError("port must look like /dev/cu.usbserial-XXXX or rfc2217://host:port")
        out[name] = v
    return out


# ---------------------------------------------------------------- jobs
JOBS: dict[str, dict] = {}
LOCK = threading.Lock()


def start_job(cid: str, params: dict) -> dict:
    argv = CMD[cid][5](params)
    JOBS_DIR.mkdir(parents=True, exist_ok=True)
    jid = time.strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:6]
    log = JOBS_DIR / f"{jid}-{cid}.log"
    fh = log.open("w")
    fh.write("$ " + " ".join(argv) + "\n\n")
    fh.flush()
    proc = subprocess.Popen(argv, cwd=ROOT, stdout=fh, stderr=subprocess.STDOUT)
    job = {"id": jid, "command": cid, "title": CMD[cid][2], "argv": " ".join(argv), "started": time.time(),
           "log": str(log), "rc": None, "proc": proc}
    with LOCK:
        JOBS[jid] = job

    def wait():
        job["rc"] = proc.wait()
        job["ended"] = time.time()
        fh.close()
    threading.Thread(target=wait, daemon=True).start()
    return job


def job_view(j: dict) -> dict:
    return {k: v for k, v in j.items() if k != "proc"} | {
        "running": j["rc"] is None, "elapsed_s": round((j.get("ended") or time.time()) - j["started"], 1)}


def past_jobs() -> list[dict]:
    """Logs of jobs from earlier server sessions (kept on disk)."""
    known = {Path(j["log"]).name for j in JOBS.values()}
    out = []
    for p in sorted(JOBS_DIR.glob("*.log"), reverse=True)[:40] if JOBS_DIR.exists() else []:
        if p.name not in known:
            out.append({"id": "file:" + p.name, "command": p.stem.split("-", 2)[-1], "title": p.name,
                        "running": False, "rc": "?", "elapsed_s": None, "log": str(p)})
    return out


# ---------------------------------------------------------------- data
def runs() -> list[dict]:
    out = []
    if not RAW.exists():
        return out
    for d in RAW.iterdir():
        if not d.is_dir():
            continue
        m = d / "manifest.json"
        info = {"run": d.name, "environment": {"sim": "simulation", "hw": "hardware"}.get(
            d.name.split("_")[0], d.name.split("_")[0])}
        if m.exists():
            try:
                j = json.loads(m.read_text())
                info.update(status=j.get("status"), outcome=j.get("outcome"), created=j.get("created_utc"),
                            board=j.get("board"), profile=j.get("profile"), environment=j.get("environment"),
                            records=j.get("records") if isinstance(j.get("records"), int) else None)
            except (OSError, json.JSONDecodeError):
                info["status"] = "unreadable manifest"
        else:
            info["status"] = "in progress / no manifest"
            info["created"] = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(d.stat().st_mtime))
        out.append(info)
    out.sort(key=lambda r: r.get("created") or "", reverse=True)
    return out


def run_detail(name: str) -> dict:
    d = RAW / Path(name).name
    if not d.is_dir():
        raise FileNotFoundError(name)
    det = {"run": d.name, "files": [{"name": p.name, "bytes": p.stat().st_size} for p in sorted(d.iterdir())
                                    if p.is_file()]}
    for f in ("manifest.json", "summary.json"):
        try:
            det[f.split(".")[0]] = json.loads((d / f).read_text())
        except (OSError, json.JSONDecodeError):
            det[f.split(".")[0]] = None
    return det


def campaign() -> dict:
    fz = ROOT / "experiments" / "simulation" / "campaign-frozen.json"
    if not fz.exists():
        return {"state": "not frozen"}
    f = json.loads(fz.read_text())
    cfgs = f["plan"]["configurations"]
    stamp = f["frozen_utc"][:19].replace("-", "").replace(":", "")
    after = sum(1 for r in runs() if len(r["run"].split("_")) > 2 and r["run"].split("_")[-2] > stamp)
    res = {"state": "frozen", "frozen_utc": f["frozen_utc"], "plan_sha256": f.get("plan_sha256"),
           "configurations": len(cfgs), "runs_since_freeze": after, "budgets": f["plan"].get("deadline_budgets_ms"),
           "reliability": f["plan"].get("reliability"), "repetitions": f["plan"].get("repetitions"),
           "evaluation": None}
    ev = next(iter(sorted((PROC / "campaign").glob("**/evaluation.json"))), None)
    if ev:
        e = json.loads(ev.read_text())
        counts: dict[str, int] = {}
        for r in e["results"]:
            counts[r["decision"]] = counts.get(r["decision"], 0) + 1
        res["state"] = "evaluated"
        res["evaluation"] = {"path": str(ev.relative_to(ROOT)), "decisions": counts, "results": e["results"],
                             "minima": e.get("minima", [])}
    return res


def _connected() -> dict:
    """USB serial devices present right now, keyed by kind (pyserial when available; else none)."""
    try:
        from serial.tools import list_ports
    except ImportError:
        return {}
    found: dict[str, str] = {}
    for d in list_ports.comports():
        if d.vid == 0x2341 or (d.vid == 0x1a86 and d.pid == 0x7523):
            found.setdefault("unor3", d.device)
        elif d.vid in (0x10C4, 0x0403, 0x303A) or (d.vid == 0x1A86 and d.pid != 0x7523):
            found.setdefault("esp32", d.device)
    return found


def _median(csv_name: str, alg: str, op: str, stage: str = "A") -> str | None:
    f = PROC / csv_name
    if not f.exists():
        return None
    for r in csv.DictReader(f.open()):
        if r.get("alg") == alg and r.get("op") == op and r.get("stage", "A") == stage and r.get("median_us"):
            us = float(r["median_us"])
            return f"{us / 1000:.1f} ms" if us < 1e6 else f"{us / 1e6:.2f} s"
    return None


def boards() -> dict:
    """Every microcontroller the lab uses: the two physical boards and the fabricated Renode profiles."""
    rs = runs()
    conn = _connected()

    def last_hw(board: str) -> dict | None:
        r = next((x for x in rs if x.get("environment") == "hardware" and x.get("board") == board), None)
        return r and {"run": r["run"], "status": r.get("status"), "created": r.get("created")}

    deficit = None
    ub = ROOT / "experiments" / "boundaries" / "unor3-pqc.json"
    if ub.exists():
        deficit = json.loads(ub.read_text()).get("roles", {}).get("kem_device", {}).get("deficit_bytes_lower_bound")
    physical = [
        {"name": "ESP32 (ESP32-D0WD-V3, WROOM module)", "id": "esp32", "kind": "physical",
         "core": "Xtensa LX6, 2 cores, 240 MHz", "sram": "520 KB", "flash": "4 MB",
         "runs": "ML-KEM-512, ML-DSA-44, P-256, firmware verification, Wi-Fi gateway session",
         "role": "PQC target (the board under test)", "environments": "hardware + Espressif QEMU",
         "connected": conn.get("esp32"), "last_hardware_run": last_hw("esp32"),
         "headline": {"ML-KEM-512 keygen": _median("esp32-hw-selftest.csv", "ML-KEM-512", "keygen"),
                      "ML-DSA-44 sign": _median("esp32-hw-selftest.csv", "ML-DSA-44", "sign"),
                      "ECDSA-P256 sign": _median("esp32-hw-selftest.csv", "ECDSA-P256", "sign")}},
        {"name": "Arduino Uno R3 (ATmega328P)", "id": "unor3", "kind": "physical",
         "core": "AVR 8-bit, 16 MHz", "sram": "2 KB", "flash": "32 KB (31.5 KB usable)",
         "runs": "P-256 ECDH + ECDSA only (micro-ecc)",
         "role": "classical baseline + memory boundary; PQC UNSUPPORTED"
                 + (f" (short by >= {deficit} B)" if deficit is not None else ""),
         "environments": "hardware + simavr", "connected": conn.get("unor3"), "last_hardware_run": last_hw("unor3"),
         "headline": {"ECDSA-P256 sign": _median("unor3-hw-classical.csv", "ECDSA-P256", "sign"),
                      "ECDSA-P256 verify": _median("unor3-hw-classical.csv", "ECDSA-P256", "verify")}},
    ]
    minima: dict[tuple, int] = {}
    c = campaign()
    for m in (c.get("evaluation") or {}).get("minima", []):
        if m.get("smallest_pass"):
            minima[(m["board"], m["role"])] = m["smallest_pass"]["ram_kib"]
    simulated = []
    pf = ROOT / "sim" / "renode" / "profiles.json"
    for name, prof in (json.loads(pf.read_text()).items() if pf.exists() else []):
        if name.startswith("_"):
            continue
        simulated.append({
            "name": f"renode-{name}", "id": name, "kind": "simulated (fabricated profile, not a real board)",
            "core": f"{prof.get('cpu')}, {prof.get('mhz')} MHz", "sram": f"{prof.get('ram_kib')} KiB",
            "flash": f"{prof.get('flash_kib')} KiB", "like": prof.get("like"),
            "runs": "ML-KEM-512, ML-DSA-44, P-256 (RAM swept per role)", "environments": "Renode 1.17.1",
            "smallest_pass_kib": {role: minima.get((f"renode-{name}", role))
                                  for role in ("kem", "verify", "sign", "classical", "all")}})
    return {"physical": physical, "simulated": simulated,
            "also_needed": [
                {"item": "USB power meter (INA219/INA226, Nordic PPK2 or Otii) + one GPIO marker wire",
                 "for": "Phase 7 measured energy on the ESP32", "have": False},
                {"item": "2.4 GHz Wi-Fi network shared by the ESP32 and this computer",
                 "for": "Phase 4 Wi-Fi gateway session", "have": (ROOT / ".secrets" / "esp32-wifi.env").exists()}],
            "note": "Only the ESP32 and the Uno are physical. Renode profiles are fabricated core+memory sizes; "
                    "their results are simulation, never a hardware minimum."}


def results() -> dict:
    tables = {}
    for p in sorted(PROC.glob("*.csv")):
        rows = list(csv.DictReader(p.open()))
        tables[p.name] = {"columns": list(rows[0].keys()) if rows else [], "rows": rows}
    sweep = PROC / "renode-sweep.json"
    sw = json.loads(sweep.read_text()) if sweep.exists() else {}
    exp = {str(p.relative_to(ROOT)): json.loads(p.read_text())
           for p in sorted((ROOT / "experiments").rglob("*.json"))}
    return {"tables": tables,
            "sweep": [{k: v for k, v in b.items() if k != "probes"} | {"probes": len(b.get("probes", []))}
                      for b in sw.get("boundaries", [])],
            "sweep_probes": [p for b in sw.get("boundaries", []) for p in b.get("probes", [])],
            "experiments": exp,
            "figures": sorted(p.name for p in (PROC / "report").glob("*.png"))}


def docs() -> list[dict]:
    out = [{"path": n, "title": n} for n in TOP_DOCS if (ROOT / n).exists()]
    out += [{"path": str(p.relative_to(ROOT)), "title": p.name} for p in sorted((ROOT / "docs").glob("*.md"))]
    out += [{"path": str(p.relative_to(ROOT)), "title": str(p.relative_to(ROOT / "benchmarks"))}
            for p in sorted((ROOT / "benchmarks").glob("*/README.md"))]
    for p in [PROC / "report" / "REPORT.md", PROC / "campaign" / "report.md"]:
        if p.exists():
            out.append({"path": str(p.relative_to(ROOT)), "title": str(p.relative_to(PROC))})
    return out


# ---------------------------------------------------------------- benchmark suites
def _csv(p: Path) -> list[dict]:
    return list(csv.DictReader(p.open())) if p.exists() else []


def _jsonl(p: Path) -> list[dict]:
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()] if p.exists() else []


def suite_dir(name: str) -> Path:
    d = SUITES / Path(name).name
    if not d.is_dir():
        raise FileNotFoundError(name)
    return d


def planned_runs(plan: dict) -> int:
    n = 0
    for d in plan["suite"]["devices"]:
        n += d["boots"] * (len(d.get("roles", [])) if d["runner"] == "renode" else 1)
    return n


_LIVE: dict[str, tuple] = {}


def live(d: Path) -> dict:
    """Aggregates computed from the runs captured so far (cached until device_runs.jsonl changes)."""
    sys.path.insert(0, str(ROOT / "scripts"))
    import sim_benchmark_suite as SB
    f = d / "device_runs.jsonl"
    key = f.stat().st_mtime if f.exists() else 0
    if d.name not in _LIVE or _LIVE[d.name][0] != key:
        c = SB.compute(d)
        s_ = lambda v: "" if v is None else str(v)  # noqa: E731  same shape as the CSV files
        _LIVE[d.name] = (key, {k: [{kk: s_(vv) for kk, vv in r.items()} for r in c[k]]
                               for k in ("records", "events", "summary", "memory", "comparison")})
    return _LIVE[d.name][1]


def suite_state(d: Path, prog: list[dict]) -> str:
    if (d / "REPORT.md").exists():
        return "complete"
    if any(e.get("event") == "suite_interrupted" for e in prog):
        return "interrupted"
    last = (d / "progress.jsonl").stat().st_mtime if (d / "progress.jsonl").exists() else 0
    return "running" if time.time() - last < 3600 else "stopped (no activity for 1 h)"


def hardware_validation(summary: list[dict]) -> dict | None:
    """Real ESP32 (environment=hardware) vs the suite's ESP32 QEMU icount model, per operation."""
    hw = sorted(RAW.glob("hw_esp32_selftest_*/summary.json")) if RAW.exists() else []
    hw = [p for p in hw if json.loads(p.read_text()).get("status") == "complete"]
    if not hw:
        return None
    src = hw[-1]
    man = json.loads((src.parent / "manifest.json").read_text())
    ops = {(o["stage"], o["alg"], o["op"]): o for o in json.loads(src.read_text())["operations"]}
    rows = []
    for s_ in summary:
        if s_["device"] != "esp32-qemu-icount" or s_["stage"] not in ("A", "D"):
            continue
        o = ops.get((s_["stage"], s_["alg"], s_["op"]))
        if not o or not o.get("median_ns") or not s_.get("median_ms"):
            continue
        hw_ms = o["median_ns"] / 1e6
        rows.append({"stage": s_["stage"], "alg": s_["alg"], "op": s_["op"], "hardware_ms": round(hw_ms, 4),
                     "hardware_cycles": o.get("cycles"), "icount_ms": float(s_["median_ms"]),
                     "hardware_over_icount": round(hw_ms / float(s_["median_ms"]), 3)})
    return {"run": src.parent.name, "created": man.get("created_utc"), "port": (man.get("capture") or {}).get("port"),
            "elf": (man.get("firmware") or {}).get("elf_sha256", "")[:12], "rows": rows,
            "note": "Hardware = a physical ESP32 (one boot, not a power cycle). icount = QEMU instruction-count model. "
                    "Ratios are a model-accuracy check, not pooled numbers. Hardware runs built before the probe fix "
                    "report ECDH shared cycles 2x (their t_ns is correct)."}


def suites() -> list[dict]:
    out = []
    for d in sorted(SUITES.glob("*/plan.json"), reverse=True) if SUITES.exists() else []:
        plan = json.loads(d.read_text())
        prog = _jsonl(d.parent / "progress.jsonl")
        out.append({"name": d.parent.name, "started": plan.get("started_utc"),
                    "state": suite_state(d.parent, prog),
                    "devices": [x["id"] for x in plan["suite"]["devices"]], "planned_runs": planned_runs(plan),
                    "done_runs": sum(1 for e in prog if e.get("event") == "done"),
                    "errors": sum(1 for e in prog if e.get("event") == "error")})
    return out


def suite(name: str) -> dict:
    d = suite_dir(name)
    plan = json.loads((d / "plan.json").read_text())
    runs_ = _jsonl(d / "device_runs.jsonl")
    for r in runs_:
        rd = d / "devices" / r["device"] / r["run"]
        r["files"] = [{"name": f.name, "bytes": f.stat().st_size} for f in sorted(rd.iterdir())] if rd.exists() else []
    prog = _jsonl(d / "progress.jsonl")
    complete = (d / "REPORT.md").exists()
    agg = {k: _csv(d / f"{k}.csv") for k in ("summary", "comparison", "memory")} if complete else \
        {k: v for k, v in live(d).items() if k in ("summary", "comparison", "memory")}
    return {"name": d.name, "plan": plan, "planned_runs": planned_runs(plan), "state": suite_state(d, prog),
            "progress": prog, "device_runs": runs_, **agg, "live": not complete, "complete": complete,
            "hardware_validation": hardware_validation(agg["summary"]),
            "files": [f.name for f in sorted(d.iterdir()) if f.is_file()],
            "console": {f.name: f.stat().st_size for f in sorted((d / "work").glob("*"))} if (d / "work").exists() else {}}


def suite_rows(name: str, fname: str, q: dict, cap: int = 20000) -> dict:
    d = suite_dir(name)
    p = d / fname
    src = csv.DictReader(p.open()) if p.exists() else live(d)[fname.split(".")[0]]
    keys = [k for k in ("device", "config", "stage", "alg", "op", "boot", "run", "event", "kind") if q.get(k)]
    text = (q.get("q") or "").lower()
    rows, total = [], 0
    if True:
        for r in src:
            if any(r.get(k) != q[k] for k in keys) or (text and text not in " ".join(r.values()).lower()):
                continue
            total += 1
            if len(rows) < cap:
                rows.append(r)
    return {"rows": rows, "total": total, "capped": total > cap}


def safe_path(rel: str) -> Path:
    p = (ROOT / rel).resolve()
    if rel in TOP_DOCS or any(p == r.resolve() or r.resolve() in p.parents for r in SERVE_ROOTS):
        if p.is_file():
            return p
    raise PermissionError(rel)


def status() -> dict:
    rs = runs()
    by_env: dict[str, int] = {}
    for r in rs:
        by_env[r["environment"] or "?"] = by_env.get(r["environment"] or "?", 0) + 1
    hw = by_env.get("hardware", 0)
    c = campaign()
    energy = list(RAW.glob("*/energy*.csv")) if RAW.exists() else []
    phases = [
        ("0", "Crypto adapter, KATs, wire protocol", "host", "done", "test"),
        ("1", "Gateway/device demo, firmware signing", "host", "done", "demo"),
        ("2", "Host benchmark pilot", "host", "done" if (PROC / "host-pilot.csv").exists() else "open", "benchmark"),
        ("3", "ESP32 in QEMU: self-test + network", "simulation",
         "done" if (PROC / "esp32-qemu-net.csv").exists() else "open", "qemu"),
        ("4", "ESP32 hardware + Wi-Fi gateway", "hardware",
         f"{hw} hardware run(s); Wi-Fi gate open" if hw else "open: needs the board", "hw-esp32"),
        ("5", "Uno: P-256 baseline + PQC deficit", "simulation",
         "done" if (ROOT / "experiments/boundaries/unor3-pqc.json").exists() else "open", "simavr"),
        ("6", "Renode Cortex-M / RV32 RAM sweep", "simulation",
         "done" if (PROC / "renode-sweep.json").exists() else "open", "sweep"),
        ("7", "Energy estimates", "simulation",
         "estimates written" if energy else "blocked: no cited datasheet currents", "energy"),
        ("8", "Frozen-plan campaign + report", "simulation", "done" if c["state"] == "evaluated" else c["state"],
         "evaluate"),
    ]
    return {"time": time.strftime("%Y-%m-%d %H:%M:%S"),
            "phases": [dict(zip(("id", "name", "environment", "state", "command"), p)) for p in phases],
            "runs_total": len(rs), "runs_by_environment": by_env, "recent_runs": rs[:12],
            "campaign": c | ({"evaluation": {k: v for k, v in c["evaluation"].items() if k != "results"}}
                             if c.get("evaluation") else {}),
            "jobs": [job_view(j) for j in sorted(JOBS.values(), key=lambda j: j["started"], reverse=True)]
            + past_jobs()}


def commands() -> list[dict]:
    return [{"group": g, "id": i, "title": t, "what": w, "takes": d, "runnable": b is not None,
             "params": [{"name": n, "kind": k, "default": df, "help": h} for n, k, df, h in ps], "command": disp}
            for g, i, t, w, d, b, ps, disp in COMMANDS]


# ---------------------------------------------------------------- http
class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code: int, body: bytes, ctype: str):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def js(self, obj, code=200):
        self.send(code, json.dumps(obj, default=str).encode(), "application/json")

    def body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if u.path == "/":
                return self.send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
            if u.path == "/api/status":
                return self.js(status())
            if u.path == "/api/boards":
                return self.js(boards())
            if u.path == "/api/commands":
                return self.js(commands())
            if u.path == "/api/results":
                return self.js(results())
            if u.path == "/api/campaign":
                return self.js(campaign())
            if u.path == "/api/runs":
                return self.js(runs())
            if u.path == "/api/run":
                return self.js(run_detail(q.get("name", "")))
            if u.path == "/api/suites":
                return self.js(suites())
            if u.path == "/api/suite":
                return self.js(suite(q.get("name", "")))
            if u.path == "/api/suite-records":
                return self.js(suite_rows(q.get("name", ""), "records.csv", q))
            if u.path == "/api/suite-events":
                return self.js(suite_rows(q.get("name", ""), "events.csv", q, 5000))
            if u.path == "/api/docs":
                return self.js(docs())
            if u.path == "/api/file":
                p = safe_path(q.get("path", ""))
                data = p.read_bytes()
                if p.suffix == ".png":
                    return self.send(200, data, "image/png")
                ctype = mimetypes.guess_type(p.name)[0] or "text/plain"
                if len(data) > TEXT_LIMIT:
                    data = data[:TEXT_LIMIT] + f"\n\n[truncated: file is {len(data)} bytes]".encode()
                return self.send(200, data, ("text/plain" if not ctype.startswith("image") else ctype)
                                 + "; charset=utf-8")
            if u.path == "/api/log":
                jid = q.get("id", "")
                if jid.startswith("file:"):
                    p = JOBS_DIR / Path(jid[5:]).name
                    return self.js({"id": jid, "running": False, "rc": "?", "tail": p.read_text(errors="replace")[-40000:]})
                j = JOBS.get(jid)
                if not j:
                    return self.js({"error": "no such job"}, 404)
                return self.js(job_view(j) | {"tail": Path(j["log"]).read_text(errors="replace")[-40000:]})
            if u.path.startswith("/fig/"):
                p = PROC / "report" / Path(u.path[5:]).name
                if p.suffix == ".png" and p.exists():
                    return self.send(200, p.read_bytes(), "image/png")
        except (PermissionError, FileNotFoundError):
            return self.js({"error": "not available"}, 404)
        return self.js({"error": "not found"}, 404)

    def do_POST(self):
        u = urlparse(self.path)
        if u.path == "/api/exec":
            b = self.body()
            cid = b.get("command")
            if cid not in CMD or CMD[cid][5] is None:
                return self.js({"error": f"not runnable from the page: {cid}"}, 400)
            if any(j["command"] == cid and j["rc"] is None for j in JOBS.values()):
                return self.js({"error": f"{cid} is already running"}, 409)
            try:
                params = validate(cid, b.get("params") or {})
            except (ValueError, TypeError) as e:
                return self.js({"error": str(e)}, 400)
            return self.js(job_view(start_job(cid, params)))
        if u.path == "/api/stop":
            j = JOBS.get(self.body().get("id"))
            if j and j["rc"] is None:
                j["proc"].terminate()  # runners keep their run folder (status interrupted)
            return self.js({"ok": bool(j)})
        return self.js({"error": "not found"}, 404)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8800)
    a = ap.parse_args(argv)
    print(f"PQC lab: http://{a.host}:{a.port}  (Ctrl-C to stop)", flush=True)
    ThreadingHTTPServer((a.host, a.port), H).serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
