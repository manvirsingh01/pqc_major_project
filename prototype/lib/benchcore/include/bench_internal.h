/*
 * Internal interfaces of benchcore, shared by its source files and the host
 * unit tests. Not needed by platform code.
 */
#ifndef BENCH_INTERNAL_H
#define BENCH_INTERNAL_H

#include <stddef.h>
#include <stdint.h>

#include "bench.h"

#ifdef __cplusplus
extern "C" {
#endif

#if defined(__GNUC__) || defined(__clang__)
#define BENCH_NOINLINE __attribute__((noinline))
#else
#define BENCH_NOINLINE
#endif

/* ------------------------------------------------------------------ */
/* Algorithm registry (algs.c)                                          */
/* ------------------------------------------------------------------ */
typedef struct {
    const char *name;         /* "ML-KEM-512", "X25519" */
    const char *family;       /* "pq" or "classical" */
    const char *impl;         /* implementation, e.g. "pqclean-clean" */
    int nist_level;           /* NIST security category (classical: 1 ~ 128-bit) */
    size_t pk_bytes, sk_bytes, ct_bytes, ss_bytes;
    /* Peak stack the slowest operation needed on a 64-bit host build;
     * used to skip an algorithm on a device whose stack is clearly too
     * small instead of crashing. 32-bit targets need slightly less. */
    size_t est_stack;
    int (*keypair)(uint8_t *pk, uint8_t *sk);
    int (*encaps)(uint8_t *ct, uint8_t *ss, const uint8_t *pk);
    int (*decaps)(uint8_t *ss, const uint8_t *ct, const uint8_t *sk);
} bench_kem_t;

typedef struct {
    const char *name;
    const char *family;
    const char *impl;
    int nist_level;
    size_t pk_bytes, sk_bytes, sig_bytes;   /* sig_bytes = maximum */
    size_t est_stack;
    int (*keypair)(uint8_t *pk, uint8_t *sk);
    int (*sign)(uint8_t *sig, size_t *siglen, const uint8_t *m, size_t mlen,
                const uint8_t *sk);
    /* Returns 0 if and only if the signature is valid. */
    int (*verify)(const uint8_t *sig, size_t siglen, const uint8_t *m,
                  size_t mlen, const uint8_t *pk);
} bench_sig_t;

/* A KEM and signature pair used together in a session handshake. */
typedef struct {
    const char *name;         /* e.g. "ML-KEM-512+ML-DSA-44" */
    const char *kem;
    const char *sig;
} bench_suite_t;

size_t bench_kem_count(void);
const bench_kem_t *bench_kem_get(size_t i);
size_t bench_sig_count(void);
const bench_sig_t *bench_sig_get(size_t i);
size_t bench_suite_count(void);
const bench_suite_t *bench_suite_get(size_t i);
const bench_kem_t *bench_kem_find(const char *name);
const bench_sig_t *bench_sig_find(const char *name);

/* ------------------------------------------------------------------ */
/* Stack metering (stackmeter.c)                                        */
/* ------------------------------------------------------------------ */
/* Bytes below the painting function's frame that are never painted, so
 * painting cannot clobber the painter's own frame. Reported stack use
 * therefore has a floor and a resolution of about this many bytes. */
#define BENCH_STACK_MARGIN 256u

void stackmeter_init(uint8_t *lo, uint8_t *hi);
/* Stack bytes still free below the caller (minus the margin). */
size_t stackmeter_available(void);
/* Paints the free stack; call right before the operation. */
void stackmeter_paint(void);
/* Peak stack used since the last paint, in bytes. Sets *overflow if the
 * whole painted area was consumed (the result is then a lower bound). */
size_t stackmeter_peak(int *overflow);
size_t stackmeter_total(void);

/* ------------------------------------------------------------------ */
/* Heap tracking (heap.c)                                               */
/* ------------------------------------------------------------------ */
void *bench_malloc(size_t n);     /* also declared in pqclean/common/bench_alloc.h */
void bench_free(void *p);
void bench_heap_reset_peak(void);
size_t bench_heap_peak(void);     /* peak bytes outstanding since reset */
size_t bench_heap_current(void);

/* ------------------------------------------------------------------ */
/* Statistics (stats.c)                                                 */
/* ------------------------------------------------------------------ */
typedef struct {
    uint32_t n;
    uint64_t min_ns, max_ns;
    double mean, m2;           /* Welford running mean / sum of squares */
} bench_stats_t;

void stats_init(bench_stats_t *s);
void stats_add(bench_stats_t *s, uint64_t ns);
uint64_t stats_mean_ns(const bench_stats_t *s);
uint64_t stats_sd_ns(const bench_stats_t *s);
uint64_t ticks_to_ns(uint32_t ticks);
uint64_t ns_to_cycles(uint64_t ns);   /* 0 if the CPU clock is unknown */

/* ------------------------------------------------------------------ */
/* Output: one JSON object per line, prefixed with "@@" (out.c)         */
/* ------------------------------------------------------------------ */
void out_begin(const char *type);
void out_str(const char *key, const char *val);
void out_u64(const char *key, uint64_t v);
void out_i64(const char *key, int64_t v);
void out_end(void);
/* Formats v in decimal into buf (>= 21 bytes); returns the length. */
size_t fmt_u64(char *buf, uint64_t v);

/* ------------------------------------------------------------------ */
/* Benchmarks (bench.c, scenarios.c)                                    */
/* ------------------------------------------------------------------ */
typedef struct {
    const bench_config_t *cfg;
    int failures;
    uint32_t energy_seq;
} bench_ctx_t;

int bench_name_selected(const bench_ctx_t *ctx, const char *name);
/* Elapsed time is accumulated from per-iteration deltas (a 32-bit cycle
 * counter wraps every ~18 s at 240 MHz, so it cannot time a whole run). */
int bench_should_continue(const bench_ctx_t *ctx, uint32_t done, uint64_t elapsed_ns);
void bench_kem_run(bench_ctx_t *ctx, const bench_kem_t *k);
void bench_sig_run(bench_ctx_t *ctx, const bench_sig_t *s);
void bench_session_run(bench_ctx_t *ctx, const bench_suite_t *suite, int static_server_key);
void bench_fw_run(bench_ctx_t *ctx, const bench_sig_t *s);
size_t bench_session_need(const bench_suite_t *suite);
size_t bench_fw_need(const bench_sig_t *s);

/* Emits an "alg" record for an algorithm that was not run. */
void bench_emit_skip(const char *kind, const char *alg, const char *reason,
                     size_t est_stack, size_t avail_stack);
/* Returns 1 if there is enough stack for est bytes (or estimates are ignored).
 * est includes the algorithm's buffers, which are allocated on the stack. */
int bench_stack_ok(const bench_ctx_t *ctx, size_t est, size_t *avail);

/* One timed measurement of an operation, with optional stack/heap metering. */
typedef struct {
    bench_stats_t time;
    size_t stack_peak;
    size_t heap_peak;
    int stack_overflow;
    uint32_t ok, fail;
} bench_op_t;

void bench_op_init(bench_op_t *op);
void bench_op_emit(bench_ctx_t *ctx, const char *kind, const char *alg,
                   const char *opname, const bench_op_t *op);
void bench_emit_sample(bench_ctx_t *ctx, const char *alg, const char *opname,
                       uint32_t i, uint64_t ns);

/* Shared random message filler for scenarios. */
void bench_fill(uint8_t *p, size_t n);

#ifdef __cplusplus
}
#endif

#endif /* BENCH_INTERNAL_H */
