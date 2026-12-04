/*
 * crypto_adapter: the one fixed crypto API used by every target (host
 * library, ESP32 firmware, simulated boards).
 *
 *   ML-KEM-512 (FIPS 203)  - mlkem-native, pinned in dependencies.lock
 *   ML-DSA-44  (FIPS 204)  - mldsa-native, pinned in dependencies.lock
 *   P-256 ECDH / ECDSA     - micro-ecc, the classical reference
 *
 * All functions return 0 on success and a negative PQC_ERR_* value on
 * failure. Randomness comes from randombytes(), which each platform supplies
 * (shared/random_host.c, firmware random_esp.c, ...). A platform without a
 * reviewed entropy source must make randombytes() fail, never fall back.
 */
#ifndef PQC_CRYPTO_ADAPTER_H
#define PQC_CRYPTO_ADAPTER_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define PQC_KEM_PUBLICKEYBYTES 800
#define PQC_KEM_SECRETKEYBYTES 1632
#define PQC_KEM_CIPHERTEXTBYTES 768
#define PQC_KEM_SHAREDSECRETBYTES 32

#define PQC_SIG_PUBLICKEYBYTES 1312
#define PQC_SIG_SECRETKEYBYTES 2560
#define PQC_SIG_BYTES 2420
#define PQC_SIG_MAX_CONTEXT 255

#define PQC_P256_PUBLICKEYBYTES 64   /* uncompressed X || Y, big endian */
#define PQC_P256_SECRETKEYBYTES 32
#define PQC_P256_SHAREDSECRETBYTES 32
#define PQC_P256_SIGBYTES 64         /* r || s */

#define PQC_OK 0
#define PQC_ERR_FAIL (-1)        /* operation failed (e.g. RNG, internal error) */
#define PQC_ERR_VERIFY (-2)      /* signature did not verify */
#define PQC_ERR_ARG (-3)         /* invalid argument (length, context) */

/* Library identification, e.g. "mlkem-native v2.1.0 / mldsa-native v2.1.0 / micro-ecc v2.1". */
const char *pqc_adapter_version(void);

/* ---- ML-KEM-512 ---- */
int pqc_kem_keypair(uint8_t pk[PQC_KEM_PUBLICKEYBYTES], uint8_t sk[PQC_KEM_SECRETKEYBYTES]);
int pqc_kem_encaps(uint8_t ct[PQC_KEM_CIPHERTEXTBYTES], uint8_t ss[PQC_KEM_SHAREDSECRETBYTES],
                   const uint8_t pk[PQC_KEM_PUBLICKEYBYTES]);
/* Implicit rejection: a malformed ciphertext yields a pseudorandom ss and PQC_OK. */
int pqc_kem_decaps(uint8_t ss[PQC_KEM_SHAREDSECRETBYTES], const uint8_t ct[PQC_KEM_CIPHERTEXTBYTES],
                   const uint8_t sk[PQC_KEM_SECRETKEYBYTES]);

/* ---- ML-DSA-44, pure mode with a context string (FIPS 204 Alg. 2/3) ---- */
int pqc_sig_keypair(uint8_t pk[PQC_SIG_PUBLICKEYBYTES], uint8_t sk[PQC_SIG_SECRETKEYBYTES]);
int pqc_sig_sign(uint8_t sig[PQC_SIG_BYTES], const uint8_t *m, size_t mlen, const uint8_t *ctx,
                 size_t ctxlen, const uint8_t sk[PQC_SIG_SECRETKEYBYTES]);
/* Returns PQC_OK if valid, PQC_ERR_VERIFY if not. */
int pqc_sig_verify(const uint8_t *sig, size_t siglen, const uint8_t *m, size_t mlen,
                   const uint8_t *ctx, size_t ctxlen, const uint8_t pk[PQC_SIG_PUBLICKEYBYTES]);

/* ---- P-256 classical reference (micro-ecc) ---- */
int pqc_p256_keypair(uint8_t pk[PQC_P256_PUBLICKEYBYTES], uint8_t sk[PQC_P256_SECRETKEYBYTES]);
int pqc_p256_ecdh(uint8_t ss[PQC_P256_SHAREDSECRETBYTES], const uint8_t peer_pk[PQC_P256_PUBLICKEYBYTES],
                  const uint8_t sk[PQC_P256_SECRETKEYBYTES]);
/* ECDSA over a 32-byte digest (the caller hashes, e.g. SHA-256). */
int pqc_p256_sign(uint8_t sig[PQC_P256_SIGBYTES], const uint8_t digest[32],
                  const uint8_t sk[PQC_P256_SECRETKEYBYTES]);
int pqc_p256_verify(const uint8_t sig[PQC_P256_SIGBYTES], const uint8_t digest[32],
                    const uint8_t pk[PQC_P256_PUBLICKEYBYTES]);

#if defined(PQC_ADAPTER_TEST_API)
/* Deterministic entry points for known-answer tests ONLY. Compiled in only
 * when PQC_ADAPTER_TEST_API is defined (host test library); firmware builds
 * never include them. They take explicit coins and never touch the RNG. */
int pqc_kem_keypair_derand(uint8_t pk[PQC_KEM_PUBLICKEYBYTES], uint8_t sk[PQC_KEM_SECRETKEYBYTES],
                           const uint8_t coins[64]);
int pqc_kem_encaps_derand(uint8_t ct[PQC_KEM_CIPHERTEXTBYTES], uint8_t ss[PQC_KEM_SHAREDSECRETBYTES],
                          const uint8_t pk[PQC_KEM_PUBLICKEYBYTES], const uint8_t coins[32]);
int pqc_sig_keypair_derand(uint8_t pk[PQC_SIG_PUBLICKEYBYTES], uint8_t sk[PQC_SIG_SECRETKEYBYTES],
                           const uint8_t seed[32]);
/* FIPS 204 ML-DSA.Sign_internal: pre is the formatted prefix (0x00||ctxlen||ctx for pure mode). */
int pqc_sig_sign_internal(uint8_t sig[PQC_SIG_BYTES], const uint8_t *m, size_t mlen,
                          const uint8_t *pre, size_t prelen, const uint8_t rnd[32],
                          const uint8_t sk[PQC_SIG_SECRETKEYBYTES]);
#endif

/* Provided by the platform. Must return 0 and fill out[0..n) with output of a
 * reviewed entropy source, or return non-zero. */
int randombytes(uint8_t *out, size_t n);

#ifdef __cplusplus
}
#endif

#endif /* PQC_CRYPTO_ADAPTER_H */
