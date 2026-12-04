"""Firmware signing/verification: Python signer <-> C verifier interop, fixture, key safety."""
import ctypes
import hashlib
import re
import tempfile
import unittest
from pathlib import Path

from host import crypto, firmware_verify, signer
from host.manifest import Manifest, SIG_CONTEXT, key_id
from scripts import generate_fixture as G

ROOT = Path(__file__).resolve().parent.parent
ACCEPT, MALFORMED, KEY_ID, SIGNATURE, TARGET, ROLLBACK, LENGTH, DIGEST = 0, -10, -11, -12, -13, -14, -15, -16


def c_verify(lib, manifest: bytes, pk: bytes, target: str, minv: int, image: bytes) -> int:
    f = lib._l.pqc_fw_verify_buffer
    f.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint32,
                  ctypes.c_char_p, ctypes.c_size_t]
    f.restype = ctypes.c_int
    return f(manifest, len(manifest), pk, target.encode(), minv, image, len(image))


def signed(lib, pk, sk, image: bytes, target="esp32", version=3) -> bytes:
    m = Manifest(target, version, len(image), hashlib.sha256(image).digest(), key_id(pk))
    return Manifest(target, version, len(image), m.digest, m.key_id, lib.sign(m.body(), sk, SIG_CONTEXT)).encode()


class TestCVerifier(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = crypto.load(test_api=True)
        cls.pk, cls.sk = cls.lib.sig_keypair()
        cls.image = G.image_bytes(1234, 5000)  # not a multiple of the 1 KiB chunk
        cls.man = signed(cls.lib, cls.pk, cls.sk, cls.image)

    def test_accept_and_rejections(self):
        L, pk, img, man = self.lib, self.pk, self.image, self.man
        self.assertEqual(c_verify(L, man, pk, "esp32", 0, img), ACCEPT)
        bad = bytearray(img)
        bad[len(bad) // 2] ^= 1
        self.assertEqual(c_verify(L, man, pk, "esp32", 0, bytes(bad)), DIGEST)
        self.assertEqual(c_verify(L, man, pk, "esp32", 0, img[:-1]), LENGTH)
        self.assertEqual(c_verify(L, man, pk, "esp32", 0, img + b"x"), LENGTH)
        self.assertEqual(c_verify(L, man, pk, "esp32s3", 0, img), TARGET)
        self.assertEqual(c_verify(L, man, pk, "esp3", 0, img), TARGET)
        self.assertEqual(c_verify(L, man, pk, "esp32", 4, img), ROLLBACK)
        other_pk, _ = L.sig_keypair()
        self.assertEqual(c_verify(L, man, other_pk, "esp32", 0, img), KEY_ID)
        sigflip = man[:-1] + bytes([man[-1] ^ 1])
        self.assertEqual(c_verify(L, sigflip, pk, "esp32", 0, img), SIGNATURE)
        fieldflip = bytearray(man)
        fieldflip[12] ^= 1  # inside version/length: signature must catch it
        self.assertEqual(c_verify(L, bytes(fieldflip), pk, "esp32", 0, img), SIGNATURE)
        self.assertEqual(c_verify(L, man[:-1], pk, "esp32", 0, img), MALFORMED)
        self.assertEqual(c_verify(L, b"XXXX" + man[4:], pk, "esp32", 0, img), MALFORMED)

    def test_python_and_c_agree(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "img.bin"
            p.write_bytes(self.image)
            self.assertTrue(firmware_verify.verify(self.man, p, self.pk, "esp32").accepted)
            p.write_bytes(self.image[:-1] + bytes([self.image[-1] ^ 1]))
            self.assertFalse(firmware_verify.verify(self.man, p, self.pk, "esp32").accepted)

    def test_c_and_python_image_streams_match(self):
        f = self.lib._l.bench_fixture_image
        f.argtypes = [ctypes.c_uint32, ctypes.c_char_p, ctypes.c_size_t]
        f.restype = None
        buf = ctypes.create_string_buffer(4099)
        f(G.SEED, buf, 4099)
        self.assertEqual(buf.raw, G.image_bytes(G.SEED, 4099))


class TestCommittedFixture(unittest.TestCase):
    def test_fixture_verifies(self):
        path = ROOT / "firmware" / "main" / "fixture.h"
        if not path.exists():
            self.skipTest("fixture.h not generated yet")
        text = path.read_text()

        def arr(name):
            body = re.search(rf"{name}\[\d+\] = {{(.*?)}};", text, re.S).group(1)
            return bytes(int(x, 16) for x in re.findall(r"0x([0-9a-f]{2})", body))

        def define(name):
            return re.search(rf"#define {name} (\S+)", text).group(1)

        lib = crypto.load(test_api=True)
        n = int(define("FIXTURE_IMAGE_LEN").rstrip("u"))
        seed = int(define("FIXTURE_IMAGE_SEED").rstrip("u"), 16)
        img = G.image_bytes(seed, n)
        self.assertEqual(hashlib.sha256(img).hexdigest(), define("FIXTURE_IMAGE_SHA256").strip('"'))
        target = define("FIXTURE_TARGET").strip('"')
        minv = int(define("FIXTURE_MIN_VERSION").rstrip("u"))
        self.assertEqual(c_verify(lib, arr("fixture_manifest"), arr("fixture_pk"), target, minv, img), ACCEPT)
        self.assertNotIn("secret", re.sub(r"/\*.*?\*/", "", text, flags=re.S).lower())


class TestKeySafety(unittest.TestCase):
    def test_keygen_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            pub = signer.keygen(Path(d) / "k")
            before = (Path(d) / "k" / "secret.key").read_bytes()
            self.assertEqual(len(pub.read_bytes()), crypto.SIG_PK)
            self.assertEqual((Path(d) / "k" / "secret.key").stat().st_mode & 0o777, 0o600)
            with self.assertRaises(SystemExit):
                signer.keygen(Path(d) / "k")
            self.assertEqual((Path(d) / "k" / "secret.key").read_bytes(), before)

    def test_generate_fixture_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "fixture.h"
            out.write_text("existing")
            self.assertEqual(G.main(["--out", str(out)]), 1)
            self.assertEqual(out.read_text(), "existing")


if __name__ == "__main__":
    unittest.main()
