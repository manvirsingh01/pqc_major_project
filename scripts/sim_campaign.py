"""Simulation campaign: draft a plan from the pilot sweep, then capture its boots.

  python3 scripts/sim_campaign.py plan [--sweep results/processed/renode-sweep.json]
                                       [--out experiments/simulation/campaign-draft.json]
  python3 scripts/campaign_method.py freeze experiments/simulation/campaign-draft.json \
                                            experiments/simulation/campaign-frozen.json
  python3 scripts/sim_campaign.py run --plan experiments/simulation/campaign-frozen.json
  python3 scripts/evaluate_campaign.py --plan experiments/simulation/campaign-frozen.json

`plan` turns pilot data (the Renode boundary sweep) into configurations:
  - every Renode profile x role at its nominal RAM,
  - for each profile x role, the smallest RAM that passed in the pilot (boundary_min_ok)
    and the largest that failed (boundary_max_fail),
  - ESP32 under QEMU (the existing selftest image; roles are subsets of its operations),
  - Uno under simavr: classical; PQC is UNSUPPORTED (experiments/boundaries/unor3-pqc.json).
It builds every image now and records its ELF SHA-256, so the frozen plan pins the
exact binaries. Budgets are copied from experiments/simulation/budgets.json: they are
a declared deployment profile (policy), not measurements, and are frozen with the plan.

`run` captures `boots_required` independent simulator boots per configuration
(separate simulator processes: NOT power cycles), skipping nothing on failure.
Every run lands in results/raw/ like any other.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import campaign_method  # noqa: E402
import run_renode as R  # noqa: E402
import run_simavr  # noqa: E402
import run_storage  # noqa: E402

ROOT = R.ROOT
EXP = ROOT / "experiments" / "simulation"
ROLE_OPS = {
    "kem": [("ML-KEM-512", "keygen"), ("ML-KEM-512", "encaps"), ("ML-KEM-512", "decaps")],
    "sign": [("ML-DSA-44", "keygen"), ("ML-DSA-44", "sign"), ("ML-DSA-44", "verify")],
    "verify": [("ML-DSA-44+SHA-256", "fw_verify_valid"), ("ML-DSA-44+SHA-256", "fw_verify_tampered")],
    "classical": [("ECDH-P256", "keygen"), ("ECDH-P256", "shared"), ("ECDSA-P256", "sign"),
                  ("ECDSA-P256", "verify")],
}


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def plan(sweep: Path, out: Path) -> dict:
    sw = json.loads(sweep.read_text())
    budgets = json.loads((EXP / "budgets.json").read_text())
    reps = budgets["repetitions"]
    configs = []
    seen = set()

    def renode(name, role, ram_kib, kind):
        key = (name, role, ram_kib)
        if key in seen:
            return
        seen.add(key)
        p = R.PROFILES[name]
        work = ROOT / "build" / "renode-plan" / f"{name}_{role}_{ram_kib}k"
        b = R.build(name, p, role, ram_kib * 1024, p["flash_kib"] * 1024, reps["warmups"], reps["iterations"], work)
        configs.append({
            "id": f"renode-{name}/{role}/{ram_kib}k", "runner": "renode", "board": f"renode-{name}",
            "run_profile": f"{role}-{ram_kib}k", "profile": name, "role": role, "ram_kib": ram_kib,
            "flash_kib": p["flash_kib"], "kind": kind, "linked": b["linked"],
            "elf_sha256": b.get("elf_sha256"),
            "memory_budget": {"ram_bytes": ram_kib * 1024, "flash_bytes": p["flash_kib"] * 1024},
        })

    for b in sw["boundaries"]:
        name, role = b["profile"], b["role"]
        renode(name, role, R.PROFILES[name]["ram_kib"], "nominal")
        if b["min_ok_kib"]:
            renode(name, role, b["min_ok_kib"], "boundary_min_ok")
        if b["max_fail_kib"]:
            renode(name, role, b["max_fail_kib"], "boundary_max_fail")

    esp_elf = ROOT / "build" / "firmware" / "pqc_iot_selftest.elf"
    try:  # rebuild from the current sources so the pinned hash is what `run` will boot (--no-build)
        import run_qemu
        run_qemu.build(run_qemu.idf_env(), esp_elf.parent, "selftest")
    except (subprocess.CalledProcessError, OSError, SystemExit) as e:
        print(f"ESP-IDF build unavailable ({e}); ESP32 configurations left out of the plan", file=sys.stderr)
        esp_elf = None
    if esp_elf and esp_elf.exists():
        for role in ROLE_OPS:
            configs.append({
                "id": f"esp32-qemu-icount/{role}", "runner": "qemu", "board": "esp32-qemu-icount",
                "run_profile": "selftest", "clock_model": "icount",
                "role": role, "kind": "nominal", "linked": True, "elf_sha256": sha(esp_elf),
                "memory_budget": {"stack_bytes": 65536,
                                  "note": "operations run in a statically allocated 64 KiB task stack; the image "
                                          "links and boots, so static RAM fits the chip"},
            })

    elf, _ = run_simavr.build(reps["warmups"], reps["iterations"])
    configs.append({
        "id": "unor3-simavr/classical", "runner": "simavr", "board": "unor3-simavr", "run_profile": "classical",
        "role": "classical", "kind": "nominal", "linked": True, "elf_sha256": sha(elf),
        "memory_budget": {"ram_bytes": 2048, "flash_bytes": run_simavr.FLASH_USABLE},
    })
    for role in ("kem", "verify", "sign"):
        configs.append({
            "id": f"unor3/{role}", "runner": None, "board": "unor3", "role": role, "kind": "nominal",
            "fixed_classification": "UNSUPPORTED",
            "evidence": "experiments/boundaries/unor3-pqc.json",
            "memory_budget": {"ram_bytes": 2048},
        })

    draft = {
        "name": budgets["name"], "environment": "simulation",
        "description": "Simulated campaign: fabricated Renode profiles, ESP32 under Espressif QEMU, Uno under "
                       "simavr. Boots are separate simulator processes, NOT power cycles; no result of this "
                       "plan is a hardware minimum.",
        "pilot": str(sweep.relative_to(ROOT)), "repetitions": reps, "reliability": budgets["reliability"],
        "deadline_budgets_ms": budgets["deadline_budgets_ms"], "budget_basis": budgets["_basis"],
        "role_ops": {k: [f"{a}/{o}" for a, o in v] for k, v in ROLE_OPS.items()},
        "configurations": configs,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(draft, indent=2) + "\n")  # a draft is editable; the frozen copy is not
    print(f"wrote {out}: {len(configs)} configurations, digest {campaign_method.digest(draft)}")
    return draft


def _renode_config(c: dict, reps: dict) -> list[str]:
    n = 1 if not c["linked"] else reps["boots_required"]  # a link failure is deterministic: one attempt records it
    out = []
    for i in range(n):
        r = R.one_retrying(c["profile"], c["role"], c["ram_kib"], c["flash_kib"], reps["warmups"],
                           reps["iterations"], 3600, run_storage.RAW, None, quiet=True)
        out.append(f"{c['id']} boot {i + 1}/{n}: {r['outcome']} ({r['run']})")
        if r["outcome"].startswith("FAIL_MEMORY"):
            break  # deterministic memory failure for a pinned image; repeating it adds no information
    return out


def run(frozen: Path, only: str | None, jobs: int) -> int:
    f = campaign_method.load_verified(frozen)
    pl = f["plan"]
    reps = pl["repetitions"]
    n = reps["boots_required"]
    cs = [c for c in pl["configurations"] if (not only or only in c["id"]) and c.get("runner")]
    # Renode timing is an instruction count (virtual time), so parallel host load cannot change it:
    # independent configurations run concurrently; boots of one configuration stay sequential.
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=jobs) as ex:
        for lines in ex.map(lambda c: _renode_config(c, reps), [c for c in cs if c["runner"] == "renode"]):
            print("\n".join(lines), flush=True)
    # QEMU follows host wall time and simavr is slow: run them alone, after Renode.
    if any(c["runner"] == "qemu" for c in cs):
        for i in range(n):
            rc = subprocess.run([sys.executable, str(ROOT / "scripts" / "run_qemu.py"), "--profile",
                                 "selftest", "--no-build", "--raw-root", str(run_storage.RAW)]).returncode
            print(f"esp32-qemu boot {i + 1}/{n}: rc={rc}", flush=True)
    if any(c["runner"] == "simavr" for c in cs):
        for i in range(n):
            rc = run_simavr.main([])
            print(f"unor3-simavr boot {i + 1}/{n}: rc={rc}", flush=True)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan")
    p.add_argument("--sweep", type=Path, default=ROOT / "results" / "processed" / "renode-sweep.json")
    p.add_argument("--out", type=Path, default=EXP / "campaign-draft.json")
    r = sub.add_parser("run")
    r.add_argument("--plan", type=Path, default=EXP / "campaign-frozen.json")
    r.add_argument("--only", help="substring of configuration ids to run")
    r.add_argument("--jobs", type=int, default=6, help="Renode configurations run concurrently")
    a = ap.parse_args(argv)
    if a.cmd == "plan":
        plan(a.sweep, a.out)
        return 0
    return run(a.plan, a.only, a.jobs)


if __name__ == "__main__":
    sys.exit(main())
