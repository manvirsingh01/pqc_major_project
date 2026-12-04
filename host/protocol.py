"""PQC-IoT wire protocol, Python reference implementation (docs/ARCHITECTURE.md).

The C implementation (firmware/components/protocol/protocol.c) must stay
byte-compatible with this file; scripts/check_c_interop.py checks that.

Frame (all integers big endian):
    version u8 | type u8 | session_id 16 B | payload_len u32 | payload (<= 4096 B)

Handshake (suite 0x0001 = ML-KEM-512 / ML-DSA-44 / HKDF-SHA256 / AES-256-GCM):
    1 hello    D->G  suite u16 | device_nonce 32 | ephemeral ML-KEM pk 800          (834 B)
    2 reply    G->D  suite u16 | gateway_nonce 32 | ML-KEM ct 768 | ML-DSA sig 2420  (3222 B)
    3 dconfirm D->G  HMAC-SHA256(k_confirm, "device confirm" || TH)                  (32 B)
    4 gconfirm G->D  HMAC-SHA256(k_confirm, "gateway confirm" || TH)                 (32 B)
  The protocol version travels in every frame header (hello included).
  Signed transcript  S = "PQC-IOT-v1\\0device\\0gateway\\0" || hello frame
                         || reply frame without its trailing 2420-byte signature
                     (the reply header, as sent, still counts the signature in its length)
  Signature          pure ML-DSA-44 over S with context "pqc-iot-v1"
  Transcript hash    TH = SHA-256(S || signature)
  Keys               HKDF-SHA256(salt = TH, ikm = shared secret) -> 32-byte keys for
                     device->gateway, gateway->device and confirmation (distinct labels)
  Total              4 x 22-byte headers + 834 + 3222 + 32 + 32 = 4208 bytes

Protected record (type 5):
    payload = seq u64 | AES-256-GCM(key_dir, nonce = 0u32 || seq u64, plaintext,
                                    aad = session_id || direction u8 || type u8 || seq u64)
    overhead = 22 (header) + 8 (seq) + 16 (tag) = 46 bytes
    The receiver requires seq to be strictly greater than the last accepted one; a
    record that fails authentication never advances the receive counter.

Security scope (state this in any report): only the GATEWAY is authenticated to
the device. The device's identity is unauthenticated metadata. Python bytes
cannot be reliably zeroized; this module is a lab peer, not a production stack.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import socket
import struct
from dataclasses import dataclass, field

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from . import crypto

VERSION = 1
SUITE = 0x0001
HEADER = struct.Struct(">BB16sI")
HEADER_LEN = HEADER.size  # 22
MAX_PAYLOAD = 4096
SESSION_ID_LEN = 16
NONCE_LEN = 32

T_HELLO, T_REPLY, T_DEVICE_CONFIRM, T_GATEWAY_CONFIRM, T_RECORD = 1, 2, 3, 4, 5
TYPE_NAMES = {1: "hello", 2: "reply", 3: "device_confirm", 4: "gateway_confirm", 5: "record"}

DIR_DEVICE_TO_GATEWAY = 1
DIR_GATEWAY_TO_DEVICE = 2

SIG_CONTEXT = b"pqc-iot-v1"
TRANSCRIPT_PREFIX = b"PQC-IOT-v1\x00device\x00gateway\x00"
LABEL_D2G = b"pqc-iot-v1 key device->gateway"
LABEL_G2D = b"pqc-iot-v1 key gateway->device"
LABEL_CONFIRM = b"pqc-iot-v1 key confirm"
CONFIRM_DEVICE = b"device confirm"
CONFIRM_GATEWAY = b"gateway confirm"

HELLO_LEN = 2 + NONCE_LEN + crypto.KEM_PK            # 834
REPLY_LEN = 2 + NONCE_LEN + crypto.KEM_CT + crypto.SIG_BYTES  # 3222
CONFIRM_LEN = 32
TAG_LEN = 16
RECORD_OVERHEAD = HEADER_LEN + 8 + TAG_LEN           # 46
HANDSHAKE_BYTES = 4 * HEADER_LEN + HELLO_LEN + REPLY_LEN + 2 * CONFIRM_LEN  # 4208

# Application record kinds (first plaintext byte).
REC_TELEMETRY = 1
REC_ACK = 2
ACK_ACCEPTED = 0       # accepted into the gateway queue (NOT broker delivery)
ACK_QUEUE_FULL = 1


class ProtocolError(Exception):
    """Malformed, unexpected or unauthenticated protocol input."""


# ---------------------------------------------------------------------------
# Framing
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Frame:
    type: int
    session_id: bytes
    payload: bytes
    version: int = VERSION

    def encode(self) -> bytes:
        if len(self.session_id) != SESSION_ID_LEN:
            raise ProtocolError("session id must be 16 bytes")
        if len(self.payload) > MAX_PAYLOAD:
            raise ProtocolError(f"payload {len(self.payload)} > {MAX_PAYLOAD}")
        return HEADER.pack(self.version, self.type, self.session_id, len(self.payload)) + self.payload


def decode_header(h: bytes) -> tuple[int, int, bytes, int]:
    if len(h) != HEADER_LEN:
        raise ProtocolError("short header")
    version, ftype, sid, length = HEADER.unpack(h)
    if version != VERSION:
        raise ProtocolError(f"unsupported protocol version {version}")
    if ftype not in TYPE_NAMES:
        raise ProtocolError(f"unknown frame type {ftype}")
    if length > MAX_PAYLOAD:
        raise ProtocolError(f"payload length {length} exceeds {MAX_PAYLOAD}")
    return version, ftype, sid, length


def decode_frame(data: bytes) -> Frame:
    version, ftype, sid, length = decode_header(data[:HEADER_LEN])
    if len(data) != HEADER_LEN + length:
        raise ProtocolError("frame length mismatch")
    return Frame(ftype, sid, data[HEADER_LEN:], version)


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ProtocolError("connection closed")
        buf += chunk
    return bytes(buf)


def read_frame(sock: socket.socket) -> tuple[Frame, bytes]:
    """Read one frame; returns the frame and its exact wire bytes."""
    h = _recv_exact(sock, HEADER_LEN)
    _, _, _, length = decode_header(h)
    p = _recv_exact(sock, length)
    raw = h + p
    return decode_frame(raw), raw


def expect(frame: Frame, ftype: int, session_id: bytes | None, length: int | None = None) -> None:
    if frame.type != ftype:
        raise ProtocolError(f"expected {TYPE_NAMES[ftype]}, got {TYPE_NAMES.get(frame.type, frame.type)}")
    if session_id is not None and not hmac.compare_digest(frame.session_id, session_id):
        raise ProtocolError("session id mismatch")
    if length is not None and len(frame.payload) != length:
        raise ProtocolError(f"{TYPE_NAMES[ftype]}: payload {len(frame.payload)} != {length}")


# ---------------------------------------------------------------------------
# Key schedule
# ---------------------------------------------------------------------------

def hkdf_extract(salt: bytes, ikm: bytes) -> bytes:
    return hmac.new(salt, ikm, hashlib.sha256).digest()


def hkdf_expand(prk: bytes, info: bytes, length: int) -> bytes:
    out, t, i = b"", b"", 1
    while len(out) < length:
        t = hmac.new(prk, t + info + bytes([i]), hashlib.sha256).digest()
        out += t
        i += 1
    return out[:length]


def signed_transcript(hello_raw: bytes, reply_raw: bytes) -> bytes:
    return TRANSCRIPT_PREFIX + hello_raw + reply_raw[:-crypto.SIG_BYTES]


@dataclass
class SessionKeys:
    th: bytes
    d2g: bytes
    g2d: bytes
    confirm: bytes

    @classmethod
    def derive(cls, shared_secret: bytes, th: bytes) -> "SessionKeys":
        prk = hkdf_extract(th, shared_secret)
        return cls(th, hkdf_expand(prk, LABEL_D2G, 32), hkdf_expand(prk, LABEL_G2D, 32),
                   hkdf_expand(prk, LABEL_CONFIRM, 32))

    def confirm_tag(self, role: bytes) -> bytes:
        return hmac.new(self.confirm, role + self.th, hashlib.sha256).digest()


# ---------------------------------------------------------------------------
# Protected records
# ---------------------------------------------------------------------------

@dataclass
class RecordChannel:
    """Per-session protected-record state for one endpoint."""
    session_id: bytes
    send_key: bytes
    recv_key: bytes
    send_dir: int
    recv_dir: int
    send_seq: int = 0
    last_recv_seq: int = -1
    _closed: bool = field(default=False, repr=False)

    @staticmethod
    def _nonce(seq: int) -> bytes:
        return b"\x00\x00\x00\x00" + struct.pack(">Q", seq)

    def _aad(self, direction: int, seq: int) -> bytes:
        return self.session_id + bytes([direction, T_RECORD]) + struct.pack(">Q", seq)

    def seal(self, plaintext: bytes) -> Frame:
        if self._closed:
            raise ProtocolError("channel closed")
        if self.send_seq >= 2 ** 64 - 1:
            raise ProtocolError("sequence exhausted")
        seq = self.send_seq
        ct = AESGCM(self.send_key).encrypt(self._nonce(seq), plaintext, self._aad(self.send_dir, seq))
        self.send_seq += 1
        return Frame(T_RECORD, self.session_id, struct.pack(">Q", seq) + ct)

    def open(self, frame: Frame) -> bytes:
        expect(frame, T_RECORD, self.session_id)
        if len(frame.payload) < 8 + TAG_LEN:
            raise ProtocolError("record too short")
        seq = struct.unpack(">Q", frame.payload[:8])[0]
        if seq <= self.last_recv_seq:
            raise ProtocolError(f"replayed or reordered record (seq {seq} <= {self.last_recv_seq})")
        try:
            pt = AESGCM(self.recv_key).decrypt(self._nonce(seq), frame.payload[8:],
                                               self._aad(self.recv_dir, seq))
        except Exception as e:  # cryptography raises InvalidTag
            raise ProtocolError("record authentication failed") from e
        self.last_recv_seq = seq  # only after successful authentication
        return pt

    def close(self) -> None:
        # Best effort only: Python cannot guarantee the old key objects are wiped.
        self.send_key = self.recv_key = b""
        self._closed = True


def telemetry(body: bytes) -> bytes:
    return bytes([REC_TELEMETRY]) + body


def ack(seq: int, status: int) -> bytes:
    return bytes([REC_ACK]) + struct.pack(">QB", seq, status)


def parse_record(pt: bytes) -> tuple[int, bytes]:
    if not pt:
        raise ProtocolError("empty record")
    return pt[0], pt[1:]


def parse_ack(body: bytes) -> tuple[int, int]:
    if len(body) != 9:
        raise ProtocolError("bad ack")
    return struct.unpack(">QB", body)


# ---------------------------------------------------------------------------
# Handshake state machines (transport-agnostic: frames in, frames out)
# ---------------------------------------------------------------------------

class DeviceHandshake:
    """Device side. Holds the provisioned gateway ML-DSA public key."""

    def __init__(self, gateway_pk: bytes, lib: crypto.Lib | None = None):
        self.lib = lib or crypto.load()
        self.gateway_pk = gateway_pk
        self.session_id = os.urandom(SESSION_ID_LEN)
        self.nonce = os.urandom(NONCE_LEN)
        self._epk, self._esk = self.lib.kem_keypair()
        self.hello_raw = b""
        self.keys: SessionKeys | None = None

    def hello(self) -> bytes:
        payload = struct.pack(">H", SUITE) + self.nonce + self._epk
        self.hello_raw = Frame(T_HELLO, self.session_id, payload).encode()
        return self.hello_raw

    def on_reply(self, reply_raw: bytes) -> bytes:
        """Validate the gateway reply; return the device-confirmation frame."""
        frame = decode_frame(reply_raw)
        expect(frame, T_REPLY, self.session_id, REPLY_LEN)
        p = frame.payload
        if struct.unpack(">H", p[:2])[0] != SUITE:
            raise ProtocolError("gateway selected an unsupported suite")
        ct = p[2 + NONCE_LEN:2 + NONCE_LEN + crypto.KEM_CT]
        sig = p[-crypto.SIG_BYTES:]
        transcript = signed_transcript(self.hello_raw, reply_raw)
        # Verify BEFORE decapsulating.
        if not self.lib.verify(sig, transcript, self.gateway_pk, SIG_CONTEXT):
            raise ProtocolError("gateway signature invalid")
        ss = self.lib.kem_decaps(ct, self._esk)
        self._esk = b""
        self.keys = SessionKeys.derive(ss, hashlib.sha256(transcript + sig).digest())
        return Frame(T_DEVICE_CONFIRM, self.session_id, self.keys.confirm_tag(CONFIRM_DEVICE)).encode()

    def on_gateway_confirm(self, raw: bytes) -> RecordChannel:
        frame = decode_frame(raw)
        expect(frame, T_GATEWAY_CONFIRM, self.session_id, CONFIRM_LEN)
        if self.keys is None or not hmac.compare_digest(frame.payload, self.keys.confirm_tag(CONFIRM_GATEWAY)):
            raise ProtocolError("gateway key confirmation failed")
        return RecordChannel(self.session_id, self.keys.d2g, self.keys.g2d,
                             DIR_DEVICE_TO_GATEWAY, DIR_GATEWAY_TO_DEVICE)


class GatewayHandshake:
    """Gateway side. Holds the gateway ML-DSA secret key."""

    def __init__(self, gateway_sk: bytes, lib: crypto.Lib | None = None):
        self.lib = lib or crypto.load()
        self.gateway_sk = gateway_sk
        self.session_id = b""
        self.keys: SessionKeys | None = None

    def on_hello(self, hello_raw: bytes) -> bytes:
        frame = decode_frame(hello_raw)
        expect(frame, T_HELLO, None, HELLO_LEN)
        if struct.unpack(">H", frame.payload[:2])[0] != SUITE:
            raise ProtocolError("device offered an unsupported suite")
        self.session_id = frame.session_id
        epk = frame.payload[2 + NONCE_LEN:]
        ct, ss = self.lib.kem_encaps(epk)
        body = struct.pack(">H", SUITE) + os.urandom(NONCE_LEN) + ct
        # Header length counts the signature that will follow.
        header = HEADER.pack(VERSION, T_REPLY, self.session_id, len(body) + crypto.SIG_BYTES)
        transcript = TRANSCRIPT_PREFIX + hello_raw + header + body
        sig = self.lib.sign(transcript, self.gateway_sk, SIG_CONTEXT)
        self.keys = SessionKeys.derive(ss, hashlib.sha256(transcript + sig).digest())
        return header + body + sig

    def on_device_confirm(self, raw: bytes) -> tuple[bytes, RecordChannel]:
        frame = decode_frame(raw)
        expect(frame, T_DEVICE_CONFIRM, self.session_id, CONFIRM_LEN)
        if self.keys is None or not hmac.compare_digest(frame.payload, self.keys.confirm_tag(CONFIRM_DEVICE)):
            raise ProtocolError("device key confirmation failed")
        out = Frame(T_GATEWAY_CONFIRM, self.session_id, self.keys.confirm_tag(CONFIRM_GATEWAY)).encode()
        return out, RecordChannel(self.session_id, self.keys.g2d, self.keys.d2g,
                                  DIR_GATEWAY_TO_DEVICE, DIR_DEVICE_TO_GATEWAY)


# ---------------------------------------------------------------------------
# Socket helpers
# ---------------------------------------------------------------------------

def device_connect(sock: socket.socket, gateway_pk: bytes, lib: crypto.Lib | None = None) -> RecordChannel:
    hs = DeviceHandshake(gateway_pk, lib)
    sock.sendall(hs.hello())
    _, reply = read_frame(sock)
    sock.sendall(hs.on_reply(reply))
    _, gconf = read_frame(sock)
    return hs.on_gateway_confirm(gconf)


def gateway_accept(sock: socket.socket, gateway_sk: bytes, lib: crypto.Lib | None = None) -> RecordChannel:
    hs = GatewayHandshake(gateway_sk, lib)
    _, hello = read_frame(sock)
    sock.sendall(hs.on_hello(hello))
    _, dconf = read_frame(sock)
    gconf, channel = hs.on_device_confirm(dconf)
    sock.sendall(gconf)
    return channel
