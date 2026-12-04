/*
 * Host (macOS / Linux) HAL: used for development, unit tests and as a
 * desktop reference point. The benchmark runs on a pthread whose stack we
 * allocate ourselves, so stack metering works the same way as on devices.
 */
#define _DEFAULT_SOURCE
#define _DARWIN_C_SOURCE
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#if defined(__APPLE__)
#include <sys/random.h>
#endif

#include "bench.h"

#ifndef HOST_STACK_BYTES
#define HOST_STACK_BYTES (4u * 1024u * 1024u)
#endif

static const char *g_board = "host";

void bhal_host_set_board(const char *name) { g_board = name; }

uint32_t bhal_ticks(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint32_t)((uint64_t)ts.tv_sec * 1000000000ull + (uint64_t)ts.tv_nsec);
}
uint32_t bhal_tick_hz(void) { return 1000000000u; }
uint32_t bhal_cpu_hz(void) { return 0; }
const char *bhal_timer_name(void) { return "clock_gettime-monotonic"; }

void bhal_random(uint8_t *out, size_t n) {
    while (n) {
        size_t c = n > 256 ? 256 : n;
        if (getentropy(out, c) != 0) {
            perror("getentropy");
            abort();
        }
        out += c;
        n -= c;
    }
}
const char *bhal_rng_name(void) { return "getentropy"; }

void bhal_write(const char *s, size_t n) {
    fwrite(s, 1, n, stdout);
    fflush(stdout);
}
void bhal_marker(int on) { (void)on; }
void bhal_yield(void) {}
void bhal_delay_ms(uint32_t ms) { usleep(ms * 1000u); }

const char *bhal_board(void) { return g_board; }
const char *bhal_arch(void) {
#if defined(__aarch64__) || defined(__arm64__)
    return "aarch64";
#elif defined(__x86_64__)
    return "x86_64";
#else
    return "host";
#endif
}

uint32_t bhal_workload_start(uint32_t pct) { (void)pct; return 0; }
void bhal_workload_stop(void) {}

typedef struct {
    void (*fn)(void *);
    void *arg;
} thunk_t;

static void *thread_main(void *p) {
    thunk_t *t = (thunk_t *)p;
    t->fn(t->arg);
    return NULL;
}

int bhal_run_on_stack(void (*fn)(void *), void *arg, uint8_t **lo, uint8_t **hi,
                     size_t reserve_heap_bytes) {
    (void)reserve_heap_bytes;
    size_t page = (size_t)sysconf(_SC_PAGESIZE);
    size_t size = (HOST_STACK_BYTES + page - 1) / page * page;
    void *stack = NULL;
    if (posix_memalign(&stack, page, size) != 0) {
        return -1;
    }
    *lo = (uint8_t *)stack;
    *hi = (uint8_t *)stack + size;

    pthread_attr_t attr;
    pthread_t th;
    thunk_t t = { fn, arg };
    int rc = pthread_attr_init(&attr);
    if (rc == 0) rc = pthread_attr_setstack(&attr, stack, size);
    if (rc == 0) rc = pthread_create(&th, &attr, thread_main, &t);
    if (rc == 0) rc = pthread_join(th, NULL);
    pthread_attr_destroy(&attr);
    free(stack);
    return rc;
}
