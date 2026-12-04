"""Simulation tooling: energy estimates stay labelled, Uno deficit arithmetic, runner gates."""
import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import estimate_energy as EE  # noqa: E402
import run_qemu  # noqa: E402
import run_renode  # noqa: E402
import run_simavr  # noqa: E402
import run_storage  # noqa: E402
import uno_pqc_boundary as UNO  # noqa: E402


def _run(root: Path, environment: str, cycles=1_600_000) -> Path:
    run = run_storage.create_run("unor3-simavr", "classical", environment, root=root)
    run.write_json("manifest.json", {"run_id": run.run_id, "environment": environment, "board": "unor3-simavr",
                                     "simulation_caveat": "test"})
    run.write_json("summary.json", {"operations": [
        {"stage": "A", "alg": "ECDSA-P256", "op": "sign", "successes": 100, "cycles": cycles}]})
    return run.path


class TestEnergyEstimates(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.out = self.tmp / "e.csv"

    def _params(self, **entry):
        p = self.tmp / "p.json"
        p.write_text(json.dumps({"unor3-simavr": entry}))
        return p

    def _rows(self):
        with open(self.out) as f:
            return list(csv.DictReader(f))

    def test_uncited_parameters_give_no_number(self):
        run = _run(self.tmp, "simulation")
        p = self._params(voltage_v=5.0, active_current_a=0.01, f_cpu_hz=16_000_000, source=None)
        EE.main([str(run), "--params", str(p), "--output", str(self.out)])
        (row,) = self._rows()
        self.assertEqual(row["energy_estimated_uj"], "")
        self.assertIn("source", row["not_estimated_reason"])

    def test_cited_parameters_estimate_and_label(self):
        run = _run(self.tmp, "simulation", cycles=16_000_000)  # 1 s at 16 MHz
        p = self._params(voltage_v=5.0, active_current_a=0.01, f_cpu_hz=16_000_000, source="test sheet")
        EE.main([str(run), "--params", str(p), "--output", str(self.out)])
        (row,) = self._rows()
        self.assertAlmostEqual(float(row["energy_estimated_uj"]), 50_000.0)  # 5 V x 10 mA x 1 s
        self.assertIn("estimated", row["basis"])
        self.assertNotIn("energy_uj", row)  # reserved for measured traces

    def test_refuses_non_simulation_runs(self):
        for env in ("hardware", "host"):
            run = _run(self.tmp, env)
            with self.assertRaises(SystemExit):
                EE.main([str(run), "--params", str(self._params()), "--output", str(self.out)])


class TestUnoBoundary(unittest.TestCase):
    def test_deficits_from_adapter_sizes(self):
        e = UNO.build(None, None)
        roles = e["roles"]
        self.assertEqual(roles["kem_device"]["min_buffer_bytes"], 800 + 1632)
        self.assertEqual(roles["firmware_verification"]["min_buffer_bytes"], 1312 + 2420)
        self.assertEqual(roles["device_signing"]["min_buffer_bytes"], 2560 + 2420)
        self.assertEqual(roles["device_signing"]["deficit_bytes_lower_bound"], 2560 + 2420 - 2048)
        self.assertTrue(all(r["classification"] == "UNSUPPORTED" for r in roles.values()))
        self.assertEqual(e["classical_baseline_context"], None)


class TestRunnerGates(unittest.TestCase):
    @staticmethod
    def rec(stage, op, it, ok=True, t_ns=1000):
        return {"stage": stage, "alg": "x", "op": op, "iter": it, "ok": ok, "t_ns": t_ns}

    def test_injection_is_followed_by_same_iter_session(self):
        recs = [self.rec("E", "session", i) for i in range(4)]
        recs.insert(2, self.rec("E", "session_interrupt_injected", 2))
        g = run_qemu.net_gate(recs + [self.rec("C", "session", 0)], [])
        self.assertTrue(g["stage_e_recovered_after_each_interruption"])
        recs[3]["ok"] = False  # the session right after the injection failed
        self.assertFalse(run_qemu.net_gate(recs, [])["stage_e_recovered_after_each_interruption"])

    def test_sensor_gate_counts_misses_and_anomalies(self):
        recs = [self.rec("B", "job_response", 0), self.rec("B", "job_response", 1, ok=False, t_ns=20_000_000),
                self.rec("B", "job_response", 2, ok=False, t_ns=None)]
        g = run_qemu.sensor_gate(recs)
        self.assertEqual((g["jobs"], g["deadline_misses"], g["clock_anomalies"]), (3, 1, 1))
        self.assertFalse(g["all_deadlines_met"])
        self.assertIsNone(run_qemu.sensor_gate([self.rec("A", "keygen", 0)]))

    def test_renode_stack_below_ram_is_detected(self):
        log = ("[WARNING] sysbus: [cpu: 0x212] WriteDoubleWord to non existing peripheral at 0x1FFFD5DC, value 0x1.\n"
               "[WARNING] sysbus: ReadDoubleWord from non existing peripheral at 0x40001000.\n")
        self.assertEqual(run_renode.below_ram(log, 0x20000000), [0x1FFFD5DC])
        self.assertEqual(run_renode.below_ram(log, 0x80000000), [])  # 0x1FFF... is far below RV32 RAM

    def test_rv32_ram_must_be_4k_aligned(self):
        with self.assertRaises(SystemExit):  # Renode's RISC-V model hangs on unaligned regions
            run_renode.one("rv32-400k", "kem", 50, None, 1, 1, 10, Path(tempfile.mkdtemp()), None)

    def test_simavr_flag_is_simulator_only(self):
        """PQC_SIMAVR drops the real-UART TXC flush (14x slower in simavr); hardware builds must keep it."""
        import inspect
        import hw_campaign
        import run_hw_uno
        import run_simavr
        self.assertIn('"-DPQC_SIMAVR"] if simulator', inspect.getsource(run_simavr.build))
        for mod in (run_hw_uno, hw_campaign):
            calls = [l for l in inspect.getsource(mod).splitlines() if "run_simavr.build(" in l]
            self.assertTrue(calls, mod.__name__)
            for call in calls:
                self.assertIn("simulator=False", call, f"{mod.__name__}: {call.strip()}")

    def test_simavr_line_cleanup(self):
        self.assertEqual(run_simavr.clean('RESULT {"a":1}.'), 'RESULT {"a":1}')
        self.assertEqual(run_simavr.clean('\x1b[32mINFO {"b":2}.\x1b[0m'), 'INFO {"b":2}')
        self.assertEqual(run_simavr.clean("plain text."), "plain text.")


if __name__ == "__main__":
    unittest.main()
