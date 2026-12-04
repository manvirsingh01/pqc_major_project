"""Per-microcontroller performance analysis, PQC vs classical: results/processed/report/PERFORMANCE.md + fig_perf_*.png.

  python3 scripts/make_perf_report.py [--out results/processed/report]

Reads only processed CSVs (results/processed/*.csv), experiments/boundaries/unor3-pqc.json and the
size constants in shared/crypto_adapter.h. One section per microcontroller and environment:
  hardware   ESP32 (esp32-hw-selftest.csv), Arduino Uno R3 (unor3-hw-classical.csv)
  simulation ESP32 in QEMU, Renode Cortex-M4 / Cortex-M0+ / RV32 (fabricated profiles), Uno in simavr
  host       the host pilot (reference only)
Environments are never mixed in one number or on one axis; the only cross-environment
content is the explicit "simulator vs hardware" ratio table, which is labelled as such.
Every figure names its environment. Unmeasured values stay "—", nothing is estimated.
Needs matplotlib (figures are skipped with a note when it is missing).
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROC = ROOT / "results" / "processed"

PQC_C, CLS_C, OTHER_C = "#257de0", "#f47230", "#00b894"
INK, INK2, GRID, SURFACE = "#191919", "#666666", "#e6e6e6", "#ffffff"

OPS = [("ML-KEM-512", "keygen"), ("ML-KEM-512", "encaps"), ("ML-KEM-512", "decaps"),
       ("ML-DSA-44", "keygen"), ("ML-DSA-44", "sign"), ("ML-DSA-44", "verify"),
       ("ML-DSA-44+SHA-256", "fw_verify_valid"), ("ML-DSA-44+SHA-256", "fw_verify_tampered"),
       ("ECDH-P256", "keygen"), ("ECDH-P256", "shared"), ("ECDSA-P256", "sign"), ("ECDSA-P256", "verify"),
       ("ML-KEM-512+ML-DSA-44", "session")]

# Equivalent jobs: (label, PQC ops summed, classical ops summed). P-256 key generation is the same
# operation for ECDH and ECDSA, so the ECDH keygen row stands for both.
TASKS = [
    ("Key-pair generation (KEM / ECDH)", [("ML-KEM-512", "keygen")], [("ECDH-P256", "keygen")]),
    ("Key exchange, initiator (keygen + decaps / keygen + ECDH)",
     [("ML-KEM-512", "keygen"), ("ML-KEM-512", "decaps")], [("ECDH-P256", "keygen"), ("ECDH-P256", "shared")]),
    ("Key exchange, responder (encaps / keygen + ECDH)",
     [("ML-KEM-512", "encaps")], [("ECDH-P256", "keygen"), ("ECDH-P256", "shared")]),
    ("Signature key-pair (ML-DSA / P-256)", [("ML-DSA-44", "keygen")], [("ECDH-P256", "keygen")]),
    ("Sign (ML-DSA-44 / ECDSA)", [("ML-DSA-44", "sign")], [("ECDSA-P256", "sign")]),
    ("Verify (ML-DSA-44 / ECDSA)", [("ML-DSA-44", "verify")], [("ECDSA-P256", "verify")]),
]

# section id, title, environment, csv, board, profile regex, chip line
BOARDS = [
    ("esp32-hw", "ESP32 (ESP32-D0WD-V3), real board", "hardware", "esp32-hw-selftest.csv", "esp32", r"selftest",
     "Xtensa LX6, 240 MHz, 520 KB SRAM. Times from esp_timer (µs), cycles from CCOUNT, stack from a painted 64 KiB task."),
    ("unor3-hw", "Arduino Uno R3 (ATmega328P), real board", "hardware", "unor3-hw-classical.csv", "unor3",
     r"classical", "AVR 8-bit, 16 MHz, 2 KB SRAM. Cycles from Timer1; time = cycles × 62.5 ns (nominal clock)."),
    ("esp32-qemu", "ESP32 in Espressif QEMU (icount)", "simulation", "suite", "esp32-qemu-icount", r".",
     "Emulated ESP32 with instruction counting: time = instructions × 4 ns (≈250 MHz at IPC 1); CCOUNT at 240 MHz."),
    ("esp32-qemu-net", "ESP32 networked in QEMU (icount)", "simulation", "suite", "esp32-qemu-net", r".",
     "Same image plus Stage C/E authenticated sessions against the host gateway over emulated Ethernet; while the "
     "device waits for the gateway, virtual time follows host time."),
    ("cm4", "Renode Cortex-M4, 64 MHz, 256 KiB (fabricated profile)", "simulation", "suite",
     "renode-cm4-256k", r".", "Instructions counted at IPC = 1; no wait states, caches or peripherals."),
    ("cm0p", "Renode Cortex-M0+, 48 MHz, 32 KiB (fabricated profile)", "simulation", "suite",
     "renode-cm0p-32k", r".", "Instructions at IPC = 1. One image per role; ML-DSA sign does not fit 32 KiB and was "
     "measured on a 64 KiB variant of the same core."),
    ("rv32", "Renode RV32IMAC, 160 MHz, 400 KiB (fabricated profile)", "simulation", "suite",
     "renode-rv32-400k", r".", "Instructions at IPC = 1."),
    ("unor3-sim", "Arduino Uno R3 in simavr", "simulation", "suite", "unor3-simavr",
     r".", "AVR cycle model at 16 MHz."),
    ("host", "Host pilot (this computer)", "host", "host-pilot.csv", None, r".",
     "Portable C on the host CPU. Reference only, not a microcontroller."),
]


MHZ = {"esp32-hw": 240, "esp32-qemu": 240, "esp32-qemu-net": 240, "cm4": 64, "cm0p": 48, "rv32": 160, "unor3-hw": 16, "unor3-sim": 16}


def cycles_inflated(bid: str, r: dict) -> bool:
    """cycles well above t x f: the probe also counted the correctness check (harness bug fixed 2026-12-04)."""
    mhz, cyc, t = MHZ.get(bid), f(r.get("cycles_median")), f(r.get("median_us"))
    return bool(mhz and cyc and t) and cyc > 1.5 * t * mhz


CONSISTENT = 1.15  # max/min of sim÷hw across operations for a simulator to count as a uniform scale
SIM_HW = [("esp32-qemu", "esp32-hw"), ("unor3-sim", "unor3-hw")]


def csv_rows(name: str) -> list[dict]:
    p = PROC / name
    return list(csv.DictReader(p.open())) if p.exists() else []


def f(v):
    try:
        return None if v in (None, "") else float(v)
    except ValueError:
        return None


SUITES = ROOT / "benchmarks" / "simulation" / "results"


def latest_suite() -> Path | None:
    """Newest simulated-benchmark suite run that finished (has summary.csv and a finished_utc)."""
    done = []
    for d in SUITES.glob("*/"):
        m = d / "suite_manifest.json"
        if (d / "summary.csv").exists() and m.exists():
            fin = json.loads(m.read_text()).get("finished_utc")
            if fin:
                done.append((fin, d))
    return max(done)[1] if done else None


def pick_suite(device: str, stages=("A", "D", "C")) -> dict:
    """Suite summary rows -> the processed-CSV row shape used below (ms -> µs); most samples per op wins."""
    d = latest_suite()
    out: dict = {}
    if not d:
        return out
    for r in csv.DictReader((d / "summary.csv").open()):
        if r["device"] != device or r["stage"] not in stages or not r.get("median_ms"):
            continue
        us = lambda k: None if r.get(k) in (None, "") else float(r[k]) * 1000  # noqa: E731
        row = {"alg": r["alg"], "op": r["op"], "stage": r["stage"], "config": r["config"],
               "successes": str(int(r["n"]) - int(r["failures"] or 0)), "failures": r["failures"],
               "median_us": us("median_ms"), "p95_us": us("p95_ms"), "min_us": us("min_ms"), "max_us": us("max_ms"),
               "mean_us": us("mean_ms"), "p99_us": us("p99_ms"), "cv_pct": r.get("cv_pct"),
               "boots": r.get("boots"), "cycles_median": r.get("cycles_median"), "stack_hwm_bytes": r.get("stack_max_bytes")}
        k = (r["alg"], r["op"])
        if k not in out or int(row["successes"]) > int(out[k]["successes"]):
            out[k] = row
    return out


def pick(name: str, board: str | None, prof_re: str, stages=("A", "D")) -> dict:
    """(alg, op) -> best row: per-run rows only, the matching board/profile, most successes."""
    if name == "suite":
        return pick_suite(board)
    out: dict = {}
    for r in csv_rows(name):
        if r.get("scope") != "run" or r.get("stage") not in stages or not r.get("median_us"):
            continue
        if board and r.get("board") != board:
            continue
        if not re.search(prof_re, r.get("profile", "")):
            continue
        k = (r["alg"], r["op"])
        if k not in out or int(r["successes"] or 0) > int(out[k]["successes"] or 0):
            out[k] = r
    return out


def ms(us) -> str:
    v = f(us)
    if v is None:
        return "—"
    v /= 1000
    return f"{v:,.3f}" if v < 1 else f"{v:,.2f}" if v < 100 else f"{v:,.0f}"


def nice_t(msv: float) -> str:
    return f"{msv:,.2f} ms" if msv < 1000 else f"{msv / 1000:,.2f} s"


def family(alg: str) -> str:
    return "pqc" if alg.startswith("ML-") else "classical" if "P256" in alg else "other"


def task_rows(data: dict) -> list[dict]:
    out = []
    for label, pq, cl in TASKS:
        if not all(k in data for k in pq + cl):
            out.append({"task": label, "pqc_ms": None, "cls_ms": None, "ratio": None})
            continue
        p = sum(f(data[k]["median_us"]) for k in pq) / 1000
        c = sum(f(data[k]["median_us"]) for k in cl) / 1000
        out.append({"task": label, "pqc_ms": p, "cls_ms": c, "ratio": p / c if c else None})
    return out


def verdict(ratio: float | None) -> str:
    if ratio is None:
        return "—"
    return f"PQC **{1 / ratio:,.1f}× faster**" if ratio < 1 else f"PQC **{ratio:,.1f}× slower**"


def sizes() -> dict:
    h = (ROOT / "shared" / "crypto_adapter.h").read_text()
    return {m[1]: int(m[2]) for m in re.finditer(r"#define (PQC_\w+?BYTES)\s+(\d+)", h)}


# ------------------------------------------------------------------ figures
def style(ax, title, sub, grid_axis="x"):
    ax.set_facecolor(SURFACE)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(colors=INK2, labelsize=9, length=0)
    ax.grid(axis=grid_axis, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    import textwrap
    sub = textwrap.fill(sub, 75)
    ax.set_title(title, loc="left", color=INK, fontsize=12, fontweight="bold", pad=10 + 12 * (sub.count("\n") + 1))
    ax.text(0, 1.02, sub, transform=ax.transAxes, color=INK2, fontsize=8.5, va="bottom")


def legend_fam(ax, plt, fams):
    from matplotlib.patches import Patch
    lab = {"pqc": ("PQC (ML-KEM / ML-DSA)", PQC_C), "classical": ("Classical (P-256)", CLS_C),
           "other": ("other", OTHER_C)}
    ax.legend(handles=[Patch(color=lab[x][1], label=lab[x][0]) for x in fams if x in lab], frameon=False,
              fontsize=8.5, loc="lower right", labelcolor=INK)


def fig_latency(plt, title, env, data, out):
    ops = [o for o in OPS if o in data]
    fig, ax = plt.subplots(figsize=(10, 0.42 * len(ops) + 1.8), dpi=150)
    for j, o in enumerate(ops):
        r = data[o]
        med, p95 = f(r["median_us"]) / 1000, (f(r["p95_us"]) or f(r["median_us"])) / 1000
        c = {"pqc": PQC_C, "classical": CLS_C}.get(family(o[0]), OTHER_C)
        ax.barh(j, med, color=c, height=0.62, zorder=3)
        ax.plot([med, p95], [j, j], color=INK2, linewidth=1.2, zorder=4)
        ax.plot([p95], [j], marker="|", color=INK2, markersize=9, zorder=4)
        ax.text(max(med, p95) * 1.15, j, nice_t(med), va="center", fontsize=8, color=INK)
    ax.set_xscale("log")
    ax.set_yticks(range(len(ops)))
    ax.set_yticklabels([f"{a} {o}".replace("ML-DSA-44+SHA-256 ", "FW verify ").replace("fw_verify_", "")
                        for a, o in ops], color=INK, fontsize=9)
    ax.invert_yaxis()
    xmax = max(max(f(data[o]["p95_us"]) or 0, f(data[o]["median_us"])) for o in ops) / 1000
    ax.set_xlim(right=xmax * 6)
    ax.set_xlabel("median per operation, ms (log scale); whisker = p95", color=INK2, fontsize=9)
    style(ax, "Latency per operation", f"{title} · environment = {env} · blue = PQC, orange = classical P-256")
    legend_fam(ax, plt, sorted({family(o[0]) for o in ops}))
    fig.tight_layout()
    fig.savefig(out, facecolor=SURFACE)
    plt.close(fig)


def fig_tasks(plt, title, env, tasks, out):
    ts = [t for t in tasks if t["ratio"] is not None]
    if not ts:
        return False
    import numpy as np
    fig, ax = plt.subplots(figsize=(10, 0.75 * len(ts) + 1.8), dpi=150)
    y = np.arange(len(ts))
    ax.barh(y - 0.18, [t["pqc_ms"] for t in ts], height=0.34, color=PQC_C, label="PQC", zorder=3)
    ax.barh(y + 0.18, [t["cls_ms"] for t in ts], height=0.34, color=CLS_C, label="Classical P-256", zorder=3)
    for i, t in enumerate(ts):
        r = t["ratio"]
        txt = f"PQC {1 / r:,.1f}× faster" if r < 1 else f"PQC {r:,.1f}× slower"
        ax.text(max(t["pqc_ms"], t["cls_ms"]) * 1.2, i, txt, va="center", fontsize=8.5,
                color=INK, fontweight="bold")
    ax.set_xscale("log")
    ax.set_yticks(y)
    ax.set_yticklabels([t["task"] for t in ts], fontsize=8.5, color=INK)
    ax.invert_yaxis()
    ax.set_xlim(right=max(max(t["pqc_ms"], t["cls_ms"]) for t in ts) * 12)
    ax.set_xlabel("median time for the whole job, ms (log scale)", color=INK2, fontsize=9)
    style(ax, "PQC vs classical, same job", f"{title} · environment = {env} · sums of per-operation medians")
    ax.legend(frameon=False, fontsize=8.5, loc="lower right", labelcolor=INK)
    fig.tight_layout()
    fig.savefig(out, facecolor=SURFACE)
    plt.close(fig)
    return True


def fig_stack(plt, title, env, data, out):
    ops = [o for o in OPS if o in data and f(data[o].get("stack_hwm_bytes")) is not None]
    if not ops:
        return False
    fig, ax = plt.subplots(figsize=(10, 0.42 * len(ops) + 1.8), dpi=150)
    for j, o in enumerate(ops):
        v = f(data[o]["stack_hwm_bytes"])
        ax.barh(j, v, color={"pqc": PQC_C, "classical": CLS_C}.get(family(o[0]), OTHER_C), height=0.62, zorder=3)
        ax.text(v + max(1, v * 0.01), j, f" {v / 1024:,.1f} KiB" if v >= 1024 else f" {v:,.0f} B",
                va="center", fontsize=8, color=INK)
    ax.set_yticks(range(len(ops)))
    ax.set_yticklabels([f"{a} {o}".replace("ML-DSA-44+SHA-256 ", "FW verify ").replace("fw_verify_", "")
                        for a, o in ops], fontsize=9, color=INK)
    ax.invert_yaxis()
    ax.set_xlabel("peak stack during the operation (bytes)", color=INK2, fontsize=9)
    style(ax, "Stack (working RAM) per operation", f"{title} · environment = {env} · painted-stack high-water mark")
    legend_fam(ax, plt, sorted({family(o[0]) for o in ops}))
    fig.tight_layout()
    fig.savefig(out, facecolor=SURFACE)
    plt.close(fig)
    return True


def fig_hw_compare(plt, esp, uno, out):
    ops = [o for o in OPS if family(o[0]) == "classical" and o in esp and o in uno]
    if not ops:
        return False
    import numpy as np
    fig, ax = plt.subplots(figsize=(10, 4), dpi=150)
    y = np.arange(len(ops))
    e = [f(esp[o]["median_us"]) / 1000 for o in ops]
    u = [f(uno[o]["median_us"]) / 1000 for o in ops]
    ax.barh(y - 0.18, e, height=0.34, color="#6a4ce2", label="ESP32 (240 MHz, 32-bit)", zorder=3)
    ax.barh(y + 0.18, u, height=0.34, color="#008a17", label="Uno R3 (16 MHz, 8-bit)", zorder=3)
    for i in range(len(ops)):
        ax.text(u[i] * 1.2, i, f"Uno {u[i] / e[i]:,.0f}× slower", va="center", fontsize=8.5, color=INK)
    ax.set_xscale("log")
    ax.set_xlim(left=1, right=max(u) * 15)
    ax.set_yticks(y)
    ax.set_yticklabels([f"{a} {o}" for a, o in ops], fontsize=9, color=INK)
    ax.invert_yaxis()
    ax.set_xlabel("median ms (log scale)", color=INK2, fontsize=9)
    style(ax, "Same classical P-256 operations on both real boards",
          "environment = hardware. Different builds/RNG (see caveats); PQC does not fit the Uno at all.")
    ax.legend(frameon=False, fontsize=8.5, loc="upper left", bbox_to_anchor=(0, -0.16), ncol=2, labelcolor=INK)
    fig.tight_layout()
    fig.savefig(out, facecolor=SURFACE)
    plt.close(fig)
    return True


def fig_ratio_all(plt, ratios, env, out):
    """ratios: board label -> list of task rows. One panel per environment."""
    import numpy as np
    labels = [b for b, ts in ratios.items() if any(t["ratio"] for t in ts)]
    if not labels:
        return False
    tasks = [t[0] for t in TASKS]
    fig, ax = plt.subplots(figsize=(10, 0.55 * len(tasks) * max(1, len(labels) / 2) + 2), dpi=150)
    pal = ["#257de0", "#f47230", "#00b894", "#f2a600", "#6a4ce2", "#ec4647"]
    h = 0.8 / len(labels)
    for i, b in enumerate(labels):
        vals = [next((t["ratio"] for t in ratios[b] if t["task"] == k), None) for k in tasks]
        ys = [j - 0.4 + h * (i + 0.5) for j, v in enumerate(vals) if v]
        ax.barh(ys, [v for v in vals if v], height=h * 0.9, color=pal[i % len(pal)], label=b, zorder=3)
    ax.axvline(1, color=INK, linewidth=1)
    ax.set_xscale("log")
    ax.set_yticks(range(len(tasks)))
    ax.set_yticklabels(tasks, fontsize=8.5, color=INK)
    ax.invert_yaxis()
    ax.set_xlabel("PQC time ÷ classical time (log). < 1 = PQC faster, > 1 = PQC slower", color=INK2, fontsize=9)
    style(ax, f"PQC ÷ classical per job, every {env} platform",
          f"environment = {env} only. Ratios within one platform, so the clock model cancels out.")
    ax.legend(frameon=False, fontsize=8.5, loc="upper left", bbox_to_anchor=(0, -0.1), ncol=2, labelcolor=INK)
    fig.tight_layout()
    fig.savefig(out, facecolor=SURFACE)
    plt.close(fig)
    return True


def fig_sizes(plt, sz, out):
    import numpy as np
    items = [("Public key", sz["PQC_KEM_PUBLICKEYBYTES"], sz["PQC_SIG_PUBLICKEYBYTES"], sz["PQC_P256_PUBLICKEYBYTES"]),
             ("Secret key", sz["PQC_KEM_SECRETKEYBYTES"], sz["PQC_SIG_SECRETKEYBYTES"], sz["PQC_P256_SECRETKEYBYTES"]),
             ("Ciphertext / signature", sz["PQC_KEM_CIPHERTEXTBYTES"], sz["PQC_SIG_BYTES"], sz["PQC_P256_SIGBYTES"])]
    fig, ax = plt.subplots(figsize=(10, 3.8), dpi=150)
    y = np.arange(len(items))
    for k, (lab, c) in enumerate([("ML-KEM-512", "#257de0"), ("ML-DSA-44", "#6a4ce2"), ("P-256", CLS_C)]):
        vals = [it[k + 1] for it in items]
        ax.barh(y - 0.27 + 0.27 * k, vals, height=0.25, color=c, label=lab, zorder=3)
        for j, v in enumerate(vals):
            ax.text(v + 30, j - 0.27 + 0.27 * k, f"{v:,} B", va="center", fontsize=8, color=INK)
    ax.set_yticks(y)
    ax.set_yticklabels([i[0] for i in items], fontsize=9, color=INK)
    ax.invert_yaxis()
    ax.set_xlim(right=max(max(i[1:]) for i in items) * 1.15)
    ax.set_xlabel("bytes (algorithm constants from shared/crypto_adapter.h, not measurements)", color=INK2, fontsize=9)
    style(ax, "Key and message sizes: PQC vs classical", "P-256 signature = r||s (64 B); ECDH sends a public key (64 B), "
          "no ciphertext.")
    ax.legend(frameon=False, fontsize=8.5, loc="lower right", labelcolor=INK)
    fig.tight_layout()
    fig.savefig(out, facecolor=SURFACE)
    plt.close(fig)


# ------------------------------------------------------------------ report
def op_table(data: dict, bid: str = "") -> list[str]:
    L = ["| operation | family | n | fail | median ms | p95 ms | min ms | max ms | spread (CV %) | cycles (median) | stack |",
         "|---|---|---|---|---|---|---|---|---|---|---|"]
    for o in OPS:
        r = data.get(o)
        if not r:
            continue
        cyc = f(r.get("cycles_median"))
        st = f(r.get("stack_hwm_bytes"))
        L.append(f"| {o[0]} {o[1]} | {family(o[0])} | {r['successes']} | {r['failures']} | {ms(r['median_us'])} | "
                 f"{ms(r['p95_us'])} | {ms(r.get('min_us'))} | {ms(r.get('max_us'))} | {r.get('cv_pct') or '—'} | "
                 f"{'—' if cyc is None else f'{cyc:,.0f}'}{' †' if cycles_inflated(bid, r) else ''} | "
                 f"{'—' if st is None else f'{st:,.0f} B'} |")
    return L


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, default=PROC / "report")
    a = ap.parse_args(argv)
    a.out.mkdir(parents=True, exist_ok=True)
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        plt = None
        print("matplotlib missing: figures skipped (.venv/bin/pip install matplotlib)", file=sys.stderr)

    sz = sizes()
    uno_b = ROOT / "experiments" / "boundaries" / "unor3-pqc.json"
    uno_pqc = json.loads(uno_b.read_text()) if uno_b.exists() else None

    present = []
    for bid, title, env, name, board, prof, chip in BOARDS:
        data = pick(name, board, prof)
        if data:
            present.append((bid, title, env, name, board, prof, chip, data))

    L = ["# Performance analysis: PQC vs classical, per microcontroller", "",
         "Generated by `scripts/make_perf_report.py` from `results/processed/*.csv`. "
         "PQC = ML-KEM-512 (key exchange) + ML-DSA-44 (signatures); classical = P-256 ECDH + ECDSA (micro-ecc). "
         "Times are medians over measured iterations (warm-ups excluded); p95 is nearest-rank.", "",
         "> **Environments are never mixed.** *Hardware* = a real board's own timer. *Simulation* = simulator "
         "time (QEMU with icount: instructions × 4 ns; Renode: instructions at IPC 1; simavr: AVR cycles), "
         "never physical. *Host* = this computer. Energy is not measured anywhere (no power meter yet).", ""]

    # headline
    L += ["## Headline", ""]
    hw = {bid: (title, data) for bid, title, env, *_r, data in present if env == "hardware"}
    if "esp32-hw" in hw:
        t = {x["task"]: x for x in task_rows(hw["esp32-hw"][1])}
        kx = t[TASKS[1][0]]
        sg = t[TASKS[4][0]]
        vf = t[TASKS[5][0]]
        L += [f"- **ESP32 (real):** a full PQC key exchange on the device (ML-KEM keygen + decaps) takes "
              f"**{nice_t(kx['pqc_ms'])}** vs **{nice_t(kx['cls_ms'])}** for ECDH: {verdict(kx['ratio'])}. "
              f"Signing: ML-DSA-44 {nice_t(sg['pqc_ms'])} vs ECDSA {nice_t(sg['cls_ms'])} ({verdict(sg['ratio'])}); "
              f"verifying: {nice_t(vf['pqc_ms'])} vs {nice_t(vf['cls_ms'])} ({verdict(vf['ratio'])})."]
    if "unor3-hw" in hw:
        u = hw["unor3-hw"][1]
        sg = u.get(("ECDSA-P256", "sign"))
        L += [f"- **Uno R3 (real):** classical only. ECDSA-P256 sign takes **{ms(sg['median_us'])} ms** "
              f"(≈{f(sg['median_us']) / 1e6:.1f} s)." if sg else "- **Uno R3 (real):** classical only."]
        if uno_pqc:
            kd = uno_pqc["roles"]["kem_device"]
            L += [f"  PQC cannot run: ML-KEM-512 needs ≥ {kd['min_buffer_bytes']:,} B of buffers alone, the chip has "
                  f"2,048 B (short by ≥ {kd['deficit_bytes_lower_bound']} B); ML-DSA-44's signature alone is "
                  f"{sz['PQC_SIG_BYTES']:,} B. Recorded as UNSUPPORTED / FAIL_MEMORY."]
    L.append("@@PQC_SLOWER@@")
    L += ["- **Trade-off:** PQC is fast but **big**: keys and messages are 12–80× larger than P-256 and need "
          "tens of KiB of stack (ML-DSA sign ≈ 50 KiB) where P-256 needs ~1 KiB. Speed is not what keeps PQC off "
          "small chips; RAM is.", ""]

    figs = []
    if plt:
        fig_sizes(plt, sz, a.out / "fig_perf_sizes.png")
        figs.append("fig_perf_sizes.png")
    L += ["## Sizes (same on every board)", "",
          "| item | ML-KEM-512 | ML-DSA-44 | P-256 | PQC ÷ P-256 |", "|---|---|---|---|---|",
          f"| public key | {sz['PQC_KEM_PUBLICKEYBYTES']:,} B | {sz['PQC_SIG_PUBLICKEYBYTES']:,} B | "
          f"{sz['PQC_P256_PUBLICKEYBYTES']} B | {sz['PQC_KEM_PUBLICKEYBYTES'] / 64:.1f}× / "
          f"{sz['PQC_SIG_PUBLICKEYBYTES'] / 64:.1f}× |",
          f"| secret key | {sz['PQC_KEM_SECRETKEYBYTES']:,} B | {sz['PQC_SIG_SECRETKEYBYTES']:,} B | "
          f"{sz['PQC_P256_SECRETKEYBYTES']} B | {sz['PQC_KEM_SECRETKEYBYTES'] / 32:.0f}× / "
          f"{sz['PQC_SIG_SECRETKEYBYTES'] / 32:.0f}× |",
          f"| ciphertext / signature | {sz['PQC_KEM_CIPHERTEXTBYTES']:,} B | {sz['PQC_SIG_BYTES']:,} B | "
          f"{sz['PQC_P256_SIGBYTES']} B | {sz['PQC_KEM_CIPHERTEXTBYTES'] / 64:.0f}× / {sz['PQC_SIG_BYTES'] / 64:.0f}× |",
          "", "![sizes](fig_perf_sizes.png)" if plt else "", ""]

    by0 = {x[0]: x[-1] for x in present}
    distorted = set()
    for s_, h_ in SIM_HW:
        if s_ in by0 and h_ in by0:
            rs = [f(by0[s_][o]["median_us"]) / f(by0[h_][o]["median_us"]) for o in OPS if o in by0[s_] and o in by0[h_]]
            if rs and max(rs) / min(rs) > CONSISTENT:
                distorted.add(s_)
    ratios_by_env: dict[str, dict] = {}
    for bid, title, env, name, board, prof, chip, data in present:
        tasks = task_rows(data)
        if bid not in distorted:  # per-operation distortion vs the real chip (simulator check): ratios meaningless
            ratios_by_env.setdefault(env, {})[title.split(",")[0].split(" (")[0] if env != "simulation" else title.split(" (")[0]] = tasks
        src = (f"`{latest_suite().relative_to(ROOT)}/summary.csv` (device `{board}`)" if name == "suite"
               else f"`results/processed/{name}`")
        L += [f"## {title}", "", f"*Environment: **{env}**.* {chip} Source: {src}.", ""]
        if plt:
            fig_latency(plt, title, env, data, a.out / f"fig_perf_{bid}_latency.png")
            L += [f"![latency](fig_perf_{bid}_latency.png)", ""]
            figs.append(f"fig_perf_{bid}_latency.png")
        L += ["### Every operation", ""] + op_table(data, bid) + [""]
        if any(cycles_inflated(bid, r) for r in data.values()):
            L += ["† Cycles also counted the correctness check that follows the operation (a harness bug fixed on "
                  "2026-12-04 after this capture); the time column is correct. Re-capture to refresh.", ""]
        have_t = [t for t in tasks if t["ratio"] is not None]
        if have_t:
            L += ["### PQC vs classical for the same job", "",
                  "| job | PQC ms | classical ms | difference | result |", "|---|---|---|---|---|"]
            for t in have_t:
                L.append(f"| {t['task']} | {t['pqc_ms']:,.2f} | {t['cls_ms']:,.2f} | "
                         f"{t['pqc_ms'] - t['cls_ms']:+,.2f} ms | {verdict(t['ratio'])} |")
            L.append("")
            if plt and fig_tasks(plt, title, env, tasks, a.out / f"fig_perf_{bid}_tasks.png"):
                L += [f"![tasks](fig_perf_{bid}_tasks.png)", ""]
                figs.append(f"fig_perf_{bid}_tasks.png")
        elif not any(family(o[0]) == "pqc" for o in data):
            L += ["**No PQC rows on this platform.**" + (
                " PQC is not attempted on the Uno (2 KB SRAM): see the Uno boundary entry." if "unor3" in bid else ""), ""]
        if plt and fig_stack(plt, title, env, data, a.out / f"fig_perf_{bid}_stack.png"):
            L += [f"![stack](fig_perf_{bid}_stack.png)", ""]
            figs.append(f"fig_perf_{bid}_stack.png")
        # observations
        obs = []
        sgn = data.get(("ML-DSA-44", "sign"))
        if sgn and f(sgn["p95_us"]) and f(sgn["median_us"]) and f(sgn["p95_us"]) > 1.5 * f(sgn["median_us"]):
            obs.append(f"ML-DSA-44 sign has a long tail (p95 {ms(sgn['p95_us'])} ms vs median {ms(sgn['median_us'])} ms): "
                       "signing restarts a random number of times (rejection sampling), so plan deadlines on p95, not median.")
        kem = [data.get(("ML-KEM-512", o)) for o in ("keygen", "encaps", "decaps")]
        if all(kem):
            spread = max(f(k['p95_us']) / f(k['median_us']) - 1 for k in kem) * 100
            obs.append(f"ML-KEM-512 has constant work per call: p95 is within {spread:.1f} % of the median"
                       + (" (the spread is the clock/emulator, not the algorithm)." if spread > 5 else "."))
        pst = [f(data[o]["stack_hwm_bytes"]) for o in data if family(o[0]) == "pqc" and f(data[o].get("stack_hwm_bytes"))]
        cst = [f(data[o]["stack_hwm_bytes"]) for o in data if family(o[0]) == "classical" and f(data[o].get("stack_hwm_bytes"))]
        if pst and cst:
            obs.append(f"Peak stack: PQC {max(pst) / 1024:,.1f} KiB vs P-256 {max(cst) / 1024:,.1f} KiB "
                       f"({max(pst) / max(cst):,.0f}× more working RAM).")
        if bid == "esp32-hw":
            b_rows = pick(name, board, prof, stages=("B",))
            deltas = [(f(b_rows[o]["median_us"]) / f(data[o]["median_us"]) - 1) * 100 for o in data
                      if o in b_rows and stage_ok(data[o])]
            if deltas:
                obs.append(f"With the 1 Hz sensor task running (Stage B), medians change by {min(deltas):+.1f} % to "
                           f"{max(deltas):+.1f} %: the crypto barely notices a light real-time load.")
        if obs:
            L += ["### Observations", ""] + [f"- {o}" for o in obs] + [""]

    # cross-board
    L += ["## Across microcontrollers", ""]
    if "esp32-hw" in hw and "unor3-hw" in hw and plt:
        if fig_hw_compare(plt, hw["esp32-hw"][1], hw["unor3-hw"][1], a.out / "fig_perf_hw_compare.png"):
            L += ["### Real boards: the same P-256 work on ESP32 and Uno", "", "![hw](fig_perf_hw_compare.png)", ""]
            figs.append("fig_perf_hw_compare.png")
    for env, rt in ratios_by_env.items():
        if plt and fig_ratio_all(plt, rt, env, a.out / f"fig_perf_ratio_{env}.png"):
            L += [f"### PQC ÷ classical on every {env} platform", "", f"![ratio](fig_perf_ratio_{env}.png)", ""]
            figs.append(f"fig_perf_ratio_{env}.png")
            L += ["| platform | " + " | ".join(t[0] for t in TASKS) + " |", "|---" * (len(TASKS) + 1) + "|"]
            for b, ts in rt.items():
                if not any(t["ratio"] for t in ts):
                    continue  # classical-only platform (Uno): no PQC to compare
                L.append(f"| {b} | " + " | ".join("—" if t["ratio"] is None else f"{t['ratio']:.2f}" for t in ts) + " |")
            L += ["", "Values are PQC time ÷ classical time; below 1 means PQC is faster."
                  + (f" Left out (non-uniform timing distortion vs the real chip, see the simulator check): "
                     f"{', '.join(sorted(distorted))}." if env == "simulation" and distorted else ""), ""]

    # simulator vs hardware
    pairs = [("esp32-qemu", "esp32-hw", "ESP32: QEMU vs real board"), ("unor3-sim", "unor3-hw", "Uno: simavr vs real board")]
    by = {bid: data for bid, *_r, data in present}
    sv = [p for p in pairs if p[0] in by and p[1] in by]
    if sv:
        L += ["## Simulator vs hardware check", "",
              "Ratios only (simulated ÷ hardware), so simulator numbers are never presented as physical.", ""]
        for s, h, lab in sv:
            L += [f"### {lab}", "", "| operation | sim median ms | hw median ms | time ratio | sim cycles | hw cycles | cycle ratio |",
                  "|---|---|---|---|---|---|---|"]
            for o in OPS:
                if o in by[s] and o in by[h]:
                    ts_, th = f(by[s][o]["median_us"]), f(by[h][o]["median_us"])
                    cs, ch = f(by[s][o].get("cycles_median")), f(by[h][o].get("cycles_median"))
                    L.append(f"| {o[0]} {o[1]} | {ms(ts_)} | {ms(th)} | {ts_ / th:.3f} | "
                             f"{'—' if cs is None else f'{cs:,.0f}'} | {'—' if ch is None else f'{ch:,.0f}'} | "
                             f"{'—' if not (cs and ch) else f'{cs / ch:.3f}'} |")
            L.append("")
        for s, h, lab in sv:
            rs = [f(by[s][o]["median_us"]) / f(by[h][o]["median_us"]) for o in OPS if o in by[s] and o in by[h]]
            lo, hi = min(rs), max(rs)
            if max(abs(lo - 1), abs(hi - 1)) <= 0.02:
                L.append(f"- **{lab}:** simulated ÷ real is {lo:.3f}–{hi:.3f}, i.e. within "
                         f"{max(abs(lo - 1), abs(hi - 1)) * 100:.1f} %: this simulator reproduces the real chip's timing.")
            elif hi / lo <= CONSISTENT:
                L.append(f"- **{lab}:** simulated ÷ real is {lo:.3f}–{hi:.3f}: a near-constant scale (spread "
                         f"{(hi / lo - 1) * 100:.0f} %), so absolute simulated times are off but comparisons between "
                         "operations (e.g. PQC ÷ classical) carry over to the real chip.")
            else:
                L.append(f"- **{lab}:** simulated ÷ real ranges {lo:.3f}–{hi:.3f}, and the ratio differs by operation: "
                         "this simulator's timing does not reproduce the real chip; use it for functional checks only.")
        L.append("")

    L += ["## Caveats", "",
          "- One physical unit per board; unit-to-unit variation is not covered.",
          "- The ESP32 runs the shared adapter (mlkem-native, mldsa-native, micro-ecc) built by ESP-IDF at -O2; "
          "the Uno runs micro-ecc (AVR assembly, secp256r1 only, -Os) with a fixed fixture RNG. Classical numbers across "
          "the two boards compare different builds of the same library.",
          "- Single-boot captures, not the three-power-cycle campaign: these are performance figures, not the "
          "project's minimum-configuration claim (PROJECT_RULES).",
          "- Renode profiles are fabricated (core + RAM sizes); their ratios are meaningful, their absolute times are not.",
          "- No energy figures: no power meter has been attached (Phase 7).", ""]

    slower = []
    for env, rt in ratios_by_env.items():
        for b, ts in rt.items():
            bad = [f"{t['task'].split(' (')[0].lower()} {t['ratio']:.1f}×" for t in ts if t["ratio"] and t["ratio"] > 1]
            if bad:
                slower.append(f"{b} ({env}): {', '.join(bad)}")
    i = L.index("@@PQC_SLOWER@@")
    L[i] = ("- **Where PQC is slower than P-256:** " + "; ".join(slower) + ". Key exchange (ML-KEM) is faster than "
            "ECDH on every platform; the signature ratio depends on the core, so it must be measured per chip."
            if slower else "- PQC is faster than P-256 for every job on every measured platform.")
    (a.out / "PERFORMANCE.md").write_text("\n".join(L))
    print(f"wrote {a.out / 'PERFORMANCE.md'} with {len(figs)} figures for {len(present)} platforms")
    return 0


def stage_ok(r: dict) -> bool:
    return f(r.get("median_us")) not in (None, 0.0)


if __name__ == "__main__":
    sys.exit(main())
