"""The report generator labels environments and never needs raw data."""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import make_report  # noqa: E402


@unittest.skipUnless((ROOT / "results" / "processed" / "renode-sweep.json").exists(), "no sweep summary yet")
class TestReport(unittest.TestCase):
    def test_report_is_labelled_simulation(self):
        out = Path(tempfile.mkdtemp())
        self.assertEqual(make_report.main(["--out", str(out), "--campaign", "t"]), 0)
        text = (out / "REPORT.md").read_text()
        self.assertIn("**simulation**", text)
        self.assertIn("None of it is a physical timing", text)
        self.assertNotIn("energy_uj |", text)


if __name__ == "__main__":
    unittest.main()
