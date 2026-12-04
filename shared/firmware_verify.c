#include "firmware_verify.h"

#include <string.h>

#include "pqc_sha256.h"

static const uint8_t MAGIC[4] = {'P', 'Q', 'F', 'W'};
static const uint8_t CTX[] = "pqc-iot-fw-v1";

static uint32_t be32(const uint8_t *p) {
    return (uint32_t)p[0] << 24 | (uint32_t)p[1] << 16 | (uint32_t)p[2] << 8 | p[3];
}

/* Constant-time comparison of public-but-checked values (digest, key id). */
static int ct_eq(const uint8_t *a, const uint8_t *b, size_t n) {
    uint8_t d = 0;
    for (size_t i = 0; i < n; i++) d |= a[i] ^ b[i];
    return d == 0;
}

int pqc_fw_verify(const uint8_t *m, size_t mlen, const uint8_t pk[PQC_SIG_PUBLICKEYBYTES], const char *target,
                  uint32_t min_version, pqc_fw_read_fn read, void *ud) {
    /* ---- parse (layout documented in host/manifest.py) ---- */
    if (m == NULL || mlen < 6 || memcmp(m, MAGIC, 4) != 0 || m[4] != 1) return PQC_FW_ERR_MALFORMED;
    size_t tl = m[5];
    size_t off = 6 + tl;
    if (tl < 1 || tl > 32 || mlen < off + 8 + 32 + 8 + 2) return PQC_FW_ERR_MALFORMED;
    const uint8_t *mtarget = m + 6;
    uint32_t version = be32(m + off);
    uint32_t image_len = be32(m + off + 4);
    const uint8_t *digest = m + off + 8;
    const uint8_t *kid = m + off + 40;
    size_t body_len = off + 48;
    size_t sig_len = (size_t)m[body_len] << 8 | m[body_len + 1];
    const uint8_t *sig = m + body_len + 2;
    if (mlen != body_len + 2 + sig_len) return PQC_FW_ERR_MALFORMED;

    /* ---- 1. signature against the trusted key, before trusting any field ---- */
    uint8_t h[32];
    pqc_sha256_ctx c;
    pqc_sha256_init(&c);
    pqc_sha256_update(&c, pk, PQC_SIG_PUBLICKEYBYTES);
    pqc_sha256_final(&c, h);
    if (!ct_eq(h, kid, 8)) return PQC_FW_ERR_KEY_ID;
    if (pqc_sig_verify(sig, sig_len, m, body_len, CTX, sizeof CTX - 1, pk) != PQC_OK) return PQC_FW_ERR_SIGNATURE;

    /* ---- 2. policy ---- */
    size_t want_tl = strlen(target);
    if (want_tl != tl || memcmp(mtarget, target, tl) != 0) return PQC_FW_ERR_TARGET;
    if (version < min_version) return PQC_FW_ERR_ROLLBACK;

    /* ---- 3. streaming digest ---- */
    uint8_t chunk[PQC_FW_CHUNK];
    uint64_t total = 0;
    pqc_sha256_init(&c);
    for (;;) {
        long n = read(ud, chunk, sizeof chunk);
        if (n < 0) return PQC_FW_ERR_READ;
        if (n == 0) break;
        total += (uint64_t)n;
        if (total > image_len) return PQC_FW_ERR_LENGTH;
        pqc_sha256_update(&c, chunk, (size_t)n);
    }
    pqc_sha256_final(&c, h);
    if (total != image_len) return PQC_FW_ERR_LENGTH;
    if (!ct_eq(h, digest, 32)) return PQC_FW_ERR_DIGEST;
    return PQC_FW_ACCEPT;
}

typedef struct {
    const uint8_t *p;
    size_t left;
} buf_reader_t;

static long buf_read(void *ud, uint8_t *out, size_t n) {
    buf_reader_t *r = (buf_reader_t *)ud;
    if (n > r->left) n = r->left;
    memcpy(out, r->p, n);
    r->p += n;
    r->left -= n;
    return (long)n;
}

int pqc_fw_verify_buffer(const uint8_t *manifest, size_t manifest_len, const uint8_t pk[PQC_SIG_PUBLICKEYBYTES],
                         const char *target, uint32_t min_version, const uint8_t *image, size_t image_len) {
    buf_reader_t r = {image, image_len};
    return pqc_fw_verify(manifest, manifest_len, pk, target, min_version, buf_read, &r);
}

const char *pqc_fw_reason(int code) {
    switch (code) {
    case PQC_FW_ACCEPT: return "valid";
    case PQC_FW_ERR_MALFORMED: return "malformed manifest";
    case PQC_FW_ERR_KEY_ID: return "untrusted key id";
    case PQC_FW_ERR_SIGNATURE: return "manifest signature invalid";
    case PQC_FW_ERR_TARGET: return "target mismatch";
    case PQC_FW_ERR_ROLLBACK: return "version below minimum";
    case PQC_FW_ERR_LENGTH: return "image length mismatch";
    case PQC_FW_ERR_DIGEST: return "image digest mismatch";
    case PQC_FW_ERR_READ: return "image read error";
    default: return "unknown";
    }
}
