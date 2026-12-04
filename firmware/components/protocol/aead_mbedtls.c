/* AES-256-GCM for the protocol, on mbedTLS (ESP-IDF's copy on the ESP32 and, for
 * the host interop build, the same mbedTLS source tree compiled natively). */
#include "pqc_protocol.h"

#include "mbedtls/gcm.h"

int pqc_aead_seal(const uint8_t key[32], const uint8_t nonce[12], const uint8_t *aad, size_t aad_len,
                  const uint8_t *pt, size_t pt_len, uint8_t *ct_and_tag) {
    mbedtls_gcm_context g;
    int rc;
    mbedtls_gcm_init(&g);
    rc = mbedtls_gcm_setkey(&g, MBEDTLS_CIPHER_ID_AES, key, 256);
    if (rc == 0)
        rc = mbedtls_gcm_crypt_and_tag(&g, MBEDTLS_GCM_ENCRYPT, pt_len, nonce, 12, aad, aad_len, pt, ct_and_tag,
                                       PQC_PROTO_TAG_LEN, ct_and_tag + pt_len);
    mbedtls_gcm_free(&g);
    return rc == 0 ? 0 : -1;
}

int pqc_aead_open(const uint8_t key[32], const uint8_t nonce[12], const uint8_t *aad, size_t aad_len,
                  const uint8_t *ct_and_tag, size_t ct_len_with_tag, uint8_t *pt) {
    mbedtls_gcm_context g;
    int rc;
    if (ct_len_with_tag < PQC_PROTO_TAG_LEN) return -1;
    size_t n = ct_len_with_tag - PQC_PROTO_TAG_LEN;
    mbedtls_gcm_init(&g);
    rc = mbedtls_gcm_setkey(&g, MBEDTLS_CIPHER_ID_AES, key, 256);
    if (rc == 0)
        rc = mbedtls_gcm_auth_decrypt(&g, n, nonce, 12, aad, aad_len, ct_and_tag + n, PQC_PROTO_TAG_LEN, ct_and_tag,
                                      pt);
    mbedtls_gcm_free(&g);
    return rc == 0 ? 0 : -1;
}
