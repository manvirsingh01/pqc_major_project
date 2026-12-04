/*
 * Peak-stack measurement by stack painting.
 *
 * The benchmark runs on a dedicated stack [lo, hi) set up by the HAL, so the
 * bounds are known exactly on every platform. Before an operation the free
 * part of that stack (from lo up to just below the caller) is filled with a
 * pattern; afterwards the lowest overwritten word marks the deepest point
 * the operation (plus any interrupt that fired meanwhile) reached.
 */
#include "bench_internal.h"

#define PATTERN 0xA5C3A5C3u

static uintptr_t g_lo, g_hi;
static uintptr_t g_ref;   /* stack depth at paint time */
static uintptr_t g_top;   /* highest painted address (exclusive) */

/* Address of a local in a non-inlined frame: an approximation of the stack
 * pointer one call below the caller. Returned as an integer so the compiler
 * cannot treat it as a dangling pointer. */
static BENCH_NOINLINE uintptr_t current_sp(void) {
    volatile uint32_t marker = 0;
    uintptr_t p = (uintptr_t)&marker;
    (void)marker;
    return p;
}

void stackmeter_init(uint8_t *lo, uint8_t *hi) {
    g_lo = ((uintptr_t)lo + 15u) & ~(uintptr_t)15u;
    g_hi = (uintptr_t)hi;
    g_ref = g_top = 0;
}

size_t stackmeter_total(void) { return (size_t)(g_hi - g_lo); }

size_t stackmeter_available(void) {
    uintptr_t sp = current_sp();
    if (g_lo == 0 || sp < g_lo + BENCH_STACK_MARGIN) {
        return 0;
    }
    return (size_t)(sp - BENCH_STACK_MARGIN - g_lo);
}

BENCH_NOINLINE void stackmeter_paint(void) {
    uintptr_t ref = current_sp();
    uintptr_t top = (ref - BENCH_STACK_MARGIN) & ~(uintptr_t)3u;
    g_ref = ref;
    g_top = top;
    if (g_lo == 0 || top <= g_lo) {
        return;
    }
    for (volatile uint32_t *w = (volatile uint32_t *)g_lo; (uintptr_t)w < top; w++) {
        *w = PATTERN;
    }
}

size_t stackmeter_peak(int *overflow) {
    if (overflow) {
        *overflow = 0;
    }
    if (g_lo == 0 || g_top <= g_lo) {
        return 0;
    }
    const volatile uint32_t *w = (const volatile uint32_t *)g_lo;
    while ((uintptr_t)w < g_top && *w == PATTERN) {
        w++;
    }
    if ((uintptr_t)w == g_lo && overflow) {
        *overflow = 1; /* deepest painted word was overwritten */
    }
    return (size_t)(g_ref - (uintptr_t)w);
}
