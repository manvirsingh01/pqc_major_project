"""Gateway: TCP server that terminates PQC sessions from devices.

  python -m host.gateway --key .secrets/gateway [--bind 0.0.0.0] [--port 8765]

Bounded concurrent workers (excess connections are closed at once), 10 s
socket timeouts. Each telemetry record goes into a bounded volatile queue; the
encrypted ACK means "accepted into the gateway queue", NOT broker delivery.
Events are printed as JSON lines.

Something must consume that queue, or after `queue_size` records every ACK
becomes QUEUE_FULL (the first simulated net run hit exactly this: 64 accepted,
then 1046 refused). `QueueSink` is that consumer: a local stand-in for the
broker that takes records off the queue and logs a `sink` event for each. It is
a log, not a broker; it says nothing about upstream delivery. The CLI starts it
unless `--no-sink` is given (which keeps the old behaviour for backpressure tests).
"""
from __future__ import annotations

import argparse
import json
import queue
import socket
import sys
import threading
import time
from pathlib import Path

from . import crypto
from . import protocol as P
from .signer import load_secret


class Gateway:
    def __init__(self, sk: bytes, bind: str = "127.0.0.1", port: int = 8765, max_workers: int = 4,
                 queue_size: int = 64, timeout: float = 10.0, log=None):
        self.sk = sk
        self.lib = crypto.load()
        self.timeout = timeout
        self.queue: queue.Queue = queue.Queue(maxsize=queue_size)
        self._slots = threading.BoundedSemaphore(max_workers)
        self._log = log or (lambda ev: print(json.dumps(ev), flush=True))
        self._sock = socket.create_server((bind, port), reuse_port=False)
        self._sock.settimeout(0.5)
        self.address = self._sock.getsockname()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def log(self, event: str, **kw) -> None:
        self._log({"ts": round(time.time(), 3), "event": event, **kw})

    def start(self) -> "Gateway":
        self._thread = threading.Thread(target=self.serve_forever, name="gateway", daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(5)
        self._sock.close()

    def serve_forever(self) -> None:
        self.log("listening", host=self.address[0], port=self.address[1])
        while not self._stop.is_set():
            try:
                conn, peer = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            if not self._slots.acquire(blocking=False):
                self.log("rejected_busy", peer=f"{peer[0]}:{peer[1]}")
                conn.close()
                continue
            threading.Thread(target=self._handle, args=(conn, peer), daemon=True).start()

    def _handle(self, conn: socket.socket, peer) -> None:
        sid = None
        t0 = time.perf_counter()
        try:
            conn.settimeout(self.timeout)
            ch = P.gateway_accept(conn, self.sk, self.lib)
            sid = ch.session_id.hex()
            self.log("session_established", peer=f"{peer[0]}:{peer[1]}", session_id=sid,
                     handshake_ms=round((time.perf_counter() - t0) * 1e3, 3))
            while True:
                try:
                    frame, _ = P.read_frame(conn)
                except P.ProtocolError as e:
                    if str(e) == "connection closed":
                        break
                    raise
                kind, body = P.parse_record(ch.open(frame))
                seq = ch.last_recv_seq
                if kind != P.REC_TELEMETRY:
                    raise P.ProtocolError(f"unexpected record kind {kind}")
                try:
                    self.queue.put_nowait({"session_id": sid, "seq": seq, "body": body})
                    status = P.ACK_ACCEPTED
                except queue.Full:
                    status = P.ACK_QUEUE_FULL
                conn.sendall(ch.seal(P.ack(seq, status)).encode())
                self.log("record", session_id=sid, seq=seq, bytes=len(body),
                         status="queued" if status == P.ACK_ACCEPTED else "queue_full")
            self.log("session_closed", session_id=sid)
        except (P.ProtocolError, OSError, crypto.CryptoError) as e:
            self.log("session_error", session_id=sid, peer=f"{peer[0]}:{peer[1]}", error=str(e))
        finally:
            conn.close()
            self._slots.release()


class QueueSink:
    """Drains Gateway.queue in a background thread (local stand-in for a broker).

    Every consumed record is logged as event "sink" with the queue depth seen
    after the take, so a run's evidence shows the queue never silently filled.
    """

    def __init__(self, gw: Gateway, log=None):
        self.gw = gw
        self._log = log or gw._log
        self.consumed = 0
        self.max_depth = 0
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> "QueueSink":
        self._thread = threading.Thread(target=self._run, name="gateway-sink", daemon=True)
        self._thread.start()
        return self

    def _run(self) -> None:
        while not (self._stop.is_set() and self.gw.queue.empty()):
            try:
                item = self.gw.queue.get(timeout=0.2)
            except queue.Empty:
                continue
            depth = self.gw.queue.qsize()
            self.consumed += 1
            self.max_depth = max(self.max_depth, depth + 1)
            self._log({"ts": round(time.time(), 3), "event": "sink", "session_id": item["session_id"],
                       "seq": item["seq"], "bytes": len(item["body"]), "queue_depth_after": depth})
            self.gw.queue.task_done()

    def stop(self) -> None:
        """Stop after draining whatever is still queued."""
        self._stop.set()
        if self._thread:
            self._thread.join(5)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m host.gateway", description=__doc__.split("\n\n")[0])
    ap.add_argument("--key", type=Path, default=Path(".secrets/gateway"), help="gateway key directory")
    ap.add_argument("--bind", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--max-workers", type=int, default=4)
    ap.add_argument("--no-sink", action="store_true",
                    help="do not drain the queue (ACKs turn QUEUE_FULL once it fills)")
    a = ap.parse_args(argv)
    _, sk = load_secret(a.key)
    gw = Gateway(sk, a.bind, a.port, a.max_workers)
    sink = None if a.no_sink else QueueSink(gw).start()
    try:
        gw.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if sink:
            sink.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
