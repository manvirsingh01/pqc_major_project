/* SHA-256 for the firmware verifier via mbedTLS. With CONFIG_MBEDTLS_HARDWARE_SHA
 * the ESP32 SHA engine is used when free (software fallback when it is busy). */
#include "mbedtls/sha256.h"
#include "sdkconfig.h"

#include "pqc_sha256.h"

_Static_assert(sizeof(mbedtls_sha256_context) <= sizeof(pqc_sha256_ctx), "pqc_sha256_ctx too small");

void pqc_sha256_init(pqc_sha256_ctx *c) {
    mbedtls_sha256_context *m = (mbedtls_sha256_context *)c;
    mbedtls_sha256_init(m);
    mbedtls_sha256_starts(m, 0);
}

void pqc_sha256_update(pqc_sha256_ctx *c, const uint8_t *d, size_t n) {
    mbedtls_sha256_update((mbedtls_sha256_context *)c, d, n);
}

void pqc_sha256_final(pqc_sha256_ctx *c, uint8_t out[32]) {
    mbedtls_sha256_context *m = (mbedtls_sha256_context *)c;
    mbedtls_sha256_finish(m, out);
    mbedtls_sha256_free(m);
}

const char *pqc_sha256_impl(void) {
#if CONFIG_MBEDTLS_HARDWARE_SHA
    return "mbedtls (ESP32 SHA engine enabled, sw fallback if busy)";
#else
    return "mbedtls (software)";
#endif
}
