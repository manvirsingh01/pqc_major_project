"""Phase 6 sweep: reference runs + per-role RAM boundaries on the Renode profiles.

  python3 scripts/renode_sweep.py [--raw-root DIR] [--summary results/processed/renode-sweep.json]

1. Reference runs (10 warm-ups + 100 iterations), role "all" on every profile, plus
   "classical" on cm0p-32k (whose 32 KiB cannot hold the PQC stack: that run is
   expected to end FAIL_MEMORY and is kept as the demonstration).
2. Boundaries: for each profile x role (kem, verify, sign, classical) bisect RAM in
   1 KiB steps with a short run (1 warm-up + 3 iterations), every probe kept as its
   own run. cm0p sign is searched up to 128 KiB (a fabricated, larger M0+) because
   it cannot pass at 32 KiB.

Writes a summary (min passing / max failing KiB per profile x role, the runs behind
them, measured static + stack) to results/processed/renode-sweep.json and the
reference runs' statistics to results/processed/renode-reference.csv. Simulation only.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analyse_results  # noqa: E402
import run_renode as R  # noqa: E402
import run_storage  # noqa: E402

REFERENCE = [("cm4-256k", "all"), ("rv32-400k", "all"), ("cm0p-32k", "all"), ("cm0p-32k", "classical")]
ROLES = ("kem", "verify", "sign", "classical")
HI_OVERRIDE = {("cm0p-32k", "sign"): 128, ("cm0p-32k", "all"): 128}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--raw-root", type=Path, default=run_storage.RAW)
    ap.add_argument("--summary", type=Path, default=R.ROOT / "results" / "processed" / "renode-sweep.json")
    ap.add_argument("--reference-csv", type=Path, default=R.ROOT / "results" / "processed" / "renode-reference.csv")
    ap.add_argument("--skip-reference", action="store_true")
    ap.add_argument("--roles", default=",".join(ROLES), help="comma list; 'all' = combined Stage A + D image")
    ap.add_argument("--merge", action="store_true", help="add these boundaries to an existing summary")
    a = ap.parse_args(argv)
    roles = a.roles.split(",")
    prior = json.loads(a.summary.read_text()) if a.merge and a.summary.exists() else None
    profiles = [k for k in R.PROFILES if not k.startswith("_")]

    ref = prior["reference_runs"] if prior else []
    if not a.skip_reference:
        for name, role in REFERENCE:
            ref.append(R.one(name, role, R.PROFILES[name]["ram_kib"], None, 10, 100, 3600, a.raw_root, None))
        rows = analyse_results.analyse([a.raw_root / r["run"] for r in ref if r["outcome"] != "FAIL_MEMORY_link"])
        analyse_results.write_csv(rows, a.reference_csv)

    bounds = [b for b in (prior or {}).get("boundaries", []) if b["role"] not in roles]
    for name in profiles:
        for role in roles:
            hi = HI_OVERRIDE.get((name, role), R.PROFILES[name]["ram_kib"])
            b = R.boundary(name, role, 1, hi, 1, 3, 1800, a.raw_root)
            ok = next((p for p in b["probes"] if p["ram_kib"] == b["min_ok_kib"]), None)
            bounds.append({"profile": name, "role": role, "searched_up_to_kib": hi, "resolution_kib": b["resolution_kib"],
                           "min_ok_kib": b["min_ok_kib"], "max_fail_kib": b["max_fail_kib"],
                           "fail_kind_at_max_fail": next((p["outcome"] for p in b["probes"]
                                                          if p["ram_kib"] == b["max_fail_kib"]), None),
                           "static_ram_bytes_at_min_ok": ok and ok["static_ram_bytes"],
                           "peak_stack_bytes_at_min_ok": ok and ok["peak_stack_bytes"],
                           "flash_bytes": ok and ok["flash_bytes"],
                           "probes": [{k: p[k] for k in ("run", "ram_kib", "outcome")} for p in b["probes"]]})
            print(json.dumps({k: v for k, v in bounds[-1].items() if k != "probes"}), flush=True)

    a.summary.parent.mkdir(parents=True, exist_ok=True)
    a.summary.write_text(json.dumps({
        "environment": "simulation", "simulator": R.renode_version(),
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "caveat": "fabricated Renode profiles (core + memory sizes only); boundaries are simulated FAIL_MEMORY "
                  "boundaries at 1 KiB resolution (4 KiB on RV32, see profiles.json) under short runs, not physical-device minima",
        "reference_runs": ref, "boundaries": bounds,
    }, indent=2) + "\n")
    print(f"wrote {a.summary}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
