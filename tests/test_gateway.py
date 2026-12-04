"""Gateway queue: without a consumer it fills and ACKs turn QUEUE_FULL; QueueSink drains it.

Regression for the first simulated net run (results/raw/sim_esp32-qemu_net_*_3d52ac8f),
where the runner never drained the 64-slot queue: 64 records accepted, 1046 refused.
"""
import time
import unittest

from host import crypto, protocol as P
from host.device import run_session
from host.gateway import Gateway, QueueSink


class TestGatewayQueue(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = crypto.load()
        cls.pk, cls.sk = cls.lib.sig_keypair()

    def _gateway(self, events, queue_size=3):
        gw = Gateway(self.sk, "127.0.0.1", 0, queue_size=queue_size, log=events.append).start()
        self.addCleanup(gw.stop)
        return gw

    def _statuses(self, gw, sessions):
        host, port = gw.address
        out = []
        for _ in range(sessions):
            r = run_session(host, port, self.pk, records=2)
            out += [st for _, st in r["acks"]]
        return out

    def test_without_sink_queue_fills(self):
        events = []
        gw = self._gateway(events)
        st = self._statuses(gw, 3)
        self.assertEqual(st[:3], [P.ACK_ACCEPTED] * 3)
        self.assertEqual(st[3:], [P.ACK_QUEUE_FULL] * 3)

    def test_sink_drains_queue(self):
        events = []
        gw = self._gateway(events)
        sink = QueueSink(gw).start()
        statuses = []
        for _ in range(5):
            statuses += self._statuses(gw, 1)
            deadline = time.monotonic() + 2
            while not gw.queue.empty() and time.monotonic() < deadline:
                time.sleep(0.01)
        sink.stop()
        self.assertEqual(statuses, [P.ACK_ACCEPTED] * 10)
        self.assertEqual(sink.consumed, 10)
        sinks = [e for e in events if e["event"] == "sink"]
        self.assertEqual(len(sinks), 10)
        self.assertTrue(all("queue_depth_after" in e for e in sinks))


if __name__ == "__main__":
    unittest.main()
