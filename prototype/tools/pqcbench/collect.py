"""Capture a benchmark run from a board's serial port (or from stdin for the
host build) into results/raw/<board>-<timestamp>.jsonl.

  python3 tools/collect.py --port /dev/cu.usbmodem1101 --board nucleo_f446re
  build/host/pqcbench | python3 tools/collect.py --stdin --board host
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time
from pathlib import Path

from .records import parse_line


def summarize(rec: dict) -> str | None:
    t = rec["t"]
    if t == "hello":
        return (f"board={rec.get('board')} arch={rec.get('arch')} cpu={rec.get('cpu_hz', 0) / 1e6:.0f} MHz "
                f"timer={rec.get('timer')} stack={rec.get('stack_bytes')} B")
    if t == "op":
        return (f"{rec['alg']:12} {rec['op']:8} {rec['mean_ns'] / 1e6:10.3f} ms  stack {rec['stack']:6} B  "
                f"ok {rec['ok']}/{rec['n']}")
    if t in ("alg", "session", "fw") and rec.get("status") not in (None, "ok"):
        return f"{t} {rec.get('alg') or rec.get('suite')}: {rec.get('status')} {rec.get('reason', '')}"
    if t == "session":
        return f"session {rec['suite']} ({rec['mode']}) {rec['mean_ns'] / 1e6:.3f} ms, tx {rec['tx_bytes']} B"
    if t == "fw":
        return f"fw-verify {rec['alg']} {rec['total_mean_ns'] / 1e6:.3f} ms for {rec['image_bytes']} B"
    if t == "done":
        return f"done, failures={rec['failures']}"
    if t == "error":
        return f"ERROR {rec}"
    return None


def lines_from_serial(port: str, baud: int, reset: bool, kick_after: float):
    try:
        import serial  # pyserial
    except ImportError:
        raise SystemExit("pyserial is required: pip install -r tools/requirements.txt")
    s = serial.Serial(port, baud, timeout=0.5)
    if reset:
        # ESP32 dev boards: RTS -> EN (reset), DTR -> IO0. Nucleo/Pico ignore this.
        s.dtr = False
        s.rts = True
        time.sleep(0.1)
        s.rts = False
    started = time.monotonic()
    kicked = False
    buf = b""
    while True:
        chunk = s.read(512)
        if chunk:
            buf += chunk
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                yield line.decode("utf-8", errors="replace")
        elif not kicked and kick_after and time.monotonic() - started > kick_after:
            s.write(b"r")  # the firmware reruns on 'r'
            kicked = True


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--port", help="serial port")
    src.add_argument("--stdin", action="store_true", help="read from standard input")
    ap.add_argument("--board", help="board name for the file (default: from the hello record)")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--reset", action="store_true", help="pulse RTS to reset the board first")
    ap.add_argument("--kick-after", type=float, default=8.0,
                    help="send 'r' if nothing arrives within this many seconds (0 = never)")
    ap.add_argument("--timeout", type=float, default=3600.0, help="give up after this many seconds")
    ap.add_argument("--out-dir", type=Path, default=Path("results/raw"))
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args(argv)

    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    a.out_dir.mkdir(parents=True, exist_ok=True)
    tmp = a.out_dir / f".capture-{stamp}.jsonl"
    board = a.board
    got_hello = done = False
    deadline = time.monotonic() + a.timeout
    source = sys.stdin if a.stdin else lines_from_serial(a.port, a.baud, a.reset, a.kick_after)

    with open(tmp, "w") as f:
        f.write(json.dumps({"t": "collect", "board": a.board, "port": a.port or "stdin",
                            "captured_at": dt.datetime.now().isoformat(timespec="seconds")}) + "\n")
        for line in source:
            rec = parse_line(line)
            if rec is None:
                if line.strip() and not a.quiet:
                    print(f"  | {line.rstrip()}", file=sys.stderr)
            else:
                if rec["t"] == "hello":
                    got_hello = True
                    board = board or rec.get("board")
                if got_hello:
                    f.write(json.dumps(rec, separators=(",", ":")) + "\n")
                    f.flush()
                msg = summarize(rec)
                if msg and not a.quiet:
                    print(msg, file=sys.stderr)
                if rec["t"] == "done" and got_hello:
                    done = True
                    break
            if time.monotonic() > deadline:
                print("timeout", file=sys.stderr)
                break

    out = a.out_dir / f"{board or 'unknown'}-{stamp}.jsonl"
    tmp.rename(out)
    print(f"wrote {out}" + ("" if done else " (INCOMPLETE: no 'done' record)"), file=sys.stderr)
    return 0 if done else 1
