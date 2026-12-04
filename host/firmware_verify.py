"""Host-side firmware manifest/image verifier.

  python -m host.firmware_verify --pubkey trusted.pub --manifest app.manifest --image app.bin \\
                                 --target esp32-devkitc --min-version 2

Produces a DECISION only (exit 0 = accept, 1 = reject). It does not activate
an image, touch secure boot or persist a rollback counter: OTA activation and
hardware-backed rollback protection are out of scope (docs/ARCHITECTURE.md).
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import sys
from dataclasses import dataclass
from pathlib import Path

from . import crypto
from .manifest import CHUNK, Manifest, ManifestError, SIG_CONTEXT, key_id


@dataclass(frozen=True)
class Decision:
    accepted: bool
    reason: str
    version: int | None = None


def verify(manifest_bytes: bytes, image_path: Path, trusted_pk: bytes, target: str,
           min_version: int = 0) -> Decision:
    try:
        m = Manifest.decode(manifest_bytes)
    except ManifestError as e:
        return Decision(False, f"malformed manifest: {e}")
    # 1. Signature against the trusted key (before trusting any field).
    if not hmac.compare_digest(m.key_id, key_id(trusted_pk)):
        return Decision(False, "manifest signed by an untrusted key id", m.version)
    if not crypto.load().verify(m.signature, m.body(), trusted_pk, SIG_CONTEXT):
        return Decision(False, "manifest signature invalid", m.version)
    # 2. Policy.
    if m.target != target:
        return Decision(False, f"target mismatch ({m.target!r} != {target!r})", m.version)
    if m.version < min_version:
        return Decision(False, f"version {m.version} below minimum {min_version} (rollback)", m.version)
    # 3. Streaming digest (1 KiB chunks, as on the MCU).
    h, n = hashlib.sha256(), 0
    with open(image_path, "rb") as f:
        while chunk := f.read(CHUNK):
            h.update(chunk)
            n += len(chunk)
    if n != m.image_len:
        return Decision(False, f"image length {n} != manifest {m.image_len}", m.version)
    if not hmac.compare_digest(h.digest(), m.digest):
        return Decision(False, "image digest mismatch", m.version)
    return Decision(True, "valid", m.version)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m host.firmware_verify", description=__doc__.split("\n\n")[0])
    ap.add_argument("--pubkey", type=Path, required=True)
    ap.add_argument("--manifest", type=Path, required=True)
    ap.add_argument("--image", type=Path, required=True)
    ap.add_argument("--target", required=True)
    ap.add_argument("--min-version", type=int, default=0)
    a = ap.parse_args(argv)
    d = verify(a.manifest.read_bytes(), a.image, a.pubkey.read_bytes(), a.target, a.min_version)
    print(f"{'ACCEPT' if d.accepted else 'REJECT'}: {d.reason}")
    return 0 if d.accepted else 1


if __name__ == "__main__":
    sys.exit(main())
