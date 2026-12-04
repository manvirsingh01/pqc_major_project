/*
 * Compile-time configuration. Every value can be overridden with -D in
 * platformio.ini (build_flags), the host Makefile (CFLAGS) or the
 * PLATFORMIO_BUILD_FLAGS environment variable (used by tools/sizes.py).
 */
#ifndef BENCH_CONFIG_H
#define BENCH_CONFIG_H

/* ---- Which algorithms are compiled in ------------------------------
 * BENCH_DEFAULT_ENABLE sets the default for all of them; each can then be
 * switched individually. tools/sizes.py builds with
 * -DBENCH_DEFAULT_ENABLE=0 -DBENCH_<ALG>=1 to isolate one algorithm's
 * flash/RAM cost. Unused algorithms are removed by the linker
 * (--gc-sections), so the build reflects what a real product would ship. */
#ifndef BENCH_DEFAULT_ENABLE
#define BENCH_DEFAULT_ENABLE 1
#endif
#ifndef BENCH_X25519
#define BENCH_X25519 BENCH_DEFAULT_ENABLE
#endif
#ifndef BENCH_ED25519
#define BENCH_ED25519 BENCH_DEFAULT_ENABLE
#endif
#ifndef BENCH_ML_KEM_512
#define BENCH_ML_KEM_512 BENCH_DEFAULT_ENABLE
#endif
#ifndef BENCH_ML_KEM_768
#define BENCH_ML_KEM_768 BENCH_DEFAULT_ENABLE
#endif
#ifndef BENCH_ML_KEM_1024
#define BENCH_ML_KEM_1024 BENCH_DEFAULT_ENABLE
#endif
#ifndef BENCH_ML_DSA_44
#define BENCH_ML_DSA_44 BENCH_DEFAULT_ENABLE
#endif
#ifndef BENCH_ML_DSA_65
#define BENCH_ML_DSA_65 BENCH_DEFAULT_ENABLE
#endif
#ifndef BENCH_ML_DSA_87
#define BENCH_ML_DSA_87 BENCH_DEFAULT_ENABLE
#endif

/* Scenarios (session handshakes, firmware verification). */
#ifndef BENCH_SCENARIOS
#define BENCH_SCENARIOS 1
#endif

/* ---- Run parameters (defaults for bench_config_t) ------------------ */
#ifndef BENCH_ITERATIONS
#define BENCH_ITERATIONS 100
#endif
#ifndef BENCH_MIN_ITERATIONS
#define BENCH_MIN_ITERATIONS 10
#endif
#ifndef BENCH_TIME_BUDGET_MS
#define BENCH_TIME_BUDGET_MS 60000
#endif
#ifndef BENCH_STACK_ITERS
#define BENCH_STACK_ITERS 3
#endif
#ifndef BENCH_SIG_MSG_BYTES
#define BENCH_SIG_MSG_BYTES 32
#endif
#ifndef BENCH_FW_IMAGE_BYTES
#define BENCH_FW_IMAGE_BYTES (128u * 1024u)
#endif
#ifndef BENCH_ENERGY_MS
#define BENCH_ENERGY_MS 0          /* set e.g. 2000 to enable the energy phase */
#endif
#ifndef BENCH_ENERGY_GAP_MS
#define BENCH_ENERGY_GAP_MS 500
#endif
#ifndef BENCH_WORKLOAD_PCT
#define BENCH_WORKLOAD_PCT 0
#endif
#ifndef BENCH_EMIT_SAMPLES
#define BENCH_EMIT_SAMPLES 0
#endif
#ifndef BENCH_IGNORE_STACK_ESTIMATES
#define BENCH_IGNORE_STACK_ESTIMATES 0
#endif

/* ---- Platform knobs ------------------------------------------------- */
#ifndef BENCH_BOARD
#define BENCH_BOARD "unknown"
#endif
#ifndef BENCH_MARKER_PIN
#define BENCH_MARKER_PIN -1        /* GPIO for energy windows; -1 = none */
#endif
/* Upper bound on the dedicated benchmark stack the HAL tries to allocate. */
#ifndef BENCH_STACK_MAX_BYTES
#define BENCH_STACK_MAX_BYTES (256u * 1024u)
#endif
/* Heap left free after the benchmark stack is allocated (SHAKE contexts,
 * serial driver, ...). */
#ifndef BENCH_HEAP_RESERVE_BYTES
#define BENCH_HEAP_RESERVE_BYTES 4096u
#endif
/* Delay before the run starts, so a host can attach to the serial port. */
#ifndef BENCH_START_DELAY_MS
#define BENCH_START_DELAY_MS 2000
#endif

#define BENCH_PROTOCOL_VERSION 1

#endif /* BENCH_CONFIG_H */
