"""Socket-level interop: the C device (build/c_device) against the Python gateway.

  python3 scripts/check_c_interop.py        (after `make interop` builds build/c_device)

Checks, over real loopback TCP:
  1. C device completes the handshake with host/gateway.py and gets an
     encrypted "queued" ACK for every telemetry record;
  2. a deliberately interrupted session (hello, then close) is logged by the
     gateway as a session error and the next fresh session succeeds;
  3. a gateway holding a different ML-DSA key is rejected by the C device
     with "gateway signature invalid".
Uses throwaway in-memory gateway keys; nothing is written to .secrets/ or results/.
Exit status 0 only if all checks pass.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from host import crypto  # noqa: E402
from host.gateway import Gateway  # noqa: E402

C_DEVICE = ROOT / "build" / "c_device"


def run_device(port: int, pk_file: Path, records: int, hello_only: bool = False) -> tuple[int, dict]:
    args = [str(C_DEVICE), "127.0.0.1", str(port), str(pk_file), str(records)] + (["hello-only"] if hello_only else [])
    p = subprocess.run(args, capture_output=True, text=True, timeout=60)
    try:
        out = json.loads(p.stdout.strip().splitlines()[-1])
    except (IndexError, json.JSONDecodeError):
        out = {"raw_stdout": p.stdout, "stderr": p.stderr}
    return p.returncode, out


def main() -> int:
    if not C_DEVICE.exists():
        print("build/c_device missing: run `make interop`", file=sys.stderr)
        return 2
    lib = crypto.load()
    pk, sk = lib.sig_keypair()
    events: list[dict] = []
    results: dict[str, bool] = {}
    with tempfile.TemporaryDirectory() as td:
        pk_file = Path(td) / "gateway.pk"
        pk_file.write_bytes(pk)

        gw = Gateway(sk, "127.0.0.1", 0, log=events.append).start()
        port = gw.address[1]
        try:
            rc, out = run_device(port, pk_file, 5)
            print("session      :", json.dumps(out))
            results["c_device_session_5_acks"] = rc == 0 and [a[1] for a in out.get("acks", [])] == [0] * 5 \
                and [a[0] for a in out["acks"]] == list(range(5))

            rc_i, out_i = run_device(port, pk_file, 0, hello_only=True)
            rc2, out2 = run_device(port, pk_file, 1)
            time.sleep(0.3)
            print("interrupted  :", json.dumps(out_i))
            print("next session :", json.dumps(out2))
            errs = [e for e in events if e["event"] == "session_error"]
            results["interruption_logged_and_recovered"] = rc_i == 0 and bool(errs) and rc2 == 0
            gw_sids = {e["session_id"] for e in events if e["event"] == "session_established"}
            results["gateway_saw_c_session_ids"] = {out.get("session_id"), out2.get("session_id")} <= gw_sids
        finally:
            gw.stop()

        _, other_sk = lib.sig_keypair()
        gw2 = Gateway(other_sk, "127.0.0.1", 0, log=lambda e: None).start()
        try:
            rc3, out3 = run_device(gw2.address[1], pk_file, 1)
            print("wrong key    :", json.dumps(out3))
            results["wrong_gateway_key_rejected"] = rc3 != 0 and out3.get("rc") == -22
        finally:
            gw2.stop()

    for k, v in results.items():
        print(f"  {'PASS' if v else 'FAIL'}  {k}")
    ok = all(results.values())
    print("C/Python interop:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
