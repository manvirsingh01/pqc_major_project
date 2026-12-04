"""Complete simulated benchmark suite: every simulated device, PQC and classical, all raw data.

  python3 scripts/sim_benchmark_suite.py run [--suite benchmarks/simulation/suite.json] [--only ID[,ID]]
                                             [--jobs 6] [--warmups N --iterations N] [--out DIR]
  (--warmups/--iterations apply to Renode and simavr; the ESP32 image has them compiled in: 10 + 100)
  python3 scripts/sim_benchmark_suite.py aggregate benchmarks/simulation/results/<suite-run>

`run` creates benchmarks/simulation/results/<name>_<UTC>_<id>/ exclusively, then:
  1. Renode configurations (virtual time) and the Uno in simavr (cycle-counted), in parallel,
     together with the ESP32 self-test in QEMU with -icount (virtual time, so host load
     cannot change its numbers);
  2. the networked ESP32 in QEMU (icount; its idle waits for the real-time host gateway follow host time), alone.
Every device run is a normal run folder in results/raw/ (never modified); the suite folder
gets a byte-for-byte copy of each (transcript.log = every UART line, records.jsonl, events.csv,
manifest.json, summary.json, renode.log / gateway_events.jsonl) under devices/<device>/<run>/,
then the aggregates:
  records.csv     every RESULT line of every run (warm-ups included, flagged), one row per iteration
  events.csv      every INFO line (boot, start/done, schedule, error, ...) of every run
  summary.csv     per device x configuration x stage x op: n, failures, upper95, min/median/mean/p95/p99/max,
                  stdev, CV, per-boot medians, cycles, stack median/max
  comparison.csv  PQC vs classical per device (device-side key agreement, signing, verification, stack)
  memory.csv      per configuration: RAM size, static RAM, peak stack, outcome
  progress.jsonl  live log of what ran when (the dashboard follows it)
  suite_manifest.json, REPORT.md
Configurations of one device with the same image may pool boots (labelled with the boot count);
different devices, clocks or environments are never pooled. Everything is SIMULATION.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import platform
import shutil
import statistics
import subprocess
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analyse_results as A  # noqa: E402
import run_storage  # noqa: E402

ROOT = run_storage.ROOT
SUITE = ROOT / "benchmarks" / "simulation" / "suite.json"
OUT = ROOT / "benchmarks" / "simulation" / "results"
PY = sys.executable
PQC = ("ML-KEM-512", "ML-DSA-44", "ML-DSA-44+SHA-256", "ML-KEM-512+ML-DSA-44")
LOCK = threading.Lock()


def family(alg: str) -> str:
    return "pqc" if alg.startswith(PQC) else "classical" if "P256" in alg else "other"


class Suite:
    def __init__(self, path: Path):
        self.path = path
        self.raw = run_storage.RAW

    def log(self, **ev):
        ev = {"t": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())} | ev
        with LOCK, open(self.path / "progress.jsonl", "a") as f:
            f.write(json.dumps(ev) + "\n")
        print(json.dumps(ev), flush=True)

    def new_runs(self, before: set, prefix: str) -> list[str]:
        return sorted(d.name for d in self.raw.iterdir() if d.name not in before and d.name.startswith(prefix))

    def keep(self, device: str, run: str, **meta) -> dict:
        src = self.raw / run
        dst = self.path / "devices" / device / run
        dst.mkdir(parents=True)
        for f in sorted(src.iterdir()):
            if f.is_file():
                shutil.copyfile(f, dst / f.name)
        return {"device": device, "run": run} | meta


def run_renode(s: Suite, d: dict, reps: dict) -> list[dict]:
    import run_renode as R
    out = []
    for role, ram in d["roles"]:
        for boot in range(1, d["boots"] + 1):
            s.log(device=d["id"], event="start", config=f"{role}@{ram}k", boot=boot)
            r = R.one_retrying(d["profile"], role, ram, None, reps["warmups"], reps["iterations"], 3600,
                               s.raw, None, quiet=True)
            out.append(s.keep(d["id"], r["run"], config=f"{role}@{ram}k", role=role, ram_kib=ram, boot=boot,
                              outcome=r["outcome"]))
            s.log(device=d["id"], event="done", config=f"{role}@{ram}k", boot=boot, run=r["run"],
                  outcome=r["outcome"])
            if r["outcome"].startswith("FAIL_MEMORY"):
                break  # deterministic for a fixed image: one recorded failure is the evidence
    return out


def run_simavr(s: Suite, d: dict, reps: dict) -> list[dict]:
    import run_simavr
    out = []
    for boot in range(1, d["boots"] + 1):
        before = {p.name for p in s.raw.iterdir()}
        s.log(device=d["id"], event="start", config="classical", boot=boot)
        rc = run_simavr.main(["--warmups", str(reps["warmups"]), "--iterations", str(reps["iterations"]),
                              "--raw-root", str(s.raw), "--output", str(s.path / "work" / f"{d['id']}-{boot}.csv")])
        for run in s.new_runs(before, "sim_unor3-simavr_classical_"):
            out.append(s.keep(d["id"], run, config="classical", role="classical", ram_kib=2, boot=boot,
                              outcome="ok" if rc == 0 else f"exit {rc}"))
            s.log(device=d["id"], event="done", config="classical", boot=boot, run=run, rc=rc)
    return out


def run_qemu(s: Suite, d: dict, reps: dict, build: bool) -> list[dict]:
    out = []
    board = "esp32-qemu-icount" if d["clock"] == "icount" else "esp32-qemu"
    for boot in range(1, d["boots"] + 1):
        before = {p.name for p in s.raw.iterdir()}
        s.log(device=d["id"], event="start", config=d["profile"], boot=boot)
        cmd = [PY, str(ROOT / "scripts" / "run_qemu.py"), "--profile", d["profile"], "--clock", d["clock"],
               "--raw-root", str(s.raw), "--output", str(s.path / "work" / f"{d['id']}-{boot}.csv"),
               "--timeout", "7200"]
        if not build or boot > 1:
            cmd.append("--no-build")
        with open(s.path / "work" / f"{d['id']}-{boot}.console.log", "w") as log:
            rc = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT).returncode
        for run in s.new_runs(before, f"sim_{board}_{d['profile']}_"):
            out.append(s.keep(d["id"], run, config=d["profile"], role="all", ram_kib=None, boot=boot,
                              outcome="ok" if rc == 0 else f"gate failed (exit {rc})"))
            s.log(device=d["id"], event="done", config=d["profile"], boot=boot, run=run, rc=rc)
        if rc and not s.new_runs(before, f"sim_{board}_{d['profile']}_"):
            s.log(device=d["id"], event="error", detail=f"run_qemu exited {rc} without a run folder")
    return out


# ------------------------------------------------------------------ aggregation
def load(path: Path, device_runs: list[dict]) -> tuple[list[dict], list[dict], list[dict]]:
    recs, evs, mans = [], [], []
    for dr in device_runs:
        d = path / "devices" / dr["device"] / dr["run"]
        man = json.loads((d / "manifest.json").read_text()) if (d / "manifest.json").exists() else {}
        mans.append(dr | {"manifest": man})
        if (d / "records.jsonl").exists():
            for line in (d / "records.jsonl").read_text().splitlines():
                r = json.loads(line)
                base = {k: r.get(k) for k in ("stage", "alg", "op", "iter", "ok", "t_ns", "cycles",
                                              "stack_hwm_bytes", "heap_peak_bytes", "line_no")}
                extra = {k: v for k, v in r.items() if k not in base}
                recs.append({"device": dr["device"], "config": dr["config"], "boot": dr["boot"], "run": dr["run"],
                             **base, "warmup": (r.get("iter") or 0) < 0, "family": family(r["alg"]),
                             "extra": json.dumps(extra, sort_keys=True) if extra else ""})
        if (d / "events.csv").exists():
            for e in csv.DictReader((d / "events.csv").open()):
                try:
                    name = json.loads(e["detail"]).get("event", "")
                except (json.JSONDecodeError, AttributeError):
                    name = ""
                evs.append({"device": dr["device"], "config": dr["config"], "boot": dr["boot"], "run": dr["run"],
                            "line_no": e["line_no"], "kind": e["kind"], "event": name, "detail": e["detail"]})
    return recs, evs, mans


def stats(rs: list[dict]) -> dict:
    meas = [r for r in rs if not r["warmup"]]
    ok = [r for r in meas if r["ok"] and r["t_ns"] is not None]
    t = sorted(r["t_ns"] for r in ok)
    cyc = sorted(r["cycles"] for r in ok if r["cycles"] is not None)
    stk = [r["stack_hwm_bytes"] for r in ok if r["stack_hwm_bytes"] is not None]
    heap = [r["heap_peak_bytes"] for r in ok if r["heap_peak_bytes"] is not None]
    boots = sorted({r["boot"] for r in rs})
    bmed = [statistics.median(sorted(r["t_ns"] for r in ok if r["boot"] == b)) for b in boots
            if any(r["boot"] == b for r in ok)]
    f = len(meas) - len([r for r in meas if r["ok"]])
    mean = statistics.fmean(t) if t else None
    sd = statistics.stdev(t) if len(t) > 1 else None
    ms = lambda ns: None if ns is None else round(ns / 1e6, 6)  # noqa: E731
    return {
        "boots": len(boots), "warmups_excluded": len(rs) - len(meas), "n": len(meas), "failures": f,
        "failure_upper95": None if not meas else round(A.upper95(f, len(meas)), 6),
        "min_ms": ms(t[0]) if t else None, "median_ms": ms(statistics.median(t)) if t else None,
        "mean_ms": ms(mean), "p95_ms": ms(A.nearest_rank(t, 0.95)), "p99_ms": ms(A.nearest_rank(t, 0.99)),
        "max_ms": ms(t[-1]) if t else None, "stdev_ms": ms(sd),
        "cv_pct": round(100 * sd / mean, 4) if sd is not None and mean else None,
        "boot_medians_ms": " ".join(str(ms(b)) for b in bmed),
        "cycles_median": statistics.median(cyc) if cyc else None, "cycles_min": cyc[0] if cyc else None,
        "cycles_max": cyc[-1] if cyc else None,
        "stack_median_bytes": statistics.median(stk) if stk else None, "stack_max_bytes": max(stk) if stk else None,
        "heap_max_bytes": max(heap) if heap else None,
    }


def write_csv(path: Path, rows: list[dict]) -> None:
    cols = list(dict.fromkeys(k for r in rows for k in r)) if rows else ["empty"]
    with open(path, "x", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow({k: "" if r.get(k) is None else r[k] for k in cols})


def compute(path: Path) -> dict:
    """All aggregates from the runs copied so far (also used live by the dashboard while a suite runs)."""
    sm = json.loads((path / "suite_manifest.json").read_text()) if (path / "suite_manifest.json").exists() \
        else json.loads((path / "plan.json").read_text())
    devs = {d["id"]: d for d in sm["suite"]["devices"]}
    dr = path / "device_runs.jsonl"
    runs = sm.get("device_runs") or ([json.loads(l) for l in dr.read_text().splitlines() if l.strip()]
                                     if dr.exists() else [])
    recs, evs, mans = load(path, runs)

    groups: dict[tuple, list[dict]] = {}
    for r in recs:
        groups.setdefault((r["device"], r["config"], r["stage"], r["alg"], r["op"]), []).append(r)
    summary = [{"device": k[0], "label": devs.get(k[0], {}).get("label"), "config": k[1], "stage": k[2],
                "alg": k[3], "op": k[4], "family": family(k[3]), **stats(v)} for k, v in sorted(groups.items())]
    memory = []
    for m in mans:
        man = m["manifest"]
        mem = man.get("memory") or {}
        sec = (man.get("firmware") or {}).get("sections") or {}
        sec = sec if isinstance(sec, dict) else {}
        memory.append({"device": m["device"], "config": m["config"], "boot": m["boot"], "run": m["run"],
                       "outcome": m.get("outcome"), "status": man.get("status"),
                       "ram_bytes": mem.get("ram_bytes") or sec.get("sram_bytes"),
                       "static_ram_bytes": mem.get("static_ram_bytes") or sec.get("static_ram_bytes"),
                       "peak_stack_bytes": mem.get("peak_stack_bytes") or max(
                           [r["stack_hwm_bytes"] or 0 for r in recs if r["run"] == m["run"]] or [0]) or None,
                       "flash_bytes": sec.get("flash_bytes") or (man.get("firmware") or {}).get("app_bin_bytes")
                       or mem.get("flash_bytes"),
                       "elf_sha256": (man.get("firmware") or {}).get("elf_sha256") or man.get("elf_sha256")})
    comp = []
    pick = {}
    for s in summary:  # stage A (D for firmware verify) is the primitive benchmark; first config that has it
        if s["stage"] in ("A", "D") and s["median_ms"] is not None:
            pick.setdefault((s["device"], s["alg"], s["op"]), s)
    pairs = [
        ("key agreement, device side", [("ML-KEM-512", "keygen"), ("ML-KEM-512", "decaps")],
         [("ECDH-P256", "keygen"), ("ECDH-P256", "shared")]),
        ("key agreement, responder side", [("ML-KEM-512", "encaps")], [("ECDH-P256", "keygen"), ("ECDH-P256", "shared")]),
        ("signature keygen", [("ML-DSA-44", "keygen")], [("ECDH-P256", "keygen")]),
        ("sign", [("ML-DSA-44", "sign")], [("ECDSA-P256", "sign")]),
        ("verify", [("ML-DSA-44", "verify")], [("ECDSA-P256", "verify")]),
    ]
    for dev in devs:
        for name, pq, cl in pairs:
            a = [pick.get((dev, *o)) for o in pq]
            b = [pick.get((dev, *o)) for o in cl]
            av = sum(x["median_ms"] for x in a) if all(a) else None
            bv = sum(x["median_ms"] for x in b) if all(b) else None
            comp.append({"device": dev, "label": devs[dev].get("label"), "metric": name,
                         "pqc_ops": " + ".join(f"{x}/{y}" for x, y in pq), "pqc_median_ms": av,
                         "classical_ops": " + ".join(f"{x}/{y}" for x, y in cl), "classical_median_ms": bv,
                         "pqc_over_classical": round(av / bv, 4) if av and bv else None,
                         "note": "" if av and bv else ("PQC not run on this device" if bv else
                                                       "classical not run" if av else "not run")})
        st = {f: [s["stack_max_bytes"] for s in summary if s["device"] == dev and s["family"] == f
                  and s["stack_max_bytes"] is not None] for f in ("pqc", "classical")}
        comp.append({"device": dev, "label": devs[dev].get("label"), "metric": "peak stack (bytes)",
                     "pqc_ops": "max over PQC ops", "pqc_median_ms": max(st["pqc"]) if st["pqc"] else None,
                     "classical_ops": "max over P-256 ops",
                     "classical_median_ms": max(st["classical"]) if st["classical"] else None,
                     "pqc_over_classical": round(max(st["pqc"]) / max(st["classical"]), 4)
                     if st["pqc"] and st["classical"] else None, "note": "values are bytes, not ms"})
    return {"sm": sm, "records": recs, "events": evs, "summary": summary, "memory": memory, "comparison": comp}


def aggregate(path: Path) -> dict:
    c = compute(path)
    for name in ("records", "events", "summary", "memory", "comparison"):
        write_csv(path / f"{name}.csv", c[name])
    report(path, c["sm"], c["summary"], c["comparison"], c["memory"], len(c["records"]), len(c["events"]))
    return {"records": len(c["records"]), "events": len(c["events"]), "summary_rows": len(c["summary"])}


def report(path, sm, summary, comp, memory, nrec, nev):
    L = [f"# {sm['suite']['name']} · {path.name}", "",
         "**SIMULATION ONLY.** Simulator time and simulated memory; never physical timing, energy or a "
         "hardware minimum. Devices, clocks and environments are never pooled.", "",
         f"Started {sm.get('started_utc')} · finished {sm.get('finished_utc', '—')} · {nrec} iteration records · "
         f"{nev} events · host {sm.get('host', {}).get('os')}", "", "## Devices", "",
         "| device | arch | clock model | stages | runs |", "|---|---|---|---|---|"]
    for d in sm["suite"]["devices"]:
        n = sum(1 for m in memory if m["device"] == d["id"])
        L.append(f"| {d['label']} | {d.get('arch', '')} | {d.get('clock_model', '')} | {d.get('stages', '')} | {n} |")
    L += ["", "## PQC vs classical (median, simulated ms)", "",
          "| device | metric | PQC | classical | ratio |", "|---|---|---|---|---|"]
    for c in comp:
        L.append(f"| {c['label']} | {c['metric']} | {c['pqc_median_ms'] if c['pqc_median_ms'] is not None else '—'} | "
                 f"{c['classical_median_ms'] if c['classical_median_ms'] is not None else '—'} | "
                 f"{c['pqc_over_classical'] if c['pqc_over_classical'] is not None else c['note']} |")
    L += ["", "## Every operation", "",
          "| device | config | stage | operation | n | fail | median ms | p95 ms | max ms | CV % | cycles | stack max B |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for s in summary:
        L.append(f"| {s['device']} | {s['config']} | {s['stage']} | {s['alg']} {s['op']} | {s['n']} | {s['failures']} | "
                 f"{s['median_ms']} | {s['p95_ms']} | {s['max_ms']} | {s['cv_pct']} | {s['cycles_median']} | "
                 f"{s['stack_max_bytes']} |")
    L += ["", "## Memory per run", "", "| device | config | boot | outcome | RAM B | static B | peak stack B |",
          "|---|---|---|---|---|---|---|"]
    for m in memory:
        L.append(f"| {m['device']} | {m['config']} | {m['boot']} | {m['outcome']} | {m['ram_bytes']} | "
                 f"{m['static_ram_bytes']} | {m['peak_stack_bytes']} |")
    L += ["", "Uno R3 PQC: UNSUPPORTED, see experiments/boundaries/unor3-pqc.json (never built, per PROJECT_RULES).", ""]
    (path / "REPORT.md").open("x").write("\n".join(L))


# ------------------------------------------------------------------ main
def run(suite_path: Path, only: set | None, jobs: int, reps_over: dict, out_root: Path = OUT) -> Path:
    suite = json.loads(suite_path.read_text())
    reps = suite["repetitions"] | {k: v for k, v in reps_over.items() if v is not None}
    devices = [d for d in suite["devices"] if not only or d["id"] in only]
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    path = out_root / f"{suite['name']}_{stamp}_{uuid.uuid4().hex[:8]}"
    path.mkdir(parents=True, exist_ok=False)
    (path / "work").mkdir()
    s = Suite(path)
    plan = {"suite": suite | {"devices": devices, "repetitions": reps},
            "suite_sha256": hashlib.sha256(suite_path.read_bytes()).hexdigest(),
            "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "host": {"os": platform.platform(), "machine": platform.machine(), "python": platform.python_version()},
            "raw_root": str(s.raw)}
    (path / "plan.json").open("x").write(json.dumps(plan, indent=2))
    s.log(event="suite_start", devices=[d["id"] for d in devices], reps=reps)

    all_runs: list[dict] = []

    def record(rs):
        with LOCK, open(path / "device_runs.jsonl", "a") as f:
            for r in rs:
                f.write(json.dumps(r) + "\n")
        all_runs.extend(rs)

    def go(d):
        try:
            if d["runner"] == "renode":
                record(run_renode(s, d, reps))
            elif d["runner"] == "simavr":
                record(run_simavr(s, d, reps))
            elif d["runner"] == "qemu":
                record(run_qemu(s, d, reps, build=True))
        except BaseException as e:  # noqa: BLE001  a failing device is recorded, the suite goes on
            s.log(device=d["id"], event="error", detail=f"{type(e).__name__}: {e}")

    # networked QEMU talks to a real-time host gateway (and wall-clock QEMU follows host time): run it alone
    parallel = [d for d in devices if not (d["runner"] == "qemu" and (d["clock"] == "wall" or d["profile"] == "net"))]
    renode_cfgs = [d for d in parallel if d["runner"] == "renode"]
    others = [d for d in parallel if d["runner"] != "renode"]
    with ThreadPoolExecutor(max_workers=max(1, jobs)) as ex:
        list(ex.map(go, others + renode_cfgs))
    for d in devices:
        if d not in parallel:  # wall-clock QEMU: alone, so host load from other simulators cannot skew it
            go(d)

    sm = plan | {"finished_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "device_runs": all_runs}
    (path / "suite_manifest.json").open("x").write(json.dumps(sm, indent=2))
    agg = aggregate(path)
    s.log(event="suite_done", **agg)
    print(f"\nsuite folder: {path}")
    return path


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--suite", type=Path, default=SUITE)
    r.add_argument("--only", help="comma-separated device ids")
    r.add_argument("--jobs", type=int, default=6)
    r.add_argument("--warmups", type=int)
    r.add_argument("--iterations", type=int)
    r.add_argument("--raw-root", type=Path, default=run_storage.RAW)
    r.add_argument("--out", type=Path, default=OUT, help="suite folders go here (use a scratch dir for smoke runs)")
    g = sub.add_parser("aggregate")
    g.add_argument("path", type=Path)
    a = ap.parse_args(argv)
    if a.cmd == "aggregate":
        print(aggregate(a.path))
        return 0
    run_storage.RAW = a.raw_root
    run(a.suite, set(a.only.split(",")) if a.only else None, a.jobs,
        {"warmups": a.warmups, "iterations": a.iterations}, a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
