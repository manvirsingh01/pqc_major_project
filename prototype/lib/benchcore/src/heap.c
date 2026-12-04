/*
 * Heap tracker. PQClean's fips202.c is built with bench_alloc.h, which
 * redirects its malloc/free here. Each block carries a small header with its
 * size so the number of bytes outstanding (and its peak) is exact.
 */
#include <stdlib.h>

#include "bench_internal.h"

typedef union {
    size_t size;
    max_align_t align;
} block_hdr_t;

static size_t g_cur, g_peak;

void *bench_malloc(size_t n) {
    block_hdr_t *h = (block_hdr_t *)malloc(sizeof(block_hdr_t) + n);
    if (h == NULL) {
        return NULL;
    }
    h->size = n;
    g_cur += n;
    if (g_cur > g_peak) {
        g_peak = g_cur;
    }
    return h + 1;
}

void bench_free(void *p) {
    if (p == NULL) {
        return;
    }
    block_hdr_t *h = (block_hdr_t *)p - 1;
    g_cur -= h->size;
    free(h);
}

void bench_heap_reset_peak(void) { g_peak = g_cur; }
size_t bench_heap_peak(void) { return g_peak; }
size_t bench_heap_current(void) { return g_cur; }
