"""scripts/integrate_energy.py: trapezoidal join of a marker trace to probed records.

Synthetic traces here are TEST INPUTS in a temp dir; nothing is written under results/.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import integrate_energy as ie  # noqa: E402

RATE = 10_000  # Hz


def make_run(d: Path, pulses_s: list[float], env="hardware", run_id="abc12345"):
    recs = [{"stage": "A", "alg": "X", "op": "op", "iter": i - 1, "ok": True, "t_ns": int(w * 1e9),
             "cycles": 1, "stack_hwm_bytes": 1, "heap_peak_bytes": None} for i, w in enumerate(pulses_s)]
    recs.insert(1, {"stage": "B", "alg": "sensor", "op": "sample", "iter": 0, "ok": True, "t_ns": 5,
                    "cycles": None, "stack_hwm_bytes": None, "heap_peak_bytes": None})  # unprobed: no pulse
    (d / "records.jsonl").write_text("".join(json.dumps(r) + "\n" for r in recs))
    (d / "manifest.json").write_text(json.dumps({"run_id": run_id, "environment": env, "board": "esp32"}))


def make_trace(path: Path, pulses_s: list[float], v=3.3, i_hi=0.1, i_lo=0.02, gap_at=None, end_high=False):
    t, rows, dt = 0.0, [], 1.0 / RATE
    def emit(n, m, cur):
        nonlocal t
        for _ in range(n):
            rows.append(f"{t:.9f},{v},{cur},{m}")
            t += dt
    emit(50, 0, i_lo)
    for k, w in enumerate(pulses_s):
        n = int(round(w * RATE)) + 1
        if gap_at == k:
            emit(n // 2, 1, i_hi)
            t += 10 * dt
            emit(n - n // 2, 1, i_hi)
        else:
            emit(n, 1, i_hi)
        emit(50, 0, i_lo)
    if end_high:
        emit(5, 1, i_hi)
    path.write_text("time_s,voltage_v,current_a,marker\n" + "\n".join(rows) + "\n")


def manifest(path: Path, run_id="abc12345", dropped=0):
    path.write_text(json.dumps({"run_id": run_id, "instrument": "test", "boundary": "3V3 rail",
                                "calibration": "none (test)", "sample_rate_hz": RATE, "dropped_samples": dropped}))


class TestIntegrateEnergy(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.widths = [0.01, 0.02, 0.05]

    def tearDown(self):
        self.tmp.cleanup()

    def test_join_and_trapezoid(self):
        make_run(self.d, self.widths)
        make_trace(self.d / "trace.csv", self.widths)
        manifest(self.d / "em.json")
        rows, meta = ie.join(self.d, self.d / "trace.csv", self.d / "em.json")
        self.assertEqual(meta["pulses"], 3)
        for r, w in zip(rows, self.widths):  # constant P = 0.33 W over the pulse width
            self.assertAlmostEqual(r["energy_uj"], 0.33 * w * 1e6, delta=1.0)
            self.assertEqual(r["kind"], "measured_gross")
        self.assertNotIn("sensor", {r["alg"] for r in rows})

    def test_rejections(self):
        cases = {
            "pulse count": lambda: (make_run(self.d, self.widths), make_trace(self.d / "trace.csv", self.widths[:2]),
                                    manifest(self.d / "em.json")),
            "dropped": lambda: (make_run(self.d, self.widths), make_trace(self.d / "trace.csv", self.widths),
                                manifest(self.d / "em.json", dropped=3)),
            "gap": lambda: (make_run(self.d, self.widths), make_trace(self.d / "trace.csv", self.widths, gap_at=1),
                            manifest(self.d / "em.json")),
            "ends high": lambda: (make_run(self.d, self.widths),
                                  make_trace(self.d / "trace.csv", self.widths, end_high=True),
                                  manifest(self.d / "em.json")),
            "width": lambda: (make_run(self.d, [0.01, 0.02, 0.5]), make_trace(self.d / "trace.csv", self.widths),
                              manifest(self.d / "em.json")),
            "simulation": lambda: (make_run(self.d, self.widths, env="simulation"),
                                   make_trace(self.d / "trace.csv", self.widths), manifest(self.d / "em.json")),
            "run id": lambda: (make_run(self.d, self.widths), make_trace(self.d / "trace.csv", self.widths),
                               manifest(self.d / "em.json", run_id="other")),
        }
        for name, setup in cases.items():
            with self.subTest(name):
                setup()
                with self.assertRaises(ie.TraceRejected):
                    ie.join(self.d, self.d / "trace.csv", self.d / "em.json")


if __name__ == "__main__":
    unittest.main()
