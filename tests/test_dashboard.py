"""The dashboard runs only catalogued commands with validated parameters and serves no file outside its roots."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "dashboard"))
import server  # noqa: E402


class TestDashboard(unittest.TestCase):
    def test_paths_outside_roots_are_refused(self):
        for bad in ("../etc/passwd", ".secrets/sim-gateway/sk.bin", "host/gateway.py", "docs/../.secrets/x",
                    "/etc/passwd", "results/../Makefile"):
            with self.assertRaises((PermissionError, FileNotFoundError)):
                server.safe_path(bad)
        self.assertEqual(server.safe_path("README.md").name, "README.md")

    def test_parameters_are_validated(self):
        with self.assertRaises(ValueError):
            server.validate("benchmark-custom", {"processes": 0})
        with self.assertRaises(ValueError):
            server.validate("hw-esp32", {"port": "/dev/x; rm -rf ~"})
        with self.assertRaises(ValueError):
            server.validate("renode-probe", {"role": "kem; ls"})
        p = server.validate("benchmark-custom", {"processes": "2", "iterations": 50})
        self.assertEqual(server.CMD["benchmark-custom"][5](p)[-1], "50")

    def test_terminal_only_commands_have_no_runner(self):
        for cid in ("campaign-freeze", "fetch", "fixture", "clean", "rfc2217"):
            self.assertIsNone(server.CMD[cid][5], cid)


if __name__ == "__main__":
    unittest.main()
