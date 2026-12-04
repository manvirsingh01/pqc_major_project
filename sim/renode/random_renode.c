/*
 * randombytes() for the Renode profiles: the STM32 RNG peripheral MODEL mapped at
 * 0x50060800 in every generated platform. In Renode its output comes from the
 * simulator's seeded PRNG: functional only, NEVER evidence of entropy.
 * Fails (non-zero) if the peripheral is absent, reports a seed/clock error or never
 * becomes ready; there is no fallback.
 */
#include <stddef.h>
#include <stdint.h>

#include "crypto_adapter.h"

#define RNG_BASE 0x50060800u
#define RNG_CR (*(volatile uint32_t *)(RNG_BASE + 0x0))
#define RNG_SR (*(volatile uint32_t *)(RNG_BASE + 0x4))
#define RNG_DR (*(volatile uint32_t *)(RNG_BASE + 0x8))
#define RNG_EN (1u << 2)
#define SR_DRDY 1u
#define SR_ERR (0x6u | 0x60u) /* CECS|SECS and CEIS|SEIS */
#define SPIN 100000

static int ready;

int pqc_rng_init(void) {
    RNG_CR = RNG_EN;
    for (int i = 0; i < SPIN; i++) {
        uint32_t sr = RNG_SR;
        if (sr & SR_ERR) return -1;
        if (sr & SR_DRDY) {
            ready = 1;
            return 0;
        }
    }
    return -1;
}

int randombytes(uint8_t *out, size_t n) {
    if (!ready) return -1;
    while (n) {
        int i = 0;
        uint32_t sr;
        while (!((sr = RNG_SR) & SR_DRDY)) {
            if ((sr & SR_ERR) || ++i > SPIN) return -1;
        }
        uint32_t w = RNG_DR;
        for (int b = 0; b < 4 && n; b++, n--) *out++ = (uint8_t)(w >> (8 * b));
    }
    return 0;
}
