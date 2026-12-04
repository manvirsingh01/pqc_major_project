"""Energy per operation from a measured current trace.

Build an energy firmware variant (BENCH_ENERGY_MS > 0, e.g. env
esp32dev_energy). For every operation the device runs it back to back for
BENCH_ENERGY_MS with the marker GPIO high and reports an "energy_window"
record (operation, repetitions). Record supply current with an instrument
that also samples the marker pin as a digital input, for example a Nordic
PPK2 (logic port D0..D7) or a Joulescope (GPI), and export CSV.

This tool finds the marker-high windows in the trace, pairs them in order
with the energy_window records from the collected run, and integrates

    E_window = V * sum(I * dt)               (gross)
    E_net    = E_window - V * I_idle * T      (minus idle current between windows)

then divides by the repetition count to give energy per operation.
"""
from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
from pathlib import Path

from .records import load_run

TIME_SCALE = {"s": 1.0, "ms": 1e-3, "us": 1e-6}
CURRENT_SCALE = {"A": 1.0, "mA": 1e-3, "uA": 1e-6, "nA": 1e-9}

# Column-name guesses for common exports: (time, time unit, current, current unit, marker)
PRESETS = {
    "ppk2": ("Timestamp(ms)", "ms", "Current(uA)", "uA", "D0-D7"),
    "joulescope": ("time", "s", "current", "A", "in0"),
}


def read_trace(path: Path, time_col: str, time_unit: str, cur_col: str, cur_unit: str,
               marker_col: str, marker_bit: int) -> tuple[list[float], list[float], list[int]]:
    t, i, m = [], [], []
    ts, cs = TIME_SCALE[time_unit], CURRENT_SCALE[cur_unit]
    with open(path, newline="") as f:
        reader = csv.DictReader(f)
        missing = [c for c in (time_col, cur_col, marker_col) if c not in (reader.fieldnames or [])]
        if missing:
            raise SystemExit(f"{path}: missing column(s) {missing}; have {reader.fieldnames}")
        for row in reader:
            raw = row[marker_col].strip()
            if set(raw) <= {"0", "1"} and len(raw) > 1:
                # PPK2 exports the logic port as a bit string "D0..D7", D0 first.
                level = int(raw[marker_bit])
            else:
                level = 1 if float(raw) >= 0.5 else 0
            t.append(float(row[time_col]) * ts)
            i.append(float(row[cur_col]) * cs)
            m.append(level)
    return t, i, m


def windows(t: list[float], m: list[int]) -> list[tuple[int, int]]:
    """Index ranges [start, end) where the marker is high."""
    out, start = [], None
    for k, level in enumerate(m):
        if level and start is None:
            start = k
        elif not level and start is not None:
            out.append((start, k))
            start = None
    if start is not None:
        out.append((start, len(m)))  # trace ended while high: incomplete
    return out


def integrate(t: list[float], i: list[float], a: int, b: int) -> tuple[float, float]:
    """(charge in coulombs, duration in seconds) over samples [a, b), trapezoidal."""
    q = 0.0
    for k in range(a + 1, b):
        q += 0.5 * (i[k] + i[k - 1]) * (t[k] - t[k - 1])
    return q, (t[b - 1] - t[a]) if b - 1 > a else 0.0


def idle_current(t, i, wins) -> float:
    """Median current in the gaps between windows."""
    samples = []
    for (a0, b0), (a1, _) in zip(wins, wins[1:]):
        gap = i[b0:a1]
        # Skip the edges of the gap (marker/rail settling).
        trim = len(gap) // 5
        samples.extend(gap[trim:len(gap) - trim] if len(gap) > 10 else gap)
    return statistics.median(samples) if samples else 0.0


def analyze(trace: tuple, log_records: list[dict], voltage: float, skip: int = 0) -> list[dict]:
    t, i, m = trace
    wins = windows(t, m)[skip:]
    recs = [r for r in log_records if r["t"] == "energy_window"]
    if len(wins) != len(recs):
        print(f"warning: {len(wins)} marker windows in trace vs {len(recs)} energy_window records; "
              f"pairing the first {min(len(wins), len(recs))} in order", file=sys.stderr)
    i_idle = idle_current(t, i, wins)
    out = []
    for (a, b), rec in zip(wins, recs):
        q, dur = integrate(t, i, a, b)
        reported = rec["dur_ns"] / 1e9
        gross = voltage * q
        net = gross - voltage * i_idle * dur
        out.append({
            "seq": rec["seq"], "kind": rec["kind"], "alg": rec["alg"], "op": rec["op"],
            "count": rec["count"], "window_s": dur, "reported_s": reported,
            "mean_ma": (q / dur * 1e3) if dur else 0.0, "idle_ma": i_idle * 1e3,
            "uj_per_op": gross / rec["count"] * 1e6,
            "uj_per_op_net": net / rec["count"] * 1e6,
            "timing_mismatch": abs(dur - reported) > max(0.05 * reported, 0.01),
        })
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--trace", required=True, type=Path, help="current trace CSV")
    ap.add_argument("--log", required=True, type=Path, help="collected run (.jsonl) of the energy firmware")
    ap.add_argument("--preset", choices=sorted(PRESETS), default="ppk2")
    ap.add_argument("--time-col"), ap.add_argument("--time-unit", choices=sorted(TIME_SCALE))
    ap.add_argument("--current-col"), ap.add_argument("--current-unit", choices=sorted(CURRENT_SCALE))
    ap.add_argument("--marker-col")
    ap.add_argument("--marker-bit", type=int, default=0, help="bit of a D0-D7 string (PPK2), default 0")
    ap.add_argument("--voltage", type=float, required=True, help="supply voltage during the trace (V)")
    ap.add_argument("--skip-windows", type=int, default=0, help="ignore this many leading marker windows")
    ap.add_argument("--out", type=Path, help="write JSON here (default results/energy-<board>.json)")
    a = ap.parse_args(argv)

    tcol, tunit, ccol, cunit, mcol = PRESETS[a.preset]
    trace = read_trace(a.trace, a.time_col or tcol, a.time_unit or tunit, a.current_col or ccol,
                       a.current_unit or cunit, a.marker_col or mcol, a.marker_bit)
    run = load_run(a.log)
    if run is None:
        raise SystemExit(f"{a.log}: no run found")
    rows = analyze(trace, run.records, a.voltage, a.skip_windows)
    out = a.out or Path("results") / f"energy-{run.key}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"board": run.key, "voltage": a.voltage, "trace": str(a.trace),
                               "ops": rows}, indent=1))
    for r in rows:
        flag = "  (window length differs from device report!)" if r["timing_mismatch"] else ""
        print(f"{r['alg']:12} {r['op']:8} {r['uj_per_op']:12.2f} uJ/op  net {r['uj_per_op_net']:12.2f} uJ/op"
              f"  ({r['count']} ops, {r['mean_ma']:.2f} mA){flag}")
    print(f"wrote {out}")
    return 0
