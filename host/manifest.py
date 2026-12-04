"""Firmware manifest format, shared by host/signer.py, host/firmware_verify.py
and the MCU verifier (firmware/components/firmware_verify/).

Binary layout (big endian):
    magic        4  b"PQFW"
    format       1  = 1
    target_len   1  1..32
    target       target_len bytes, UTF-8 (e.g. "esp32-devkitc")
    version      4  u32, monotonically increasing firmware version
    image_len    4  u32
    digest      32  SHA-256 of the image
    key_id       8  first 8 bytes of SHA-256(signer ML-DSA public key)
    sig_len      2  u16 (= 2420)
    signature    sig_len  ML-DSA-44 over every byte before sig_len, context "pqc-iot-fw-v1"
"""
from __future__ import annotations

import hashlib
import struct
from dataclasses import dataclass

MAGIC = b"PQFW"
FORMAT = 1
SIG_CONTEXT = b"pqc-iot-fw-v1"
CHUNK = 1024  # streaming hash chunk; the MCU verifier never holds the whole image


class ManifestError(Exception):
    pass


def key_id(public_key: bytes) -> bytes:
    return hashlib.sha256(public_key).digest()[:8]


@dataclass(frozen=True)
class Manifest:
    target: str
    version: int
    image_len: int
    digest: bytes
    key_id: bytes
    signature: bytes = b""

    def body(self) -> bytes:
        t = self.target.encode()
        if not 1 <= len(t) <= 32:
            raise ManifestError("target must be 1..32 bytes")
        if len(self.digest) != 32 or len(self.key_id) != 8:
            raise ManifestError("bad digest or key id length")
        return (MAGIC + bytes([FORMAT, len(t)]) + t + struct.pack(">II", self.version, self.image_len)
                + self.digest + self.key_id)

    def encode(self) -> bytes:
        return self.body() + struct.pack(">H", len(self.signature)) + self.signature

    @classmethod
    def decode(cls, data: bytes) -> "Manifest":
        if len(data) < 6 or data[:4] != MAGIC:
            raise ManifestError("not a PQFW manifest")
        if data[4] != FORMAT:
            raise ManifestError(f"unsupported manifest format {data[4]}")
        tl = data[5]
        off = 6 + tl
        if not 1 <= tl <= 32 or len(data) < off + 8 + 32 + 8 + 2:
            raise ManifestError("truncated manifest")
        target = data[6:off].decode("utf-8", errors="strict")
        version, image_len = struct.unpack(">II", data[off:off + 8])
        digest = data[off + 8:off + 40]
        kid = data[off + 40:off + 48]
        (sl,) = struct.unpack(">H", data[off + 48:off + 50])
        sig = data[off + 50:]
        if len(sig) != sl:
            raise ManifestError("signature length mismatch")
        return cls(target, version, image_len, digest, kid, sig)


def hash_file(path) -> tuple[bytes, int]:
    h, n = hashlib.sha256(), 0
    with open(path, "rb") as f:
        while chunk := f.read(CHUNK):
            h.update(chunk)
            n += len(chunk)
    return h.digest(), n
