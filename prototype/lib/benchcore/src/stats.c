#include <math.h>

#include "bench_internal.h"

void stats_init(bench_stats_t *s) {
    s->n = 0;
    s->min_ns = UINT64_MAX;
    s->max_ns = 0;
    s->mean = 0.0;
    s->m2 = 0.0;
}

void stats_add(bench_stats_t *s, uint64_t ns) {
    double x = (double)ns;
    s->n++;
    double d = x - s->mean;
    s->mean += d / (double)s->n;
    s->m2 += d * (x - s->mean);
    if (ns < s->min_ns) {
        s->min_ns = ns;
    }
    if (ns > s->max_ns) {
        s->max_ns = ns;
    }
}

uint64_t stats_mean_ns(const bench_stats_t *s) {
    return s->n ? (uint64_t)(s->mean + 0.5) : 0;
}

uint64_t stats_sd_ns(const bench_stats_t *s) {
    if (s->n < 2) {
        return 0;
    }
    return (uint64_t)(sqrt(s->m2 / (double)(s->n - 1)) + 0.5);
}

uint64_t ticks_to_ns(uint32_t ticks) {
    uint32_t hz = bhal_tick_hz();
    if (hz == 1000000000u) {
        return ticks;
    }
    return ((uint64_t)ticks * 1000000000ull + hz / 2) / hz;
}

uint64_t ns_to_cycles(uint64_t ns) {
    uint32_t hz = bhal_cpu_hz();
    if (hz == 0) {
        return 0;
    }
    /* ns * hz can exceed 2^64 for very long runs; split to stay exact enough. */
    return (ns / 1000u) * (uint64_t)hz / 1000000u + ((ns % 1000u) * (uint64_t)hz) / 1000000000u;
}
