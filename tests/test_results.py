"""Results pipeline: storage never overwrites, nulls stay null, warm-ups excluded."""
import csv
import json
import tempfile
import unittest
from pathlib import Path

from scripts import analyse_results as A
from scripts import run_storage as S


def rec(alg, op, it, ok=True, t=1000, **kw):
    r = {"stage": "A", "alg": alg, "op": op, "iter": it, "ok": ok, "t_ns": t}
    r.update(kw)
    return r


class TestStats(unittest.TestCase):
    def test_nearest_rank_p95(self):
        vals = list(range(1, 101))
        self.assertEqual(A.nearest_rank(vals, 0.95), 95)  # ceil(0.95*100)=95
        self.assertEqual(A.nearest_rank(list(range(1, 21)), 0.95), 19)
        self.assertEqual(A.nearest_rank([7], 0.95), 7)
        self.assertIsNone(A.nearest_rank([], 0.95))

    def test_upper_bound(self):
        self.assertAlmostEqual(A.upper95(0, 1000), 0.002991, places=5)
        self.assertGreater(A.upper95(1, 100), 1 / 100)
        self.assertLess(A.upper95(1, 100), 0.05)

    def test_warmups_excluded_and_failures_counted(self):
        recs = [rec("X", "op", -2, t=10 ** 9), rec("X", "op", -1, t=10 ** 9)]
        recs += [rec("X", "op", i, t=1000 + i) for i in range(9)]
        recs.append(rec("X", "op", 9, ok=False, t=5))
        (s,) = A.summarize(recs)
        self.assertEqual((s["warmups_excluded"], s["attempts"], s["successes"], s["failures"]), (2, 10, 9, 1))
        self.assertEqual(s["max_ns"], 1008)  # neither warm-ups nor the failure count as timed
        self.assertEqual(s["median_ns"], 1004)
        self.assertAlmostEqual(s["failure_fraction"], 0.1)

    def test_nulls_stay_null(self):
        recs = [rec("X", "op", i, cycles=None, stack_hwm_bytes=100) for i in range(3)]
        recs.append(rec("X", "op", 3, cycles=None, stack_hwm_bytes=None))
        (s,) = A.summarize(recs)
        self.assertIsNone(s["cycles"])
        self.assertIsNone(s["stack_hwm_bytes"])  # partial coverage -> not reported
        self.assertIsNone(s["energy_uj"])


class TestStorage(unittest.TestCase):
    def test_run_folder_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            run = S.create_run("my board", "stage A", "host", root=Path(d))
            self.assertTrue(run.path.name.startswith("host_my-board_stage-A_"))
            run.write("records.jsonl", "")
            with self.assertRaises(FileExistsError):
                run.write("records.jsonl", "x")
            self.assertEqual(S.create_run("b", "p", root=Path(d)).environment, "unclassified")
            with self.assertRaises(ValueError):
                S.create_run("b", "p", "hardwareish", root=Path(d))

    def test_parse_lines_keeps_everything(self):
        lines = ['INFO {"event":"start"}', 'RESULT {"alg":"A","op":"o","iter":0,"ok":true,"t_ns":5}',
                 "RESULT {broken", "boot noise", ""]
        recs, events = S.parse_lines(lines)
        self.assertEqual(len(recs), 1)
        self.assertIsNone(recs[0]["cycles"])  # absent -> null, never 0
        self.assertEqual([e["kind"] for e in events], ["info", "unparsed", "text"])

    def test_csv_writes_null_as_empty(self):
        with tempfile.TemporaryDirectory() as d:
            run = S.create_run("b", "p", "host", root=Path(d))
            run.write("records.jsonl", S.records_jsonl([rec("X", "op", 0, cycles=None)]))
            run.write_json("manifest.json", {"run_id": run.run_id, "environment": "host", "board": "b",
                                             "profile": "p", "status": "complete"})
            out = Path(d) / "o.csv"
            A.write_csv(A.analyse([run.path]), out)
            (row,) = list(csv.DictReader(open(out)))
            self.assertEqual(row["cycles_median"], "")
            self.assertEqual(row["energy_uj"], "")
            self.assertEqual(row["environment"], "host")
            self.assertEqual(row["median_us"], "1.0")


if __name__ == "__main__":
    unittest.main()
