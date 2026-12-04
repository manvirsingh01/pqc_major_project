/* PQClean's randomness hook, served by the platform HAL. */
#include "bench.h"
#include "common/randombytes.h"

int randombytes(uint8_t *output, size_t n) {
    bhal_random(output, n);
    return 0;
}
