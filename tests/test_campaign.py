"""Campaign freeze + evaluation: decisions name the failing budget; nothing passes on thin evidence."""
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import campaign_method as CM  # noqa: E402
import evaluate_campaign as EV  # noqa: E402
import run_storage  # noqa: E402

ELF = "ab" * 32


def plan(**over):
    p = {
        "name": "t", "repetitions": {"warmups": 1, "iterations": 4, "boots_required": 3},
        "reliability": {"max_failure_upper95": 0.6},
        "deadline_budgets_ms": {"ML-KEM-512/keygen": 10},
        "role_ops": {"kem": ["ML-KEM-512/keygen"]},
        "configurations": [{"id": "renode-x/kem/8k", "runner": "renode", "board": "renode-x",
                            "run_profile": "kem-8k", "role": "kem", "ram_kib": 8, "kind": "nominal",
                            "linked": True, "elf_sha256": ELF, "memory_budget": {"ram_bytes": 8192}}],
    }
    p.update(over)
    return p


def fake_run(root: Path, t_ns=1_000_000, ok=True, elf=ELF, outcome="ok", status="complete", stack=1000,
             static=2000):
    run = run_storage.create_run("renode-x", "kem-8k", "simulation", root=root)
    recs = [{"stage": "A", "alg": "ML-KEM-512", "op": "keygen", "iter": i, "ok": ok, "t_ns": t_ns,
             "cycles": 10, "stack_hwm_bytes": stack, "heap_peak_bytes": 0} for i in range(-1, 4)]
    run.write("records.jsonl", run_storage.records_jsonl(recs))
    run.write_json("manifest.json", {"environment": "simulation", "board": "renode-x", "profile": "kem-8k",
                                     "created_utc": run.created_utc, "status": status, "outcome": outcome,
                                     "firmware": {"elf_sha256": elf, "link_errors": ["region RAM overflowed"]},
                                     "memory": {"static_ram_bytes": static}})
    time.sleep(0.01)
    return run.path


class TestCampaign(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.raw = self.d / "raw"
        self.raw.mkdir()

    def freeze(self, p):
        draft = self.d / "draft.json"
        draft.write_text(json.dumps(p))
        frozen = self.d / f"frozen-{time.monotonic_ns()}.json"
        CM.freeze(draft, frozen)
        time.sleep(1.1)  # created_utc has 1 s resolution: runs must be strictly after the freeze
        return CM.load_verified(frozen)

    def decide(self, f):
        c = f["plan"]["configurations"][0]
        return EV.evaluate(c, f["plan"], EV.load_runs(self.raw), f["frozen_utc"], None)

    def test_freeze_never_overwrites_and_detects_edits(self):
        draft = self.d / "d.json"
        draft.write_text(json.dumps(plan()))
        frozen = self.d / "f.json"
        CM.freeze(draft, frozen)
        with self.assertRaises(FileExistsError):
            CM.freeze(draft, frozen)
        f = json.loads(frozen.read_text())
        f["plan"]["deadline_budgets_ms"]["ML-KEM-512/keygen"] = 99
        frozen.write_text(json.dumps(f))
        with self.assertRaises(SystemExit):
            CM.load_verified(frozen)

    def test_pass_needs_three_boots(self):
        f = self.freeze(plan())
        for _ in range(2):
            fake_run(self.raw)
        r = self.decide(f)
        self.assertEqual(r["decision"], "INSUFFICIENT_EVIDENCE")
        fake_run(self.raw)
        r = self.decide(f)
        self.assertEqual(r["decision"], "PASS", r["failing_budgets"])
        self.assertEqual(r["memory"]["peak_ram_bytes"], 3000)

    def test_pilot_runs_and_other_elfs_are_excluded(self):
        for _ in range(3):
            fake_run(self.raw)  # before the freeze
        f = self.freeze(plan())
        for _ in range(3):
            fake_run(self.raw, elf="cd" * 32)
        r = self.decide(f)
        self.assertEqual(r["decision"], "NOT_MEASURED")
        reasons = {x["reason"].split(":")[0].split(" ")[0] for x in r["excluded_runs"]}
        self.assertEqual(reasons, {"created", "ELF"})

    def test_deadline_failure_is_named(self):
        f = self.freeze(plan())
        for _ in range(3):
            fake_run(self.raw, t_ns=20_000_000)
        r = self.decide(f)
        self.assertEqual(r["decision"], "FAIL_DEADLINE")
        self.assertIn("p95 <= 10 ms", r["failing_budgets"][0]["budget"])
        self.assertIn("over by 10.0 ms", r["failing_budgets"][0]["detail"])

    def test_memory_failure_decides_alone(self):
        f = self.freeze(plan())
        fake_run(self.raw, outcome="FAIL_MEMORY_runtime", status="failed")
        r = self.decide(f)
        self.assertEqual(r["decision"], "FAIL_MEMORY")
        self.assertEqual(r["failing_budgets"][0]["budget"], "ram_bytes <= 8192")

    def test_operation_failures_are_correctness_failures(self):
        f = self.freeze(plan())
        for _ in range(3):
            fake_run(self.raw, ok=False)
        self.assertEqual(self.decide(f)["decision"], "FAIL_CORRECTNESS")

    def test_minima_pairs_smallest_pass_with_adjacent_failure(self):
        rs = [{"id": f"r/{k}", "board": "renode-x", "role": "kem", "ram_kib": k, "decision": d,
               "failing_budgets": [] if d == "PASS" else [{"budget": "ram_bytes", "detail": "x"}],
               "memory": {"peak_ram_bytes": k * 1000}}
              for k, d in ((64, "PASS"), (21, "PASS"), (20, "FAIL_MEMORY"))]
        (m,) = EV.minima(rs)
        self.assertEqual(m["smallest_pass"]["ram_kib"], 21)
        self.assertEqual(m["adjacent_failure"]["ram_kib"], 20)


if __name__ == "__main__":
    unittest.main()
