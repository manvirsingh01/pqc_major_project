"""Test device peer: one session, N telemetry records, encrypted ACKs.

  python -m host.device --gateway-pk .secrets/gateway/public.key [--host 127.0.0.1] [--port 8765]
"""
from __future__ import annotations

import argparse
import json
import socket
import sys
import time
from pathlib import Path

from . import crypto
from . import protocol as P


def run_session(host: str, port: int, gateway_pk: bytes, records: int = 1, timeout: float = 10.0) -> dict:
    lib = crypto.load()
    t0 = time.perf_counter()
    with socket.create_connection((host, port), timeout=timeout) as s:
        s.settimeout(timeout)
        ch = P.device_connect(s, gateway_pk, lib)
        t_hs = time.perf_counter()
        acks = []
        for i in range(records):
            body = json.dumps({"sensor": "synthetic", "i": i, "temp_c": 21.5 + i * 0.1}).encode()
            s.sendall(ch.seal(P.telemetry(body)).encode())
            frame, _ = P.read_frame(s)
            kind, ack_body = P.parse_record(ch.open(frame))
            if kind != P.REC_ACK:
                raise P.ProtocolError("expected ACK")
            acks.append(P.parse_ack(ack_body))
        ch.close()
    t1 = time.perf_counter()
    return {"session_id": ch.session_id.hex(), "handshake_ms": round((t_hs - t0) * 1e3, 3),
            "total_ms": round((t1 - t0) * 1e3, 3), "acks": acks,
            "all_accepted": all(st == P.ACK_ACCEPTED for _, st in acks) and len(acks) == records}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m host.device", description=__doc__.split("\n\n")[0])
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--gateway-pk", type=Path, default=Path(".secrets/gateway/public.key"))
    ap.add_argument("--records", type=int, default=1)
    a = ap.parse_args(argv)
    r = run_session(a.host, a.port, a.gateway_pk.read_bytes(), a.records)
    print(json.dumps(r))
    return 0 if r["all_accepted"] else 1


if __name__ == "__main__":
    sys.exit(main())
