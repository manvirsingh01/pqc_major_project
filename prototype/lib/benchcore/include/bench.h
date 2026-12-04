/*
 * pqc-iot-bench: public API of the portable benchmark harness.
 *
 * The harness is plain C99 and knows nothing about the platform. Each
 * platform (host/hal_host.c, src/hal_arduino.cpp) implements the bhal_*
 * functions below; everything else lives in lib/benchcore/src.
 */
#ifndef BENCH_H
#define BENCH_H

#include <stddef.h>
#include <stdint.h>

#include "bench_config.h"

#ifdef __cplusplus
extern "C" {
#endif

/* ------------------------------------------------------------------ */
/* Run configuration (runtime; defaults come from bench_config.h)      */
/* ------------------------------------------------------------------ */
typedef struct {
    uint32_t iterations;       /* timed iterations per algorithm/scenario */
    uint32_t min_iterations;   /* never stop before this many, even past the time budget */
    uint32_t time_budget_ms;   /* per algorithm/scenario; 0 = no budget */
    uint32_t stack_iters;      /* iterations that also measure peak stack */
    uint32_t sig_msg_bytes;    /* message length signed in the signature benchmark */
    uint32_t fw_image_bytes;   /* simulated firmware image size for the fw-verify scenario */
    uint32_t energy_ms;        /* per-op energy window length; 0 = energy phase off */
    uint32_t energy_gap_ms;    /* idle gap (marker low) between energy windows */
    uint32_t workload_pct;     /* background CPU load during timing; 0 = none */
    int emit_samples;          /* also emit every raw timing sample */
    int ignore_stack_estimates;/* run algorithms even if the stack looks too small */
    const char *filter;        /* only algorithms whose name contains this; NULL = all */
} bench_config_t;

void bench_config_defaults(bench_config_t *cfg);

/* Runs the whole suite on a dedicated, measured stack. Returns the number of
 * failed checks (0 = everything verified). */
int bench_main(const bench_config_t *cfg);

/* ------------------------------------------------------------------ */
/* Platform HAL                                                         */
/* ------------------------------------------------------------------ */

/* Free-running counter; the harness computes deltas as (uint32_t)(b - a),
 * so a counter that wraps is fine as long as one operation does not take a
 * full wrap period. */
uint32_t bhal_ticks(void);
uint32_t bhal_tick_hz(void);
uint32_t bhal_cpu_hz(void);          /* 0 if unknown (cycles are then not reported) */
const char *bhal_timer_name(void);   /* e.g. "dwt-cyccnt", "micros", "ccount" */

void bhal_random(uint8_t *out, size_t n);
const char *bhal_rng_name(void);     /* names an insecure DRBG honestly */

void bhal_write(const char *s, size_t n);
void bhal_marker(int on);            /* energy-measurement GPIO; no-op if none */
void bhal_yield(void);               /* called between iterations (never inside a timed region) */
void bhal_delay_ms(uint32_t ms);

const char *bhal_board(void);
const char *bhal_arch(void);

/* Background load to emulate "typical device workload". Returns the load
 * actually applied in percent, or 0 if the platform does not support it. */
uint32_t bhal_workload_start(uint32_t pct);
void bhal_workload_stop(void);

/* Dedicated benchmark stack. The HAL allocates the largest stack it safely
 * can, fills in *lo / *hi (lowest and one-past-highest usable address) and
 * then calls fn(arg) with the stack pointer inside [lo, hi). Returns 0 on
 * success, non-zero if no stack could be set up. */
int bhal_run_on_stack(void (*fn)(void *), void *arg, uint8_t **lo, uint8_t **hi,
                     size_t reserve_heap_bytes);

#ifdef __cplusplus
}
#endif

#endif /* BENCH_H */
