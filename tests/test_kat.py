"""Upstream known-answer tests (Phase 0 gate).

Reproduces mlkem-native's and mldsa-native's own KAT generators
(test/src/gen_KAT.c at the pinned commits) through our adapter's
deterministic entry points, and compares the SHA-256 of the output with
the kat-sha256 values in the vendored upstream META.yml files. A match
means our build of the pinned code produces upstream's exact vectors.
"""
import hashlib
import re
import unittest
from pathlib import Path

from host import crypto

ROOT = Path(__file__).resolve().parent.parent
SEED = bytes(range(32, 96))


def upstream_kat_sha256(meta: Path, name: str) -> str:
    text = meta.read_text()
    m = re.search(rf"- name: {re.escape(name)}\n(?:\s+.*\n)*?\s+kat-sha256: ([0-9a-f]{{64}})", text)
    if not m:
        raise AssertionError(f"no kat-sha256 for {name} in {meta}")
    return m.group(1)


def shake256(data: bytes, n: int) -> bytes:
    return hashlib.shake_256(data).digest(n)


class TestUpstreamKAT(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = crypto.load(test_api=True)

    def test_mlkem512_kat(self):
        lib = self.lib
        out = []
        coins = shake256(SEED, 96)
        for _ in range(100):
            coins = shake256(coins, 96)
            pk, sk = lib.kem_keypair_derand(coins[:64])
            out.append(f"pk = {pk.hex()}\n")
            out.append(f"sk = {sk.hex()}\n")
            ct, ss1 = lib.kem_encaps_derand(pk, coins[64:96])
            out.append(f"ct = {ct.hex()}\n")
            ss2 = lib.kem_decaps(ct, sk)
            self.assertEqual(ss1, ss2)
            out.append(f"ss = {ss1.hex()}\n")
        got = hashlib.sha256("".join(out).encode()).hexdigest()
        want = upstream_kat_sha256(ROOT / "third_party/mlkem-native/META.yml", "ML-KEM-512")
        self.assertEqual(got, want, "ML-KEM-512 output differs from upstream KAT")

    def test_mldsa44_kat(self):
        lib = self.lib
        clen = 32 + 32 + 2048
        out = []
        coins = shake256(SEED, clen)
        i = 0
        while i < 2048:
            coins = shake256(coins, clen)
            m = coins[64:64 + i]
            pk, sk = lib.sig_keypair_derand(coins[:32])
            out.append(pk.hex() + "\n")
            out.append(sk.hex() + "\n")
            sig = lib.sign_internal(m, b"\x00\x00", coins[32:64], sk)
            out.append(sig.hex() + "\n")
            self.assertTrue(lib.verify(sig, m, pk), "upstream KAT signature must verify")
            i = 1 if i == 0 else i << 2
        got = hashlib.sha256("".join(out).encode()).hexdigest()
        want = upstream_kat_sha256(ROOT / "third_party/mldsa-native/META.yml", "ML-DSA-44")
        self.assertEqual(got, want, "ML-DSA-44 output differs from upstream KAT")

    def test_production_library_has_no_deterministic_api(self):
        prod = crypto.load(test_api=False)
        with self.assertRaises(crypto.CryptoError):
            prod.kem_keypair_derand(bytes(64))
        with self.assertRaises(AttributeError):
            prod._l.pqc_kem_keypair_derand  # noqa: B018 - symbol must not exist


class TestAdapter(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = crypto.load()

    def test_kem_roundtrip_and_implicit_rejection(self):
        pk, sk = self.lib.kem_keypair()
        self.assertEqual((len(pk), len(sk)), (800, 1632))
        ct, ss = self.lib.kem_encaps(pk)
        self.assertEqual((len(ct), len(ss)), (768, 32))
        self.assertEqual(self.lib.kem_decaps(ct, sk), ss)
        bad = bytes([ct[0] ^ 1]) + ct[1:]
        self.assertNotEqual(self.lib.kem_decaps(bad, sk), ss)

    def test_sig_context_and_tamper(self):
        pk, sk = self.lib.sig_keypair()
        sig = self.lib.sign(b"manifest", sk, b"pqc-iot-v1")
        self.assertEqual(len(sig), 2420)
        self.assertTrue(self.lib.verify(sig, b"manifest", pk, b"pqc-iot-v1"))
        self.assertFalse(self.lib.verify(sig, b"manifest", pk, b"other-context"))
        self.assertFalse(self.lib.verify(sig, b"manifesT", pk, b"pqc-iot-v1"))
        self.assertFalse(self.lib.verify(sig[:-1] + bytes([sig[-1] ^ 1]), b"manifest", pk, b"pqc-iot-v1"))
        self.assertFalse(self.lib.verify(sig[:-1], b"manifest", pk, b"pqc-iot-v1"))
        with self.assertRaises(crypto.CryptoError):
            self.lib.sign(b"m", sk, b"x" * 256)

    def test_p256_reference(self):
        d = hashlib.sha256(b"image").digest()
        pk, sk = self.lib.p256_keypair()
        sig = self.lib.p256_sign(d, sk)
        self.assertTrue(self.lib.p256_verify(sig, d, pk))
        self.assertFalse(self.lib.p256_verify(sig, hashlib.sha256(b"imagE").digest(), pk))
        a, b = self.lib.p256_keypair(), self.lib.p256_keypair()
        self.assertEqual(self.lib.p256_ecdh(a[0], b[1]), self.lib.p256_ecdh(b[0], a[1]))


if __name__ == "__main__":
    unittest.main()
