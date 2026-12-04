"""Aggregate collected runs into a report that answers the research question:
how small can an IoT device be and still run PQC reliably?

Inputs (all optional except at least one run):
  results/raw/*.jsonl        runs captured by collect.py (latest per board)
  results/sizes-<env>.json   per-algorithm flash/RAM deltas from sizes.py
  results/energy-<key>.json  measured energy per op from energy.py
  tools/config/*.toml        board specs, limits, link models

Outputs:
  results/report.md          tables: timing, memory, sessions, firmware
                             verification, reliability, energy, communication,
                             PQ-vs-classical ratios, minimum workable configuration
  results/summary.csv        long-form metrics for your own plotting
  results/plots/*.png        with --plots (needs matplotlib)
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path

from . import comm, config
from .records import Run, load_runs

KEM_OPS = ("keypair", "encaps", "decaps")
SIG_OPS = ("keypair", "sign", "verify")
CLASSICAL = {"kem": "X25519", "sig": "Ed25519"}


def ms(ns: float | None) -> str:
    if ns is None:
        return "–"
    v = ns / 1e6
    if v >= 100:
        return f"{v:,.0f}"
    if v >= 1:
        return f"{v:.2f}"
    return f"{v:.3f}"


def kib(b: float | None) -> str:
    return "–" if b is None else f"{b / 1024:.1f}"


def table(header: list[str], rows: list[list], align: str | None = None) -> str:
    align = align or ("l" + "r" * (len(header) - 1))
    sep = ["---:" if c == "r" else "---" for c in align]
    lines = ["| " + " | ".join(header) + " |", "| " + " | ".join(sep) + " |"]
    lines += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(lines)


class Data:
    """Index of everything loaded, keyed by run key (board[@loadN])."""

    def __init__(self, runs: list[Run], boards: dict, sizes: dict, energy: dict):
        self.runs = {r.key: r for r in runs}
        self.boards = boards
        self.sizes = sizes
        self.energy = energy
        self.op = {}        # (key, alg, op) -> record
        self.alg = {}       # (key, alg) -> alg record
        self.session = {}   # (key, suite, mode) -> record
        self.fw = {}        # (key, alg) -> record
        for k, r in self.runs.items():
            for rec in r.records:
                t = rec["t"]
                if t == "op":
                    self.op[(k, rec["alg"], rec["op"])] = rec
                elif t == "alg":
                    self.alg[(k, rec["alg"])] = rec
                elif t == "session":
                    self.session[(k, rec["suite"], rec["mode"])] = rec
                elif t == "fw":
                    self.fw[(k, rec["alg"])] = rec

    def keys(self, include_load=True) -> list[str]:
        def tier(k):
            b = self.boards.get(self.runs[k].board, {})
            return (-b.get("tier", 0), k)
        return sorted((k for k in self.runs if include_load or "@load" not in k), key=tier)

    def board_spec(self, key: str) -> dict:
        return self.boards.get(self.runs[key].board, {})

    def algs(self, kind: str) -> list[str]:
        level = {}
        for (_, alg), rec in self.alg.items():
            if rec.get("kind") == kind:
                level[alg] = rec.get("level", 0)
        # classical baseline first, then by NIST level
        return sorted(level, key=lambda a: (a not in CLASSICAL.values(), level[a], a))

    def peak_stack(self, key: str, alg: str, ops) -> int | None:
        vals = [self.op[(key, alg, o)]["stack"] for o in ops if (key, alg, o) in self.op]
        return max(vals) if vals else None

    def peak_heap(self, key: str, alg: str, ops) -> int | None:
        vals = [self.op[(key, alg, o)]["heap"] for o in ops if (key, alg, o) in self.op]
        return max(vals) if vals else None

    def flash_delta(self, key: str, alg: str) -> int | None:
        s = self.sizes.get(self.runs[key].board, {}).get("algs", {}).get(alg)
        return s.get("flash_delta") if s and s.get("status") == "ok" else None

    def size_status(self, key: str, alg: str) -> str | None:
        s = self.sizes.get(self.runs[key].board, {}).get("algs", {}).get(alg)
        return s.get("status") if s else None


# ---------------------------------------------------------------------------
# Report sections
# ---------------------------------------------------------------------------

def sec_boards(d: Data) -> str:
    rows = []
    for k in d.keys():
        h, b = d.runs[k].hello, d.board_spec(k)
        rows.append([k, b.get("label", "?"), b.get("core", h.get("arch")),
                     f"{h.get('cpu_hz', 0) / 1e6:.0f}" if h.get("cpu_hz") else b.get("cpu_mhz", "?"),
                     b.get("ram_kb", "?"), b.get("flash_kb", "?"), kib(h.get("stack_bytes")),
                     h.get("timer"), h.get("rng"), h.get("workload_pct", 0),
                     "yes" if d.runs[k].complete else "**no**"])
    return "## Boards tested\n\n" + table(
        ["Run", "Board", "Core", "MHz", "RAM KB", "Flash KB", "Bench stack KiB", "Timer", "RNG",
         "Load %", "Complete"], rows, "llllrrrllrl") + \
        "\n\n`Bench stack` is the dedicated stack the harness could allocate: an upper bound on what any " \
        "single operation may use on that board.\n"


def sec_timing(d: Data, kind: str) -> str:
    ops = KEM_OPS if kind == "kem" else SIG_OPS
    keys = d.keys(include_load=False)
    rows = []
    for alg in d.algs(kind):
        for op in ops:
            row = [alg, op]
            for k in keys:
                r = d.op.get((k, alg, op))
                if r:
                    row.append(ms(r["mean_ns"]) + (f" ±{ms(r['sd_ns'])}" if r["sd_ns"] > 0.05 * r["mean_ns"] else ""))
                else:
                    a = d.alg.get((k, alg))
                    row.append(f"_{a['status']}_" if a else "–")
            rows.append(row)
    title = "Key establishment (KEM)" if kind == "kem" else "Signatures"
    return f"### {title}: mean time per operation (ms)\n\n" + \
        table(["Algorithm", "Op"] + keys, rows, "ll" + "r" * len(keys)) + "\n"


def sec_cycles(d: Data) -> str:
    keys = [k for k in d.keys(include_load=False) if d.runs[k].hello.get("cpu_hz")]
    if not keys:
        return ""
    rows = []
    for kind, ops in (("kem", KEM_OPS), ("sig", SIG_OPS)):
        for alg in d.algs(kind):
            for op in ops:
                row = [alg, op]
                for k in keys:
                    r = d.op.get((k, alg, op))
                    row.append(f"{r['cycles'] / 1e3:,.0f}" if r and r.get("cycles") else "–")
                rows.append(row)
    return "### CPU cycles per operation (thousands)\n\nCycles normalise for clock speed, so they compare " \
           "architectures (M0+ vs M4 vs Xtensa vs RISC-V) rather than boards.\n\n" + \
        table(["Algorithm", "Op"] + keys, rows, "ll" + "r" * len(keys)) + "\n"


def sec_memory(d: Data) -> str:
    keys = d.keys(include_load=False)
    rows = []
    for kind, ops in (("kem", KEM_OPS), ("sig", SIG_OPS)):
        for alg in d.algs(kind):
            for k in keys:
                a = d.alg.get((k, alg))
                if not a:
                    continue
                stack = d.peak_stack(k, alg, ops)
                heap = d.peak_heap(k, alg, ops)
                buf = a.get("buffers")
                total = (stack or 0) + (heap or 0) + (buf or 0) if stack is not None else None
                fl = d.flash_delta(k, alg)
                rows.append([alg, k, a["status"], kib(stack), kib(heap), kib(buf), f"**{kib(total)}**",
                             kib(fl) if fl is not None else (d.size_status(k, alg) or "–")])
    return "## Memory\n\nPeak stack is measured by stack painting on the device (resolution about 256 B). " \
           "Buffers are the keys, ciphertexts and signatures the application must hold. Flash is the " \
           "algorithm's code size over the harness baseline (from `tools/sizes.py`).\n\n" + \
        table(["Algorithm", "Run", "Status", "Peak stack KiB", "Heap KiB", "Buffers KiB",
               "RAM for crypto KiB", "Flash KiB"], rows, "lllrrrrr") + "\n"


def sec_sessions(d: Data) -> str:
    keys = d.keys(include_load=False)
    rows = []
    order = [f"{k}+{s}" for k, s in comm.SUITES]
    suites = sorted({(s, m) for (_, s, m) in d.session},
                    key=lambda x: (order.index(x[0]) if x[0] in order else len(order), x))
    for suite, mode in suites:
        row = [suite, mode]
        tx = rx = None
        for k in keys:
            r = d.session.get((k, suite, mode))
            if not r:
                row.append("–")
            elif r.get("status") != "ok":
                row.append(f"_{r['status']}_")
            else:
                row.append(ms(r["mean_ns"]))
                tx, rx = r["tx_bytes"], r["rx_bytes"]
        row.append(f"{tx:,} / {rx:,}" if tx is not None else "–")
        rows.append(row)
    return "## Secure session (device-side compute per handshake, ms)\n\n" \
           "`ephemeral`: device generates an ephemeral KEM key, signs it, verifies the server's signature " \
           "and decapsulates (mutual authentication). `static`: device encapsulates to a pre-provisioned " \
           "server KEM key and signs (KEMTLS-like). Public keys are pre-provisioned; no certificates.\n\n" + \
        table(["Suite", "Mode"] + keys + ["Bytes up / down"], rows, "ll" + "r" * (len(keys) + 1)) + "\n"


def sec_fw(d: Data) -> str:
    keys = d.keys(include_load=False)
    rows = []
    for alg in d.algs("sig"):
        for k in keys:
            r = d.fw.get((k, alg))
            if not r:
                continue
            if r.get("status") == "skipped":
                rows.append([alg, k, "_skipped_", "–", "–", "–", "–", "–"])
                continue
            rows.append([alg, k, r["status"], kib(r["image_bytes"]), ms(r["hash_mean_ns"]), ms(r["verify_mean_ns"]),
                         ms(r["total_mean_ns"]), kib(r["stack"])])
    return "## Firmware verification\n\nSHAKE256 over the image in flash, then signature verification of " \
           "the 64-byte digest.\n\n" + table(["Signature", "Run", "Status", "Image KiB", "Hash ms",
                                                  "Verify ms", "Total ms", "Peak stack KiB"], rows, "lllrrrrr") + "\n"


def sec_reliability(d: Data) -> str:
    rows = []
    for k in d.keys():
        for (kk, alg), a in sorted(d.alg.items()):
            if kk != k or a.get("status") == "skipped":
                continue
            ops = KEM_OPS if a["kind"] == "kem" else SIG_OPS
            ok = sum(d.op[(k, alg, o)]["ok"] for o in ops if (k, alg, o) in d.op)
            n = sum(d.op[(k, alg, o)]["n"] for o in ops if (k, alg, o) in d.op)
            rows.append([k, alg, f"{ok}/{n}", f"{a.get('neg_ok', 0)}/{a.get('neg_n', 0)}", a["status"]])
        for (kk, suite, mode), s in sorted(d.session.items()):
            if kk == k and s.get("status") != "skipped":
                rows.append([k, f"session {suite} ({mode})", f"{s['ok']}/{s['n']}", "–", s["status"]])
    return "## Reliability\n\nEvery timed iteration is checked (shared secrets match, signatures verify). " \
           "Negative tests: a modified ciphertext must give a different key, and a modified signature or " \
           "message must be rejected. Runs tagged `@loadN` ran with N % background CPU load.\n\n" + \
        table(["Run", "Algorithm / scenario", "Correct", "Negative tests passed", "Status"], rows, "llrrl") + "\n"


def sec_ratios(d: Data) -> str:
    keys = d.keys(include_load=False)
    rows = []
    pairs = [("kem", "ML-KEM-512", "encaps"), ("kem", "ML-KEM-512", "decaps"), ("kem", "ML-KEM-768", "encaps"),
             ("sig", "ML-DSA-44", "sign"), ("sig", "ML-DSA-44", "verify"), ("sig", "ML-DSA-65", "verify")]
    for kind, alg, op in pairs:
        base = CLASSICAL[kind]
        row = [f"{alg} {op} vs {base}"]
        for k in keys:
            a, b = d.op.get((k, alg, op)), d.op.get((k, base, op))
            row.append(f"{a['mean_ns'] / b['mean_ns']:.2f}×" if a and b and b["mean_ns"] else "–")
        rows.append(row)
    for suite, base in (("ML-KEM-512+ML-DSA-44", "X25519+Ed25519"), ("ML-KEM-768+ML-DSA-65", "X25519+Ed25519")):
        for mode in ("ephemeral", "static"):
            row = [f"session {suite} ({mode}) vs classical"]
            for k in keys:
                a, b = d.session.get((k, suite, mode)), d.session.get((k, base, mode))
                ok = a and b and a.get("status") == "ok" and b.get("status") == "ok" and b["mean_ns"]
                row.append(f"{a['mean_ns'] / b['mean_ns']:.2f}×" if ok else "–")
            rows.append(row)
    sizes = []
    for kem, sig in comm.SUITES[2:5]:
        tx, rx = comm.handshake_bytes(kem, sig, "ephemeral")
        btx, brx = comm.handshake_bytes("X25519", "Ed25519", "ephemeral")
        sizes.append(f"{kem}+{sig}: {(tx + rx) / (btx + brx):.0f}× the bytes of X25519+Ed25519")
    return "## PQC compared with classical cryptography on the same device\n\nTime ratios (>1 means PQC is " \
           "slower). The classical baseline is X25519 / Ed25519 (Monocypher), compiled with the same " \
           "flags.\n\n" + table(["Comparison"] + keys, rows, "l" + "r" * len(keys)) + \
        "\n\nHandshake size (ephemeral mode): " + "; ".join(sizes) + ".\n"


def sec_energy(d: Data) -> str:
    keys = d.keys(include_load=False)
    out = ["## Energy per operation\n"]
    measured = [k for k in keys if d.runs[k].board in d.energy or k in d.energy]
    if measured:
        rows = []
        for k in measured:
            e = d.energy.get(k) or d.energy.get(d.runs[k].board)
            for r in e["ops"]:
                rows.append([k, r["alg"], r["op"], f"{r['uj_per_op']:.1f}", f"{r['uj_per_op_net']:.1f}",
                             f"{r['mean_ma']:.1f}"])
        out.append("Measured (`tools/energy.py`, marker-gated current trace):\n\n" +
                   table(["Run", "Algorithm", "Op", "µJ/op", "µJ/op above idle", "Mean mA"], rows, "lllrrr") + "\n")
    rows = []
    for k in keys:
        b = d.board_spec(k)
        if not b.get("active_ma") or k in measured:
            continue
        v, ma = b.get("voltage", 3.3), b["active_ma"]
        for (kk, alg, op), r in sorted(d.op.items()):
            if kk == k:
                rows.append([k, alg, op, f"{r['mean_ns'] / 1e9 * ma * v * 1e3:.1f}"])
        for (kk, suite, mode), s in sorted(d.session.items()):
            if kk == k and s.get("status") == "ok":
                rows.append([k, f"session {suite}", mode, f"{s['mean_ns'] / 1e9 * ma * v * 1e3:.1f}"])
    if rows:
        out.append("**Estimated** as time × datasheet active current × voltage (`tools/config/boards.toml`); "
                   "replace with measurements for the final results:\n\n" +
                   table(["Run", "Algorithm / scenario", "Op", "≈ µJ"], rows, "lllr") + "\n")
    if len(out) == 1:
        out.append("No energy data (no measured traces, and no active-current figures for the boards run).\n")
    return "\n".join(out)


def sec_comm(d: Data, links: dict) -> str:
    rows = comm.handshake_table(links)
    # Cross-check device-reported handshake sizes against the model.
    mism = []
    for (k, suite, mode), s in d.session.items():
        if s.get("status") != "ok":
            continue
        kem, sig = s["kem"], s["sig"]
        if kem in comm.KEM_SIZES and sig in comm.SIG_SIZES:
            if comm.handshake_bytes(kem, sig, mode) != (s["tx_bytes"], s["rx_bytes"]):
                mism.append(f"{k} {suite} {mode}")
    check = ("Device-reported handshake sizes match the model." if not mism else
             "**Mismatch between device-reported and modelled sizes:** " + ", ".join(mism))
    fw = comm.firmware_table(links)
    fw_rows = [[r["sig"], links[r["link"]]["label"], r["manifest_bytes"], r["frames"], comm.fmt_ms(r["airtime_ms"])]
               for r in fw]
    return "## Communication overhead\n\nModelled from standard sizes and the link parameters in " \
           "`tools/config/links.toml` (first-order estimates). " + check + "\n\n" + \
        comm.markdown(rows, links) + "\n\n### Firmware update signature overhead\n\n" + \
        table(["Signature", "Link", "Manifest bytes", "Frames", "Airtime"], fw_rows, "llrrr") + "\n"


# ---------------------------------------------------------------------------
# Minimum workable configuration
# ---------------------------------------------------------------------------

def evaluate(d: Data, limits: dict) -> list[dict]:
    """For each use case and each board, decide whether it works within the
    limits, and why not if it does not."""
    out = []
    ram_frac = limits.get("ram_budget_fraction", 0.75)
    flash_frac = limits.get("flash_budget_fraction", 0.5)
    min_rate = limits.get("min_success_rate", 1.0)

    def ram_check(k, need):
        b = d.board_spec(k)
        cap = b.get("usable_ram_kb", 0) * 1024 * ram_frac
        return cap == 0 or need <= cap, cap

    def flash_check(k, algs):
        b = d.board_spec(k)
        cap = b.get("flash_kb", 0) * 1024 * flash_frac
        deltas = [d.flash_delta(k, a) for a in algs]
        if any(d.size_status(k, a) == "does_not_fit" for a in algs):
            return False, cap, None
        if cap == 0 or any(x is None for x in deltas):
            return True, cap, None  # unknown: not measured
        total = sum(deltas)
        return total <= cap, cap, total

    for k in d.keys(include_load=False):
        if d.board_spec(k).get("reference_only"):
            continue
        for (kk, suite, mode), s in d.session.items():
            if kk != k:
                continue
            uc = {"use_case": f"session {suite} ({mode})", "run": k}
            if s.get("status") != "ok":
                uc.update(ok=False, why=s.get("status", "?") + (f" ({s.get('reason')})" if s.get("reason") else ""))
            else:
                rate = s["ok"] / s["n"] if s["n"] else 0
                need = s["stack"] + s["heap"] + s["buffers"]
                ram_ok, cap = ram_check(k, need)
                fl_ok, fcap, ftot = flash_check(k, [s["kem"], s["sig"]])
                why = []
                if rate < min_rate:
                    why.append(f"success {rate:.2%}")
                if s["mean_ns"] / 1e6 > limits.get("session_max_ms", 1e9):
                    why.append(f"{ms(s['mean_ns'])} ms > {limits['session_max_ms']} ms")
                if not ram_ok:
                    why.append(f"needs {kib(need)} KiB RAM > budget {kib(cap)}")
                if not fl_ok:
                    why.append("flash" + (f" {kib(ftot)} KiB > budget {kib(fcap)}" if ftot else " does not fit"))
                uc.update(ok=not why, why="; ".join(why), time_ms=s["mean_ns"] / 1e6, ram_need=need,
                          flash=ftot)
            out.append(uc)
        for (kk, alg), f in d.fw.items():
            if kk != k:
                continue
            uc = {"use_case": f"firmware verify {alg}", "run": k}
            if f.get("status") != "ok":
                uc.update(ok=False, why=f.get("status", "?") + (f" ({f.get('reason')})" if f.get("reason") else ""))
            else:
                a = d.alg.get((k, alg), {})
                need = f["stack"] + f["heap"] + f["sig_bytes"] + f["pk_bytes"] + 128
                ram_ok, cap = ram_check(k, need)
                fl_ok, fcap, ftot = flash_check(k, [alg])
                why = []
                if f["n"] and f["ok"] / f["n"] < min_rate:
                    why.append("verification failures")
                if f["total_mean_ns"] / 1e6 > limits.get("fw_verify_max_ms", 1e9):
                    why.append(f"{ms(f['total_mean_ns'])} ms > {limits['fw_verify_max_ms']} ms")
                if not ram_ok:
                    why.append(f"needs {kib(need)} KiB RAM > budget {kib(cap)}")
                if not fl_ok:
                    why.append("flash")
                uc.update(ok=not why, why="; ".join(why), time_ms=f["total_mean_ns"] / 1e6, ram_need=need,
                          flash=ftot, status=a.get("status"))
            out.append(uc)
    return out


def sec_minimum(d: Data, limits: dict) -> str:
    ev = evaluate(d, limits)
    if not ev:
        return "## Minimum workable configuration\n\nNo device runs yet (host runs are reference only).\n"
    by_uc = defaultdict(list)
    for e in ev:
        by_uc[e["use_case"]].append(e)
    rows = []
    for uc in sorted(by_uc, key=lambda u: (not u.startswith("session X25519") and not u.endswith("Ed25519"), u)):
        es = sorted(by_uc[uc], key=lambda e: d.board_spec(e["run"]).get("tier", 0))
        passing = [e for e in es if e["ok"]]
        if passing:
            m = passing[0]
            b = d.board_spec(m["run"])
            smallest = f"**{m['run']}** ({b.get('core')}, {b.get('cpu_mhz')} MHz, {b.get('ram_kb')} KB RAM, " \
                       f"{b.get('flash_kb')} KB flash)"
            detail = f"{m['time_ms']:.1f} ms, {kib(m['ram_need'])} KiB RAM"
        else:
            smallest, detail = "_none of the tested boards_", ""
        failing = [f"{e['run']}: {e['why']}" for e in es if not e["ok"]]
        rows.append([uc, smallest, detail, "<br>".join(failing) or "–"])
    lim = ", ".join(f"{k} = {v}" for k, v in limits.items())
    return "## Minimum workable configuration\n\nFor each use case, the smallest tested board (by tier in " \
           "`boards.toml`) that completes it with 100 % correct results within the limits (" + lim + "). " \
           "RAM need = peak stack + heap + buffers; it must fit in the RAM budget share of usable RAM.\n\n" + \
        table(["Use case", "Smallest workable board", "On that board", "Boards that do not qualify"], rows,
              "llll") + "\n"


# ---------------------------------------------------------------------------

def write_csv(d: Data, path: Path) -> None:
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["run", "board", "kind", "alg", "op", "n", "ok", "mean_ns", "sd_ns", "min_ns", "max_ns",
                    "cycles", "stack", "heap", "tx_bytes", "rx_bytes"])
        for (k, alg, op), r in sorted(d.op.items()):
            w.writerow([k, d.runs[k].board, r["kind"], alg, op, r["n"], r["ok"], r["mean_ns"], r["sd_ns"],
                        r["min_ns"], r["max_ns"], r["cycles"], r["stack"], r["heap"], "", ""])
        for (k, suite, mode), s in sorted(d.session.items()):
            if s.get("status") == "skipped":
                continue
            w.writerow([k, d.runs[k].board, "session", suite, mode, s["n"], s["ok"], s["mean_ns"], s["sd_ns"],
                        s["min_ns"], s["max_ns"], s["cycles"], s["stack"], s["heap"], s["tx_bytes"], s["rx_bytes"]])
        for (k, alg), r in sorted(d.fw.items()):
            if r.get("status") == "skipped":
                continue
            w.writerow([k, d.runs[k].board, "fw", alg, "hash+verify", r["n"], r["ok"], r["total_mean_ns"],
                        "", "", "", "", r["stack"], r["heap"], "", ""])


def plots(d: Data, outdir: Path) -> list[Path]:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib not installed: skipping plots")
        return []
    outdir.mkdir(parents=True, exist_ok=True)
    made = []
    keys = d.keys(include_load=False)
    for kind, ops in (("kem", KEM_OPS), ("sig", SIG_OPS)):
        algs = d.algs(kind)
        fig, axes = plt.subplots(1, len(ops), figsize=(5 * len(ops), 4), sharey=True)
        for ax, op in zip(axes, ops):
            for i, k in enumerate(keys):
                ys = [d.op[(k, a, op)]["mean_ns"] / 1e6 if (k, a, op) in d.op else float("nan") for a in algs]
                xs = [j + i * 0.8 / len(keys) for j in range(len(algs))]
                ax.bar(xs, ys, width=0.8 / len(keys), label=k)
            ax.set_xticks([j + 0.4 - 0.4 / len(keys) for j in range(len(algs))], algs, rotation=30, ha="right")
            ax.set_yscale("log")
            ax.set_title(op)
        axes[0].set_ylabel("ms (log scale)")
        axes[-1].legend(fontsize=7)
        fig.tight_layout()
        p = outdir / f"time-{kind}.png"
        fig.savefig(p, dpi=150)
        plt.close(fig)
        made.append(p)
    return made


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--results", type=Path, default=Path("results"))
    ap.add_argument("--all-runs", action="store_true", help="do not reduce to the latest run per board")
    ap.add_argument("--boards", type=Path), ap.add_argument("--limits", type=Path), ap.add_argument("--links", type=Path)
    ap.add_argument("--plots", action="store_true", help="also write results/plots/*.png (matplotlib)")
    a = ap.parse_args(argv)

    runs = load_runs(a.results / "raw", latest_only=not a.all_runs)
    if not runs:
        raise SystemExit(f"no runs in {a.results / 'raw'}: capture one with tools/collect.py or `make bench`")
    sizes = {}
    for p in a.results.glob("sizes-*.json"):
        s = json.loads(p.read_text())
        sizes[s["env"]] = s
    energy = {}
    for p in a.results.glob("energy-*.json"):
        e = json.loads(p.read_text())
        energy[e["board"]] = e
    limits = config.limits(a.limits)
    links = config.links(a.links)
    d = Data(runs, config.boards(a.boards), sizes, energy)

    parts = [
        "# PQC on constrained IoT devices: results\n",
        "Generated by `tools/analyze.py` from " + ", ".join(f"`{r.path.name}`" for r in runs) + ".\n",
        sec_minimum(d, limits),
        sec_boards(d),
        "## Execution time\n",
        sec_timing(d, "kem"),
        sec_timing(d, "sig"),
        sec_cycles(d),
        sec_memory(d),
        sec_sessions(d),
        sec_fw(d),
        sec_ratios(d),
        sec_reliability(d),
        sec_energy(d),
        sec_comm(d, links),
    ]
    a.results.mkdir(parents=True, exist_ok=True)
    report = a.results / "report.md"
    report.write_text("\n".join(parts))
    write_csv(d, a.results / "summary.csv")
    made = plots(d, a.results / "plots") if a.plots else []
    print(f"wrote {report} and {a.results / 'summary.csv'}" + "".join(f", {p}" for p in made))
    return 0
