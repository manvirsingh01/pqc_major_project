#include "bench.h"

#include <stdio.h>
#include <string.h>

#include "crypto_adapter.h"
#include "firmware_verify.h"
#include "pqc_sha256.h"

#define LINE_MAX_LEN 512

/* Static buffers: keep them off the measured stack. */
static uint8_t kem_pk[PQC_KEM_PUBLICKEYBYTES], kem_sk[PQC_KEM_SECRETKEYBYTES];
static uint8_t kem_ct[PQC_KEM_CIPHERTEXTBYTES], kem_ss1[32], kem_ss2[32];
static uint8_t sig_pk[PQC_SIG_PUBLICKEYBYTES], sig_sk[PQC_SIG_SECRETKEYBYTES], sig[PQC_SIG_BYTES];
static uint8_t ec_pk[64], ec_sk[32], ec_peer_pk[64], ec_peer_sk[32], ec_ss1[32], ec_ss2[32], ec_sig[64];

/* Both signature schemes sign the same 32-byte message (a fixed SHA-256 digest),
 * so neither side's timing includes hashing a longer payload. */
static const uint8_t MSG[32] = {
    0x9f, 0x86, 0xd0, 0x81, 0x88, 0x4c, 0x7d, 0x65, 0x9a, 0x2f, 0xea, 0xa0, 0xc5, 0x5a, 0xd0, 0x15,
    0xa3, 0xbf, 0x4f, 0x1b, 0x2b, 0x0b, 0x82, 0x2c, 0xd1, 0x5d, 0x6c, 0x15, 0xb0, 0xf0, 0x0a, 0x08};
static const uint8_t CTX[] = "pqc-iot-v1";
#define CTXLEN (sizeof(CTX) - 1)

typedef struct {
    const bench_cfg_t *cfg;
    const char *stage;
    uint64_t t0;
    int failures;
} run_t;

static void fmt_i64(char *buf, size_t n, int has, int64_t v) {
    if (has) {
        snprintf(buf, n, "%lld", (long long)v);
    } else {
        snprintf(buf, n, "null");
    }
}

static void start(run_t *r) {
    if (r->cfg->probe_begin) r->cfg->probe_begin();
    r->t0 = r->cfg->now_ns();
}

/* Called with the stop timestamp already taken. extra: "" or ",\"k\":v..." */
static void emit_line(const bench_cfg_t *cfg, const char *stage, const char *alg, const char *op, int iter, int ok,
                      uint64_t t_ns, int have, int64_t cyc, int64_t stk, int64_t heap, const char *extra) {
    char c[24], s[24], h[24], line[LINE_MAX_LEN];
    fmt_i64(c, sizeof c, have & BENCH_HAVE_CYCLES, cyc);
    fmt_i64(s, sizeof s, have & BENCH_HAVE_STACK, stk);
    fmt_i64(h, sizeof h, have & BENCH_HAVE_HEAP, heap);
    snprintf(line, sizeof line,
             "RESULT {\"stage\":\"%s\",\"alg\":\"%s\",\"op\":\"%s\",\"iter\":%d,\"ok\":%s,"
             "\"t_ns\":%llu,\"cycles\":%s,\"stack_hwm_bytes\":%s,\"heap_peak_bytes\":%s%s}",
             stage, alg, op, iter, ok ? "true" : "false", (unsigned long long)t_ns, c, s, h, extra);
    cfg->emit(line);
}

/* probe_end must run right after the stop timestamp, BEFORE any correctness check:
 * a check can be expensive (ECDH shared recomputes the peer's secret) and would
 * otherwise inflate cycles/stack while t_ns stayed correct (bug found 2026-12-04:
 * ECDH shared cycles were exactly 2x its t_ns on real ESP32 and every simulator). */
typedef struct { int have; int64_t cyc, stk, heap; } probe_t;

static probe_t probe_now(const run_t *r) {
    probe_t p = {0, 0, 0, 0};
    if (r->cfg->probe_end) p.have = r->cfg->probe_end(&p.cyc, &p.stk, &p.heap);
    return p;
}

static void record_probed(run_t *r, const char *alg, const char *op, int iter, int ok, uint64_t t1, probe_t p,
                          const char *extra) {
    emit_line(r->cfg, r->stage, alg, op, iter, ok, t1 - r->t0, p.have, p.cyc, p.stk, p.heap, extra);
    if (!ok && iter >= 0) r->failures++;
}

static void record(run_t *r, const char *alg, const char *op, int iter, int ok, uint64_t t1, const char *extra) {
    record_probed(r, alg, op, iter, ok, t1, probe_now(r), extra);
}

uint64_t bench_begin(const bench_cfg_t *cfg) {
    if (cfg->probe_begin) cfg->probe_begin();
    return cfg->now_ns();
}

int bench_end(const bench_cfg_t *cfg, const char *stage, const char *alg, const char *op, int iter, int ok,
              uint64_t t0, uint64_t t1, const char *extra) {
    run_t r = {cfg, stage, t0, 0};
    record(&r, alg, op, iter, ok, t1, extra ? extra : "");
    return ok;
}

void bench_emit_unprobed(const bench_cfg_t *cfg, const char *stage, const char *alg, const char *op, int iter,
                         int ok, uint64_t t_ns, const char *extra) {
    emit_line(cfg, stage, alg, op, iter, ok, t_ns, 0, 0, 0, 0, extra ? extra : "");
}

/* Timing covers only the call; the correctness check is evaluated after the stop timestamp. */
#define TIMED(r, alg, op, iter, call, check)                       \
    do {                                                           \
        int rc_;                                                   \
        uint64_t t1_;                                              \
        probe_t p_;                                                \
        start(r);                                                  \
        rc_ = (call);                                              \
        t1_ = (r)->cfg->now_ns();                                  \
        p_ = probe_now(r); /* before the check: see probe_now */   \
        record_probed(r, alg, op, iter, rc_ == PQC_OK && (check), t1_, p_, ""); \
    } while (0)

void bench_info(const bench_cfg_t *cfg, const char *stage, const char *event, int failures) {
    char line[LINE_MAX_LEN];
    snprintf(line, sizeof line,
             "INFO {\"event\":\"%s\",\"stage\":\"%s\",\"platform\":\"%s\",\"clock\":\"%s\",\"warmups\":%d,"
             "\"iterations\":%d,\"crypto\":\"%s\",\"sha256\":\"%s\",\"failures\":%d}",
             event, stage, cfg->platform, cfg->clock_name, cfg->warmups, cfg->iterations,
             pqc_adapter_version(), pqc_sha256_impl(), failures);
    cfg->emit(line);
}

/* Per-family loops. Exported separately so a role-specific image (e.g. KEM only)
 * links only that family's code and buffers (-ffunction-sections/-fdata-sections). */
int bench_kem(const bench_cfg_t *cfg, const char *stage) {
    run_t r = {cfg, stage, 0, 0};
    run_t *R = &r;
    for (int i = -cfg->warmups; i < cfg->iterations; i++) {
        TIMED(R, "ML-KEM-512", "keygen", i, pqc_kem_keypair(kem_pk, kem_sk), 1);
        TIMED(R, "ML-KEM-512", "encaps", i, pqc_kem_encaps(kem_ct, kem_ss1, kem_pk), 1);
        TIMED(R, "ML-KEM-512", "decaps", i, pqc_kem_decaps(kem_ss2, kem_ct, kem_sk),
              memcmp(kem_ss1, kem_ss2, 32) == 0);
    }
    return r.failures;
}

int bench_sig(const bench_cfg_t *cfg, const char *stage) {
    run_t r = {cfg, stage, 0, 0};
    run_t *R = &r;
    for (int i = -cfg->warmups; i < cfg->iterations; i++) {
        TIMED(R, "ML-DSA-44", "keygen", i, pqc_sig_keypair(sig_pk, sig_sk), 1);
        TIMED(R, "ML-DSA-44", "sign", i, pqc_sig_sign(sig, MSG, sizeof MSG, CTX, CTXLEN, sig_sk), 1);
        TIMED(R, "ML-DSA-44", "verify", i,
              pqc_sig_verify(sig, sizeof sig, MSG, sizeof MSG, CTX, CTXLEN, sig_pk), 1);
    }
    return r.failures;
}

int bench_p256(const bench_cfg_t *cfg, const char *stage) {
    run_t r = {cfg, stage, 0, 0};
    run_t *R = &r;
    for (int i = -cfg->warmups; i < cfg->iterations; i++) {
        /* ECDH: the peer key pair is generated untimed; only our side is timed. */
        int peer_ok = pqc_p256_keypair(ec_peer_pk, ec_peer_sk) == PQC_OK;
        TIMED(R, "ECDH-P256", "keygen", i, pqc_p256_keypair(ec_pk, ec_sk), peer_ok);
        TIMED(R, "ECDH-P256", "shared", i, pqc_p256_ecdh(ec_ss1, ec_peer_pk, ec_sk),
              pqc_p256_ecdh(ec_ss2, ec_pk, ec_peer_sk) == PQC_OK && memcmp(ec_ss1, ec_ss2, 32) == 0);
        TIMED(R, "ECDSA-P256", "sign", i, pqc_p256_sign(ec_sig, MSG, ec_sk), 1);
        TIMED(R, "ECDSA-P256", "verify", i, pqc_p256_verify(ec_sig, MSG, ec_pk), 1);
    }
    return r.failures;
}

static int primitives(const bench_cfg_t *cfg, const char *stage) {
    bench_info(cfg, stage, "start", 0);
    int failures = bench_kem(cfg, stage) + bench_sig(cfg, stage) + bench_p256(cfg, stage);
    bench_info(cfg, stage, "done", failures);
    return failures;
}

int bench_stage_a(const bench_cfg_t *cfg) { return primitives(cfg, "A"); }
int bench_stage_b(const bench_cfg_t *cfg) { return primitives(cfg, "B"); }

/* ---------------- Stage D ---------------- */

/* Image byte stream: xorshift32 words, little endian. Mirrored in scripts/generate_fixture.py. */
typedef struct {
    uint32_t state;
    uint32_t pos, len, tamper_at; /* tamper_at == UINT32_MAX: none */
    uint8_t word[4];
} img_reader_t;

static uint32_t xorshift32(uint32_t x) {
    x ^= x << 13;
    x ^= x >> 17;
    x ^= x << 5;
    return x;
}

static void img_reset(img_reader_t *r, uint32_t seed, uint32_t len, uint32_t tamper_at) {
    r->state = seed;
    r->pos = 0;
    r->len = len;
    r->tamper_at = tamper_at;
}

static long img_read(void *ud, uint8_t *out, size_t n) {
    img_reader_t *r = (img_reader_t *)ud;
    size_t k = 0;
    while (k < n && r->pos < r->len) {
        if ((r->pos & 3) == 0) {
            r->state = xorshift32(r->state);
            for (int b = 0; b < 4; b++) r->word[b] = (uint8_t)(r->state >> (8 * b));
        }
        uint8_t v = r->word[r->pos & 3];
        if (r->pos == r->tamper_at) v ^= 0x01;
        out[k++] = v;
        r->pos++;
    }
    return (long)k;
}

void bench_fixture_image(uint32_t seed, uint8_t *out, size_t n) {
    img_reader_t r;
    img_reset(&r, seed, (uint32_t)n, UINT32_MAX);
    img_read(&r, out, n);
}

int bench_stage_d(const bench_cfg_t *cfg, const bench_fw_fixture_t *fx) {
    run_t r = {cfg, "D", 0, 0};
    img_reader_t img;
    char extra[96];
    bench_info(cfg, "D", "start", 0);
    for (int i = -cfg->warmups; i < cfg->iterations; i++) {
        for (int tampered = 0; tampered <= 1; tampered++) {
            img_reset(&img, fx->image_seed, fx->image_len, tampered ? fx->image_len / 2 : UINT32_MAX);
            start(&r);
            int rc = pqc_fw_verify(fx->manifest, fx->manifest_len, fx->pk, fx->target, fx->min_version,
                                   img_read, &img);
            uint64_t t1 = cfg->now_ns();
            /* Decision is checked after the timer stops. */
            int ok = tampered ? rc == PQC_FW_ERR_DIGEST : rc == PQC_FW_ACCEPT;
            snprintf(extra, sizeof extra, ",\"decision\":\"%s\",\"reason\":\"%s\",\"image_bytes\":%lu",
                     rc == PQC_FW_ACCEPT ? "accept" : "reject", pqc_fw_reason(rc), (unsigned long)fx->image_len);
            record(&r, "ML-DSA-44+SHA-256", tampered ? "fw_verify_tampered" : "fw_verify_valid", i, ok, t1,
                   extra);
        }
    }
    bench_info(cfg, "D", "done", r.failures);
    return r.failures;
}
