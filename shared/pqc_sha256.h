/* SHA-256 interface used by the firmware verifier. Host: sha256_portable.c.
 * ESP32: firmware/components/crypto_adapter/sha256_esp.c (mbedTLS, may use the
 * hardware SHA engine; pqc_sha256_impl() names which one is in use). */
#ifndef PQC_SHA256_H
#define PQC_SHA256_H
#include <stddef.h>
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    /* Large enough for the portable state and for mbedtls_sha256_context. */
    uint64_t opaque[32];
} pqc_sha256_ctx;

void pqc_sha256_init(pqc_sha256_ctx *c);
void pqc_sha256_update(pqc_sha256_ctx *c, const uint8_t *d, size_t n);
void pqc_sha256_final(pqc_sha256_ctx *c, uint8_t out[32]);
const char *pqc_sha256_impl(void);

#ifdef __cplusplus
}
#endif
#endif
