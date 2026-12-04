"""Evaluate a frozen campaign plan against its captured runs (BENCHMARK_METHODOLOGY).

  python3 scripts/evaluate_campaign.py [--plan experiments/simulation/campaign-frozen.json]
        [--out results/processed/campaign/<plan name>/]

Per configuration, exactly one of
  PASS | FAIL_MEMORY | FAIL_DEADLINE | FAIL_CORRECTNESS | FAIL_RELIABILITY |
  UNSUPPORTED | NOT_MEASURED | INSUFFICIENT_EVIDENCE
with every failing budget named and quantified (not a bare "fail").

Eligible evidence: runs in results/raw/ with the configuration's board and run
profile, created after the plan's `frozen_utc`, whose ELF SHA-256 is the one the
plan pins (excluded runs are listed with the reason). PASS needs, on pooled
measured records from `boots_required` complete boots: full iteration coverage,
zero failed operations, the one-sided 95 % failure bound within the plan, every
p95 within its deadline budget, and a measured memory peak within the memory
budget. A missing counter or budget means "cannot award a pass".

Writes evaluation.json and report.md. The report states, per role, the smallest
tested PASS configuration and its adjacent failure, and carries the limitations.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analyse_results as A  # noqa: E402
import campaign_method  # noqa: E402
import run_storage  # noqa: E402

ROOT = run_storage.ROOT
ORDER = ["FAIL_MEMORY", "FAIL_CORRECTNESS", "FAIL_RELIABILITY", "FAIL_DEADLINE"]


def load_runs(raw: Path) -> list[tuple[Path, dict]]:
    out = []
    for m in sorted(raw.glob("*/manifest.json")):
        try:
            out.append((m.parent, json.loads(m.read_text())))
        except json.JSONDecodeError:
            continue
    return out


def elf_of(m: dict) -> str | None:
    return (m.get("firmware") or {}).get("elf_sha256")


def select(c: dict, runs, frozen_utc: str, environment: str = "simulation"):
    eligible, excluded = [], []
    for path, m in runs:
        if m.get("environment") != environment or m.get("board") != c["board"] or m.get("profile") != c.get("run_profile"):
            continue
        if m.get("created_utc", "") <= frozen_utc:  # 1 s resolution: the freeze second itself is ambiguous
            excluded.append({"run": path.name, "reason": "created before (or in the same second as) the plan "
                                                         "was frozen: pilot data"})
        elif m.get("outcome") == "simulator_hang":
            excluded.append({"run": path.name, "reason": "simulator hung before the firmware printed anything: "
                                                         "host-side failure, not a device outcome"})
        elif environment == "hardware" and m.get("power_cycle") is not True:
            excluded.append({"run": path.name, "reason": "not preceded by an operator power cycle (a reset over "
                                                         "the serial port is not an independent boot)"})
        elif c.get("linked") and elf_of(m) != c["elf_sha256"]:
            excluded.append({"run": path.name, "reason": f"ELF {str(elf_of(m))[:12]} != plan {c['elf_sha256'][:12]}"})
        else:
            eligible.append((path, m))
    return eligible, excluded


def role_ops(plan: dict, role: str) -> list[str]:
    """The frozen op list; the combined `all` image runs every role, so it is their union (derived, not edited)."""
    if role in plan["role_ops"]:
        return plan["role_ops"][role]
    if role == "all":
        return [o for ops in plan["role_ops"].values() for o in ops]
    raise SystemExit(f"role {role!r} has no operation list in the frozen plan")


def evaluate(c: dict, plan: dict, runs, frozen_utc: str, uno_boundary: dict | None) -> dict:
    res = {"id": c["id"], "board": c["board"], "role": c["role"], "kind": c["kind"],
           "ram_kib": c.get("ram_kib"), "memory_budget": c.get("memory_budget"), "failing_budgets": [],
           "runs": [], "excluded_runs": []}
    if c.get("fixed_classification"):
        res["decision"] = c["fixed_classification"]
        if uno_boundary:
            r = uno_boundary["roles"][{"kem": "kem_device", "verify": "firmware_verification",
                                       "sign": "device_signing"}[c["role"]]]
            res["failing_budgets"].append({
                "budget": "ram_bytes <= 2048", "kind": "FAIL_MEMORY (argument, not attempted)",
                "detail": f"{r['algorithm']} {r['binding_op']}: adapter buffers alone need >= {r['min_buffer_bytes']} B, "
                          f"deficit >= {r['deficit_bytes_lower_bound']} B before any stack or working memory"})
        res["evidence"] = c.get("evidence")
        return res
    env = plan.get("environment", "simulation")
    eligible, excluded = select(c, runs, frozen_utc, env)
    res["excluded_runs"] = excluded
    res["runs"] = [p.name for p, _ in eligible]
    if not eligible:
        res["decision"] = "NOT_MEASURED"
        return res
    fails = defaultdict(list)
    mem_budget = c["memory_budget"]

    # Memory failures are deterministic for a pinned image: one attempt decides.
    for p, m in eligible:
        oc = m.get("outcome")
        if oc in ("FAIL_MEMORY_link", "FAIL_MEMORY_runtime"):
            detail = ("does not link: " + "; ".join(m["firmware"].get("link_errors", []))[:300]
                      if oc == "FAIL_MEMORY_link" else
                      (m.get("error") or {}).get("detail", "stack reached the guard band"))
            fails["FAIL_MEMORY"].append({"budget": f"ram_bytes <= {mem_budget.get('ram_bytes')}",
                                         "detail": detail, "run": p.name})
    if fails["FAIL_MEMORY"]:
        res["decision"] = "FAIL_MEMORY"
        res["failing_budgets"] = fails["FAIL_MEMORY"][:1]
        return res

    reps = plan["repetitions"]
    complete = [(p, m) for p, m in eligible if m.get("status") in ("complete", "complete_with_failures")]
    broken = [(p, m) for p, m in eligible if (p, m) not in complete]
    if broken:
        fails["FAIL_RELIABILITY"].append({
            "budget": "every boot completes",
            "detail": f"{len(broken)} of {len(eligible)} boots ended {sorted({m.get('status') for _, m in broken})}",
        })
    if len(complete) < reps["boots_required"]:
        res["decision"] = "INSUFFICIENT_EVIDENCE" if not broken else "FAIL_RELIABILITY"
        res["failing_budgets"] = fails["FAIL_RELIABILITY"] or [
            {"budget": f"boots >= {reps['boots_required']}", "detail": f"{len(complete)} complete boots"}]
        return res

    records = []
    for p, _ in complete:
        _, recs = run_storage.load_run(p)
        records += recs
    ops = role_ops(plan, c["role"])
    summary = {f"{o['alg']}/{o['op']}": o for o in A.summarize(records)}
    res["operations"] = {}
    peak_stack = 0
    need = reps["iterations"] * len(complete)
    for key in ops:
        o = summary.get(key)
        if not o:
            fails["INSUFFICIENT"].append({"budget": f"{key} measured", "detail": "no records"})
            continue
        p95_ms = None if o["p95_ns"] is None else o["p95_ns"] / 1e6
        res["operations"][key] = {"attempts": o["attempts"], "failures": o["failures"],
                                  "failure_upper95": o["failure_upper95"], "median_ms_sim": o["median_ns"] and o["median_ns"] / 1e6,
                                  "p95_ms_sim": p95_ms, "cycles_median": o["cycles"], "stack_hwm_bytes": o["stack_hwm_bytes"]}
        if o["attempts"] < need:
            fails["INSUFFICIENT"].append({"budget": f"{key} attempts >= {need}", "detail": f"{o['attempts']}"})
        if o["failures"]:
            fails["FAIL_CORRECTNESS"].append({"budget": f"{key} failures == 0",
                                              "detail": f"{o['failures']} of {o['attempts']} failed"})
        if o["failure_upper95"] is not None and o["failure_upper95"] > plan["reliability"]["max_failure_upper95"]:
            fails["FAIL_RELIABILITY"].append({
                "budget": f"{key} failure_upper95 <= {plan['reliability']['max_failure_upper95']}",
                "detail": f"{o['failure_upper95']:.4f} ({o['failures']}/{o['attempts']})"})
        budget = plan["deadline_budgets_ms"].get(key)
        if budget is None or p95_ms is None:
            fails["INSUFFICIENT"].append({"budget": f"{key} deadline", "detail": "no budget or no timed success"})
        elif p95_ms > budget:
            fails["FAIL_DEADLINE"].append({"budget": f"{key} p95 <= {budget} ms "
                                                     f"({'physical' if env == 'hardware' else 'simulated'})",
                                           "detail": f"p95 {p95_ms:.1f} ms, over by {p95_ms - budget:.1f} ms"})
        stacks = [r["stack_hwm_bytes"] for r in records
                  if f"{r['alg']}/{r['op']}" == key and r["iter"] >= 0 and r.get("stack_hwm_bytes") is not None]
        if not stacks:
            fails["INSUFFICIENT"].append({"budget": "memory", "detail": f"{key}: no stack measurement"})
        else:
            peak_stack = max(peak_stack, max(stacks))

    m0 = complete[0][1]
    mem = {"peak_stack_bytes": peak_stack}
    if "ram_bytes" in mem_budget:
        static = (m0.get("memory") or {}).get("static_ram_bytes")
        if static is None:
            static = ((m0.get("firmware") or {}).get("sections") or {}).get("static_ram_bytes")
        if static is None:
            fails["INSUFFICIENT"].append({"budget": "memory", "detail": "no static RAM figure"})
        else:
            mem.update(static_ram_bytes=static, peak_ram_bytes=static + peak_stack)
            if static + peak_stack > mem_budget["ram_bytes"]:
                fails["FAIL_MEMORY"].append({"budget": f"ram_bytes <= {mem_budget['ram_bytes']}",
                                             "detail": f"peak {static + peak_stack} B"})
    if "stack_bytes" in mem_budget and peak_stack > mem_budget["stack_bytes"]:
        fails["FAIL_MEMORY"].append({"budget": f"stack_bytes <= {mem_budget['stack_bytes']}",
                                     "detail": f"peak stack {peak_stack} B"})
    res["memory"] = mem

    for k in ORDER:
        if fails[k]:
            res["decision"] = k
            res["failing_budgets"] = [x for kk in ORDER for x in fails[kk]]
            return res
    if fails["INSUFFICIENT"]:
        res["decision"] = "INSUFFICIENT_EVIDENCE"
        res["failing_budgets"] = fails["INSUFFICIENT"]
        return res
    res["decision"] = "PASS"
    return res


def minima(results: list[dict]) -> list[dict]:
    """Per role and Renode profile: smallest tested PASS RAM and the adjacent (largest smaller) failure."""
    out = []
    by = defaultdict(list)
    for r in results:
        if r["board"].startswith("renode-") and r["ram_kib"]:
            by[(r["role"], r["board"])].append(r)
        elif r.get("environment") == "hardware" and r["ram_kib"]:
            by[(r["role"], "hardware boards")].append(r)  # physical boards: compare across boards by SRAM
    for (role, board), rs in sorted(by.items()):
        passes = sorted((r for r in rs if r["decision"] == "PASS"), key=lambda r: r["ram_kib"])
        best = passes[0] if passes else None
        below = sorted((r for r in rs if r["decision"] != "PASS" and (not best or r["ram_kib"] < best["ram_kib"])),
                       key=lambda r: -r["ram_kib"])
        adj = below[0] if below else None
        out.append({"role": role, "board": board,
                    "smallest_pass": best and {"id": best["id"], "ram_kib": best["ram_kib"],
                                               "peak_ram_bytes": best.get("memory", {}).get("peak_ram_bytes")},
                    "adjacent_failure": adj and {"id": adj["id"], "ram_kib": adj["ram_kib"],
                                                 "decision": adj["decision"],
                                                 "failing_budget": (adj["failing_budgets"] or [{}])[0]}})
    return out


def report_hardware(plan_f: dict, results: list[dict], mins: list[dict]) -> str:
    plan = plan_f["plan"]
    L = [f"# Hardware campaign report: {plan['name']}", "",
         f"Plan `{plan_f['plan_sha256'][:16]}…` frozen {plan_f['frozen_utc']}. Environment: **hardware** (real "
         "ESP32-D0WD-V3 and Arduino Uno R3). Only boots preceded by an operator power cycle (USB unplug/replug, "
         "checked by the port disappearing) and captured after the freeze with the pinned ELF count.", "",
         "## Smallest tested PASS per role (physical boards, by SRAM)", "",
         "| role | smallest PASS | SRAM | adjacent failure | its failing budget |", "|---|---|---|---|---|"]
    for m in mins:
        sp, af = m["smallest_pass"], m["adjacent_failure"]
        fb = (af or {}).get("failing_budget") or {}
        L.append(f"| {m['role']} | {sp and sp['id'] or 'none'} | {sp and str(sp['ram_kib']) + ' KiB' or ''} | "
                 f"{af and af['id'] + ' ' + af['decision'] or 'none tested'} | "
                 f"{fb.get('budget', '')}: {fb.get('detail', '')[:90]} |")
    L += ["", "## Every configuration", "", "| configuration | decision | failing budget(s) | boots | excluded |",
          "|---|---|---|---|---|"]
    for r in results:
        fb = "; ".join(f"{b['budget']} ({b.get('detail', '')[:70]})" for b in r["failing_budgets"][:2])
        L.append(f"| {r['id']} | **{r['decision']}** | {fb} | {len(r['runs'])} | {len(r['excluded_runs'])} |")
    L += ["", "## Deployment budgets (policy, frozen with the plan)", "", plan["budget_basis"], "",
          "| operation | p95 budget (ms, physical) |", "|---|---|"]
    L += [f"| {k} | {v} |" for k, v in plan["deadline_budgets_ms"].items()]
    L += ["", "## Limitations (PROJECT_RULES, still in force)", "",
          "- One unit of each board: unit-to-unit variation is not covered; units are never pooled.",
          "- Times come from each chip's own timer (ESP32 esp_timer/CCOUNT; Uno Timer1 x 62.5 ns at nominal 16 MHz, "
          "resonator tolerance not calibrated).",
          "- Each power-cycled boot is followed by the board's auto-reset when the serial port opens.",
          "- Uno PQC rows are UNSUPPORTED (never attempted): the deficit is a lower bound from adapter buffer sizes "
          "(rule 8).",
          "- Classical rows use micro-ecc with a fixed fixture RNG on the Uno and on the ESP32 the shared adapter; "
          "library, RNG and encoding differ, so classical comparisons across boards are not apples-to-apples.",
          "- No energy figure appears here unless a measured trace was joined by scripts/integrate_energy.py.",
          "- Two board types are a coarse SRAM ladder (2 KiB vs 520 KiB): the PQC minimum lies between them and is "
          "bracketed more finely only by the simulated Renode sweep, which is never a hardware result."]
    return "\n".join(L) + "\n"


def report(plan_f: dict, results: list[dict], mins: list[dict]) -> str:
    plan = plan_f["plan"]
    if plan.get("environment") == "hardware":
        return report_hardware(plan_f, results, mins)
    L = [f"# Simulation campaign report: {plan['name']}", "",
         f"Plan `{plan_f['plan_sha256'][:16]}…` frozen {plan_f['frozen_utc']}. Environment: **simulation only** "
         "(fabricated Renode profiles, ESP32 in Espressif QEMU, Uno in simavr). Boots are separate simulator "
         "processes, not power cycles.", "",
         "> **No row in this report is a hardware minimum.** PROJECT_RULES #4 reserves that claim for a frozen "
         "physical campaign with three power cycles per board, which has not been run. Simulated times are "
         "instruction/cycle-model times, never physical timings.", "",
         "## Smallest tested PASS per role (simulated, per Renode profile)", "",
         "| role | profile | smallest PASS | peak RAM | adjacent failure | its failing budget |",
         "|---|---|---|---|---|---|"]
    for m in mins:
        sp, af = m["smallest_pass"], m["adjacent_failure"]
        fb = (af or {}).get("failing_budget") or {}
        L.append(f"| {m['role']} | {m['board']} | {sp and str(sp['ram_kib']) + ' KiB' or 'none'} | "
                 f"{sp and sp['peak_ram_bytes'] or ''} | "
                 f"{af and str(af['ram_kib']) + ' KiB ' + af['decision'] or 'none tested'} | "
                 f"{fb.get('budget', '')}: {fb.get('detail', '')[:90]} |")
    L += ["", "## Every configuration", "", "| configuration | kind | decision | failing budget(s) | boots |",
          "|---|---|---|---|---|"]
    for r in results:
        fb = "; ".join(f"{b['budget']} ({b.get('detail', '')[:70]})" for b in r["failing_budgets"][:2])
        L.append(f"| {r['id']} | {r['kind']} | **{r['decision']}** | {fb} | {len(r['runs'])} |")
    L += ["", "## Deployment budgets (policy, frozen with the plan)", "", plan["budget_basis"], "",
          "| operation | p95 budget (ms, simulated) |", "|---|---|"]
    L += [f"| {k} | {v} |" for k, v in plan["deadline_budgets_ms"].items()]
    L += ["", "## Limitations (PROJECT_RULES, still in force)", "",
          "- Simulation only: Renode counts instructions at IPC=1, QEMU timing follows host wall time, simavr models "
          "AVR cycles but not power. None of it is physical timing or energy (rule 9).",
          "- Renode platforms are fabricated: a CPU core and memory sizes, no real board's peripherals, wait states, "
          "memory banks or RTOS. A simulated RAM boundary is not a silicon boundary (SIMULATION_GUIDE).",
          "- Boundaries are at 1 KiB resolution and were located with short pilot runs; the frozen campaign then "
          "re-ran the configurations either side with full repetition counts.",
          "- The RNG in every simulator is a model, not an entropy source.",
          "- Uno PQC rows are UNSUPPORTED (never attempted): the deficit is a lower bound from adapter buffer sizes, "
          "not a measured FAIL_MEMORY (rule 8).",
          "- No energy figure here is measured; simulated energy can only be an estimate from "
          "scripts/estimate_energy.py with cited datasheet currents.",
          "- The ESP32 rows evaluate the stack inside a 64 KiB task; total chip RAM use is not measured in QEMU.",
          "- Physical gates (Phase 4 Wi-Fi on a real ESP32, Phase 5 on a real Uno, Phase 7 measured energy, Phase 8 "
          "three power cycles) remain open."]
    return "\n".join(L) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--plan", type=Path, default=ROOT / "experiments" / "simulation" / "campaign-frozen.json")
    ap.add_argument("--raw-root", type=Path, default=run_storage.RAW)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args(argv)
    plan_f = campaign_method.load_verified(a.plan)
    plan = plan_f["plan"]
    out = a.out or ROOT / "results" / "processed" / "campaign" / plan["name"]
    runs = load_runs(a.raw_root)
    ub = ROOT / "experiments" / "boundaries" / "unor3-pqc.json"
    uno = json.loads(ub.read_text()) if ub.exists() else None
    results = [evaluate(c, plan, runs, plan_f["frozen_utc"], uno) for c in plan["configurations"]]
    for r in results:
        r["environment"] = plan.get("environment", "simulation")
    mins = minima(results)
    out.mkdir(parents=True, exist_ok=True)
    (out / "evaluation.json").write_text(json.dumps({
        "plan": str(a.plan), "plan_sha256": plan_f["plan_sha256"], "environment": plan.get("environment", "simulation"),
        "results": results, "minima": mins}, indent=2) + "\n")
    (out / "report.md").write_text(report(plan_f, results, mins))
    counts = defaultdict(int)
    for r in results:
        counts[r["decision"]] += 1
    print(f"wrote {out}/evaluation.json and report.md: {dict(counts)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
