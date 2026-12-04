"""Wire-protocol tests: sizes, handshake, records, replay/tamper handling."""
import socket
import struct
import threading
import unittest

from host import crypto, protocol as P


class TestSizes(unittest.TestCase):
    def test_documented_sizes(self):
        self.assertEqual(P.HEADER_LEN, 22)
        self.assertEqual(P.HELLO_LEN, 834)
        self.assertEqual(P.REPLY_LEN, 3222)
        self.assertEqual(P.HANDSHAKE_BYTES, 4208)
        self.assertEqual(P.RECORD_OVERHEAD, 46)


class TestFraming(unittest.TestCase):
    def test_roundtrip(self):
        f = P.Frame(P.T_RECORD, bytes(16), b"abc")
        self.assertEqual(P.decode_frame(f.encode()), f)

    def test_rejects_bad_version_type_and_size(self):
        good = P.Frame(P.T_HELLO, bytes(16), b"x").encode()
        with self.assertRaises(P.ProtocolError):
            P.decode_frame(b"\x02" + good[1:])
        with self.assertRaises(P.ProtocolError):
            P.decode_frame(good[:1] + b"\x09" + good[2:])
        with self.assertRaises(P.ProtocolError):
            P.decode_header(P.HEADER.pack(1, 1, bytes(16), 4097))
        with self.assertRaises(P.ProtocolError):
            P.Frame(P.T_RECORD, bytes(16), bytes(4097)).encode()
        with self.assertRaises(P.ProtocolError):
            P.decode_frame(good + b"extra")


class TestHandshake(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = crypto.load()
        cls.gpk, cls.gsk = cls.lib.sig_keypair()

    def handshake(self, gpk=None):
        dev = P.DeviceHandshake(gpk or self.gpk, self.lib)
        gw = P.GatewayHandshake(self.gsk, self.lib)
        hello = dev.hello()
        reply = gw.on_hello(hello)
        dconf = dev.on_reply(reply)
        gconf, gch = gw.on_device_confirm(dconf)
        dch = dev.on_gateway_confirm(gconf)
        return dch, gch, len(hello) + len(reply) + len(dconf) + len(gconf)

    def test_full_handshake_and_sizes(self):
        dch, gch, total = self.handshake()
        self.assertEqual(total, P.HANDSHAKE_BYTES)
        f = dch.seal(P.telemetry(b'{"t":21.5}'))
        self.assertEqual(len(f.encode()), P.RECORD_OVERHEAD + 1 + len(b'{"t":21.5}'))
        kind, body = P.parse_record(gch.open(f))
        self.assertEqual((kind, body), (P.REC_TELEMETRY, b'{"t":21.5}'))
        reply = gch.seal(P.ack(0, P.ACK_ACCEPTED))
        self.assertEqual(P.parse_ack(P.parse_record(dch.open(reply))[1]), (0, P.ACK_ACCEPTED))

    def test_wrong_gateway_key_rejected_before_decaps(self):
        other_pk, _ = self.lib.sig_keypair()
        dev = P.DeviceHandshake(other_pk, self.lib)
        gw = P.GatewayHandshake(self.gsk, self.lib)
        reply = gw.on_hello(dev.hello())
        with self.assertRaisesRegex(P.ProtocolError, "signature"):
            dev.on_reply(reply)

    def test_tampered_reply_rejected(self):
        dev = P.DeviceHandshake(self.gpk, self.lib)
        gw = P.GatewayHandshake(self.gsk, self.lib)
        reply = bytearray(gw.on_hello(dev.hello()))
        reply[P.HEADER_LEN + 40] ^= 1  # inside the KEM ciphertext
        with self.assertRaises(P.ProtocolError):
            dev.on_reply(bytes(reply))

    def test_bad_confirmation_rejected(self):
        dev = P.DeviceHandshake(self.gpk, self.lib)
        gw = P.GatewayHandshake(self.gsk, self.lib)
        dconf = bytearray(dev.on_reply(gw.on_hello(dev.hello())))
        dconf[-1] ^= 1
        with self.assertRaisesRegex(P.ProtocolError, "confirmation"):
            gw.on_device_confirm(bytes(dconf))

    def test_replay_and_tamper_do_not_advance_counter(self):
        dch, gch, _ = self.handshake()
        f0 = dch.seal(P.telemetry(b"a"))
        f1 = dch.seal(P.telemetry(b"b"))
        tampered = P.Frame(f1.type, f1.session_id, f1.payload[:-1] + bytes([f1.payload[-1] ^ 1]))
        with self.assertRaisesRegex(P.ProtocolError, "authentication"):
            gch.open(tampered)
        self.assertEqual(gch.last_recv_seq, -1)  # failed auth did not advance
        self.assertEqual(gch.open(f0), P.telemetry(b"a"))
        with self.assertRaisesRegex(P.ProtocolError, "replay"):
            gch.open(f0)
        self.assertEqual(gch.open(f1), P.telemetry(b"b"))

    def test_direction_binding(self):
        dch, gch, _ = self.handshake()
        f = dch.seal(P.telemetry(b"x"))
        with self.assertRaises(P.ProtocolError):
            dch.open(f)  # a device cannot accept its own direction's record

    def test_over_sockets(self):
        a, b = socket.socketpair()
        a.settimeout(10)
        b.settimeout(10)
        result = {}

        def gw():
            ch = P.gateway_accept(b, self.gsk, self.lib)
            fr, _ = P.read_frame(b)
            result["gw"] = ch.open(fr)
            b.sendall(ch.seal(P.ack(0, P.ACK_ACCEPTED)).encode())

        t = threading.Thread(target=gw)
        t.start()
        ch = P.device_connect(a, self.gpk, self.lib)
        a.sendall(ch.seal(P.telemetry(b"hello")).encode())
        fr, _ = P.read_frame(a)
        t.join(10)
        self.assertEqual(result["gw"], P.telemetry(b"hello"))
        self.assertEqual(P.parse_ack(P.parse_record(ch.open(fr))[1]), (0, 0))
        a.close()
        b.close()


if __name__ == "__main__":
    unittest.main()
