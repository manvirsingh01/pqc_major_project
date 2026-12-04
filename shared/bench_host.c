#define _POSIX_C_SOURCE 200809L /* clock_gettime under -std=c11 on glibc */
#if defined(__APPLE__)
#define _DARWIN_C_SOURCE /* _POSIX_C_SOURCE hides clock_gettime_nsec_np / CLOCK_UPTIME_RAW */
#endif
/* Host driver for the Stage-A harness: build/pqc_bench [--warmups N] [--iterations N] */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include "bench.h"

#if defined(__APPLE__)
/* macOS CLOCK_MONOTONIC has 1 us resolution; CLOCK_UPTIME_RAW ticks at ~42 ns. */
#define CLOCK_NAME "CLOCK_UPTIME_RAW_ns"
static uint64_t now_ns(void) { return clock_gettime_nsec_np(CLOCK_UPTIME_RAW); }
#else
#define CLOCK_NAME "CLOCK_MONOTONIC_ns"
static uint64_t now_ns(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000000000ull + (uint64_t)ts.tv_nsec;
}
#endif

static void emit(const char *line) {
    fputs(line, stdout);
    fputc('\n', stdout);
    fflush(stdout);
}

int main(int argc, char **argv) {
    bench_cfg_t cfg = {now_ns, NULL, NULL, emit, CLOCK_NAME, "host", 10, 100};
    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "--warmups") && i + 1 < argc) {
            cfg.warmups = atoi(argv[++i]);
        } else if (!strcmp(argv[i], "--iterations") && i + 1 < argc) {
            cfg.iterations = atoi(argv[++i]);
        } else {
            fprintf(stderr, "usage: %s [--warmups N] [--iterations N]\n", argv[0]);
            return 2;
        }
    }
    if (cfg.warmups < 0 || cfg.iterations < 1) {
        fprintf(stderr, "invalid counts\n");
        return 2;
    }
    return bench_stage_a(&cfg) == 0 ? 0 : 1;
}
