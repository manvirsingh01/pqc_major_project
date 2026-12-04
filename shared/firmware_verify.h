/*
 * Firmware manifest verifier (MCU side of host/manifest.py, format PQFW v1).
 * Produces a decision only: no activation, no persistent rollback counter.
 * The image is streamed in <= PQC_FW_CHUNK-byte pieces and never held whole.
 */
#ifndef PQC_FIRMWARE_VERIFY_H
#define PQC_FIRMWARE_VERIFY_H
#include <stddef.h>
#include <stdint.h>

#include "crypto_adapter.h"
#ifdef __cplusplus
extern "C" {
#endif

#define PQC_FW_CHUNK 1024

#define PQC_FW_ACCEPT 0
#define PQC_FW_ERR_MALFORMED (-10)
#define PQC_FW_ERR_KEY_ID (-11)
#define PQC_FW_ERR_SIGNATURE (-12)
#define PQC_FW_ERR_TARGET (-13)
#define PQC_FW_ERR_ROLLBACK (-14)
#define PQC_FW_ERR_LENGTH (-15)
#define PQC_FW_ERR_DIGEST (-16)
#define PQC_FW_ERR_READ (-17)

/* Reads up to n bytes of the image at the current position into buf.
 * Returns the number of bytes read (0 at end) or a negative value on error. */
typedef long (*pqc_fw_read_fn)(void *ud, uint8_t *buf, size_t n);

int pqc_fw_verify(const uint8_t *manifest, size_t manifest_len, const uint8_t pk[PQC_SIG_PUBLICKEYBYTES],
                  const char *target, uint32_t min_version, pqc_fw_read_fn read, void *ud);

/* Convenience for tests: the image is in memory (still hashed in 1 KiB chunks). */
int pqc_fw_verify_buffer(const uint8_t *manifest, size_t manifest_len, const uint8_t pk[PQC_SIG_PUBLICKEYBYTES],
                         const char *target, uint32_t min_version, const uint8_t *image, size_t image_len);

const char *pqc_fw_reason(int code);

#ifdef __cplusplus
}
#endif
#endif
