/*
 * Arduino HAL for the supported device families. Each section implements
 * the bhal_* functions declared in lib/benchcore/include/bench.h.
 *
 *   ESP32 / ESP32-C3 / ESP32-S3 (arduino-esp32):
 *     timer = CPU cycle counter, RNG = hardware TRNG, benchmark stack = a
 *     FreeRTOS task whose stack we allocate (largest internal-RAM block).
 *   RP2040 (arduino-pico):
 *     timer = 1 MHz system timer (Cortex-M0+ has no cycle counter),
 *     RNG = ROSC-based hwrand32, stack switched in assembly.
 *   STM32 (stm32duino):
 *     timer = DWT cycle counter on M3/M4/M7/M33, micros() on M0/M0+,
 *     RNG = SHAKE256 DRBG seeded from the chip UID and timing jitter
 *     (NOT cryptographically secure; fine for benchmarking only),
 *     stack switched in assembly.
 */
#include <Arduino.h>
#include <stdlib.h>
#include <string.h>

#include "bench.h"
extern "C" {
#include "common/fips202.h"
}

#if defined(ARDUINO_ARCH_ESP32)
#include <esp_system.h>
#include <esp_heap_caps.h>
#if __has_include(<esp_random.h>)
#include <esp_random.h>
#endif
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>
#elif defined(ARDUINO_ARCH_RP2040)
#include <pico/time.h>
#endif

/* ------------------------------------------------------------------ */
/* Common                                                               */
/* ------------------------------------------------------------------ */
extern "C" {

void bhal_write(const char *s, size_t n) { Serial.write((const uint8_t *)s, n); }

void bhal_marker(int on) {
#if BENCH_MARKER_PIN >= 0
    digitalWrite(BENCH_MARKER_PIN, on ? HIGH : LOW);
#else
    (void)on;
#endif
}

void bhal_delay_ms(uint32_t ms) { delay(ms); }
const char *bhal_board(void) { return BENCH_BOARD; }

} /* extern "C" */

/* SHAKE256-based DRBG for boards without a usable TRNG. Benchmark only. */
static uint8_t g_drbg[32];
static uint32_t g_drbg_ctr;

__attribute__((unused)) static void drbg_seed(const uint8_t *seed, size_t n) {
    uint8_t buf[96];
    size_t m = n < 64 ? n : 64;
    memcpy(buf, g_drbg, 32);
    memcpy(buf + 32, seed, m);
    shake256(g_drbg, 32, buf, 32 + m);
}

__attribute__((unused)) static void drbg_generate(uint8_t *out, size_t n) {
    uint8_t in[36];
    while (n) {
        uint8_t block[64];
        memcpy(in, g_drbg, 32);
        memcpy(in + 32, &g_drbg_ctr, 4);
        g_drbg_ctr++;
        shake256(block, sizeof block, in, sizeof in);
        memcpy(g_drbg, block, 32); /* ratchet */
        size_t c = n < 32 ? n : 32;
        memcpy(out, block + 32, c);
        out += c;
        n -= c;
    }
}

/* ------------------------------------------------------------------ */
/* ARM Cortex-M: run a function on a caller-provided stack.             */
/* Works on ARMv6-M (M0/M0+) and ARMv7-M/ARMv8-M. r4 keeps the old sp.  */
/* ------------------------------------------------------------------ */
#if defined(__arm__) && defined(__thumb__) && !defined(ARDUINO_ARCH_ESP32)
#define HAVE_ARM_STACK_SWITCH 1
extern "C" __attribute__((naked, noinline)) void arm_call_on_stack(void (*fn)(void *), void *arg,
                                                                   void *stack_top) {
    __asm volatile(
        "push {r4, lr}   \n"
        "mov  r4, sp     \n"
        "mov  sp, r2     \n"
        "mov  r3, r0     \n"
        "mov  r0, r1     \n"
        "blx  r3         \n"
        "mov  sp, r4     \n"
        "pop  {r4, pc}   \n");
}

/* Largest block malloc will give us, probed downwards in 1 KiB steps. */
static size_t largest_malloc(size_t max) {
    for (size_t n = max & ~(size_t)1023u; n >= 1024u; n -= 1024u) {
        void *p = malloc(n);
        if (p) {
            free(p);
            return n;
        }
    }
    return 0;
}

static int arm_run_on_stack(void (*fn)(void *), void *arg, uint8_t **lo, uint8_t **hi,
                            size_t reserve) {
    size_t avail = largest_malloc(BENCH_STACK_MAX_BYTES + reserve);
    if (avail <= reserve + 2048u) {
        return -1;
    }
    size_t size = (avail - reserve) & ~(size_t)7u;
    uint8_t *stack = (uint8_t *)malloc(size);
    if (!stack) {
        return -1;
    }
    *lo = stack;
    *hi = (uint8_t *)(((uintptr_t)stack + size) & ~(uintptr_t)7u);
    arm_call_on_stack(fn, arg, *hi);
    free(stack);
    return 0;
}
#endif

/* ================================================================== */
#if defined(ARDUINO_ARCH_ESP32)
/* ================================================================== */
static TaskHandle_t g_load_task;
static volatile uint32_t g_load_busy_ms;

static void load_task(void *) {
    for (;;) {
        uint32_t start = millis();
        while (millis() - start < g_load_busy_ms) {
        }
        vTaskDelay(pdMS_TO_TICKS(10 - g_load_busy_ms));
    }
}

extern "C" {
uint32_t bhal_ticks(void) { return (uint32_t)ESP.getCycleCount(); }
uint32_t bhal_tick_hz(void) { return (uint32_t)getCpuFrequencyMhz() * 1000000u; }
uint32_t bhal_cpu_hz(void) { return (uint32_t)getCpuFrequencyMhz() * 1000000u; }
const char *bhal_timer_name(void) { return "ccount"; }
void bhal_random(uint8_t *out, size_t n) { esp_fill_random(out, n); }
const char *bhal_rng_name(void) { return "esp_fill_random"; }
void bhal_yield(void) { vTaskDelay(1); }
const char *bhal_arch(void) {
#if defined(CONFIG_IDF_TARGET_ESP32C3)
    return "esp32c3-riscv";
#elif defined(CONFIG_IDF_TARGET_ESP32S3)
    return "esp32s3-xtensa-lx7";
#elif defined(CONFIG_IDF_TARGET_ESP32)
    return "esp32-xtensa-lx6";
#else
    return "esp32-family";
#endif
}

/* 10 ms period, busy for pct% of it, on the benchmark's core at a higher
 * priority, so it preempts the crypto like an application task would. */
uint32_t bhal_workload_start(uint32_t pct) {
    if (pct == 0) return 0;
    if (pct > 90) pct = 90;
    g_load_busy_ms = pct / 10;
    if (g_load_busy_ms == 0) g_load_busy_ms = 1;
    if (!g_load_task) {
        xTaskCreatePinnedToCore(load_task, "load", 2048, NULL, 2, &g_load_task, ARDUINO_RUNNING_CORE);
    } else {
        vTaskResume(g_load_task);
    }
    return g_load_busy_ms * 10;
}
void bhal_workload_stop(void) {
    if (g_load_task) vTaskSuspend(g_load_task);
}

typedef struct {
    void (*fn)(void *);
    void *arg;
    volatile int done;
} thunk_t;

static void bench_task(void *p) {
    thunk_t *t = (thunk_t *)p;
    t->fn(t->arg);
    t->done = 1;
    vTaskDelete(NULL);
}

static StaticTask_t g_tcb;

int bhal_run_on_stack(void (*fn)(void *), void *arg, uint8_t **lo, uint8_t **hi,
                     size_t reserve) {
    const uint32_t caps = MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT;
    size_t largest = heap_caps_get_largest_free_block(caps);
    if (largest <= reserve + 4096u) return -1;
    size_t size = largest - reserve;
    if (size > BENCH_STACK_MAX_BYTES) size = BENCH_STACK_MAX_BYTES;
    size &= ~(size_t)15u;
    uint8_t *stack = (uint8_t *)heap_caps_malloc(size, caps);
    if (!stack) return -1;
    *lo = stack;
    *hi = stack + size;
    thunk_t t = { fn, arg, 0 };
    /* ESP-IDF stack depth is in bytes. */
    TaskHandle_t h = xTaskCreateStaticPinnedToCore(bench_task, "pqcbench", size, &t, 1,
                                                   (StackType_t *)stack, &g_tcb,
                                                   ARDUINO_RUNNING_CORE);
    if (!h) {
        heap_caps_free(stack);
        return -1;
    }
    while (!t.done) delay(20);
    while (eTaskGetState(h) != eDeleted) delay(5);
    delay(20);
    heap_caps_free(stack);
    return 0;
}
} /* extern "C" */

void bhal_platform_init(void) {
#if BENCH_MARKER_PIN >= 0
    pinMode(BENCH_MARKER_PIN, OUTPUT);
    digitalWrite(BENCH_MARKER_PIN, LOW);
#endif
}

/* ================================================================== */
#elif defined(ARDUINO_ARCH_RP2040)
/* ================================================================== */
static repeating_timer_t g_load_timer;
static volatile uint32_t g_load_busy_us;
static bool g_load_on;

static bool load_cb(repeating_timer_t *) {
    busy_wait_us_32(g_load_busy_us);
    return true;
}

extern "C" {
uint32_t bhal_ticks(void) { return time_us_32(); }
uint32_t bhal_tick_hz(void) { return 1000000u; }
uint32_t bhal_cpu_hz(void) { return rp2040.f_cpu(); }
const char *bhal_timer_name(void) { return "timer-1MHz"; }
void bhal_random(uint8_t *out, size_t n) {
    while (n) {
        uint32_t r = rp2040.hwrand32();
        size_t c = n < 4 ? n : 4;
        memcpy(out, &r, c);
        out += c;
        n -= c;
    }
}
const char *bhal_rng_name(void) { return "rp2040-hwrand32"; }
void bhal_yield(void) {}
const char *bhal_arch(void) { return "rp2040-cortex-m0plus"; }

/* 1 ms timer interrupt that stays busy for pct% of the period. */
uint32_t bhal_workload_start(uint32_t pct) {
    if (pct == 0) return 0;
    if (pct > 90) pct = 90;
    g_load_busy_us = pct * 10u;
    if (!g_load_on) {
        g_load_on = add_repeating_timer_us(-1000, load_cb, NULL, &g_load_timer);
    }
    return g_load_on ? pct : 0;
}
void bhal_workload_stop(void) {
    if (g_load_on) {
        cancel_repeating_timer(&g_load_timer);
        g_load_on = false;
    }
}

int bhal_run_on_stack(void (*fn)(void *), void *arg, uint8_t **lo, uint8_t **hi,
                     size_t reserve) {
    return arm_run_on_stack(fn, arg, lo, hi, reserve);
}
} /* extern "C" */

void bhal_platform_init(void) {
#if BENCH_MARKER_PIN >= 0
    pinMode(BENCH_MARKER_PIN, OUTPUT);
    digitalWrite(BENCH_MARKER_PIN, LOW);
#endif
}

/* ================================================================== */
#elif defined(ARDUINO_ARCH_STM32)
/* ================================================================== */
#if defined(__ARM_ARCH_7M__) || defined(__ARM_ARCH_7EM__) || defined(__ARM_ARCH_8M_MAIN__)
#define HAVE_DWT 1
#define DEMCR (*(volatile uint32_t *)0xE000EDFCu)
#define DWT_CTRL (*(volatile uint32_t *)0xE0001000u)
#define DWT_CYCCNT (*(volatile uint32_t *)0xE0001004u)
#endif

static HardwareTimer *g_load_timer;
static volatile uint32_t g_load_busy_us;

static void load_cb(void) {
    uint32_t start = micros();
    while (micros() - start < g_load_busy_us) {
    }
}

extern "C" {
#if HAVE_DWT
uint32_t bhal_ticks(void) { return DWT_CYCCNT; }
uint32_t bhal_tick_hz(void) { return SystemCoreClock; }
const char *bhal_timer_name(void) { return "dwt-cyccnt"; }
#else
uint32_t bhal_ticks(void) { return micros(); }
uint32_t bhal_tick_hz(void) { return 1000000u; }
const char *bhal_timer_name(void) { return "micros"; }
#endif
uint32_t bhal_cpu_hz(void) { return SystemCoreClock; }
void bhal_random(uint8_t *out, size_t n) { drbg_generate(out, n); }
const char *bhal_rng_name(void) { return "shake256-drbg-NOT-SECURE"; }
void bhal_yield(void) {}
const char *bhal_arch(void) {
#if defined(__ARM_ARCH_7EM__)
    return "stm32-cortex-m4/m7";
#elif defined(__ARM_ARCH_7M__)
    return "stm32-cortex-m3";
#elif defined(__ARM_ARCH_8M_MAIN__)
    return "stm32-cortex-m33";
#elif defined(__ARM_ARCH_6M__)
    return "stm32-cortex-m0/m0plus";
#else
    return "stm32";
#endif
}

/* TIM2 at 1 kHz, busy for pct% of each period inside the interrupt. */
uint32_t bhal_workload_start(uint32_t pct) {
    if (pct == 0) return 0;
    if (pct > 90) pct = 90;
    g_load_busy_us = pct * 10u;
    if (!g_load_timer) {
        g_load_timer = new HardwareTimer(TIM2);
        g_load_timer->setOverflow(1000, HERTZ_FORMAT);
        g_load_timer->attachInterrupt(load_cb);
    }
    g_load_timer->resume();
    return pct;
}
void bhal_workload_stop(void) {
    if (g_load_timer) g_load_timer->pause();
}

int bhal_run_on_stack(void (*fn)(void *), void *arg, uint8_t **lo, uint8_t **hi,
                     size_t reserve) {
    return arm_run_on_stack(fn, arg, lo, hi, reserve);
}
} /* extern "C" */

void bhal_platform_init(void) {
#if HAVE_DWT
    DEMCR |= (1u << 24); /* TRCENA */
    DWT_CYCCNT = 0;
    DWT_CTRL |= 1u;      /* CYCCNTENA */
#endif
    uint32_t seed[8];
    seed[0] = HAL_GetUIDw0();
    seed[1] = HAL_GetUIDw1();
    seed[2] = HAL_GetUIDw2();
    for (int i = 3; i < 8; i++) {
        delayMicroseconds(37 + i);
        seed[i] = micros() ^ (bhal_ticks() << 7);
#if defined(ATEMP)
        seed[i] ^= (uint32_t)analogRead(ATEMP) << 16;
#endif
    }
    drbg_seed((const uint8_t *)seed, sizeof seed);
#if BENCH_MARKER_PIN >= 0
    pinMode(BENCH_MARKER_PIN, OUTPUT);
    digitalWrite(BENCH_MARKER_PIN, LOW);
#endif
}

/* ================================================================== */
#else
#error "No HAL for this Arduino core yet: add a section to src/hal_arduino.cpp"
#endif
