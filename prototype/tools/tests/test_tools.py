"""Tests for the host-side tools (run: make test, or
python3 -m unittest discover -s tools/tests -t tools)."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from pqcbench import analyze, comm, config, energy
from pqcbench.records import load_run, load_runs, parse_line

FIXTURE = Path(__file__).parent / "fixtures" / "host_sample.jsonl"


class TestRecords(unittest.TestCase):
    def test_parse_line(self):
        self.assertEqual(parse_line('@@{"t":"done","failures":0}\n'), {"t": "done", "failures": 0})
        self.assertEqual(parse_line('{"t":"x"}'), {"t": "x"})
        self.assertIsNone(parse_line("ets Jun  8 2016 boot noise"))
        self.assertIsNone(parse_line("@@{broken"))

    def test_load_fixture(self):
        run = load_run(FIXTURE)
        self.assertTrue(run.complete)
        self.assertEqual(run.board, "host")
        self.assertEqual(len([r for r in run.of("op")]), 8 * 3)
        self.assertTrue(all(r["status"] == "ok" for r in run.of("alg")))

    def test_reset_midstream_keeps_last_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "b-1.jsonl"
            lines = FIXTURE.read_text().splitlines()
            p.write_text("\n".join(lines[:5] + lines) + "\n")
            run = load_run(p)
            self.assertEqual(len(run.of("op")), 24)


class TestComm(unittest.TestCase):
    def test_lora_airtime_matches_reference_calculator(self):
        # 10-byte app payload + 13 bytes LoRaWAN overhead (TTN airtime calculator values).
        self.assertAlmostEqual(comm.lora_airtime_s(23, 7, 125000) * 1e3, 61.7, places=1)
        self.assertAlmostEqual(comm.lora_airtime_s(23, 12, 125000) * 1e3, 1482.8, places=1)

    def test_handshake_bytes(self):
        self.assertEqual(comm.handshake_bytes("ML-KEM-512", "ML-DSA-44", "ephemeral"), (800 + 2420, 768 + 2420))
        self.assertEqual(comm.handshake_bytes("ML-KEM-512", "ML-DSA-44", "static"), (768 + 2420, 32))
        self.assertEqual(comm.handshake_bytes("X25519", "Ed25519", "ephemeral"), (96, 96))

    def test_fragmentation(self):
        link = {"kind": "generic", "max_payload": 100, "frame_overhead": 10, "bitrate_bps": 8000,
                "frame_fixed_us": 0}
        c = comm.link_cost(250, link)
        self.assertEqual(c.frames, 3)
        self.assertEqual(c.on_air_bytes, 280)
        self.assertAlmostEqual(c.airtime_s, 280 * 8 / 8000)

    def test_config_links_load(self):
        links = config.links()
        self.assertIn("lorawan_sf12", links)
        rows = comm.handshake_table(links)
        self.assertEqual(len(rows), len(comm.SUITES) * 2 * len(links))


class TestEnergy(unittest.TestCase):
    def test_two_windows(self):
        # 1 kHz samples; idle 1 mA; window 1: 0.1 s at 11 mA (10 ops); window 2: 0.2 s at 21 mA (4 ops).
        t, i, m = [], [], []
        def seg(dur, ma, level):
            for _ in range(int(dur * 1000)):
                t.append(len(t) / 1000)
                i.append(ma / 1000)
                m.append(level)
        seg(0.1, 1, 0); seg(0.1, 11, 1); seg(0.1, 1, 0); seg(0.2, 21, 1); seg(0.1, 1, 0)
        recs = [{"t": "energy_window", "seq": 0, "kind": "kem", "alg": "A", "op": "x", "count": 10, "dur_ns": 1e8},
                {"t": "energy_window", "seq": 1, "kind": "kem", "alg": "A", "op": "y", "count": 4, "dur_ns": 2e8}]
        rows = energy.analyze((t, i, m), recs, voltage=3.0)
        self.assertEqual(len(rows), 2)
        # gross: 3 V * 11 mA * 0.099 s / 10 ops ~= 326.7 uJ; net removes 1 mA idle
        self.assertAlmostEqual(rows[0]["uj_per_op"], 3 * 11e-3 * 0.099 / 10 * 1e6, delta=2)
        self.assertAlmostEqual(rows[0]["uj_per_op_net"], 3 * 10e-3 * 0.099 / 10 * 1e6, delta=2)
        self.assertAlmostEqual(rows[1]["uj_per_op_net"], 3 * 20e-3 * 0.199 / 4 * 1e6, delta=5)


class TestAnalyze(unittest.TestCase):
    def test_report_from_fixture(self):
        with tempfile.TemporaryDirectory() as tmp:
            res = Path(tmp)
            (res / "raw").mkdir()
            shutil.copy(FIXTURE, res / "raw" / "host-20260101-000000.jsonl")
            # Pretend the same data came from two boards, to exercise the
            # minimum-configuration logic.
            txt = FIXTURE.read_text()
            (res / "raw" / "nucleo_l073rz-20260101-000000.jsonl").write_text(
                txt.replace('"board":"host"', '"board":"nucleo_l073rz"'))
            (res / "raw" / "esp32dev-20260101-000000.jsonl").write_text(
                txt.replace('"board":"host"', '"board":"esp32dev"'))
            self.assertEqual(analyze.main(["--results", str(res)]), 0)
            report = (res / "report.md").read_text()
            for heading in ("Minimum workable configuration", "Memory", "Reliability", "Communication overhead"):
                self.assertIn(heading, report)
            # 20 KB RAM board cannot hold ML-DSA-87 buffers + stack; ESP32 can.
            line = next(l for l in report.splitlines() if l.startswith("| session ML-KEM-1024+ML-DSA-87 (static)"))
            self.assertIn("esp32dev", line)
            self.assertIn("nucleo_l073rz: needs", line)
            self.assertTrue((res / "summary.csv").exists())
            runs = load_runs(res / "raw")
            self.assertEqual(len(runs), 3)


if __name__ == "__main__":
    unittest.main()
