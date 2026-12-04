"""Energy ESTIMATES for simulated runs (Phase 7, simulation side only).

  python3 scripts/estimate_energy.py RUN_DIR [RUN_DIR ...]
        [--params experiments/energy/datasheet_currents.json]
        [--output results/processed/energy-estimates.csv]

BENCHMARK_METHODOLOGY: "Simulated boards never get a real energy trace, only an
explicitly labelled estimate from active/idle cycle counts x datasheet current;
never blend this with a measured hardware number in the same column." So:

  energy_estimated_uj = V x I_active x (cycles_median / f_cpu) x 1e6

per operation, from the run's summary.json. The output has NO `energy_uj` column
(that name is reserved for measured traces) and every row says `basis=estimated`.

Parameters come only from experiments/energy/datasheet_currents.json, keyed by the
run's board. Each entry needs voltage_v, active_current_a, f_cpu_hz and a non-empty
`source` (datasheet, table/figure, conditions). An entry with any of those missing
yields an empty estimate and the reason, never a default. Fabricated Renode
profiles have no datasheet: give them parameters only by deliberately mapping them
to a real part, and say so in `source`.

What this estimate ignores (and so why it is not a measurement): idle/sleep
current between operations, peripheral and radio current, memory wait states and
the simulator's cycle model itself (Renode counts instructions at IPC=1; QEMU's
CCOUNT is not cycle-accurate; simavr is AVR-cycle-accurate but has no power model).
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PARAMS = ROOT / "experiments" / "energy" / "datasheet_currents.json"
OUT = ROOT / "results" / "processed" / "energy-estimates.csv"
REQUIRED = ("voltage_v", "active_current_a", "f_cpu_hz", "source")
COLUMNS = ["environment", "board", "run_id", "stage", "alg", "op", "successes", "cycles_median", "f_cpu_hz",
           "voltage_v", "active_current_a", "energy_estimated_uj", "basis", "cycle_model", "params_source",
           "not_estimated_reason"]


def missing(entry: dict | None) -> list[str]:
    if not entry:
        return list(REQUIRED)
    return [k for k in REQUIRED if entry.get(k) in (None, "", 0)]


def estimate(cycles: float | None, entry: dict) -> float | None:
    if cycles is None or missing(entry):
        return None
    return entry["voltage_v"] * entry["active_current_a"] * (cycles / entry["f_cpu_hz"]) * 1e6


def rows_for_run(run: Path, params: dict) -> list[dict]:
    m = json.loads((run / "manifest.json").read_text())
    s = json.loads((run / "summary.json").read_text())
    if m.get("environment") != "simulation":
        raise SystemExit(f"{run.name}: environment={m.get('environment')}; estimates are for simulated runs only "
                         "(hardware energy comes from a measured trace, never from this script)")
    board = m["board"]
    entry = params.get(board)
    gaps = missing(entry)
    cycle_model = (m.get("simulation_caveat") or "")[:160]
    out = []
    for op in s["operations"]:
        if op.get("cycles") is None:
            reason = "no cycle count in this run"
        elif gaps:
            reason = f"no cited datasheet parameters for board {board!r} (missing: {', '.join(gaps)})"
        else:
            reason = ""
        e = None if reason else estimate(op["cycles"], entry)
        out.append({
            "environment": "simulation", "board": board, "run_id": m["run_id"], "stage": op["stage"],
            "alg": op["alg"], "op": op["op"], "successes": op["successes"], "cycles_median": op.get("cycles"),
            "f_cpu_hz": (entry or {}).get("f_cpu_hz"), "voltage_v": (entry or {}).get("voltage_v"),
            "active_current_a": (entry or {}).get("active_current_a"),
            "energy_estimated_uj": None if e is None else round(e, 3),
            "basis": "estimated: V x I_active x cycles / f (datasheet), NOT measured",
            "cycle_model": cycle_model, "params_source": (entry or {}).get("source"),
            "not_estimated_reason": reason,
        })
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("runs", nargs="+", type=Path)
    ap.add_argument("--params", type=Path, default=PARAMS)
    ap.add_argument("--output", type=Path, default=OUT)
    a = ap.parse_args(argv)
    params = {k: v for k, v in json.loads(a.params.read_text()).items() if not k.startswith("_")}
    rows = [r for run in a.runs for r in rows_for_run(run, params)]
    a.output.parent.mkdir(parents=True, exist_ok=True)
    with open(a.output, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        for r in rows:
            w.writerow({k: "" if r[k] is None else r[k] for k in COLUMNS})
    done = sum(r["energy_estimated_uj"] is not None for r in rows)
    print(f"wrote {a.output}: {done}/{len(rows)} operations estimated (simulation, estimated, not measured)")
    for reason in sorted({r["not_estimated_reason"] for r in rows if r["not_estimated_reason"]}):
        print("  not estimated:", reason)
    return 0


if __name__ == "__main__":
    sys.exit(main())
