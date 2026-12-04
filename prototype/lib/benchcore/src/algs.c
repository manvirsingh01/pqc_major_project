/*
 * Algorithm registry: a uniform KEM / signature interface over PQClean
 * (ML-KEM, ML-DSA) and Monocypher (X25519, Ed25519, the classical baseline).
 */
#include <string.h>

#include "bench_internal.h"

#include "monocypher.h"
#include "monocypher-ed25519.h"

#include "ml-kem-512/api.h"
#include "ml-kem-768/api.h"
#include "ml-kem-1024/api.h"
#include "ml-dsa-44/api.h"
#include "ml-dsa-65/api.h"
#include "ml-dsa-87/api.h"

/* ------------------------------------------------------------------ */
/* X25519 wrapped as a KEM (DHKEM-style), so it can be compared with     */
/* ML-KEM operation for operation:                                      */
/*   keypair: sk = (x, X), pk = X = x*G                                 */
/*   encaps:  e random, ct = E = e*G, ss = BLAKE2b-256(e*X || E || X)    */
/*   decaps:  ss = BLAKE2b-256(x*E || E || X)                           */
/* ------------------------------------------------------------------ */
#if BENCH_X25519
static void x25519_kdf(uint8_t ss[32], const uint8_t dh[32], const uint8_t ct[32],
                       const uint8_t pk[32]) {
    uint8_t buf[96];
    memcpy(buf, dh, 32);
    memcpy(buf + 32, ct, 32);
    memcpy(buf + 64, pk, 32);
    crypto_blake2b(ss, 32, buf, sizeof buf);
    crypto_wipe(buf, sizeof buf);
}

static int x25519_keypair(uint8_t *pk, uint8_t *sk) {
    bhal_random(sk, 32);
    crypto_x25519_public_key(pk, sk);
    memcpy(sk + 32, pk, 32);
    return 0;
}

static int x25519_encaps(uint8_t *ct, uint8_t *ss, const uint8_t *pk) {
    uint8_t e[32], dh[32];
    bhal_random(e, 32);
    crypto_x25519_public_key(ct, e);
    crypto_x25519(dh, e, pk);
    x25519_kdf(ss, dh, ct, pk);
    crypto_wipe(e, sizeof e);
    crypto_wipe(dh, sizeof dh);
    return 0;
}

static int x25519_decaps(uint8_t *ss, const uint8_t *ct, const uint8_t *sk) {
    uint8_t dh[32];
    crypto_x25519(dh, sk, ct);
    x25519_kdf(ss, dh, ct, sk + 32);
    crypto_wipe(dh, sizeof dh);
    return 0;
}
#endif

#if BENCH_ED25519
static int ed25519_keypair(uint8_t *pk, uint8_t *sk) {
    uint8_t seed[32];
    bhal_random(seed, sizeof seed);
    crypto_ed25519_key_pair(sk, pk, seed); /* wipes seed */
    return 0;
}

static int ed25519_sign(uint8_t *sig, size_t *siglen, const uint8_t *m, size_t mlen,
                        const uint8_t *sk) {
    crypto_ed25519_sign(sig, sk, m, mlen);
    *siglen = 64;
    return 0;
}

static int ed25519_verify(const uint8_t *sig, size_t siglen, const uint8_t *m, size_t mlen,
                          const uint8_t *pk) {
    if (siglen != 64) {
        return -1;
    }
    return crypto_ed25519_check(sig, pk, m, mlen);
}
#endif

/* est_stack values: peak stack of the most stack-hungry operation, measured
 * on a 64-bit host build of this code (Apple clang 21, -O2, arm64; see
 * `make bench`), rounded up to 256 bytes. 32-bit targets usually need a
 * little less, so these err towards skipping; build with
 * -DBENCH_IGNORE_STACK_ESTIMATES=1 to try anyway (overflow is then
 * detected by the stack meter's guard rather than prevented). */
#define KEM_ENTRY(NAME, NS, LEVEL, EST)                                               \
    { NAME, "pq", "pqclean-clean", LEVEL, NS##_CRYPTO_PUBLICKEYBYTES,                  \
      NS##_CRYPTO_SECRETKEYBYTES, NS##_CRYPTO_CIPHERTEXTBYTES, NS##_CRYPTO_BYTES, EST, \
      NS##_crypto_kem_keypair, NS##_crypto_kem_enc, NS##_crypto_kem_dec },

#define SIG_ENTRY(NAME, NS, LEVEL, EST)                                       \
    { NAME, "pq", "pqclean-clean", LEVEL, NS##_CRYPTO_PUBLICKEYBYTES,          \
      NS##_CRYPTO_SECRETKEYBYTES, NS##_CRYPTO_BYTES, EST, NS##_crypto_sign_keypair, \
      NS##_crypto_sign_signature, NS##_crypto_sign_verify },

static const bench_kem_t kems[] = {
#if BENCH_X25519
    { "X25519", "classical", "monocypher", 1, 32, 64, 32, 32, 1792,
      x25519_keypair, x25519_encaps, x25519_decaps },
#endif
#if BENCH_ML_KEM_512
    KEM_ENTRY("ML-KEM-512", PQCLEAN_MLKEM512_CLEAN, 1, 10240)
#endif
#if BENCH_ML_KEM_768
    KEM_ENTRY("ML-KEM-768", PQCLEAN_MLKEM768_CLEAN, 3, 15104)
#endif
#if BENCH_ML_KEM_1024
    KEM_ENTRY("ML-KEM-1024", PQCLEAN_MLKEM1024_CLEAN, 5, 21248)
#endif
    { NULL, NULL, NULL, 0, 0, 0, 0, 0, 0, NULL, NULL, NULL } /* sentinel */
};

static const bench_sig_t sigs[] = {
#if BENCH_ED25519
    { "Ed25519", "classical", "monocypher", 1, 32, 64, 64, 2304,
      ed25519_keypair, ed25519_sign, ed25519_verify },
#endif
#if BENCH_ML_DSA_44
    SIG_ENTRY("ML-DSA-44", PQCLEAN_MLDSA44_CLEAN, 2, 52224)
#endif
#if BENCH_ML_DSA_65
    SIG_ENTRY("ML-DSA-65", PQCLEAN_MLDSA65_CLEAN, 3, 79616)
#endif
#if BENCH_ML_DSA_87
    SIG_ENTRY("ML-DSA-87", PQCLEAN_MLDSA87_CLEAN, 5, 122624)
#endif
    { NULL, NULL, NULL, 0, 0, 0, 0, 0, NULL, NULL, NULL } /* sentinel */
};

/* Session suites: classical baseline, then PQ pairs at matching NIST levels. */
static const bench_suite_t suites[] = {
    { "X25519+Ed25519", "X25519", "Ed25519" },
    /* PQ key exchange with classical authentication: the usual first
     * migration step ("harvest now, decrypt later" protection). */
    { "ML-KEM-512+Ed25519", "ML-KEM-512", "Ed25519" },
    { "ML-KEM-512+ML-DSA-44", "ML-KEM-512", "ML-DSA-44" },
    { "ML-KEM-768+ML-DSA-65", "ML-KEM-768", "ML-DSA-65" },
    { "ML-KEM-1024+ML-DSA-87", "ML-KEM-1024", "ML-DSA-87" },
};

size_t bench_kem_count(void) { return sizeof kems / sizeof kems[0] - 1; }
const bench_kem_t *bench_kem_get(size_t i) { return &kems[i]; }
size_t bench_sig_count(void) { return sizeof sigs / sizeof sigs[0] - 1; }
const bench_sig_t *bench_sig_get(size_t i) { return &sigs[i]; }
size_t bench_suite_count(void) { return sizeof suites / sizeof suites[0]; }
const bench_suite_t *bench_suite_get(size_t i) { return &suites[i]; }

const bench_kem_t *bench_kem_find(const char *name) {
    for (size_t i = 0; i < bench_kem_count(); i++) {
        if (strcmp(kems[i].name, name) == 0) {
            return &kems[i];
        }
    }
    return NULL;
}

const bench_sig_t *bench_sig_find(const char *name) {
    for (size_t i = 0; i < bench_sig_count(); i++) {
        if (strcmp(sigs[i].name, name) == 0) {
            return &sigs[i];
        }
    }
    return NULL;
}
