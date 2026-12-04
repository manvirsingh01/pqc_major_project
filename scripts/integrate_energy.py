"""Join a MEASURED current trace with a hardware run's records (Phase 7, BENCHMARK_METHODOLOGY).

  python3 scripts/integrate_energy.py results/raw/hw_esp32_selftest_<ts>_<id> \\
          --trace trace.csv --energy-manifest energy_manifest.json [--output CSV]

Inputs, produced by the instrument, not by this repository:
  trace.csv            time_s,voltage_v,current_a,marker   (one continuous trace per boot;
                       marker = the firmware's PQC_POWER_MARKER_GPIO level, 0/1)
  energy_manifest.json run_id, instrument, boundary, calibration, sample_rate_hz, dropped_samples

Each probed record (cycles not null) in records.jsonl is one marker pulse, in emission order.
Pulses are matched to records in acquisition order and integrated with the trapezoidal rule
from the first to the last high sample:  E = sum 1/2 (V_j I_j + V_j+1 I_j+1)(t_j+1 - t_j).

The trace is REJECTED, never averaged through, when: the run is not environment=hardware,
the run_id differs, dropped_samples != 0, the trace does not start and end marker-low, the
pulse count differs from the probed-record count, a pulse contains a sample gap
(> GAP_FACTOR x the nominal sample period), or a pulse width is incompatible with the
record's t_ns. Output: results/processed/energy/<run_id>-measured.csv with energy_uj
(gross; incremental energy needs a matched idle trace and is not computed here).
The raw run folder and the trace are never modified.
"""
from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_storage  # noqa: E402

ROOT = run_storage.ROOT
GAP_FACTOR = 3.0
WIDTH_REL_TOL = 0.25   # pulse width vs t_ns (the marker edges sit just outside the timestamps)
WIDTH_ABS_TOL_S = 0.002


class TraceRejected(Exception):
    pass


def load_trace(path: Path) -> list[tuple[float, float, float, int]]:
    rows = []
    with path.open(newline="") as f:
        r = csv.DictReader(f)
        need = {"time_s", "voltage_v", "current_a", "marker"}
        if not need <= set(r.fieldnames or []):
            raise TraceRejected(f"trace.csv needs columns {sorted(need)}, has {r.fieldnames}")
        for row in r:
            rows.append((float(row["time_s"]), float(row["voltage_v"]), float(row["current_a"]),
                         1 if float(row["marker"]) >= 0.5 else 0))
    if len(rows) < 2:
        raise TraceRejected("trace has fewer than two samples")
    if any(b[0] <= a[0] for a, b in zip(rows, rows[1:])):
        raise TraceRejected("trace time is not strictly increasing")
    return rows


def pulses(trace, period_s: float) -> list[tuple[int, int]]:
    """(first_high_index, last_high_index) per pulse, rejecting gaps inside a pulse."""
    if trace[0][3] or trace[-1][3]:
        raise TraceRejected("trace must start and end with the marker low")
    out, start = [], None
    for i, s in enumerate(trace):
        if s[3] and start is None:
            start = i
        elif not s[3] and start is not None:
            out.append((start, i - 1))
            start = None
    for a, b in out:
        for j in range(a, b):
            if trace[j + 1][0] - trace[j][0] > GAP_FACTOR * period_s:
                raise TraceRejected(f"sample gap inside pulse at t={trace[j][0]:.6f}s")
    return out


def integrate(trace, a: int, b: int) -> float:
    e = 0.0
    for j in range(a, b):
        t0, v0, i0, _ = trace[j]
        t1, v1, i1, _ = trace[j + 1]
        e += 0.5 * (v0 * i0 + v1 * i1) * (t1 - t0)
    return e


def join(run_dir: Path, trace_path: Path, manifest_path: Path) -> tuple[list[dict], dict]:
    run_m = json.loads((run_dir / "manifest.json").read_text())
    em = json.loads(manifest_path.read_text())
    if run_m.get("environment") != "hardware":
        raise TraceRejected("measured energy is only joined to environment=hardware runs")
    if em.get("run_id") != run_m.get("run_id"):
        raise TraceRejected(f"energy_manifest run_id {em.get('run_id')!r} != run {run_m.get('run_id')!r}")
    for k in ("instrument", "boundary", "calibration", "sample_rate_hz", "dropped_samples"):
        if em.get(k) in (None, ""):
            raise TraceRejected(f"energy_manifest.json is missing {k}")
    if em["dropped_samples"] != 0:
        raise TraceRejected(f"dropped_samples = {em['dropped_samples']}")
    period = 1.0 / float(em["sample_rate_hz"])
    records = [json.loads(l) for l in (run_dir / "records.jsonl").read_text().splitlines() if l.strip()]
    probed = [r for r in records if r.get("cycles") is not None]
    trace = load_trace(trace_path)
    ps = pulses(trace, period)
    if len(ps) != len(probed):
        raise TraceRejected(f"{len(ps)} marker pulses but {len(probed)} probed records")
    out = []
    for (a, b), r in zip(ps, probed):
        width = trace[b][0] - trace[a][0]
        t = (r.get("t_ns") or 0) / 1e9
        if abs(width - t) > max(WIDTH_REL_TOL * t, WIDTH_ABS_TOL_S, 2 * period):
            raise TraceRejected(f"pulse width {width:.6f}s incompatible with {r['alg']}/{r['op']} "
                                f"iter {r['iter']} t={t:.6f}s")
        e = integrate(trace, a, b)
        out.append({"stage": r["stage"], "alg": r["alg"], "op": r["op"], "iter": r["iter"], "ok": r["ok"],
                    "t_ns": r.get("t_ns"), "pulse_s": round(width, 9), "samples": b - a + 1,
                    "energy_uj": round(e * 1e6, 3), "kind": "measured_gross"})
    meta = {"run_id": run_m["run_id"], "board": run_m.get("board"), "instrument": em["instrument"],
            "boundary": em["boundary"], "calibration": em["calibration"], "sample_rate_hz": em["sample_rate_hz"],
            "pulses": len(ps)}
    return out, meta


def summarize(rows: list[dict]) -> list[dict]:
    groups: dict[tuple, list[float]] = {}
    for r in rows:
        if r["iter"] >= 0 and r["ok"]:
            groups.setdefault((r["stage"], r["alg"], r["op"]), []).append(r["energy_uj"])
    return [{"stage": k[0], "alg": k[1], "op": k[2], "n": len(v), "energy_uj_median": statistics.median(v)}
            for k, v in groups.items()]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("run_dir", type=Path)
    ap.add_argument("--trace", type=Path, required=True)
    ap.add_argument("--energy-manifest", type=Path, required=True)
    ap.add_argument("--output", type=Path)
    a = ap.parse_args(argv)
    try:
        rows, meta = join(a.run_dir, a.trace, a.energy_manifest)
    except TraceRejected as e:
        print(f"REJECTED: {e}", file=sys.stderr)
        return 2
    out = a.output or ROOT / "results" / "processed" / "energy" / f"{meta['run_id']}-measured.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {out}: {len(rows)} pulses joined ({meta['instrument']}, {meta['boundary']})")
    for s in summarize(rows):
        print(f"  {s['stage']} {s['alg']:18} {s['op']:22} n={s['n']:>4} median {s['energy_uj_median']:.1f} uJ")
    return 0


if __name__ == "__main__":
    sys.exit(main())
