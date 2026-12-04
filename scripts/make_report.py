"""Results report with figures: results/processed/report/{REPORT.md,fig_*.png}.

  python3 scripts/make_report.py [--out results/processed/report]

Reads only processed outputs (never results/raw directly):
  host-pilot.csv, esp32-qemu-selftest.csv, esp32-qemu-net.csv, renode-reference.csv,
  unor3-simavr-classical.csv, renode-sweep.json, experiments/boundaries/unor3-pqc.json,
  campaign/<name>/evaluation.json (if evaluated), esp32-hw-selftest.csv (if a board ran).
Every figure and table names its environment. Simulated times are simulator time
(Renode: instructions at IPC=1; QEMU: emulated CCOUNT; simavr: AVR cycles), never
physical; host numbers are a different environment and are never put on a simulated axis.
Needs matplotlib (figures are skipped with a note when it is missing).
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROC = ROOT / "results" / "processed"

# Categorical palette (fixed order, validated reference instance), text inks, surface.
SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
INK, INK2, GRID, SURFACE = "#191919", "#666666", "#e6e6e6", "#ffffff"

OPS = [("ML-KEM-512", "keygen"), ("ML-KEM-512", "encaps"), ("ML-KEM-512", "decaps"),
       ("ML-DSA-44", "keygen"), ("ML-DSA-44", "sign"), ("ML-DSA-44", "verify"),
       ("ML-DSA-44+SHA-256", "fw_verify_valid"),
       ("ECDH-P256", "keygen"), ("ECDH-P256", "shared"), ("ECDSA-P256", "sign"), ("ECDSA-P256", "verify")]
# platform label -> (csv, board, profile prefix); fixed order = fixed colour
PLATFORMS = [
    ("ESP32 (QEMU, 240 MHz)", "esp32-qemu-selftest.csv", "esp32-qemu", "selftest"),
    ("Cortex-M4 64 MHz (Renode)", "renode-reference.csv", "renode-cm4-256k", "all-"),
    ("Cortex-M0+ 48 MHz (Renode)", "renode-reference.csv", "renode-cm0p-32k", ""),
    ("RV32IMAC 160 MHz (Renode)", "renode-reference.csv", "renode-rv32-400k", "all-"),
    ("ATmega328P 16 MHz (simavr)", "unor3-simavr-classical.csv", "unor3-simavr", "classical"),
]
ROLE_LABEL = {"kem": "ML-KEM-512", "verify": "FW verify\n(ML-DSA-44)", "sign": "ML-DSA-44\nsign",
              "classical": "P-256\n(ECDH+ECDSA)", "all": "all PQC +\nP-256"}


def rows(name: str) -> list[dict]:
    p = PROC / name
    return list(csv.DictReader(p.open())) if p.exists() else []


def latest_stage_a(name: str, board: str, prefix: str) -> dict:
    """(alg, op) -> row from the newest run of this board/profile (stage A, or D for fw verify)."""
    out = {}
    for r in rows(name):
        if r["board"] != board or not r["profile"].startswith(prefix) or r["scope"] != "run":
            continue
        if r["stage"] not in ("A", "D") or not r["median_us"]:
            continue
        k = (r["alg"], r["op"])
        if k not in out or r["run_id"] >= out[k]["run_id"]:
            out[k] = r
    return out


def fmt_ms(us) -> str:
    if us in (None, ""):
        return "—"
    v = float(us) / 1000
    return f"{v:,.3f}" if v < 1 else f"{v:,.1f}" if v < 100 else f"{v:,.0f}"


def style(ax, title, sub):
    ax.set_facecolor(SURFACE)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(colors=INK2, labelsize=9, length=0)
    ax.grid(axis="x", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.set_title(title, loc="left", color=INK, fontsize=12, fontweight="bold", pad=22)
    ax.text(0, 1.02, sub, transform=ax.transAxes, color=INK2, fontsize=9)


def fig_latency(plt, data, out: Path):
    ops = [o for o in OPS if any(o in d for d in data.values())]
    fig, ax = plt.subplots(figsize=(10, 7), dpi=150)
    n = len(PLATFORMS)
    for i, (label, *_rest) in enumerate(PLATFORMS):
        ys, xs = [], []
        for j, o in enumerate(ops):
            r = data[label].get(o)
            if r:
                ys.append(j + (i - (n - 1) / 2) * 0.15)
                xs.append(float(r["median_us"]) / 1000)
        ax.scatter(xs, ys, s=46, color=SERIES[i], edgecolor=SURFACE, linewidth=1.5, label=label, zorder=3)
    ax.set_xscale("log")
    ax.set_yticks(range(len(ops)))
    ax.set_yticklabels([f"{a} {o}".replace("ML-DSA-44+SHA-256 fw_verify_valid", "FW verify (valid image)")
                        for a, o in ops], color=INK)
    ax.invert_yaxis()
    ax.set_xlabel("median per operation, simulated ms (log scale)", color=INK2, fontsize=9)
    style(ax, "Operation latency by simulated platform",
          "SIMULATION ONLY: simulator time, not physical. Renode = instructions at IPC 1; profiles are fabricated.")
    ax.legend(frameon=False, fontsize=8.5, loc="upper center", bbox_to_anchor=(0.4, -0.08), ncol=3, labelcolor=INK)
    fig.tight_layout()
    fig.savefig(out, facecolor=SURFACE)
    plt.close(fig)


def fig_boundaries(plt, sweep, out: Path):
    profs = [("cm4-256k", "Cortex-M4"), ("cm0p-32k", "Cortex-M0+"), ("rv32-400k", "RV32IMAC")]
    roles = ["classical", "kem", "verify", "sign", "all"]
    b = {(x["profile"], x["role"]): x for x in sweep["boundaries"]}
    fig, ax = plt.subplots(figsize=(10, 5.5), dpi=150)
    h = 0.24
    for i, (p, lab) in enumerate(profs):
        for j, role in enumerate(roles):
            x = b.get((p, role))
            if not x or x["min_ok_kib"] is None:
                continue
            y = j + (i - 1) * (h + 0.03)
            ax.barh(y, x["min_ok_kib"], height=h, color=SERIES[i + 1], label=lab if j == 0 else None, zorder=2)
            ax.text(x["min_ok_kib"] + 0.8, y, f"{x['min_ok_kib']}", va="center", fontsize=8, color=INK)
    ax.axvline(2, color=INK2, linewidth=1, linestyle=(0, (3, 3)), zorder=1)
    ax.text(2.6, 0.5, "Uno R3 SRAM: 2 KiB", color=INK2, fontsize=8)
    ax.set_yticks(range(len(roles)))
    ax.set_yticklabels([ROLE_LABEL[r] for r in roles], color=INK)
    ax.invert_yaxis()
    ax.set_xlabel("smallest RAM that ran 1 warm-up + 3 iterations correctly, KiB", color=INK2, fontsize=9)
    style(ax, "Smallest passing RAM per role (pilot sweep)",
          "SIMULATION (Renode). Next size down failed with FAIL_MEMORY in every case; RV32 resolution is 4 KiB.")
    ax.legend(frameon=False, fontsize=9, loc="upper center", bbox_to_anchor=(0.4, -0.13), ncol=3, labelcolor=INK)
    fig.tight_layout()
    fig.savefig(out, facecolor=SURFACE)
    plt.close(fig)


def fig_ram_split(plt, sweep, uno, out: Path):
    roles = ["classical", "kem", "verify", "sign"]
    b = {(x["profile"], x["role"]): x for x in sweep["boundaries"]}
    fig, ax = plt.subplots(figsize=(10, 4.6), dpi=150)
    for j, role in enumerate(roles):
        x = b[("cm4-256k", role)]
        st, sk = x["static_ram_bytes_at_min_ok"] / 1024, x["peak_stack_bytes_at_min_ok"] / 1024
        ax.barh(j, st, height=0.5, color=SERIES[6], label="static (.data + .bss)" if j == 0 else None, zorder=2)
        ax.barh(j, sk, left=st + 0.15, height=0.5, color=SERIES[1], label="peak stack" if j == 0 else None,
                zorder=2)
        ax.text(st + sk + 0.6, j, f"{st + sk:.1f} KiB", va="center", fontsize=8, color=INK)
    ax.axvline(2, color=INK2, linewidth=1, linestyle=(0, (3, 3)))
    ax.text(2.4, 0.5, "Uno R3 SRAM: 2 KiB", color=INK2, fontsize=8)
    ax.set_yticks(range(len(roles)))
    ax.set_yticklabels([ROLE_LABEL[r] for r in roles], color=INK)
    ax.invert_yaxis()
    ax.set_xlabel("RAM used at the smallest passing size, KiB (Cortex-M4 profile)", color=INK2, fontsize=9)
    style(ax, "Where the RAM goes: stack dominates",
          "SIMULATION (Renode painted-stack probe). Uno PQC is not built: its deficit comes from adapter buffer sizes.")
    ax.legend(frameon=False, fontsize=9, loc="upper center", bbox_to_anchor=(0.4, -0.13), ncol=3, labelcolor=INK)
    fig.tight_layout()
    fig.savefig(out, facecolor=SURFACE)
    plt.close(fig)


def fig_campaign(plt, ev, out: Path):
    order = ["PASS", "FAIL_MEMORY", "FAIL_DEADLINE", "FAIL_CORRECTNESS", "FAIL_RELIABILITY", "UNSUPPORTED",
             "INSUFFICIENT_EVIDENCE", "NOT_MEASURED"]
    colors = {"PASS": "#008a17", "FAIL_MEMORY": "#ec4647", "FAIL_DEADLINE": "#f2a600", "UNSUPPORTED": "#666666"}
    boards = sorted({r["board"] for r in ev["results"]})
    counts = {b: {d: 0 for d in order} for b in boards}
    for r in ev["results"]:
        counts[r["board"]][r["decision"]] = counts[r["board"]].get(r["decision"], 0) + 1
    fig, ax = plt.subplots(figsize=(10, 0.6 * len(boards) + 1.8), dpi=150)
    used = []
    for i, bd in enumerate(boards):
        left = 0
        for d in order:
            n = counts[bd].get(d, 0)
            if not n:
                continue
            ax.barh(i, n - 0.08, left=left, height=0.55, color=colors.get(d, "#6a4ce2"),
                    label=d if d not in used else None, zorder=2)
            used.append(d)
            ax.text(left + (n - 0.08) / 2, i, str(n), ha="center", va="center", fontsize=8, color=SURFACE)
            left += n
    ax.set_yticks(range(len(boards)))
    ax.set_yticklabels(boards, color=INK)
    ax.invert_yaxis()
    ax.set_xlabel("configurations", color=INK2, fontsize=9)
    style(ax, "Frozen-plan campaign decisions per board",
          "SIMULATION: 3 simulator boots per configuration (not power cycles). No hardware minimum is implied.")
    ax.legend(frameon=False, fontsize=8, loc="upper center", bbox_to_anchor=(0.4, -0.25), ncol=4, labelcolor=INK)
    fig.tight_layout()
    fig.savefig(out, facecolor=SURFACE)
    plt.close(fig)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, default=PROC / "report")
    ap.add_argument("--campaign", default="sim-campaign-1")
    a = ap.parse_args(argv)
    a.out.mkdir(parents=True, exist_ok=True)

    data = {lab: latest_stage_a(f, b, p) for lab, f, b, p in PLATFORMS}
    host = latest_stage_a("host-pilot.csv", next((r["board"] for r in rows("host-pilot.csv")), ""), "")
    sweep = json.loads((PROC / "renode-sweep.json").read_text())
    uno = json.loads((ROOT / "experiments" / "boundaries" / "unor3-pqc.json").read_text())
    evp = next((x for x in (PROC / "campaign" / a.campaign / "evaluation.json", PROC / "campaign" / "evaluation.json")
                if x.exists()), PROC / "campaign" / a.campaign / "evaluation.json")
    ev = json.loads(evp.read_text()) if evp.exists() else None
    hw = rows("esp32-hw-selftest.csv")
    net = rows("esp32-qemu-net.csv")

    figs = []
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        plt.rcParams["font.family"] = "DejaVu Sans"
        fig_latency(plt, data, a.out / "fig_latency.png")
        fig_boundaries(plt, sweep, a.out / "fig_ram_boundaries.png")
        fig_ram_split(plt, sweep, uno, a.out / "fig_ram_split.png")
        figs = ["fig_latency.png", "fig_ram_boundaries.png", "fig_ram_split.png"]
        if ev:
            fig_campaign(plt, ev, a.out / "fig_campaign.png")
            figs.append("fig_campaign.png")
    except ImportError:
        print("matplotlib missing: figures skipped", file=sys.stderr)

    L = ["# PQC on constrained devices: results report", "",
         "Question: what is the smallest configuration that reliably runs ML-KEM-512 + ML-DSA-44, "
         "compared with a P-256 baseline?", "",
         "**Read this first.** Everything below except the host table and any `hardware` section is "
         "**simulation**: simulator time and simulated memory, on fabricated Renode profiles, Espressif "
         "QEMU and simavr. None of it is a physical timing, an energy figure, or a hardware minimum "
         "(PROJECT_RULES). Environments are never pooled into one number.", ""]

    L += ["## 1. Operation latency (median, ms)", ""]
    if "fig_latency.png" in figs:
        L += ["![latency](fig_latency.png)", ""]
    hdr = ["operation"] + [lab for lab, *_ in PLATFORMS]
    L += ["| " + " | ".join(hdr) + " |", "|" + "---|" * len(hdr)]
    for o in OPS:
        L.append("| " + f"{o[0]} {o[1]}" + " | " + " | ".join(fmt_ms(data[lab].get(o, {}).get("median_us"))
                                                              for lab, *_ in PLATFORMS) + " |")
    L += ["", "Columns are simulated environments; `—` = not run on that platform (the Uno never builds PQC; "
          "the 32 KiB Cortex-M0+ nominal image cannot hold ML-DSA). ", ""]
    if host:
        L += ["Host pilot (environment `host`, measured on the development machine, different units of "
              "reality from the columns above):", "",
              "| operation | median ms | p95 ms |", "|---|---|---|"]
        for o in OPS:
            if o in host:
                L.append(f"| {o[0]} {o[1]} | {fmt_ms(host[o]['median_us'])} | {fmt_ms(host[o]['p95_us'])} |")
        L.append("")

    L += ["## 2. Memory: smallest passing RAM per role (Renode pilot sweep)", ""]
    if "fig_ram_boundaries.png" in figs:
        L += ["![boundaries](fig_ram_boundaries.png)", "", "![ram split](fig_ram_split.png)", ""]
    L += ["| profile | role | passes at KiB | fails at KiB | resolution | static B | peak stack B |",
          "|---|---|---|---|---|---|---|"]
    for x in sweep["boundaries"]:
        L.append(f"| {x['profile']} | {x['role']} | {x['min_ok_kib']} | {x['max_fail_kib'] or '— (smallest testable size passed)'}"
                 f" | {x.get('resolution_kib', 1)} | {x['static_ram_bytes_at_min_ok']} | {x['peak_stack_bytes_at_min_ok']} |")
    L += ["", "## 3. Arduino Uno R3 (ATmega328P, 2 KiB SRAM)", "",
          f"P-256 baseline runs in simavr; PQC is **{uno['classification']}** (never attempted, per the rules). "
          "Lower-bound deficits from the adapter's buffer sizes:", "",
          "| role | needs ≥ B | deficit ≥ B |", "|---|---|---|"]
    for k, v in uno["roles"].items():
        need = v.get("min_buffer_bytes")
        L.append(f"| {k} | {need} | {v.get("deficit_bytes_lower_bound")} |")
    L.append("")

    if net:
        ok = [r for r in net if r["scope"] == "run" and r["stage"] in ("C", "E")]
        L += ["## 4. Networked ESP32 (QEMU, emulated Ethernet, in-process gateway)", "",
              "| stage | op | attempts | failures | failure upper95 | median ms | p95 ms |", "|---|---|---|---|---|---|---|"]
        seen = set()
        for r in sorted(ok, key=lambda r: r["run_id"], reverse=True):
            k = (r["stage"], r["alg"], r["op"])
            if k in seen:
                continue
            seen.add(k)
            L.append(f"| {r['stage']} | {r['alg']} {r['op']} | {r['attempts']} | {r['failures']} | "
                     f"{float(r['failure_upper95']):.4f} | {fmt_ms(r['median_us'])} | {fmt_ms(r['p95_us'])} |")
        L.append("")

    if ev:
        L += ["## 5. Frozen-plan simulation campaign", "",
              f"Plan `{ev.get('plan')}` (sha256 `{ev.get('plan_sha256', '')[:16]}…`), frozen "
              f"{json.loads((ROOT / 'experiments/simulation/campaign-frozen.json').read_text())['frozen_utc']}. Only runs created after the freeze with the pinned ELF count.", ""]
        if "fig_campaign.png" in figs:
            L += ["![campaign](fig_campaign.png)", ""]
        L += ["| configuration | decision | failing budget |", "|---|---|---|"]
        for r in ev["results"]:
            fb = "; ".join(f"{x['budget']} ({x.get('detail', '')})" for x in r.get("failing_budgets", []))[:140]
            L.append(f"| {r['id']} | {r['decision']} | {fb} |")
        if ev.get("minima"):
            L += ["", "Smallest passing configuration per board and role (simulation, frozen plan):", "",
                  "| board | role | smallest PASS | adjacent failure |", "|---|---|---|---|"]
            for m in ev["minima"]:
                sp, af = m.get("smallest_pass") or {}, m.get("adjacent_failure") or {}
                L.append(f"| {m['board']} | {m['role']} | {sp.get('id', '—')} | "
                         f"{af.get('id', '—')} {af.get('decision', '')} |")
        L.append("")
    else:
        L += ["## 5. Frozen-plan simulation campaign", "", "Not evaluated yet.", ""]

    L += ["## 6. Hardware", ""]
    if hw:
        L += ["Environment `hardware`: a physical ESP32 ran the self-test image (one boot per run; resets "
              "are not power cycles).", "", "| op | attempts | failures | median ms | p95 ms |", "|---|---|---|---|---|"]
        for r in hw:
            if r["scope"] == "run" and r["median_us"]:
                L.append(f"| {r['stage']} {r['alg']} {r['op']} | {r['attempts']} | {r['failures']} | "
                         f"{fmt_ms(r['median_us'])} | {fmt_ms(r['p95_us'])} |")
    else:
        L.append("No hardware run recorded yet. Physical gates (ESP32 Wi-Fi session, Uno run, measured energy, "
                 "three-power-cycle campaign) remain open.")
    suites = sorted((ROOT / "benchmarks" / "simulation" / "results").glob("*/REPORT.md"))
    if suites:
        sd = suites[-1].parent
        comp = list(csv.DictReader((sd / "comparison.csv").open()))
        L += ["", "## 7. Complete simulated benchmark suite", "",
              f"Latest complete suite: `benchmarks/simulation/results/{sd.name}/` (every UART line, event and "
              "iteration of every simulated device; full tables in its REPORT.md and the dashboard's Benchmarks tab). "
              "ESP32 here uses QEMU `-icount` (instruction-count time), unlike the wall-clock ESP32 column in "
              "section 1.", "", "| device | metric | PQC | P-256 | PQC ÷ P-256 |", "|---|---|---|---|---|"]
        for c in comp:
            if c["pqc_median_ms"] or c["classical_median_ms"]:
                unit = " B" if "bytes" in c["metric"] else " ms"
                f = lambda v: f"{float(v):,.3f}{unit}" if v else "—"  # noqa: E731
                L.append(f"| {c['label']} | {c['metric']} | {f(c['pqc_median_ms'])} | {f(c['classical_median_ms'])} | "
                         f"{(c['pqc_over_classical'] + '×') if c['pqc_over_classical'] else c['note']} |")
    L += ["", "## Limitations", "",
          "- Renode profiles are fabricated (core + MHz + RAM), timing assumes IPC = 1; QEMU does not model "
          "cache/flash wait states; simavr is cycle-accurate for the core only.",
          "- Energy: no numbers. `experiments/energy/datasheet_currents.json` has no cited currents yet, and "
          "`energy_uj` is reserved for measured traces.",
          "- ESP32 QEMU roles are judged on their crypto operations only. QEMU follows host wall time, so the "
          "Stage B 1 Hz sensor gate is host-load sensitive: campaign boot 2 of 3 missed one sensor deadline "
          "(worst response 15.6 ms); see that run's manifest `stage_b_sensor`.",
          "- Simulator boots are separate processes, not power cycles; the campaign cannot establish a hardware "
          "minimum.", ""]
    (a.out / "REPORT.md").write_text("\n".join(L))
    print(f"wrote {a.out / 'REPORT.md'} with {len(figs)} figures")
    return 0


if __name__ == "__main__":
    sys.exit(main())
