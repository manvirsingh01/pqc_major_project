"""`make demo`: two host peers over a local socket, end to end.

1. Gateway and device run a full PQC session (ML-KEM-512 + ML-DSA-44 + HKDF + AES-256-GCM),
   exchange one protected sensor record and a protected ACK.
2. A firmware candidate is signed; the signed image is accepted, and a tampered image,
   a wrong target and a rollback are each rejected.

All keys are throwaway keys in a temporary directory (never .secrets/).
Environment: host. Nothing here is a hardware or simulation result.
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

from . import crypto, firmware_verify, protocol as P, signer
from .device import run_session
from .gateway import Gateway


def main() -> int:
    lib = crypto.load()
    print(f"crypto: {lib.version()}   environment: host")
    ok = True
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        gw_pub = signer.keygen(tmp / "gateway")
        _, gw_sk = signer.load_secret(tmp / "gateway")
        events = []
        gw = Gateway(gw_sk, "127.0.0.1", 0, log=events.append).start()
        try:
            r = run_session("127.0.0.1", gw.address[1], gw_pub.read_bytes(), records=1)
        finally:
            gw.stop()
        est = [e for e in events if e["event"] == "session_established"]
        rec = [e for e in events if e["event"] == "record"]
        print(f"[session ] established={bool(est)} handshake={r['handshake_ms']} ms "
              f"({P.HANDSHAKE_BYTES} handshake bytes, {P.RECORD_OVERHEAD} B/record overhead)")
        print(f"[record  ] telemetry queued at gateway={bool(rec and rec[0]['status'] == 'queued')} "
              f"ACK verified by device={r['all_accepted']}")
        ok &= bool(est) and r["all_accepted"]

        # Firmware signing / verification
        image = tmp / "app.bin"
        image.write_bytes(os.urandom(200 * 1024))
        signer.keygen(tmp / "fw-signer")
        pk, sk = signer.load_secret(tmp / "fw-signer")
        manifest = signer.sign_image(image, pk, sk, "esp32-devkitc", 3).encode()
        cases = [
            ("signed image", image, "esp32-devkitc", 0, True),
            ("tampered image", None, "esp32-devkitc", 0, False),
            ("wrong target", image, "nrf52840", 0, False),
            ("rollback (min version 4)", image, "esp32-devkitc", 4, False),
        ]
        tampered = tmp / "tampered.bin"
        data = bytearray(image.read_bytes())
        data[len(data) // 2] ^= 0x01
        tampered.write_bytes(bytes(data))
        for name, img, target, minv, expect in cases:
            d = firmware_verify.verify(manifest, img or tampered, pk, target, minv)
            good = d.accepted == expect
            ok &= good
            print(f"[firmware] {name:26} -> {'ACCEPT' if d.accepted else 'REJECT'} ({d.reason})"
                  f"{'' if good else '   <-- UNEXPECTED'}")
        print(f"[firmware] manifest {len(manifest)} bytes (signature {crypto.SIG_BYTES})")
    print("demo:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
