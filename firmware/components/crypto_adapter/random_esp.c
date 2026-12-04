/*
 * ESP32 entropy for randombytes().
 *
 * esp_fill_random() reads the hardware RNG, which is only a true entropy
 * source while Wi-Fi/Bluetooth is running or while the SAR-ADC noise source
 * is enabled with bootloader_random_enable(). The self-test runs without
 * Wi-Fi, so pqc_rng_init() enables that source. Until pqc_rng_init() has
 * succeeded, randombytes() FAILS — it never falls back to a weaker generator.
 * (Phase 4: call bootloader_random_disable() before starting Wi-Fi; Wi-Fi
 * then provides the entropy.)
 */
#include <stdint.h>
#include <stddef.h>

#include "bootloader_random.h"
#include "esp_random.h"

#include "crypto_adapter.h"
#include "pqc_rng_esp.h"

static volatile int s_ready;

int pqc_rng_init(void) {
    bootloader_random_enable();
    s_ready = 1;
    return 0;
}

const char *pqc_rng_name(void) {
    return "esp_fill_random (hardware RNG, SAR-ADC entropy via bootloader_random_enable)";
}

int randombytes(uint8_t *out, size_t n) {
    if (!s_ready) {
        return -1;
    }
    esp_fill_random(out, n);
    return 0;
}
