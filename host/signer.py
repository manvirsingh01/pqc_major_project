"""Offline firmware signer (and gateway key generator).

  python -m host.signer keygen .secrets/gateway
  python -m host.signer sign --key .secrets/fw-signer --image app.bin --target esp32-devkitc \\
                             --version 3 --out app.manifest
  python -m host.signer pubkey-c .secrets/gateway/public.key gateway_pk   (C array for firmware)

keygen refuses to overwrite an existing key: a fresh key is a deliberate act.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from . import crypto
from .manifest import Manifest, SIG_CONTEXT, hash_file, key_id


def keygen(directory: Path) -> Path:
    directory = Path(directory)
    pub, sec = directory / "public.key", directory / "secret.key"
    if pub.exists() or sec.exists():
        raise SystemExit(f"refusing to overwrite existing key in {directory}")
    directory.mkdir(parents=True, exist_ok=True)
    pk, sk = crypto.load().sig_keypair()
    fd = os.open(sec, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(sk)
    with open(pub, "xb") as f:
        f.write(pk)
    return pub


def load_secret(directory: Path) -> tuple[bytes, bytes]:
    directory = Path(directory)
    sk = (directory / "secret.key").read_bytes()
    pk = (directory / "public.key").read_bytes()
    if len(sk) != crypto.SIG_SK or len(pk) != crypto.SIG_PK:
        raise SystemExit(f"{directory}: not an ML-DSA-44 key pair")
    return pk, sk


def sign_image(image: Path, pk: bytes, sk: bytes, target: str, version: int) -> Manifest:
    digest, n = hash_file(image)
    m = Manifest(target, version, n, digest, key_id(pk))
    sig = crypto.load().sign(m.body(), sk, SIG_CONTEXT)
    return Manifest(target, version, n, digest, key_id(pk), sig)


def c_array(data: bytes, name: str) -> str:
    rows = [", ".join(f"0x{b:02x}" for b in data[i:i + 12]) for i in range(0, len(data), 12)]
    return (f"static const unsigned char {name}[{len(data)}] = {{\n    " + ",\n    ".join(rows) + "\n};\n")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m host.signer", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    k = sub.add_parser("keygen", help="create an ML-DSA-44 key pair directory")
    k.add_argument("dir", type=Path)
    s = sub.add_parser("sign", help="sign a firmware image")
    s.add_argument("--key", type=Path, required=True, help="key directory")
    s.add_argument("--image", type=Path, required=True)
    s.add_argument("--target", required=True)
    s.add_argument("--version", type=int, required=True)
    s.add_argument("--out", type=Path, required=True)
    c = sub.add_parser("pubkey-c", help="print a public key as a C array")
    c.add_argument("pubkey", type=Path)
    c.add_argument("name")
    a = ap.parse_args(argv)
    if a.cmd == "keygen":
        print(f"wrote {keygen(a.dir)} (secret key next to it, mode 0600)")
    elif a.cmd == "sign":
        pk, sk = load_secret(a.key)
        m = sign_image(a.image, pk, sk, a.target, a.version)
        a.out.write_bytes(m.encode())
        print(f"signed {a.image} ({m.image_len} bytes) target={m.target} version={m.version} "
              f"key_id={m.key_id.hex()} -> {a.out} ({len(m.encode())} bytes)")
    elif a.cmd == "pubkey-c":
        sys.stdout.write(c_array(a.pubkey.read_bytes(), a.name))
    return 0


if __name__ == "__main__":
    sys.exit(main())
