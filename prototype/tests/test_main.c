/* Host unit tests for benchcore and the vendored algorithms. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "bench_internal.h"

static int g_fail, g_checks;

#define CHECK(cond)                                                           \
    do {                                                                      \
        g_checks++;                                                           \
        if (!(cond)) {                                                        \
            g_fail++;                                                         \
            fprintf(stderr, "FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond);   \
        }                                                                     \
    } while (0)

/* Sizes from FIPS 203 (ML-KEM) and FIPS 204 (ML-DSA). */
static const struct { const char *name; size_t pk, sk, ct, ss; } kem_sizes[] = {
    { "ML-KEM-512", 800, 1632, 768, 32 },
    { "ML-KEM-768", 1184, 2400, 1088, 32 },
    { "ML-KEM-1024", 1568, 3168, 1568, 32 },
    { "X25519", 32, 64, 32, 32 },
};
static const struct { const char *name; size_t pk, sk, sig; } sig_sizes[] = {
    { "ML-DSA-44", 1312, 2560, 2420 },
    { "ML-DSA-65", 1952, 4032, 3309 },
    { "ML-DSA-87", 2592, 4896, 4627 },
    { "Ed25519", 32, 64, 64 },
};

static void test_kems(void) {
    CHECK(bench_kem_count() == 4);
    for (size_t i = 0; i < sizeof kem_sizes / sizeof kem_sizes[0]; i++) {
        const bench_kem_t *k = bench_kem_find(kem_sizes[i].name);
        CHECK(k != NULL);
        if (!k) continue;
        CHECK(k->pk_bytes == kem_sizes[i].pk);
        CHECK(k->sk_bytes == kem_sizes[i].sk);
        CHECK(k->ct_bytes == kem_sizes[i].ct);
        CHECK(k->ss_bytes == kem_sizes[i].ss);
        uint8_t *pk = malloc(k->pk_bytes), *sk = malloc(k->sk_bytes), *ct = malloc(k->ct_bytes);
        uint8_t ss1[32], ss2[32], ss3[32];
        for (int r = 0; r < 20; r++) {
            CHECK(k->keypair(pk, sk) == 0);
            CHECK(k->encaps(ct, ss1, pk) == 0);
            CHECK(k->decaps(ss2, ct, sk) == 0);
            CHECK(memcmp(ss1, ss2, 32) == 0);
            ct[r] ^= 0x10;
            k->decaps(ss3, ct, sk);
            CHECK(memcmp(ss1, ss3, 32) != 0);
        }
        free(pk); free(sk); free(ct);
    }
}

static void test_sigs(void) {
    CHECK(bench_sig_count() == 4);
    for (size_t i = 0; i < sizeof sig_sizes / sizeof sig_sizes[0]; i++) {
        const bench_sig_t *s = bench_sig_find(sig_sizes[i].name);
        CHECK(s != NULL);
        if (!s) continue;
        CHECK(s->pk_bytes == sig_sizes[i].pk);
        CHECK(s->sk_bytes == sig_sizes[i].sk);
        CHECK(s->sig_bytes == sig_sizes[i].sig);
        uint8_t *pk = malloc(s->pk_bytes), *sk = malloc(s->sk_bytes), *sig = malloc(s->sig_bytes);
        uint8_t msg[59];
        size_t siglen;
        for (int r = 0; r < 10; r++) {
            bhal_random(msg, sizeof msg);
            CHECK(s->keypair(pk, sk) == 0);
            CHECK(s->sign(sig, &siglen, msg, sizeof msg, sk) == 0);
            CHECK(siglen == s->sig_bytes);
            CHECK(s->verify(sig, siglen, msg, sizeof msg, pk) == 0);
            msg[r] ^= 1;
            CHECK(s->verify(sig, siglen, msg, sizeof msg, pk) != 0);
            msg[r] ^= 1;
            sig[r * 3] ^= 0x80;
            CHECK(s->verify(sig, siglen, msg, sizeof msg, pk) != 0);
        }
        free(pk); free(sk); free(sig);
    }
}

/* ---- stack meter: a function with a known 8 KiB frame ---- */
static BENCH_NOINLINE void use_stack(size_t n) {
    volatile uint8_t buf[8192];
    for (size_t i = 0; i < n && i < sizeof buf; i++) buf[i] = (uint8_t)i;
    (void)buf[0];
}

static uint8_t g_stack[256 * 1024];

static void test_stackmeter(void) {
    /* Measure the real (pthread) stack: use a region below the current sp. */
    uint8_t probe;
    uint8_t *hi = &probe;
    stackmeter_init(hi - 512 * 1024, hi);
    stackmeter_paint();
    use_stack(8192);
    int of = 1;
    size_t used = stackmeter_peak(&of);
    CHECK(of == 0);
    CHECK(used >= 8192);
    CHECK(used <= 8192 + 2048);
    printf("  stackmeter: 8192-byte frame measured as %zu bytes\n", used);

    /* Overflow detection: a painted area smaller than the frame. */
    stackmeter_init(hi - 4096, hi);
    stackmeter_paint();
    /* Not calling use_stack here (it would really overflow into memory we
     * do not own on some systems); emulate by dirtying the lowest word. */
    *(volatile uint32_t *)(((uintptr_t)(hi - 4096) + 15u) & ~(uintptr_t)15u) = 0;
    of = 0;
    (void)stackmeter_peak(&of);
    CHECK(of == 1);
    (void)g_stack;
}

static void test_heap(void) {
    size_t base = bench_heap_current();
    bench_heap_reset_peak();
    void *a = bench_malloc(100);
    void *b = bench_malloc(50);
    bench_free(a);
    void *c = bench_malloc(10);
    CHECK(bench_heap_peak() - base == 150);
    CHECK(bench_heap_current() - base == 60);
    bench_free(b);
    bench_free(c);
    CHECK(bench_heap_current() == base);
}

static void test_fmt(void) {
    char b[21];
    CHECK(fmt_u64(b, 0) == 1 && strcmp(b, "0") == 0);
    CHECK(fmt_u64(b, 18446744073709551615ull) == 20 && strcmp(b, "18446744073709551615") == 0);
    CHECK(fmt_u64(b, 1234567890) == 10 && strcmp(b, "1234567890") == 0);
}

static void test_stats(void) {
    bench_stats_t s;
    stats_init(&s);
    stats_add(&s, 2);
    stats_add(&s, 4);
    stats_add(&s, 4);
    stats_add(&s, 4);
    stats_add(&s, 5);
    stats_add(&s, 5);
    stats_add(&s, 7);
    stats_add(&s, 9);
    CHECK(stats_mean_ns(&s) == 5);
    CHECK(stats_sd_ns(&s) == 2); /* sample sd = 2.138 */
    CHECK(s.min_ns == 2 && s.max_ns == 9);
}

/* Whole harness, few iterations, output discarded by the caller's shell. */
static void test_full_run(void) {
    bench_config_t cfg;
    bench_config_defaults(&cfg);
    cfg.iterations = 3;
    cfg.min_iterations = 1;
    cfg.stack_iters = 1;
    cfg.fw_image_bytes = 4096;
    FILE *saved = stdout;
    stdout = fopen("/dev/null", "w");
    int failures = bench_main(&cfg);
    fclose(stdout);
    stdout = saved;
    CHECK(failures == 0);
}

int main(void) {
    test_fmt();
    test_stats();
    test_heap();
    test_stackmeter();
    test_kems();
    test_sigs();
    test_full_run();
    printf("tests: %d checks, %d failed\n", g_checks, g_fail);
    return g_fail ? 1 : 0;
}
