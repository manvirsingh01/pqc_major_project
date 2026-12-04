/*
 * pqc-iot-bench addition (not part of PQClean).
 *
 * PQClean's fips202.c allocates its incremental SHAKE/SHA-3 contexts on the
 * heap. Including this header from fips202.c routes those calls through the
 * benchmark's heap tracker (lib/benchcore/src/heap.c) so peak heap use per
 * operation can be reported. It is the only change made to vendored code.
 */
#ifndef BENCH_ALLOC_H
#define BENCH_ALLOC_H

#include <stddef.h>

#ifdef __cplusplus
extern "C" {
#endif

void *bench_malloc(size_t n);
void bench_free(void *p);

#ifdef __cplusplus
}
#endif

#define malloc(n) bench_malloc(n)
#define free(p) bench_free(p)

#endif
