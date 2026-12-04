"""Summarize run folders: per-operation statistics and the processed CSV.

  python3 scripts/analyse_results.py results/raw/host_* --output results/processed/host-pilot.csv

Rules (docs/BENCHMARK_METHODOLOGY.md):
  * warm-ups (iter < 0) are excluded from timed statistics but counted;
  * median and nearest-rank p95 (index ceil(0.95 n)) over timed SUCCESSES;
  * failure_fraction = failures / measured attempts; one-sided exact 95 % upper
    bound (Clopper-Pearson; equals 1 - 0.05^(1/N) when there are no failures);
  * a null-able metric (cycles, stack, heap, energy) is reported only if every
    timed success carried a value; otherwise it stays null / empty.
Rows are per run; a "pooled" row per operation is added only when asked
(--pool), and is labelled as such.
"""
from __future__ import annotations

import argparse
import csv
import math
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_storage import NULLABLE, load_run  # noqa: E402

CSV_FIELDS = ["environment", "board", "profile", "run_id", "scope", "status", "stage", "alg", "op",
              "warmups_excluded", "attempts", "successes", "failures", "failure_fraction",
              "failure_upper95", "median_us", "p95_us", "min_us", "max_us",
              "cycles_median", "stack_hwm_bytes", "heap_peak_bytes", "energy_uj", "clock"]


def nearest_rank(sorted_vals: list, q: float):
    if not sorted_vals:
        return None
    k = max(1, math.ceil(q * len(sorted_vals)))
    return sorted_vals[k - 1]


def _binom_cdf(f: int, n: int, p: float) -> float:
    return sum(math.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(f + 1))


def upper95(f: int, n: int):
    """Exact one-sided 95 % upper bound on the failure probability."""
    if n == 0:
        return None
    if f >= n:
        return 1.0
    if f == 0:
        return 1 - 0.05 ** (1 / n)
    lo, hi = f / n, 1.0
    for _ in range(100):
        mid = (lo + hi) / 2
        if _binom_cdf(f, n, mid) > 0.05:
            lo = mid
        else:
            hi = mid
    return hi


def summarize(records: list[dict]) -> list[dict]:
    groups: dict[tuple, list[dict]] = {}
    for r in records:
        groups.setdefault((r.get("stage"), r["alg"], r["op"]), []).append(r)
    out = []
    for (stage, alg, op), rs in groups.items():
        warm = [r for r in rs if r["iter"] < 0]
        meas = [r for r in rs if r["iter"] >= 0]
        ok = [r for r in meas if r["ok"]]
        times = sorted(r["t_ns"] for r in ok)
        row = {
            "stage": stage, "alg": alg, "op": op,
            "warmups_excluded": len(warm), "attempts": len(meas), "successes": len(ok),
            "failures": len(meas) - len(ok),
            "failure_fraction": (len(meas) - len(ok)) / len(meas) if meas else None,
            "failure_upper95": upper95(len(meas) - len(ok), len(meas)),
            "median_ns": statistics.median(times) if times else None,
            "p95_ns": nearest_rank(times, 0.95),
            "min_ns": times[0] if times else None,
            "max_ns": times[-1] if times else None,
        }
        for k in NULLABLE:
            vals = [r.get(k) for r in ok]
            row[k] = statistics.median(vals) if vals and all(v is not None for v in vals) else None
        row["energy_uj"] = None  # host/simulation never carry measured energy
        out.append(row)
    return out


def _us(ns):
    return None if ns is None else round(ns / 1000, 3)


def csv_rows(manifest: dict, summary: list[dict], scope: str = "run") -> list[dict]:
    rows = []
    for s in summary:
        rows.append({
            "environment": manifest.get("environment", "unclassified"),
            "board": manifest.get("board"), "profile": manifest.get("profile"),
            "run_id": manifest.get("run_id"), "scope": scope, "status": manifest.get("status"),
            "stage": s["stage"], "alg": s["alg"], "op": s["op"],
            "warmups_excluded": s["warmups_excluded"], "attempts": s["attempts"],
            "successes": s["successes"], "failures": s["failures"],
            "failure_fraction": s["failure_fraction"],
            "failure_upper95": None if s["failure_upper95"] is None else round(s["failure_upper95"], 6),
            "median_us": _us(s["median_ns"]), "p95_us": _us(s["p95_ns"]),
            "min_us": _us(s["min_ns"]), "max_us": _us(s["max_ns"]),
            "cycles_median": s["cycles"], "stack_hwm_bytes": s["stack_hwm_bytes"],
            "heap_peak_bytes": s["heap_peak_bytes"], "energy_uj": s["energy_uj"],
            "clock": manifest.get("clock"),
        })
    return rows


def write_csv(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CSV_FIELDS, lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow({k: ("" if r.get(k) is None else r[k]) for k in CSV_FIELDS})


def analyse(run_dirs: list[Path], pool: bool = False) -> list[dict]:
    rows, all_records, manifests = [], [], []
    for d in run_dirs:
        m, recs = load_run(d)
        manifests.append(m)
        all_records += recs
        rows += csv_rows(m, summarize(recs))
    if pool and len(manifests) > 1:
        envs = {m.get("environment") for m in manifests}
        boards = {m.get("board") for m in manifests}
        if len(envs) != 1 or len(boards) != 1:
            raise SystemExit("refusing to pool runs from different environments or boards")
        pooled = {**manifests[0], "run_id": "+".join(m["run_id"] for m in manifests),
                  "status": ",".join(sorted({m.get("status", "?") for m in manifests}))}
        rows += csv_rows(pooled, summarize(all_records), scope=f"pooled_{len(manifests)}_runs")
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("runs", nargs="+", type=Path)
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--pool", action="store_true", help="add pooled rows (same environment+board only)")
    a = ap.parse_args(argv)
    rows = analyse(a.runs, a.pool)
    write_csv(rows, a.output)
    print(f"wrote {a.output} ({len(rows)} rows from {len(a.runs)} runs)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
