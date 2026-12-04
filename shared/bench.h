/*
 * Benchmark harness shared by the host pilot (shared/bench_host.c) and the
 * ESP32 firmware (firmware/main/main.c).
 *
 * Output: one line per timed attempt,
 *   RESULT {"stage":"A","alg":"ML-KEM-512","op":"keygen","iter":-10,"ok":true,
 *           "t_ns":123456,"cycles":null,"stack_hwm_bytes":null,"heap_peak_bytes":null}
 * Stage-D records add "decision" and "reason". INFO {json} lines mark start/done.
 * Negative iter = warm-up.
 *
 * Fields a platform cannot measure are emitted as null; the harness never
 * computes or estimates them. Probes and correctness checks run outside the
 * timed interval.
 */
#ifndef PQC_BENCH_H
#define PQC_BENCH_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* probe_end return bits: which outputs it filled in. */
#define BENCH_HAVE_CYCLES 1
#define BENCH_HAVE_STACK 2
#define BENCH_HAVE_HEAP 4

typedef struct {
    /* Monotonic clock in nanoseconds (resolution reported via clock_name). */
    uint64_t (*now_ns)(void);
    /* Optional per-operation probes; NULL means "not measured" -> null.
     * probe_begin runs just before the start timestamp, probe_end just after the stop one. */
    void (*probe_begin)(void);
    int (*probe_end)(int64_t *cycles, int64_t *stack_hwm_bytes, int64_t *heap_peak_bytes);
    /* Emit one complete line (no trailing newline included). */
    void (*emit)(const char *line);
    const char *clock_name;
    const char *platform;
    int warmups;
    int iterations;
} bench_cfg_t;

/* Stage A: ML-KEM-512, ML-DSA-44, P-256 reference. Returns failed measured attempts. */
int bench_stage_a(const bench_cfg_t *cfg);

/* Stage B: the same primitive loop, labelled "B"; the platform runs its 1 Hz
 * sensor task concurrently and reports that task's samples itself. */
int bench_stage_b(const bench_cfg_t *cfg);

/* The three families Stage A/B run, in this order. For role-specific images
 * (one family only); the caller emits the start/done INFO lines itself. */
int bench_kem(const bench_cfg_t *cfg, const char *stage);
int bench_sig(const bench_cfg_t *cfg, const char *stage);
int bench_p256(const bench_cfg_t *cfg, const char *stage);

/* Building blocks for platform-specific stages (C, E, sensor samples).
 * bench_begin runs probe_begin and returns the start timestamp; bench_end must be
 * called right after the stop timestamp t1 (it runs probe_end and emits the line).
 * extra: "" or ",\"key\":value,..." appended to the JSON object. Returns ok. */
uint64_t bench_begin(const bench_cfg_t *cfg);
int bench_end(const bench_cfg_t *cfg, const char *stage, const char *alg, const char *op, int iter, int ok,
              uint64_t t0, uint64_t t1, const char *extra);
/* Same line format, without probes (cycles/stack/heap emitted as null). */
void bench_emit_unprobed(const bench_cfg_t *cfg, const char *stage, const char *alg, const char *op, int iter,
                         int ok, uint64_t t_ns, const char *extra);
void bench_info(const bench_cfg_t *cfg, const char *stage, const char *event, int failures);

/* Stage D fixture: a signed manifest over a deterministic image (see
 * bench_fixture_image_byte stream / scripts/generate_fixture.py). */
typedef struct {
    const uint8_t *pk;            /* trusted ML-DSA-44 public key */
    const uint8_t *manifest;
    size_t manifest_len;
    const char *target;
    uint32_t min_version;
    uint32_t image_len;
    uint32_t image_seed;          /* xorshift32 seed of the image byte stream */
} bench_fw_fixture_t;

/* Stage D: verify the valid image (must ACCEPT) and a one-bit-modified copy
 * (must REJECT) as separate operations. Returns failed measured attempts. */
int bench_stage_d(const bench_cfg_t *cfg, const bench_fw_fixture_t *fx);

/* Fills out[0..n) with the fixture image bytes starting at offset 0. */
void bench_fixture_image(uint32_t seed, uint8_t *out, size_t n);

#ifdef __cplusplus
}
#endif
#endif
