/*
 * crypto_adapter implementation. Compile with the flags in the top-level
 * Makefile (or the ESP-IDF component), which fix the parameter sets:
 *   -DMLK_CONFIG_PARAMETER_SET=512 -DMLK_CONFIG_NAMESPACE_PREFIX=mlkem
 *   -DMLD_CONFIG_PARAMETER_SET=44  -DMLD_CONFIG_NAMESPACE_PREFIX=mldsa
 * The libraries themselves are compiled separately as single compilation
 * units (third_party/mlkem-native/mlkem/mlkem_native.c and the mldsa-native
 * equivalent) with the same flags.
 */
#include <string.h>

#include "crypto_adapter.h"
#include "mldsa_native.h"
#include "mlkem_native.h"
#include "uECC.h"

#if MLK_CONFIG_PARAMETER_SET != 512 || MLD_CONFIG_PARAMETER_SET != 44
#error "crypto_adapter is fixed to ML-KEM-512 / ML-DSA-44"
#endif

_Static_assert(PQC_KEM_PUBLICKEYBYTES == MLKEM512_PUBLICKEYBYTES, "ML-KEM-512 pk size");
_Static_assert(PQC_KEM_SECRETKEYBYTES == MLKEM512_SECRETKEYBYTES, "ML-KEM-512 sk size");
_Static_assert(PQC_KEM_CIPHERTEXTBYTES == MLKEM512_CIPHERTEXTBYTES, "ML-KEM-512 ct size");
_Static_assert(PQC_SIG_PUBLICKEYBYTES == MLDSA44_PUBLICKEYBYTES, "ML-DSA-44 pk size");
_Static_assert(PQC_SIG_SECRETKEYBYTES == MLDSA44_SECRETKEYBYTES, "ML-DSA-44 sk size");
_Static_assert(PQC_SIG_BYTES == MLDSA44_BYTES, "ML-DSA-44 signature size");

#ifndef PQC_ADAPTER_VERSION
#define PQC_ADAPTER_VERSION "mlkem-native v2.1.0 / mldsa-native v2.1.0 / micro-ecc v2.1"
#endif

const char *pqc_adapter_version(void) { return PQC_ADAPTER_VERSION; }

static int map(int rc) { return rc == 0 ? PQC_OK : PQC_ERR_FAIL; }

/* ---------------- ML-KEM-512 ---------------- */
int pqc_kem_keypair(uint8_t pk[PQC_KEM_PUBLICKEYBYTES], uint8_t sk[PQC_KEM_SECRETKEYBYTES]) {
    return map(mlkem_keypair(pk, sk));
}

int pqc_kem_encaps(uint8_t ct[PQC_KEM_CIPHERTEXTBYTES], uint8_t ss[PQC_KEM_SHAREDSECRETBYTES],
                   const uint8_t pk[PQC_KEM_PUBLICKEYBYTES]) {
    return map(mlkem_enc(ct, ss, pk));
}

int pqc_kem_decaps(uint8_t ss[PQC_KEM_SHAREDSECRETBYTES], const uint8_t ct[PQC_KEM_CIPHERTEXTBYTES],
                   const uint8_t sk[PQC_KEM_SECRETKEYBYTES]) {
    return map(mlkem_dec(ss, ct, sk));
}

/* ---------------- ML-DSA-44 ---------------- */
int pqc_sig_keypair(uint8_t pk[PQC_SIG_PUBLICKEYBYTES], uint8_t sk[PQC_SIG_SECRETKEYBYTES]) {
    return map(mldsa_keypair(pk, sk));
}

int pqc_sig_sign(uint8_t sig[PQC_SIG_BYTES], const uint8_t *m, size_t mlen, const uint8_t *ctx,
                 size_t ctxlen, const uint8_t sk[PQC_SIG_SECRETKEYBYTES]) {
    if (ctxlen > PQC_SIG_MAX_CONTEXT || (ctxlen && ctx == NULL) || (mlen && m == NULL)) {
        return PQC_ERR_ARG;
    }
    return map(mldsa_signature(sig, m, mlen, ctx, ctxlen, sk));
}

int pqc_sig_verify(const uint8_t *sig, size_t siglen, const uint8_t *m, size_t mlen,
                   const uint8_t *ctx, size_t ctxlen, const uint8_t pk[PQC_SIG_PUBLICKEYBYTES]) {
    if (ctxlen > PQC_SIG_MAX_CONTEXT || (ctxlen && ctx == NULL) || (mlen && m == NULL) || sig == NULL) {
        return PQC_ERR_ARG;
    }
    if (siglen != PQC_SIG_BYTES) {
        return PQC_ERR_VERIFY;
    }
    return mldsa_verify(sig, m, mlen, ctx, ctxlen, pk) == 0 ? PQC_OK : PQC_ERR_VERIFY;
}

/* ---------------- P-256 (micro-ecc) ---------------- */
static int uecc_rng(uint8_t *dest, unsigned size) { return randombytes(dest, size) == 0; }

static uECC_Curve p256(void) {
    uECC_set_rng(uecc_rng);
    return uECC_secp256r1();
}

int pqc_p256_keypair(uint8_t pk[PQC_P256_PUBLICKEYBYTES], uint8_t sk[PQC_P256_SECRETKEYBYTES]) {
    return uECC_make_key(pk, sk, p256()) ? PQC_OK : PQC_ERR_FAIL;
}

int pqc_p256_ecdh(uint8_t ss[PQC_P256_SHAREDSECRETBYTES], const uint8_t peer_pk[PQC_P256_PUBLICKEYBYTES],
                  const uint8_t sk[PQC_P256_SECRETKEYBYTES]) {
    return uECC_shared_secret(peer_pk, sk, ss, p256()) ? PQC_OK : PQC_ERR_FAIL;
}

int pqc_p256_sign(uint8_t sig[PQC_P256_SIGBYTES], const uint8_t digest[32],
                  const uint8_t sk[PQC_P256_SECRETKEYBYTES]) {
    return uECC_sign(sk, digest, 32, sig, p256()) ? PQC_OK : PQC_ERR_FAIL;
}

int pqc_p256_verify(const uint8_t sig[PQC_P256_SIGBYTES], const uint8_t digest[32],
                    const uint8_t pk[PQC_P256_PUBLICKEYBYTES]) {
    return uECC_verify(pk, digest, 32, sig, p256()) ? PQC_OK : PQC_ERR_VERIFY;
}

/* ---------------- Known-answer-test entry points ---------------- */
#if defined(PQC_ADAPTER_TEST_API)
int pqc_kem_keypair_derand(uint8_t pk[PQC_KEM_PUBLICKEYBYTES], uint8_t sk[PQC_KEM_SECRETKEYBYTES],
                           const uint8_t coins[64]) {
    return map(mlkem_keypair_derand(pk, sk, coins));
}

int pqc_kem_encaps_derand(uint8_t ct[PQC_KEM_CIPHERTEXTBYTES], uint8_t ss[PQC_KEM_SHAREDSECRETBYTES],
                          const uint8_t pk[PQC_KEM_PUBLICKEYBYTES], const uint8_t coins[32]) {
    return map(mlkem_enc_derand(ct, ss, pk, coins));
}

int pqc_sig_keypair_derand(uint8_t pk[PQC_SIG_PUBLICKEYBYTES], uint8_t sk[PQC_SIG_SECRETKEYBYTES],
                           const uint8_t seed[32]) {
    return map(mldsa_keypair_internal(pk, sk, seed));
}

int pqc_sig_sign_internal(uint8_t sig[PQC_SIG_BYTES], const uint8_t *m, size_t mlen,
                          const uint8_t *pre, size_t prelen, const uint8_t rnd[32],
                          const uint8_t sk[PQC_SIG_SECRETKEYBYTES]) {
    return map(mldsa_signature_internal(sig, m, mlen, pre, prelen, rnd, sk, 0));
}
#endif
