/* Minimal mbedTLS config for the HOST interop build only (Makefile: make interop).
 * The firmware uses ESP-IDF's own mbedTLS configuration, not this file. */
#define MBEDTLS_AES_C
#define MBEDTLS_GCM_C
#define MBEDTLS_CIPHER_C
