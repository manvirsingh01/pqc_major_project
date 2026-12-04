"""Hardware-plan evidence selection in scripts/evaluate_campaign.py: power cycles are required."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import evaluate_campaign as E  # noqa: E402

C = {"id": "unor3/classical", "board": "unor3", "run_profile": "classical", "linked": True, "elf_sha256": "aa"}
FROZEN = "2026-12-04T12:00:00+00:00"


def m(**kw):
    base = {"environment": "hardware", "board": "unor3", "profile": "classical", "power_cycle": True,
            "created_utc": "2026-12-04T13:00:00+00:00", "firmware": {"elf_sha256": "aa"}, "status": "complete"}
    base.update(kw)
    return base


class TestHardwareSelect(unittest.TestCase):
    def test_power_cycle_required(self):
        runs = [(Path("ok"), m()), (Path("reset"), m(power_cycle=False)), (Path("old"), m(created_utc="2026-12-04T11:00:00+00:00")),
                (Path("elf"), m(firmware={"elf_sha256": "bb"})), (Path("sim"), m(environment="simulation"))]
        eligible, excluded = E.select(C, runs, FROZEN, "hardware")
        self.assertEqual([p.name for p, _ in eligible], ["ok"])
        reasons = {x["run"]: x["reason"] for x in excluded}
        self.assertIn("power cycle", reasons["reset"])
        self.assertIn("frozen", reasons["old"])
        self.assertIn("ELF", reasons["elf"])
        self.assertNotIn("sim", reasons)  # other environments are never considered

    def test_simulation_plans_unchanged(self):
        eligible, _ = E.select(C, [(Path("s"), m(environment="simulation", power_cycle=None))], FROZEN)
        self.assertEqual(len(eligible), 1)


if __name__ == "__main__":
    unittest.main()
