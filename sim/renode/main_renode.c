/*
 * Renode driver for the shared crypto adapter + Stage-A/D harness (Phase 6, simulated).
 *
 * One source for every fabricated profile (sim/renode/profiles.json); the profile
 * fixes CPU, clock, RAM and flash, the role fixes which operations are linked:
 *   PQC_ROLE_KEM        ML-KEM-512 keygen/encaps/decaps            (Stage A rows)
 *   PQC_ROLE_SIGN       ML-DSA-44 keygen/sign/verify               (Stage A rows)
 *   PQC_ROLE_VERIFY     firmware-manifest verification fixture     (Stage D rows)
 *   PQC_ROLE_CLASSICAL  P-256 ECDH/ECDSA reference                 (Stage A rows)
 *   PQC_ROLE_ALL        Stage A + Stage D
 *
 * Probes (all from the simulator, environment=simulation):
 *   cycles           Cortex-M: SysTick (24-bit + overflow count); RV32: mcycle. Renode
 *                    advances both with virtual time, and the runner sets the CPU's
 *                    PerformanceInMips to its clock in MHz, so this is an executed-
 *                    instruction count at IPC = 1: no pipeline, wait-state or bus model.
 *   t_ns             the same counter / declared clock: simulated time.
 *   stack_hwm_bytes  painted-stack scan, measured from the TOP of RAM (_estack), so it
 *                    includes start-up/main/harness frames: total stack footprint.
 *                    (ESP32 measures below the harness call site instead.)
 *   heap_peak_bytes  0 when nothing asked _sbrk for memory (it always refuses).
 * Peak RAM for a role = static (.data+.bss, from the ELF) + max stack_hwm_bytes.
 *
 * If the stack ever reaches the guard band just above .bss, the run stops with
 * INFO {"event":"error","kind":"FAIL_MEMORY",...}: memory may already be corrupted,
 * so that operation's result is not reported as a measurement.
 */
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "bench.h"
#include "crypto_adapter.h"

#if defined(PQC_ROLE_VERIFY) || defined(PQC_ROLE_ALL)
#include "fixture.h"
#endif

#ifndef PQC_PROFILE
#define PQC_PROFILE "unknown"
#endif
#ifndef PQC_ROLE
#define PQC_ROLE "unknown"
#endif
#ifndef PQC_CPU_MHZ
#error "PQC_CPU_MHZ must be set by the runner"
#endif
#ifndef WARMUPS
#define WARMUPS 10
#endif
#ifndef ITERATIONS
#define ITERATIONS 100
#endif

#define PAINT 0xA5
#define GUARD 64     /* bytes above .bss that must stay painted */
#define STACK_GAP 64 /* left unpainted below the probe's own frame */

int pqc_rng_init(void);
extern uint8_t _ebss, _estack, _sdata;
extern volatile uint32_t pqc_heap_requested;

/* ---------------- UART: PL011 model at 0x4000C000 on every profile ---------------- */
#define UART_BASE 0x4000C000u
#define UART_DR (*(volatile uint32_t *)(UART_BASE + 0x00))
#define UART_FR (*(volatile uint32_t *)(UART_BASE + 0x18))
#define UART_CR (*(volatile uint32_t *)(UART_BASE + 0x30))

static void uart_putc(char c) {
    while (UART_FR & (1u << 5)) {} /* TXFF */
    UART_DR = (uint32_t)(uint8_t)c;
}
static void emit(const char *line) {
    while (*line) uart_putc(*line++);
    uart_putc('\n');
}

/* ---------------- cycle counter ---------------- */
#if defined(__ARM_ARCH)
#define SYST_CSR (*(volatile uint32_t *)0xE000E010u)
#define SYST_RVR (*(volatile uint32_t *)0xE000E014u)
#define SYST_CVR (*(volatile uint32_t *)0xE000E018u)
#define SCB_ICSR (*(volatile uint32_t *)0xE000ED04u)
static volatile uint32_t s_wraps;
void pqc_systick(void) { s_wraps++; }
static void counter_init(void) {
    SYST_RVR = 0x00FFFFFFu;
    SYST_CVR = 0;
    SYST_CSR = 7u; /* enable, interrupt, processor clock */
}
static uint64_t counter(void) {
    uint32_t primask;
    __asm__ volatile("mrs %0, primask\n cpsid i" : "=r"(primask));
    uint32_t hi = s_wraps, v = SYST_CVR;
    if ((SCB_ICSR & (1u << 26)) && v > 0x00800000u) hi++; /* wrap pending, not yet serviced */
    __asm__ volatile("msr primask, %0" ::"r"(primask));
    return ((uint64_t)hi << 24) | (0x00FFFFFFu - v);
}
#define COUNTER_NAME "SysTick (Renode virtual time, IPC=1 model)"
void pqc_hardfault(void) {
    emit("INFO {\"event\":\"error\",\"kind\":\"hardfault\",\"detail\":\"Cortex-M HardFault (stack overflow out of RAM "
         "is one cause)\"}");
    for (;;) {}
}
#elif defined(__riscv)
static void counter_init(void) {}
static uint64_t counter(void) {
    uint32_t hi, lo, hi2;
    do {
        __asm__ volatile("rdcycleh %0" : "=r"(hi));
        __asm__ volatile("rdcycle %0" : "=r"(lo));
        __asm__ volatile("rdcycleh %0" : "=r"(hi2));
    } while (hi != hi2);
    return ((uint64_t)hi << 32) | lo;
}
#define COUNTER_NAME "mcycle (Renode, IPC=1 model)"
static void __attribute__((interrupt("machine"), aligned(4))) trap(void) {
    uint32_t cause, tval;
    char line[160];
    __asm__ volatile("csrr %0, mcause" : "=r"(cause));
    __asm__ volatile("csrr %0, mtval" : "=r"(tval));
    snprintf(line, sizeof line, "INFO {\"event\":\"error\",\"kind\":\"trap\",\"mcause\":%lu,\"mtval\":%lu}",
             (unsigned long)cause, (unsigned long)tval);
    emit(line);
    for (;;) {}
}
#endif

static uint64_t now_ns(void) { return counter() * 1000u / PQC_CPU_MHZ; }

/* ---------------- probes ---------------- */
static uint64_t s_c0;
static int64_t s_peak_stack;

static void __attribute__((noinline)) probe_begin(void) {
    uint8_t *sp = (uint8_t *)__builtin_frame_address(0);
    for (uint8_t *p = &_ebss; p < sp - STACK_GAP; p++) *(volatile uint8_t *)p = PAINT;
    s_c0 = counter();
}

static int probe_end(int64_t *cycles, int64_t *stack, int64_t *heap) {
    uint64_t c1 = counter();
    *cycles = (int64_t)(c1 - s_c0);
    const uint8_t *p = &_ebss;
    for (int i = 0; i < GUARD; i++) {
        if (p[i] != PAINT) {
            char line[200];
            snprintf(line, sizeof line,
                     "INFO {\"event\":\"error\",\"kind\":\"FAIL_MEMORY\",\"detail\":\"stack reached the %d-byte guard "
                     "band above .bss\",\"stack_capacity_bytes\":%lu}",
                     GUARD, (unsigned long)(&_estack - &_ebss));
            emit(line);
            for (;;) {}
        }
    }
    while (p < &_estack && *p == PAINT) p++;
    *stack = (int64_t)(&_estack - p);
    if (*stack > s_peak_stack) s_peak_stack = *stack;
    *heap = (int64_t)pqc_heap_requested;
    return BENCH_HAVE_CYCLES | BENCH_HAVE_STACK | BENCH_HAVE_HEAP;
}

int main(void) {
    char line[400];
    *(volatile uint32_t *)(UART_BASE + 0x2C) = 0x60u; /* LCRH: 8-bit words */
    UART_CR = 0x301u;                                /* UARTEN | TXE | RXE */
#if defined(__riscv)
    __asm__ volatile("csrw mtvec, %0" ::"r"(&trap));
#endif
    counter_init();
    if (pqc_rng_init() != 0) {
        emit("INFO {\"event\":\"error\",\"kind\":\"rng_init_failed\"}");
        for (;;) {}
    }
    snprintf(line, sizeof line,
             "INFO {\"event\":\"boot\",\"profile\":\"%s\",\"role\":\"%s\",\"cpu_mhz\":%d,\"ram_bytes\":%lu,"
             "\"static_ram_bytes\":%lu,\"stack_capacity_bytes\":%lu,\"counter\":\"%s\","
             "\"rng\":\"STM32 RNG peripheral model (Renode PRNG): NOT entropy\"}",
             PQC_PROFILE, PQC_ROLE, PQC_CPU_MHZ, (unsigned long)(&_estack - &_sdata),
             (unsigned long)(&_ebss - &_sdata), (unsigned long)(&_estack - &_ebss), COUNTER_NAME);
    emit(line);

    bench_cfg_t cfg = {now_ns, probe_begin, probe_end, emit, "renode_counter_ns", PQC_PROFILE, WARMUPS, ITERATIONS};
    int f = 0;
#if defined(PQC_ROLE_ALL)
    f += bench_stage_a(&cfg);
#elif defined(PQC_ROLE_KEM) || defined(PQC_ROLE_SIGN) || defined(PQC_ROLE_CLASSICAL)
    bench_info(&cfg, "A", "start", 0);
#if defined(PQC_ROLE_KEM)
    f += bench_kem(&cfg, "A");
#elif defined(PQC_ROLE_SIGN)
    f += bench_sig(&cfg, "A");
#else
    f += bench_p256(&cfg, "A");
#endif
    bench_info(&cfg, "A", "done", f);
#endif
#if defined(PQC_ROLE_VERIFY) || defined(PQC_ROLE_ALL)
    bench_fw_fixture_t fx = {fixture_pk, fixture_manifest, sizeof fixture_manifest, FIXTURE_TARGET,
                             FIXTURE_MIN_VERSION, FIXTURE_IMAGE_LEN, FIXTURE_IMAGE_SEED};
    f += bench_stage_d(&cfg, &fx);
#endif
    snprintf(line, sizeof line,
             "INFO {\"event\":\"selftest_done\",\"failures\":%d,\"peak_stack_bytes\":%lld,\"heap_requested_bytes\":%lu}",
             f, (long long)s_peak_stack, (unsigned long)pqc_heap_requested);
    emit(line);
    for (;;) {}
}
