"""C protocol (firmware/components/protocol) vs the Python reference, in-process.

Needs build/libpqc_proto.so (`make interop`, which compiles ESP-IDF's mbedTLS
source natively); skipped when it has not been built.
"""
from __future__ import annotations

import ctypes
import hashlib
import hmac
import os
import struct
import unittest
from pathlib import Path

from host import crypto
from host import protocol as P

ROOT = Path(__file__).resolve().parent.parent
LIB = ROOT / "build" / "libpqc_proto.so"

ERR = {"IO": -20, "MALFORMED": -21, "SIGNATURE": -22, "CONFIRM": -23, "AUTH": -24, "REPLAY": -25, "STATE": -27}
HS_SIZE = 16384          # >= sizeof(pqc_device_hs_t)
CH_SIZE = 256            # >= sizeof(pqc_channel_t)
HELLO_OFF = 1312 + 1632 + 26  # gateway_pk, esk, then wire = prefix || hello || reply


def _load():
    lib = ctypes.CDLL(str(LIB))
    u8p, sz = ctypes.c_char_p, ctypes.c_size_t
    lib.pqc_device_hello.argtypes = [ctypes.c_void_p, u8p]
    lib.pqc_device_on_reply.argtypes = [ctypes.c_void_p, u8p, sz, ctypes.c_void_p]
    lib.pqc_device_on_gateway_confirm.argtypes = [ctypes.c_void_p, u8p, sz, ctypes.c_void_p]
    lib.pqc_channel_seal.argtypes = [ctypes.c_void_p, u8p, sz, ctypes.c_void_p, sz, ctypes.POINTER(sz)]
    lib.pqc_channel_open.argtypes = [ctypes.c_void_p, u8p, sz, ctypes.c_void_p, sz, ctypes.POINTER(sz)]
    lib.pqc_hmac_sha256.argtypes = [u8p, sz, u8p, sz, u8p, sz, ctypes.c_void_p]
    lib.pqc_hkdf_sha256.argtypes = [u8p, sz, u8p, sz, u8p, sz, ctypes.c_void_p]
    lib.pqc_proto_strerror.restype = ctypes.c_char_p
    return lib


@unittest.skipUnless(LIB.exists(), "build/libpqc_proto.so not built (make interop)")
class TestCProtocol(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = _load()
        cls.py = crypto.load()
        cls.gpk, cls.gsk = cls.py.sig_keypair()

    # -- helpers ---------------------------------------------------------
    def handshake(self, gw_sk=None, mutate_reply=None):
        """C device <-> Python gateway, step by step. Returns (rc, c_channel, py_channel, wire)."""
        hs = ctypes.create_string_buffer(HS_SIZE)
        self.assertEqual(self.c.pqc_device_hello(hs, self.gpk), 0)
        hello = hs.raw[HELLO_OFF:HELLO_OFF + P.HEADER_LEN + P.HELLO_LEN]
        gw = P.GatewayHandshake(gw_sk or self.gsk, self.py)
        reply = gw.on_hello(hello)
        if mutate_reply:
            reply = mutate_reply(reply)
        confirm = ctypes.create_string_buffer(P.HEADER_LEN + P.CONFIRM_LEN)
        rc = self.c.pqc_device_on_reply(hs, reply, len(reply), confirm)
        wire = {"hello": hello, "reply": reply}
        if rc:
            self.assertEqual(hs.raw, b"\0" * HS_SIZE, "handshake state not wiped on failure")
            return rc, None, None, wire
        gconf, py_ch = gw.on_device_confirm(confirm.raw)
        wire.update(dconfirm=confirm.raw, gconfirm=gconf)
        ch = ctypes.create_string_buffer(CH_SIZE)
        rc = self.c.pqc_device_on_gateway_confirm(hs, gconf, len(gconf), ch)
        self.assertEqual(hs.raw, b"\0" * HS_SIZE, "handshake state not wiped")
        return rc, ch, py_ch, wire

    def c_seal(self, ch, pt: bytes) -> bytes:
        out = ctypes.create_string_buffer(len(pt) + P.RECORD_OVERHEAD)
        n = ctypes.c_size_t()
        self.assertEqual(self.c.pqc_channel_seal(ch, pt, len(pt), out, len(out), ctypes.byref(n)), 0)
        return out.raw[:n.value]

    def c_open(self, ch, frame: bytes):
        out = ctypes.create_string_buffer(max(1, len(frame)))
        n = ctypes.c_size_t()
        rc = self.c.pqc_channel_open(ch, frame, len(frame), out, len(out), ctypes.byref(n))
        return rc, out.raw[:n.value] if rc == 0 else None

    # -- tests -----------------------------------------------------------
    def test_handshake_sizes_and_session(self):
        rc, ch, py_ch, w = self.handshake()
        self.assertEqual(rc, 0)
        self.assertEqual(len(w["hello"]), 856)
        self.assertEqual(sum(map(len, w.values())), P.HANDSHAKE_BYTES)  # 4208
        hello = P.decode_frame(w["hello"])
        self.assertEqual((hello.version, hello.type, struct.unpack(">H", hello.payload[:2])[0]), (1, 1, P.SUITE))
        self.assertEqual(ch.raw[:16], py_ch.session_id)

    def test_records_both_directions(self):
        rc, ch, py_ch, _ = self.handshake()
        self.assertEqual(rc, 0)
        for i in range(3):
            pt = P.telemetry(f'{{"i":{i}}}'.encode())
            frame = self.c_seal(ch, pt)
            self.assertEqual(len(frame), len(pt) + P.RECORD_OVERHEAD)
            self.assertEqual(py_ch.open(P.decode_frame(frame)), pt)
            back = py_ch.seal(P.ack(i, P.ACK_ACCEPTED)).encode()
            self.assertEqual(self.c_open(ch, back), (0, P.ack(i, P.ACK_ACCEPTED)))

    def test_replay_and_tamper_rejected_counter_not_advanced(self):
        rc, ch, py_ch, _ = self.handshake()
        self.assertEqual(rc, 0)
        f0 = py_ch.seal(b"\x02first").encode()
        self.assertEqual(self.c_open(ch, f0)[0], 0)
        self.assertEqual(self.c_open(ch, f0)[0], ERR["REPLAY"])
        f1 = bytearray(py_ch.seal(b"\x02second").encode())
        f1[-1] ^= 1
        self.assertEqual(self.c_open(ch, bytes(f1))[0], ERR["AUTH"])
        f1[-1] ^= 1  # the genuine seq-1 record must still be accepted
        self.assertEqual(self.c_open(ch, bytes(f1)), (0, b"\x02second"))

    def test_python_rejects_tampered_c_record(self):
        rc, ch, py_ch, _ = self.handshake()
        frame = bytearray(self.c_seal(ch, b"\x01x"))
        frame[P.HEADER_LEN + 8] ^= 0x80
        with self.assertRaises(P.ProtocolError):
            py_ch.open(P.decode_frame(bytes(frame)))

    def test_bad_signature_rejected_before_decaps(self):
        def flip(r):
            r = bytearray(r)
            r[-5] ^= 1
            return bytes(r)
        self.assertEqual(self.handshake(mutate_reply=flip)[0], ERR["SIGNATURE"])

    def test_wrong_gateway_key_rejected(self):
        _, other_sk = self.py.sig_keypair()
        self.assertEqual(self.handshake(gw_sk=other_sk)[0], ERR["SIGNATURE"])

    def test_malformed_replies(self):
        def bad_sid(r):
            return r[:2] + bytes(16) + r[18:]
        def bad_suite(r):
            return r[:22] + b"\x00\x02" + r[24:]
        def truncated(r):
            return r[:-1]
        for m in (bad_sid, bad_suite, truncated):
            with self.subTest(m.__name__):
                self.assertIn(self.handshake(mutate_reply=m)[0], (ERR["MALFORMED"], ERR["SIGNATURE"]))
        self.assertEqual(self.handshake(mutate_reply=bad_sid)[0], ERR["MALFORMED"])

    def test_hmac_hkdf_byte_match(self):
        key, salt, ikm, info = os.urandom(32), os.urandom(32), os.urandom(32), P.LABEL_D2G
        out = ctypes.create_string_buffer(32)
        self.c.pqc_hmac_sha256(key, 32, b"device confirm", 14, salt, 32, out)
        self.assertEqual(out.raw, hmac.new(key, b"device confirm" + salt, hashlib.sha256).digest())
        long_key = os.urandom(100)
        self.c.pqc_hmac_sha256(long_key, 100, b"m", 1, None, 0, out)
        self.assertEqual(out.raw, hmac.new(long_key, b"m", hashlib.sha256).digest())
        self.c.pqc_hkdf_sha256(salt, 32, ikm, 32, info, len(info), out)
        self.assertEqual(out.raw, P.hkdf_expand(P.hkdf_extract(salt, ikm), info, 32))


if __name__ == "__main__":
    unittest.main()
