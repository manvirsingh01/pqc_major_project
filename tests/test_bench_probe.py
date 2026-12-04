"""Regression: per-operation probes (cycles/stack) are read before the correctness check.

Bug (2026-12-04): TIMED() evaluated the check, then called probe_end, so ECDH-P256 shared
reported the peer's untimed check ECDH in `cycles` (exactly 2x its t_ns on the real ESP32
and every simulator). Here now_ns and the cycle probe use the same per-thread CPU clock,
so cycles/t_ns must be ~1 for every operation.
"""
import ctypes
import json
import statistics
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIB = ROOT / "build" / "libpqc_test.so"

NOW = ctypes.CFUNCTYPE(ctypes.c_uint64)
BEGIN = ctypes.CFUNCTYPE(None)
END = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.POINTER(ctypes.c_int64), ctypes.POINTER(ctypes.c_int64),
                       ctypes.POINTER(ctypes.c_int64))
EMIT = ctypes.CFUNCTYPE(None, ctypes.c_char_p)


class Cfg(ctypes.Structure):
    _fields_ = [("now_ns", NOW), ("probe_begin", BEGIN), ("probe_end", END), ("emit", EMIT),
                ("clock_name", ctypes.c_char_p), ("platform", ctypes.c_char_p),
                ("warmups", ctypes.c_int), ("iterations", ctypes.c_int)]


@unittest.skipUnless(LIB.exists(), "build/libpqc_test.so not built (make all)")
class TestProbeOrder(unittest.TestCase):
    def test_cycles_match_time_for_every_p256_op(self):
        lib = ctypes.CDLL(str(LIB))
        state = {"t0": 0}
        lines = []

        def begin():
            state["t0"] = time.thread_time_ns()

        def end(cyc, stk, heap):
            cyc[0] = time.thread_time_ns() - state["t0"]
            return 1  # BENCH_HAVE_CYCLES

        cbs = (NOW(time.thread_time_ns), BEGIN(begin), END(end), EMIT(lambda s: lines.append(s.decode())))
        cfg = Cfg(*cbs, b"thread_cpu_ns", b"probe-test", 0, 8)
        lib.bench_p256.argtypes = [ctypes.POINTER(Cfg), ctypes.c_char_p]
        self.assertEqual(lib.bench_p256(ctypes.byref(cfg), b"A"), 0)
        recs = [json.loads(l[len("RESULT "):]) for l in lines if l.startswith("RESULT ")]
        for op in ("keygen", "shared", "sign", "verify"):
            rs = [r for r in recs if r["op"] == op]
            ratio = statistics.median(r["cycles"] / r["t_ns"] for r in rs)
            self.assertLess(ratio, 1.35, f"{op}: probe includes work after the stop timestamp ({ratio:.2f}x)")
            self.assertGreater(ratio, 0.8, op)


if __name__ == "__main__":
    unittest.main()
