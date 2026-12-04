/* PQC-IoT wire protocol, C device side. See pqc_protocol.h and host/protocol.py. */
#include "pqc_protocol.h"

#include <string.h>

#include "pqc_sha256.h"

static const uint8_t PREFIX[PQC_PROTO_PREFIX_LEN] = "PQC-IOT-v1\0device\0gateway"; /* + implicit final NUL */
static const uint8_t SIG_CTX[] = "pqc-iot-v1";
static const uint8_t LABEL_D2G[] = "pqc-iot-v1 key device->gateway";
static const uint8_t LABEL_G2D[] = "pqc-iot-v1 key gateway->device";
static const uint8_t LABEL_CONFIRM[] = "pqc-iot-v1 key confirm";
static const uint8_t CONFIRM_DEVICE[] = "device confirm";
static const uint8_t CONFIRM_GATEWAY[] = "gateway confirm";
#define SL(s) (sizeof(s) - 1)

const char *pqc_proto_strerror(int rc) {
    switch (rc) {
    case PQC_OK: return "ok";
    case PQC_PROTO_ERR_IO: return "transport error or connection closed";
    case PQC_PROTO_ERR_MALFORMED: return "malformed or unexpected frame";
    case PQC_PROTO_ERR_SIGNATURE: return "gateway signature invalid";
    case PQC_PROTO_ERR_CONFIRM: return "key confirmation failed";
    case PQC_PROTO_ERR_AUTH: return "record authentication failed";
    case PQC_PROTO_ERR_REPLAY: return "replayed or reordered record";
    case PQC_PROTO_ERR_CRYPTO: return "crypto primitive failed";
    case PQC_PROTO_ERR_STATE: return "invalid state or buffer";
    default: return "unknown";
    }
}

void pqc_proto_wipe(void *p, size_t n) {
    volatile uint8_t *v = (volatile uint8_t *)p;
    while (n--) *v++ = 0;
}

static int ct_equal(const uint8_t *a, const uint8_t *b, size_t n) {
    uint8_t d = 0;
    for (size_t i = 0; i < n; i++) d |= a[i] ^ b[i];
    return d == 0;
}

static void put_u32(uint8_t *p, uint32_t v) {
    p[0] = (uint8_t)(v >> 24); p[1] = (uint8_t)(v >> 16); p[2] = (uint8_t)(v >> 8); p[3] = (uint8_t)v;
}
static uint32_t get_u32(const uint8_t *p) {
    return ((uint32_t)p[0] << 24) | ((uint32_t)p[1] << 16) | ((uint32_t)p[2] << 8) | p[3];
}
static void put_u64(uint8_t *p, uint64_t v) {
    for (int i = 7; i >= 0; i--) { p[i] = (uint8_t)v; v >>= 8; }
}
static uint64_t get_u64(const uint8_t *p) {
    uint64_t v = 0;
    for (int i = 0; i < 8; i++) v = (v << 8) | p[i];
    return v;
}

static void put_header(uint8_t *h, uint8_t type, const uint8_t sid[16], uint32_t len) {
    h[0] = PQC_PROTO_VERSION;
    h[1] = type;
    memcpy(h + 2, sid, PQC_PROTO_SID_LEN);
    put_u32(h + 18, len);
}

/* Header checks shared with host/protocol.py decode_header. */
static int check_header(const uint8_t *h, uint32_t *len) {
    if (h[0] != PQC_PROTO_VERSION || h[1] < PQC_T_HELLO || h[1] > PQC_T_RECORD) return PQC_PROTO_ERR_MALFORMED;
    *len = get_u32(h + 18);
    return *len > PQC_PROTO_MAX_PAYLOAD ? PQC_PROTO_ERR_MALFORMED : PQC_OK;
}

/* Full-frame check: type, session id, exact length (expected_len < 0: any). */
static int expect_frame(const uint8_t *f, size_t n, uint8_t type, const uint8_t sid[16], long expected_len) {
    uint32_t len;
    if (n < PQC_PROTO_HEADER_LEN || check_header(f, &len) != PQC_OK) return PQC_PROTO_ERR_MALFORMED;
    if (n != PQC_PROTO_HEADER_LEN + (size_t)len || f[1] != type) return PQC_PROTO_ERR_MALFORMED;
    if (!ct_equal(f + 2, sid, PQC_PROTO_SID_LEN)) return PQC_PROTO_ERR_MALFORMED;
    if (expected_len >= 0 && (long)len != expected_len) return PQC_PROTO_ERR_MALFORMED;
    return PQC_OK;
}

/* ---------------- HMAC / HKDF on the platform SHA-256 ---------------- */

void pqc_hmac_sha256(const uint8_t *key, size_t klen, const uint8_t *m1, size_t n1, const uint8_t *m2, size_t n2,
                     uint8_t out[32]) {
    uint8_t k[64], pad[64], inner[32];
    pqc_sha256_ctx c;
    memset(k, 0, sizeof k);
    if (klen > 64) {
        pqc_sha256_init(&c);
        pqc_sha256_update(&c, key, klen);
        pqc_sha256_final(&c, k);
    } else {
        memcpy(k, key, klen);
    }
    for (int i = 0; i < 64; i++) pad[i] = k[i] ^ 0x36;
    pqc_sha256_init(&c);
    pqc_sha256_update(&c, pad, 64);
    if (n1) pqc_sha256_update(&c, m1, n1);
    if (n2) pqc_sha256_update(&c, m2, n2);
    pqc_sha256_final(&c, inner);
    for (int i = 0; i < 64; i++) pad[i] = k[i] ^ 0x5c;
    pqc_sha256_init(&c);
    pqc_sha256_update(&c, pad, 64);
    pqc_sha256_update(&c, inner, 32);
    pqc_sha256_final(&c, out);
    pqc_proto_wipe(k, sizeof k);
    pqc_proto_wipe(pad, sizeof pad);
    pqc_proto_wipe(inner, sizeof inner);
}

/* HKDF-SHA256 with a single 32-byte output block (T(1) = HMAC(prk, info || 0x01)). */
void pqc_hkdf_sha256(const uint8_t *salt, size_t slen, const uint8_t *ikm, size_t ilen, const uint8_t *info,
                     size_t infolen, uint8_t out[32]) {
    static const uint8_t one = 1;
    uint8_t prk[32];
    pqc_hmac_sha256(salt, slen, ikm, ilen, NULL, 0, prk);
    pqc_hmac_sha256(prk, 32, info, infolen, &one, 1, out);
    pqc_proto_wipe(prk, sizeof prk);
}

/* ---------------- Device handshake ---------------- */

#define HELLO_OFF PQC_PROTO_PREFIX_LEN
#define REPLY_OFF (PQC_PROTO_PREFIX_LEN + PQC_PROTO_HELLO_FRAME)
#define SIG_OFF (REPLY_OFF + PQC_PROTO_REPLY_FRAME - PQC_SIG_BYTES)

static void hs_wipe(pqc_device_hs_t *hs) { pqc_proto_wipe(hs, sizeof *hs); }

int pqc_device_hello(pqc_device_hs_t *hs, const uint8_t gateway_pk[PQC_SIG_PUBLICKEYBYTES]) {
    uint8_t *h = hs->wire + HELLO_OFF, *p = h + PQC_PROTO_HEADER_LEN;
    uint8_t sid[PQC_PROTO_SID_LEN];
    hs_wipe(hs);
    memcpy(hs->gateway_pk, gateway_pk, PQC_SIG_PUBLICKEYBYTES);
    memcpy(hs->wire, PREFIX, PQC_PROTO_PREFIX_LEN);
    if (randombytes(sid, sizeof sid) != 0) goto fail;
    put_header(h, PQC_T_HELLO, sid, PQC_PROTO_HELLO_LEN);
    p[0] = (uint8_t)(PQC_PROTO_SUITE >> 8);
    p[1] = (uint8_t)PQC_PROTO_SUITE;
    if (randombytes(p + 2, PQC_PROTO_NONCE_LEN) != 0) goto fail;
    if (pqc_kem_keypair(p + 2 + PQC_PROTO_NONCE_LEN, hs->esk) != PQC_OK) goto fail;
    hs->state = 1;
    return PQC_OK;
fail:
    hs_wipe(hs);
    return PQC_PROTO_ERR_CRYPTO;
}

static const uint8_t *hs_sid(const pqc_device_hs_t *hs) { return hs->wire + HELLO_OFF + 2; }

int pqc_device_on_reply(pqc_device_hs_t *hs, const uint8_t *reply, size_t len,
                        uint8_t confirm_out[PQC_PROTO_HEADER_LEN + PQC_PROTO_CONFIRM_LEN]) {
    int rc;
    uint8_t ss[PQC_KEM_SHAREDSECRETBYTES];
    pqc_sha256_ctx c;
    if (hs->state != 1) return PQC_PROTO_ERR_STATE;
    if ((rc = expect_frame(reply, len, PQC_T_REPLY, hs_sid(hs), PQC_PROTO_REPLY_LEN)) != PQC_OK) goto fail;
    memcpy(hs->wire + REPLY_OFF, reply, len);
    const uint8_t *p = hs->wire + REPLY_OFF + PQC_PROTO_HEADER_LEN;
    if (p[0] != (PQC_PROTO_SUITE >> 8) || p[1] != (PQC_PROTO_SUITE & 0xff)) {
        rc = PQC_PROTO_ERR_MALFORMED;
        goto fail;
    }
    /* Verify the gateway's signature over prefix || hello || reply-without-signature BEFORE decaps. */
    if (pqc_sig_verify(hs->wire + SIG_OFF, PQC_SIG_BYTES, hs->wire, SIG_OFF, SIG_CTX, SL(SIG_CTX),
                       hs->gateway_pk) != PQC_OK) {
        rc = PQC_PROTO_ERR_SIGNATURE;
        goto fail;
    }
    if (pqc_kem_decaps(ss, p + 2 + PQC_PROTO_NONCE_LEN, hs->esk) != PQC_OK) {
        rc = PQC_PROTO_ERR_CRYPTO;
        goto fail;
    }
    pqc_proto_wipe(hs->esk, sizeof hs->esk);
    /* TH = SHA-256(S || sig) = SHA-256(wire). */
    pqc_sha256_init(&c);
    pqc_sha256_update(&c, hs->wire, sizeof hs->wire);
    pqc_sha256_final(&c, hs->th);
    pqc_hkdf_sha256(hs->th, 32, ss, sizeof ss, LABEL_D2G, SL(LABEL_D2G), hs->k_d2g);
    pqc_hkdf_sha256(hs->th, 32, ss, sizeof ss, LABEL_G2D, SL(LABEL_G2D), hs->k_g2d);
    pqc_hkdf_sha256(hs->th, 32, ss, sizeof ss, LABEL_CONFIRM, SL(LABEL_CONFIRM), hs->k_confirm);
    pqc_proto_wipe(ss, sizeof ss);
    put_header(confirm_out, PQC_T_DEVICE_CONFIRM, hs_sid(hs), PQC_PROTO_CONFIRM_LEN);
    pqc_hmac_sha256(hs->k_confirm, 32, CONFIRM_DEVICE, SL(CONFIRM_DEVICE), hs->th, 32,
                    confirm_out + PQC_PROTO_HEADER_LEN);
    hs->state = 2;
    return PQC_OK;
fail:
    pqc_proto_wipe(ss, sizeof ss);
    hs_wipe(hs);
    return rc;
}

int pqc_device_on_gateway_confirm(pqc_device_hs_t *hs, const uint8_t *frame, size_t len, pqc_channel_t *ch) {
    int rc;
    uint8_t want[32];
    if (hs->state != 2) return PQC_PROTO_ERR_STATE;
    if ((rc = expect_frame(frame, len, PQC_T_GATEWAY_CONFIRM, hs_sid(hs), PQC_PROTO_CONFIRM_LEN)) != PQC_OK)
        goto out;
    pqc_hmac_sha256(hs->k_confirm, 32, CONFIRM_GATEWAY, SL(CONFIRM_GATEWAY), hs->th, 32, want);
    if (!ct_equal(want, frame + PQC_PROTO_HEADER_LEN, 32)) {
        rc = PQC_PROTO_ERR_CONFIRM;
        goto out;
    }
    memset(ch, 0, sizeof *ch);
    memcpy(ch->session_id, hs_sid(hs), PQC_PROTO_SID_LEN);
    memcpy(ch->send_key, hs->k_d2g, 32);
    memcpy(ch->recv_key, hs->k_g2d, 32);
    ch->send_dir = PQC_DIR_D2G;
    ch->recv_dir = PQC_DIR_G2D;
    ch->open = 1;
    rc = PQC_OK;
out:
    pqc_proto_wipe(want, sizeof want);
    hs_wipe(hs);
    return rc;
}

int pqc_proto_read_frame(const pqc_io_t *io, uint8_t *buf, size_t cap, size_t *len) {
    uint32_t plen;
    if (cap < PQC_PROTO_HEADER_LEN) return PQC_PROTO_ERR_STATE;
    if (io->recv(io->ctx, buf, PQC_PROTO_HEADER_LEN) != 0) return PQC_PROTO_ERR_IO;
    if (check_header(buf, &plen) != PQC_OK) return PQC_PROTO_ERR_MALFORMED;
    if (PQC_PROTO_HEADER_LEN + (size_t)plen > cap) return PQC_PROTO_ERR_MALFORMED;
    if (plen && io->recv(io->ctx, buf + PQC_PROTO_HEADER_LEN, plen) != 0) return PQC_PROTO_ERR_IO;
    *len = PQC_PROTO_HEADER_LEN + plen;
    return PQC_OK;
}

int pqc_device_connect(const pqc_io_t *io, const uint8_t gateway_pk[PQC_SIG_PUBLICKEYBYTES], pqc_device_hs_t *hs,
                       pqc_channel_t *ch) {
    uint8_t confirm[PQC_PROTO_HEADER_LEN + PQC_PROTO_CONFIRM_LEN];
    uint8_t *rx = hs->wire + REPLY_OFF; /* receive the reply in place */
    size_t n;
    int rc = pqc_device_hello(hs, gateway_pk);
    if (rc != PQC_OK) return rc;
    if (io->send(io->ctx, PQC_DEVICE_HELLO_FRAME(hs), PQC_PROTO_HELLO_FRAME) != 0) { rc = PQC_PROTO_ERR_IO; goto fail; }
    if ((rc = pqc_proto_read_frame(io, rx, PQC_PROTO_REPLY_FRAME, &n)) != PQC_OK) goto fail;
    if ((rc = pqc_device_on_reply(hs, rx, n, confirm)) != PQC_OK) return rc; /* already wiped */
    if (io->send(io->ctx, confirm, sizeof confirm) != 0) { rc = PQC_PROTO_ERR_IO; goto fail; }
    if ((rc = pqc_proto_read_frame(io, confirm, sizeof confirm, &n)) != PQC_OK) goto fail;
    return pqc_device_on_gateway_confirm(hs, confirm, n, ch); /* wipes hs */
fail:
    hs_wipe(hs);
    return rc;
}

/* ---------------- Protected records ---------------- */

static void rec_nonce(uint8_t n[12], uint64_t seq) {
    memset(n, 0, 4);
    put_u64(n + 4, seq);
}

static void rec_aad(uint8_t aad[26], const uint8_t sid[16], uint8_t dir, uint64_t seq) {
    memcpy(aad, sid, 16);
    aad[16] = dir;
    aad[17] = PQC_T_RECORD;
    put_u64(aad + 18, seq);
}

int pqc_channel_seal(pqc_channel_t *ch, const uint8_t *pt, size_t pt_len, uint8_t *out, size_t out_cap,
                     size_t *out_len) {
    uint8_t nonce[12], aad[26];
    size_t total = pt_len + PQC_PROTO_RECORD_OVERHEAD;
    if (!ch->open || ch->send_seq == UINT64_MAX) return PQC_PROTO_ERR_STATE;
    if (pt_len + 8 + PQC_PROTO_TAG_LEN > PQC_PROTO_MAX_PAYLOAD || total > out_cap) return PQC_PROTO_ERR_STATE;
    uint64_t seq = ch->send_seq;
    put_header(out, PQC_T_RECORD, ch->session_id, (uint32_t)(total - PQC_PROTO_HEADER_LEN));
    put_u64(out + PQC_PROTO_HEADER_LEN, seq);
    rec_nonce(nonce, seq);
    rec_aad(aad, ch->session_id, ch->send_dir, seq);
    if (pqc_aead_seal(ch->send_key, nonce, aad, sizeof aad, pt, pt_len, out + PQC_PROTO_HEADER_LEN + 8) != 0)
        return PQC_PROTO_ERR_CRYPTO;
    ch->send_seq++;
    *out_len = total;
    return PQC_OK;
}

int pqc_channel_open(pqc_channel_t *ch, const uint8_t *frame, size_t frame_len, uint8_t *pt_out, size_t pt_cap,
                     size_t *pt_len) {
    uint8_t nonce[12], aad[26];
    int rc;
    if (!ch->open) return PQC_PROTO_ERR_STATE;
    if ((rc = expect_frame(frame, frame_len, PQC_T_RECORD, ch->session_id, -1)) != PQC_OK) return rc;
    if (frame_len < PQC_PROTO_RECORD_OVERHEAD) return PQC_PROTO_ERR_MALFORMED;
    size_t n = frame_len - PQC_PROTO_RECORD_OVERHEAD;
    if (n > pt_cap) return PQC_PROTO_ERR_STATE;
    uint64_t seq = get_u64(frame + PQC_PROTO_HEADER_LEN);
    if (ch->have_recv && seq <= ch->last_recv_seq) return PQC_PROTO_ERR_REPLAY;
    rec_nonce(nonce, seq);
    rec_aad(aad, ch->session_id, ch->recv_dir, seq);
    if (pqc_aead_open(ch->recv_key, nonce, aad, sizeof aad, frame + PQC_PROTO_HEADER_LEN + 8,
                      n + PQC_PROTO_TAG_LEN, pt_out) != 0) {
        pqc_proto_wipe(pt_out, n);
        return PQC_PROTO_ERR_AUTH; /* receive counter NOT advanced */
    }
    ch->last_recv_seq = seq;
    ch->have_recv = 1;
    *pt_len = n;
    return PQC_OK;
}

void pqc_channel_close(pqc_channel_t *ch) { pqc_proto_wipe(ch, sizeof *ch); }
