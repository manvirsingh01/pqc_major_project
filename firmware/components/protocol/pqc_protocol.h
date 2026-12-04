/*
 * PQC-IoT wire protocol, C device side. Byte-compatible with the Python
 * reference host/protocol.py (docs/ARCHITECTURE.md); scripts/check_c_interop.py
 * and tests/test_c_protocol.py check that.
 *
 * Suite 0x0001: ML-KEM-512 / ML-DSA-44 / HKDF-SHA256 / AES-256-GCM.
 * Only the GATEWAY is authenticated to the device; the device identity is
 * unauthenticated metadata. Ephemeral secrets and session keys are wiped on
 * every exit path (pqc_proto_wipe), success or failure.
 *
 * Transport-agnostic: the caller supplies exact-length send/recv callbacks.
 * No heap: all working buffers live in caller-owned structs.
 */
#ifndef PQC_PROTOCOL_H
#define PQC_PROTOCOL_H

#include <stddef.h>
#include <stdint.h>

#include "crypto_adapter.h"

#ifdef __cplusplus
extern "C" {
#endif

#define PQC_PROTO_VERSION 1
#define PQC_PROTO_SUITE 0x0001
#define PQC_PROTO_HEADER_LEN 22
#define PQC_PROTO_MAX_PAYLOAD 4096
#define PQC_PROTO_SID_LEN 16
#define PQC_PROTO_NONCE_LEN 32
#define PQC_PROTO_HELLO_LEN (2 + PQC_PROTO_NONCE_LEN + PQC_KEM_PUBLICKEYBYTES)                    /* 834 */
#define PQC_PROTO_REPLY_LEN (2 + PQC_PROTO_NONCE_LEN + PQC_KEM_CIPHERTEXTBYTES + PQC_SIG_BYTES)   /* 3222 */
#define PQC_PROTO_CONFIRM_LEN 32
#define PQC_PROTO_TAG_LEN 16
#define PQC_PROTO_RECORD_OVERHEAD (PQC_PROTO_HEADER_LEN + 8 + PQC_PROTO_TAG_LEN)                /* 46 */
#define PQC_PROTO_HANDSHAKE_BYTES \
    (4 * PQC_PROTO_HEADER_LEN + PQC_PROTO_HELLO_LEN + PQC_PROTO_REPLY_LEN + 2 * PQC_PROTO_CONFIRM_LEN) /* 4208 */

enum { PQC_T_HELLO = 1, PQC_T_REPLY = 2, PQC_T_DEVICE_CONFIRM = 3, PQC_T_GATEWAY_CONFIRM = 4, PQC_T_RECORD = 5 };
enum { PQC_DIR_D2G = 1, PQC_DIR_G2D = 2 };
enum { PQC_REC_TELEMETRY = 1, PQC_REC_ACK = 2 };
enum { PQC_ACK_ACCEPTED = 0, PQC_ACK_QUEUE_FULL = 1 };

/* Error codes (negative); 0 = PQC_OK. */
#define PQC_PROTO_ERR_IO (-20)        /* transport send/recv failed or closed */
#define PQC_PROTO_ERR_MALFORMED (-21) /* bad version/type/length/suite/session id */
#define PQC_PROTO_ERR_SIGNATURE (-22) /* gateway signature invalid */
#define PQC_PROTO_ERR_CONFIRM (-23)   /* key confirmation mismatch */
#define PQC_PROTO_ERR_AUTH (-24)      /* record authentication failed */
#define PQC_PROTO_ERR_REPLAY (-25)    /* record sequence not strictly increasing */
#define PQC_PROTO_ERR_CRYPTO (-26)    /* RNG / KEM / AEAD internal failure */
#define PQC_PROTO_ERR_STATE (-27)     /* call out of order, buffer too small, channel closed */

const char *pqc_proto_strerror(int rc);

typedef struct {
    int (*send)(void *ctx, const uint8_t *buf, size_t n); /* all n bytes or nonzero */
    int (*recv)(void *ctx, uint8_t *buf, size_t n);       /* exactly n bytes or nonzero */
    void *ctx;
} pqc_io_t;

typedef struct {
    uint8_t session_id[PQC_PROTO_SID_LEN];
    uint8_t send_key[32], recv_key[32];
    uint8_t send_dir, recv_dir;
    uint64_t send_seq;
    uint64_t last_recv_seq;
    int have_recv; /* 0 until the first record is accepted (last_recv_seq = -1 in Python) */
    int open;
} pqc_channel_t;

#define PQC_PROTO_PREFIX_LEN 26 /* "PQC-IOT-v1\0device\0gateway\0" */
#define PQC_PROTO_HELLO_FRAME (PQC_PROTO_HEADER_LEN + PQC_PROTO_HELLO_LEN) /* 856 */
#define PQC_PROTO_REPLY_FRAME (PQC_PROTO_HEADER_LEN + PQC_PROTO_REPLY_LEN) /* 3244 */

/* Device handshake working state (~7.1 KB). Keep it static or on a big stack.
 * wire = prefix || hello frame || reply frame, contiguous, so the signed transcript
 * (everything but the trailing signature) and TH = SHA-256(wire) need no copies. */
typedef struct {
    uint8_t gateway_pk[PQC_SIG_PUBLICKEYBYTES];
    uint8_t esk[PQC_KEM_SECRETKEYBYTES];
    uint8_t wire[PQC_PROTO_PREFIX_LEN + PQC_PROTO_HELLO_FRAME + PQC_PROTO_REPLY_FRAME];
    uint8_t th[32], k_d2g[32], k_g2d[32], k_confirm[32];
    int state; /* 0 idle, 1 hello built, 2 reply accepted */
} pqc_device_hs_t;

#define PQC_DEVICE_HELLO_FRAME(hs) ((hs)->wire + PQC_PROTO_PREFIX_LEN)

/* Step-wise device handshake (mirrors host/protocol.py DeviceHandshake).
 * After success, PQC_DEVICE_HELLO_FRAME(hs) holds the PQC_PROTO_HELLO_FRAME-byte hello. */
int pqc_device_hello(pqc_device_hs_t *hs, const uint8_t gateway_pk[PQC_SIG_PUBLICKEYBYTES]);
int pqc_device_on_reply(pqc_device_hs_t *hs, const uint8_t *reply, size_t len,
                        uint8_t confirm_out[PQC_PROTO_HEADER_LEN + PQC_PROTO_CONFIRM_LEN]);
int pqc_device_on_gateway_confirm(pqc_device_hs_t *hs, const uint8_t *frame, size_t len, pqc_channel_t *ch);

/* Whole handshake over a transport. Wipes hs before returning. */
int pqc_device_connect(const pqc_io_t *io, const uint8_t gateway_pk[PQC_SIG_PUBLICKEYBYTES], pqc_device_hs_t *hs,
                       pqc_channel_t *ch);

/* Protected records. out must hold pt_len + PQC_PROTO_RECORD_OVERHEAD bytes. */
int pqc_channel_seal(pqc_channel_t *ch, const uint8_t *pt, size_t pt_len, uint8_t *out, size_t out_cap,
                     size_t *out_len);
/* frame = full wire frame. pt_out must hold frame_len - PQC_PROTO_RECORD_OVERHEAD bytes. */
int pqc_channel_open(pqc_channel_t *ch, const uint8_t *frame, size_t frame_len, uint8_t *pt_out, size_t pt_cap,
                     size_t *pt_len);
/* Read one frame (header + payload) from io into buf. */
int pqc_proto_read_frame(const pqc_io_t *io, uint8_t *buf, size_t cap, size_t *len);
void pqc_channel_close(pqc_channel_t *ch);

/* Building blocks, exported for interop tests. */
void pqc_hmac_sha256(const uint8_t *key, size_t klen, const uint8_t *m1, size_t n1, const uint8_t *m2, size_t n2,
                     uint8_t out[32]);
void pqc_hkdf_sha256(const uint8_t *salt, size_t slen, const uint8_t *ikm, size_t ilen, const uint8_t *info,
                     size_t infolen, uint8_t out[32]);
void pqc_proto_wipe(void *p, size_t n);

/* AES-256-GCM, 12-byte nonce, 16-byte tag appended. Platform supplies it (aead_mbedtls.c). */
int pqc_aead_seal(const uint8_t key[32], const uint8_t nonce[12], const uint8_t *aad, size_t aad_len,
                  const uint8_t *pt, size_t pt_len, uint8_t *ct_and_tag);
int pqc_aead_open(const uint8_t key[32], const uint8_t nonce[12], const uint8_t *aad, size_t aad_len,
                  const uint8_t *ct_and_tag, size_t ct_len_with_tag, uint8_t *pt);

#ifdef __cplusplus
}
#endif
#endif
