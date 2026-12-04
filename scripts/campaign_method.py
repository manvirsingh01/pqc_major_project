"""Freeze a campaign plan before collecting its data (BENCHMARK_METHODOLOGY step 1-2).

  python3 scripts/campaign_method.py freeze DRAFT.json FROZEN.json
  python3 scripts/campaign_method.py verify FROZEN.json

`freeze` snapshots the draft plus the SHA-256 of its canonical JSON and the
freeze time into FROZEN.json, created exclusively (an existing file is never
replaced: a changed plan is a new plan with a new digest and a new file).
`verify` recomputes the digest so an edited frozen plan is detected.
scripts/evaluate_campaign.py accepts only runs created after `frozen_utc` whose
ELF hashes are the ones the plan names.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path


def canonical(plan: dict) -> bytes:
    return json.dumps(plan, sort_keys=True, separators=(",", ":")).encode()


def digest(plan: dict) -> str:
    return hashlib.sha256(canonical(plan)).hexdigest()


def freeze(draft: Path, frozen: Path) -> dict:
    plan = json.loads(draft.read_text())
    out = {"frozen_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "plan_sha256": digest(plan), "draft": str(draft), "plan": plan}
    frozen.parent.mkdir(parents=True, exist_ok=True)
    with open(frozen, "x") as f:  # never overwrite a frozen plan
        f.write(json.dumps(out, indent=2) + "\n")
    return out


def load_verified(frozen: Path) -> dict:
    f = json.loads(frozen.read_text())
    if digest(f["plan"]) != f["plan_sha256"]:
        raise SystemExit(f"{frozen}: plan digest mismatch: the frozen plan was edited")
    return f


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    fz = sub.add_parser("freeze")
    fz.add_argument("draft", type=Path)
    fz.add_argument("frozen", type=Path)
    vf = sub.add_parser("verify")
    vf.add_argument("frozen", type=Path)
    a = ap.parse_args(argv)
    if a.cmd == "freeze":
        try:
            out = freeze(a.draft, a.frozen)
        except FileExistsError:
            print(f"{a.frozen} exists; a frozen plan is never replaced", file=sys.stderr)
            return 1
        print(f"frozen {a.frozen}  sha256={out['plan_sha256']}  at {out['frozen_utc']}")
    else:
        f = load_verified(a.frozen)
        print(f"ok {a.frozen}  sha256={f['plan_sha256']}  frozen {f['frozen_utc']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
