"""ctypes binding to build/libpqc.so (shared/crypto_adapter.c).

There is deliberately no pure-Python fallback: run `make` first. The test
library (build/libpqc_test.so, deterministic KAT entry points) is loaded
only by tests via load(test_api=True).
"""
from __future__ import annotations

import ctypes
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

KEM_PK, KEM_SK, KEM_CT, KEM_SS = 800, 1632, 768, 32
SIG_PK, SIG_SK, SIG_BYTES = 1312, 2560, 2420
P256_PK, P256_SK, P256_SS, P256_SIG = 64, 32, 32, 64

OK, ERR_FAIL, ERR_VERIFY, ERR_ARG = 0, -1, -2, -3


class CryptoError(Exception):
    pass


class Lib:
    def __init__(self, path: Path, test_api: bool):
        if not path.exists():
            raise CryptoError(f"{path} not found: run `make` first")
        self._l = ctypes.CDLL(str(path))
        self.test_api = test_api
        u8p = ctypes.c_char_p
        sz = ctypes.c_size_t
        sig = {
            "pqc_kem_keypair": [u8p, u8p],
            "pqc_kem_encaps": [u8p, u8p, u8p],
            "pqc_kem_decaps": [u8p, u8p, u8p],
            "pqc_sig_keypair": [u8p, u8p],
            "pqc_sig_sign": [u8p, u8p, sz, u8p, sz, u8p],
            "pqc_sig_verify": [u8p, sz, u8p, sz, u8p, sz, u8p],
            "pqc_p256_keypair": [u8p, u8p],
            "pqc_p256_ecdh": [u8p, u8p, u8p],
            "pqc_p256_sign": [u8p, u8p, u8p],
            "pqc_p256_verify": [u8p, u8p, u8p],
        }
        if test_api:
            sig.update({
                "pqc_kem_keypair_derand": [u8p, u8p, u8p],
                "pqc_kem_encaps_derand": [u8p, u8p, u8p, u8p],
                "pqc_sig_keypair_derand": [u8p, u8p, u8p],
                "pqc_sig_sign_internal": [u8p, u8p, sz, u8p, sz, u8p, u8p],
            })
        for name, args in sig.items():
            f = getattr(self._l, name)
            f.argtypes = args
            f.restype = ctypes.c_int
        self._l.pqc_adapter_version.restype = ctypes.c_char_p

    def version(self) -> str:
        return self._l.pqc_adapter_version().decode()

    @staticmethod
    def _check(rc: int, what: str) -> None:
        if rc != OK:
            raise CryptoError(f"{what} failed ({rc})")

    # ---- ML-KEM-512 ----
    def kem_keypair(self) -> tuple[bytes, bytes]:
        pk, sk = ctypes.create_string_buffer(KEM_PK), ctypes.create_string_buffer(KEM_SK)
        self._check(self._l.pqc_kem_keypair(pk, sk), "kem_keypair")
        return pk.raw, sk.raw

    def kem_encaps(self, pk: bytes) -> tuple[bytes, bytes]:
        _len(pk, KEM_PK, "public key")
        ct, ss = ctypes.create_string_buffer(KEM_CT), ctypes.create_string_buffer(KEM_SS)
        self._check(self._l.pqc_kem_encaps(ct, ss, pk), "kem_encaps")
        return ct.raw, ss.raw

    def kem_decaps(self, ct: bytes, sk: bytes) -> bytes:
        _len(ct, KEM_CT, "ciphertext")
        _len(sk, KEM_SK, "secret key")
        ss = ctypes.create_string_buffer(KEM_SS)
        self._check(self._l.pqc_kem_decaps(ss, ct, sk), "kem_decaps")
        return ss.raw

    # ---- ML-DSA-44 ----
    def sig_keypair(self) -> tuple[bytes, bytes]:
        pk, sk = ctypes.create_string_buffer(SIG_PK), ctypes.create_string_buffer(SIG_SK)
        self._check(self._l.pqc_sig_keypair(pk, sk), "sig_keypair")
        return pk.raw, sk.raw

    def sign(self, msg: bytes, sk: bytes, ctx: bytes = b"") -> bytes:
        _len(sk, SIG_SK, "secret key")
        sig = ctypes.create_string_buffer(SIG_BYTES)
        self._check(self._l.pqc_sig_sign(sig, msg, len(msg), ctx, len(ctx), sk), "sign")
        return sig.raw

    def verify(self, sig: bytes, msg: bytes, pk: bytes, ctx: bytes = b"") -> bool:
        _len(pk, SIG_PK, "public key")
        rc = self._l.pqc_sig_verify(sig, len(sig), msg, len(msg), ctx, len(ctx), pk)
        if rc == ERR_ARG:
            raise CryptoError("verify: invalid argument")
        return rc == OK

    # ---- P-256 reference ----
    def p256_keypair(self) -> tuple[bytes, bytes]:
        pk, sk = ctypes.create_string_buffer(P256_PK), ctypes.create_string_buffer(P256_SK)
        self._check(self._l.pqc_p256_keypair(pk, sk), "p256_keypair")
        return pk.raw, sk.raw

    def p256_ecdh(self, peer_pk: bytes, sk: bytes) -> bytes:
        ss = ctypes.create_string_buffer(P256_SS)
        self._check(self._l.pqc_p256_ecdh(ss, peer_pk, sk), "p256_ecdh")
        return ss.raw

    def p256_sign(self, digest: bytes, sk: bytes) -> bytes:
        _len(digest, 32, "digest")
        sig = ctypes.create_string_buffer(P256_SIG)
        self._check(self._l.pqc_p256_sign(sig, digest, sk), "p256_sign")
        return sig.raw

    def p256_verify(self, sig: bytes, digest: bytes, pk: bytes) -> bool:
        return self._l.pqc_p256_verify(sig, digest, pk) == OK

    # ---- KAT-only deterministic entry points ----
    def kem_keypair_derand(self, coins: bytes) -> tuple[bytes, bytes]:
        self._need_test()
        pk, sk = ctypes.create_string_buffer(KEM_PK), ctypes.create_string_buffer(KEM_SK)
        self._check(self._l.pqc_kem_keypair_derand(pk, sk, coins), "kem_keypair_derand")
        return pk.raw, sk.raw

    def kem_encaps_derand(self, pk: bytes, coins: bytes) -> tuple[bytes, bytes]:
        self._need_test()
        ct, ss = ctypes.create_string_buffer(KEM_CT), ctypes.create_string_buffer(KEM_SS)
        self._check(self._l.pqc_kem_encaps_derand(ct, ss, pk, coins), "kem_encaps_derand")
        return ct.raw, ss.raw

    def sig_keypair_derand(self, seed: bytes) -> tuple[bytes, bytes]:
        self._need_test()
        pk, sk = ctypes.create_string_buffer(SIG_PK), ctypes.create_string_buffer(SIG_SK)
        self._check(self._l.pqc_sig_keypair_derand(pk, sk, seed), "sig_keypair_derand")
        return pk.raw, sk.raw

    def sign_internal(self, msg: bytes, pre: bytes, rnd: bytes, sk: bytes) -> bytes:
        self._need_test()
        sig = ctypes.create_string_buffer(SIG_BYTES)
        self._check(self._l.pqc_sig_sign_internal(sig, msg, len(msg), pre, len(pre), rnd, sk),
                    "sign_internal")
        return sig.raw

    def _need_test(self):
        if not self.test_api:
            raise CryptoError("deterministic API is only in build/libpqc_test.so")


def _len(b: bytes, n: int, what: str) -> None:
    if len(b) != n:
        raise CryptoError(f"{what}: expected {n} bytes, got {len(b)}")


_cache: dict[bool, Lib] = {}


def load(test_api: bool = False) -> Lib:
    if test_api not in _cache:
        name = "libpqc_test.so" if test_api else "libpqc.so"
        path = Path(os.environ.get("PQC_LIB_DIR", ROOT / "build")) / name
        _cache[test_api] = Lib(path, test_api)
    return _cache[test_api]
