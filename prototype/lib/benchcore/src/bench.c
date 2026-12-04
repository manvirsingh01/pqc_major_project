/*
 * Benchmark runner: per-algorithm KEM and signature benchmarks, run
 * orchestration and the shared measurement helpers.
 *
 * Every timed iteration also checks correctness (shared secrets match,
 * signatures verify) and runs untimed negative tests (tampered ciphertexts
 * must give a different shared secret; tampered signatures/messages must be
 * rejected). Those counts are the "reliability" metric.
 */
#include <string.h>

#include "bench_internal.h"

#ifndef BENCH_COMPILER
#if defined(__VERSION__)
#define BENCH_COMPILER __VERSION__
#else
#define BENCH_COMPILER "unknown"
#endif
#endif
#ifndef BENCH_OPT
#define BENCH_OPT "unspecified"
#endif

#define STR_(x) #x
#define STR(x) STR_(x)

void bench_config_defaults(bench_config_t *c) {
    c->iterations = BENCH_ITERATIONS;
    c->min_iterations = BENCH_MIN_ITERATIONS;
    c->time_budget_ms = BENCH_TIME_BUDGET_MS;
    c->stack_iters = BENCH_STACK_ITERS;
    c->sig_msg_bytes = BENCH_SIG_MSG_BYTES;
    c->fw_image_bytes = BENCH_FW_IMAGE_BYTES;
    c->energy_ms = BENCH_ENERGY_MS;
    c->energy_gap_ms = BENCH_ENERGY_GAP_MS;
    c->workload_pct = BENCH_WORKLOAD_PCT;
    c->emit_samples = BENCH_EMIT_SAMPLES;
    c->ignore_stack_estimates = BENCH_IGNORE_STACK_ESTIMATES;
    c->filter = NULL;
}

/* ------------------------------------------------------------------ */
/* Helpers                                                              */
/* ------------------------------------------------------------------ */

/* filter is a comma-separated list of substrings; a name is selected if it
 * contains any of them. */
int bench_name_selected(const bench_ctx_t *ctx, const char *name) {
    const char *f = ctx->cfg->filter;
    if (f == NULL || *f == '\0') {
        return 1;
    }
    while (*f) {
        const char *end = strchr(f, ',');
        size_t len = end ? (size_t)(end - f) : strlen(f);
        if (len > 0) {
            for (const char *p = name; *p; p++) {
                if (strncmp(p, f, len) == 0) {
                    return 1;
                }
            }
        }
        if (!end) {
            break;
        }
        f = end + 1;
    }
    return 0;
}

int bench_should_continue(const bench_ctx_t *ctx, uint32_t done, uint64_t elapsed_ns) {
    const bench_config_t *c = ctx->cfg;
    if (done >= c->iterations) {
        return 0;
    }
    if (c->time_budget_ms && done >= c->min_iterations &&
        elapsed_ns >= (uint64_t)c->time_budget_ms * 1000000ull) {
        return 0;
    }
    return 1;
}

int bench_stack_ok(const bench_ctx_t *ctx, size_t est, size_t *avail) {
    *avail = stackmeter_available();
    return ctx->cfg->ignore_stack_estimates || est <= *avail;
}

void bench_emit_skip(const char *kind, const char *alg, const char *reason, size_t est_stack,
                     size_t avail_stack) {
    out_begin("alg");
    out_str("kind", kind);
    out_str("alg", alg);
    out_str("status", "skipped");
    out_str("reason", reason);
    out_u64("est_stack", est_stack);
    out_u64("avail_stack", avail_stack);
    out_end();
}

void bench_fill(uint8_t *p, size_t n) { bhal_random(p, n); }

void bench_op_init(bench_op_t *op) {
    stats_init(&op->time);
    op->stack_peak = 0;
    op->heap_peak = 0;
    op->stack_overflow = 0;
    op->ok = 0;
    op->fail = 0;
}

void bench_op_emit(bench_ctx_t *ctx, const char *kind, const char *alg, const char *opname,
                   const bench_op_t *op) {
    (void)ctx;
    uint64_t mean = stats_mean_ns(&op->time);
    out_begin("op");
    out_str("kind", kind);
    out_str("alg", alg);
    out_str("op", opname);
    out_u64("n", op->time.n);
    out_u64("ok", op->ok);
    out_u64("fail", op->fail);
    out_u64("mean_ns", mean);
    out_u64("min_ns", op->time.n ? op->time.min_ns : 0);
    out_u64("max_ns", op->time.max_ns);
    out_u64("sd_ns", stats_sd_ns(&op->time));
    out_u64("cycles", ns_to_cycles(mean));
    out_u64("stack", op->stack_peak);
    out_u64("stack_overflow", (uint64_t)op->stack_overflow);
    out_u64("heap", op->heap_peak);
    out_end();
}

void bench_emit_sample(bench_ctx_t *ctx, const char *alg, const char *opname, uint32_t i,
                       uint64_t ns) {
    if (!ctx->cfg->emit_samples) {
        return;
    }
    out_begin("sample");
    out_str("alg", alg);
    out_str("op", opname);
    out_u64("i", i);
    out_u64("ns", ns);
    out_end();
}

/* Times one statement, optionally metering stack and heap around it.
 * Painting happens before the clock starts, so it never affects timing. */
#define TIMED(OP, MEASURE_STACK, NS_OUT, STMT)                         \
    do {                                                               \
        size_t hb_ = bench_heap_current();                             \
        bench_heap_reset_peak();                                       \
        if (MEASURE_STACK) {                                           \
            stackmeter_paint();                                        \
        }                                                              \
        uint32_t t0_ = bhal_ticks();                                    \
        STMT;                                                          \
        uint32_t t1_ = bhal_ticks();                                    \
        (NS_OUT) = ticks_to_ns(t1_ - t0_);                             \
        stats_add(&(OP)->time, (NS_OUT));                              \
        size_t hp_ = bench_heap_peak() - hb_;                          \
        if (hp_ > (OP)->heap_peak) {                                   \
            (OP)->heap_peak = hp_;                                     \
        }                                                              \
        if (MEASURE_STACK) {                                           \
            int of_;                                                   \
            size_t sp_ = stackmeter_peak(&of_);                        \
            if (sp_ > (OP)->stack_peak) {                              \
                (OP)->stack_peak = sp_;                                \
            }                                                          \
            (OP)->stack_overflow |= of_;                               \
        }                                                              \
    } while (0)

/* ------------------------------------------------------------------ */
/* Energy windows: the op runs back to back for cfg->energy_ms with the  */
/* marker GPIO high; tools/energy.py integrates the current trace over   */
/* each high window and divides by the count reported here.             */
/* ------------------------------------------------------------------ */
typedef void (*energy_op_fn)(void *arg);

static void energy_window(bench_ctx_t *ctx, const char *kind, const char *alg,
                          const char *opname, energy_op_fn fn, void *arg) {
    const bench_config_t *c = ctx->cfg;
    if (c->energy_ms == 0) {
        return;
    }
    uint64_t target = (uint64_t)c->energy_ms * 1000000ull;
    uint64_t elapsed = 0;
    uint32_t count = 0;
    bhal_workload_stop();
    bhal_delay_ms(c->energy_gap_ms);
    bhal_marker(1);
    uint32_t t0 = bhal_ticks();
    while (elapsed < target) {
        fn(arg);
        count++;
        uint32_t t1 = bhal_ticks();
        elapsed += ticks_to_ns(t1 - t0);
        t0 = t1;
    }
    bhal_marker(0);
    out_begin("energy_window");
    out_u64("seq", ctx->energy_seq++);
    out_str("kind", kind);
    out_str("alg", alg);
    out_str("op", opname);
    out_u64("count", count);
    out_u64("dur_ns", elapsed);
    out_end();
    if (c->workload_pct) {
        bhal_workload_start(c->workload_pct);
    }
}

/* ------------------------------------------------------------------ */
/* KEM benchmark                                                        */
/* ------------------------------------------------------------------ */
typedef struct {
    const bench_kem_t *k;
    uint8_t *pk, *sk, *ct, *ss;
} kem_args_t;

static void e_kem_keypair(void *a) {
    kem_args_t *x = (kem_args_t *)a;
    x->k->keypair(x->pk, x->sk);
}
static void e_kem_encaps(void *a) {
    kem_args_t *x = (kem_args_t *)a;
    x->k->encaps(x->ct, x->ss, x->pk);
}
static void e_kem_decaps(void *a) {
    kem_args_t *x = (kem_args_t *)a;
    x->k->decaps(x->ss, x->ct, x->sk);
}

static size_t kem_need(const bench_kem_t *k) {
    return k->pk_bytes + k->sk_bytes + k->ct_bytes + 3 * k->ss_bytes;
}

void bench_kem_run(bench_ctx_t *ctx, const bench_kem_t *k) {
    const bench_config_t *c = ctx->cfg;
    size_t avail, need = kem_need(k);
    if (!bench_stack_ok(ctx, k->est_stack + need, &avail)) {
        bench_emit_skip("kem", k->name, "stack_estimate", k->est_stack + need, avail);
        return;
    }
    /* Buffers live on the benchmark stack, above the painted region, so they
     * are not counted as the operation's stack use (reported as "buffers"). */
    uint8_t arena[need];
    uint8_t *pk = arena;
    uint8_t *sk = pk + k->pk_bytes;
    uint8_t *ct = sk + k->sk_bytes;
    uint8_t *ss1 = ct + k->ct_bytes;
    uint8_t *ss2 = ss1 + k->ss_bytes;
    uint8_t *ss3 = ss2 + k->ss_bytes;

    bench_op_t kp, enc, dec;
    bench_op_init(&kp);
    bench_op_init(&enc);
    bench_op_init(&dec);
    uint32_t neg_ok = 0, neg_n = 0;

    /* Warm-up (caches, flash wait states, lazy init); not recorded. */
    k->keypair(pk, sk);
    k->encaps(ct, ss1, pk);
    k->decaps(ss2, ct, sk);

    uint64_t elapsed = 0;
    for (uint32_t i = 0; bench_should_continue(ctx, i, elapsed); i++) {
        int ms = i < c->stack_iters;
        int r1 = 0, r2 = 0, r3 = 0;
        uint64_t ns;

        TIMED(&kp, ms, ns, r1 = k->keypair(pk, sk));
        elapsed += ns;
        bench_emit_sample(ctx, k->name, "keypair", i, ns);
        TIMED(&enc, ms, ns, r2 = k->encaps(ct, ss1, pk));
        elapsed += ns;
        bench_emit_sample(ctx, k->name, "encaps", i, ns);
        TIMED(&dec, ms, ns, r3 = k->decaps(ss2, ct, sk));
        elapsed += ns;
        bench_emit_sample(ctx, k->name, "decaps", i, ns);

        if (r1 == 0) kp.ok++; else kp.fail++;
        if (r2 == 0) enc.ok++; else enc.fail++;
        if (r3 == 0 && memcmp(ss1, ss2, k->ss_bytes) == 0) dec.ok++; else dec.fail++;

        /* Negative test: a modified ciphertext must not yield the same key
         * (ML-KEM's implicit rejection returns a pseudorandom key). */
        size_t pos = (size_t)i % k->ct_bytes;
        ct[pos] ^= 0x01;
        k->decaps(ss3, ct, sk);
        ct[pos] ^= 0x01;
        neg_n++;
        if (memcmp(ss3, ss1, k->ss_bytes) != 0) {
            neg_ok++;
        }
        bhal_yield();
    }

    bench_op_emit(ctx, "kem", k->name, "keypair", &kp);
    bench_op_emit(ctx, "kem", k->name, "encaps", &enc);
    bench_op_emit(ctx, "kem", k->name, "decaps", &dec);

    uint32_t fails = kp.fail + enc.fail + dec.fail + (neg_n - neg_ok);
    int overflow = kp.stack_overflow | enc.stack_overflow | dec.stack_overflow;
    ctx->failures += (int)fails + overflow;

    out_begin("alg");
    out_str("kind", "kem");
    out_str("alg", k->name);
    out_str("family", k->family);
    out_str("impl", k->impl);
    out_u64("level", (uint64_t)k->nist_level);
    out_u64("pk", k->pk_bytes);
    out_u64("sk", k->sk_bytes);
    out_u64("ct", k->ct_bytes);
    out_u64("ss", k->ss_bytes);
    out_u64("buffers", kem_need(k));
    out_str("status", overflow ? "stack_overflow" : (fails ? "fail" : "ok"));
    out_u64("n", kp.time.n);
    out_u64("neg_ok", neg_ok);
    out_u64("neg_n", neg_n);
    out_u64("est_stack", k->est_stack);
    out_u64("avail_stack", avail);
    out_end();

    if (c->energy_ms) {
        kem_args_t a = { k, pk, sk, ct, ss1 };
        k->keypair(pk, sk);
        k->encaps(ct, ss1, pk);
        energy_window(ctx, "kem", k->name, "keypair", e_kem_keypair, &a);
        k->keypair(pk, sk);
        energy_window(ctx, "kem", k->name, "encaps", e_kem_encaps, &a);
        energy_window(ctx, "kem", k->name, "decaps", e_kem_decaps, &a);
    }
}

/* ------------------------------------------------------------------ */
/* Signature benchmark                                                  */
/* ------------------------------------------------------------------ */
typedef struct {
    const bench_sig_t *s;
    uint8_t *pk, *sk, *sig, *msg;
    size_t siglen, mlen;
} sig_args_t;

static void e_sig_keypair(void *a) {
    sig_args_t *x = (sig_args_t *)a;
    x->s->keypair(x->pk, x->sk);
}
static void e_sig_sign(void *a) {
    sig_args_t *x = (sig_args_t *)a;
    x->s->sign(x->sig, &x->siglen, x->msg, x->mlen, x->sk);
}
static void e_sig_verify(void *a) {
    sig_args_t *x = (sig_args_t *)a;
    x->s->verify(x->sig, x->siglen, x->msg, x->mlen, x->pk);
}

static size_t sig_need(const bench_sig_t *s, size_t mlen) {
    return s->pk_bytes + s->sk_bytes + s->sig_bytes + mlen;
}

void bench_sig_run(bench_ctx_t *ctx, const bench_sig_t *s) {
    const bench_config_t *c = ctx->cfg;
    size_t mlen = c->sig_msg_bytes ? c->sig_msg_bytes : 1;
    size_t avail, need = sig_need(s, mlen);
    if (!bench_stack_ok(ctx, s->est_stack + need, &avail)) {
        bench_emit_skip("sig", s->name, "stack_estimate", s->est_stack + need, avail);
        return;
    }
    uint8_t arena[need];
    uint8_t *pk = arena;
    uint8_t *sk = pk + s->pk_bytes;
    uint8_t *sig = sk + s->sk_bytes;
    uint8_t *msg = sig + s->sig_bytes;

    bench_op_t kp, sg, vf;
    bench_op_init(&kp);
    bench_op_init(&sg);
    bench_op_init(&vf);
    uint32_t neg_ok = 0, neg_n = 0;
    size_t siglen = 0;

    bench_fill(msg, mlen);
    s->keypair(pk, sk);
    s->sign(sig, &siglen, msg, mlen, sk);
    s->verify(sig, siglen, msg, mlen, pk);

    uint64_t elapsed = 0;
    for (uint32_t i = 0; bench_should_continue(ctx, i, elapsed); i++) {
        int ms = i < c->stack_iters;
        int r1 = 0, r2 = 0, r3 = 0;
        uint64_t ns;
        bench_fill(msg, mlen);

        TIMED(&kp, ms, ns, r1 = s->keypair(pk, sk));
        elapsed += ns;
        bench_emit_sample(ctx, s->name, "keypair", i, ns);
        TIMED(&sg, ms, ns, r2 = s->sign(sig, &siglen, msg, mlen, sk));
        elapsed += ns;
        bench_emit_sample(ctx, s->name, "sign", i, ns);
        TIMED(&vf, ms, ns, r3 = s->verify(sig, siglen, msg, mlen, pk));
        elapsed += ns;
        bench_emit_sample(ctx, s->name, "verify", i, ns);

        if (r1 == 0) kp.ok++; else kp.fail++;
        if (r2 == 0 && siglen > 0 && siglen <= s->sig_bytes) sg.ok++; else sg.fail++;
        if (r3 == 0) vf.ok++; else vf.fail++;

        /* Negative tests: a modified signature and a modified message must
         * both be rejected. */
        size_t pos = (size_t)i % siglen;
        sig[pos] ^= 0x01;
        neg_n++;
        if (s->verify(sig, siglen, msg, mlen, pk) != 0) neg_ok++;
        sig[pos] ^= 0x01;
        msg[(size_t)i % mlen] ^= 0x01;
        neg_n++;
        if (s->verify(sig, siglen, msg, mlen, pk) != 0) neg_ok++;
        msg[(size_t)i % mlen] ^= 0x01;
        bhal_yield();
    }

    bench_op_emit(ctx, "sig", s->name, "keypair", &kp);
    bench_op_emit(ctx, "sig", s->name, "sign", &sg);
    bench_op_emit(ctx, "sig", s->name, "verify", &vf);

    uint32_t fails = kp.fail + sg.fail + vf.fail + (neg_n - neg_ok);
    int overflow = kp.stack_overflow | sg.stack_overflow | vf.stack_overflow;
    ctx->failures += (int)fails + overflow;

    out_begin("alg");
    out_str("kind", "sig");
    out_str("alg", s->name);
    out_str("family", s->family);
    out_str("impl", s->impl);
    out_u64("level", (uint64_t)s->nist_level);
    out_u64("pk", s->pk_bytes);
    out_u64("sk", s->sk_bytes);
    out_u64("sig", s->sig_bytes);
    out_u64("msg", mlen);
    out_u64("buffers", sig_need(s, mlen));
    out_str("status", overflow ? "stack_overflow" : (fails ? "fail" : "ok"));
    out_u64("n", kp.time.n);
    out_u64("neg_ok", neg_ok);
    out_u64("neg_n", neg_n);
    out_u64("est_stack", s->est_stack);
    out_u64("avail_stack", avail);
    out_end();

    if (c->energy_ms) {
        sig_args_t a = { s, pk, sk, sig, msg, 0, mlen };
        s->keypair(pk, sk);
        s->sign(sig, &a.siglen, msg, mlen, sk);
        energy_window(ctx, "sig", s->name, "keypair", e_sig_keypair, &a);
        s->keypair(pk, sk);
        energy_window(ctx, "sig", s->name, "sign", e_sig_sign, &a);
        energy_window(ctx, "sig", s->name, "verify", e_sig_verify, &a);
    }
}

/* ------------------------------------------------------------------ */
/* Orchestration                                                        */
/* ------------------------------------------------------------------ */
static uint8_t *g_stack_lo, *g_stack_hi;

static void bench_body(void *arg) {
    bench_ctx_t *ctx = (bench_ctx_t *)arg;
    const bench_config_t *c = ctx->cfg;
    stackmeter_init(g_stack_lo, g_stack_hi);

    uint32_t workload = 0;
    if (c->workload_pct) {
        workload = bhal_workload_start(c->workload_pct);
    }

    out_begin("hello");
    out_u64("v", BENCH_PROTOCOL_VERSION);
    out_str("board", bhal_board());
    out_str("arch", bhal_arch());
    out_u64("cpu_hz", bhal_cpu_hz());
    out_u64("tick_hz", bhal_tick_hz());
    out_str("timer", bhal_timer_name());
    out_str("rng", bhal_rng_name());
    out_str("compiler", BENCH_COMPILER);
    out_str("opt", BENCH_OPT);
    out_u64("stack_bytes", stackmeter_total());
    out_u64("stack_avail", stackmeter_available());
    out_u64("iterations", c->iterations);
    out_u64("time_budget_ms", c->time_budget_ms);
    out_u64("workload_pct", workload);
    out_u64("workload_req_pct", c->workload_pct);
    out_u64("energy_ms", c->energy_ms);
    out_u64("marker_pin", (uint64_t)(BENCH_MARKER_PIN < 0 ? 0 : BENCH_MARKER_PIN));
    out_u64("fw_image_bytes", c->fw_image_bytes);
    out_end();

    for (size_t i = 0; i < bench_kem_count(); i++) {
        const bench_kem_t *k = bench_kem_get(i);
        if (bench_name_selected(ctx, k->name)) {
            bench_kem_run(ctx, k);
        }
    }
    for (size_t i = 0; i < bench_sig_count(); i++) {
        const bench_sig_t *s = bench_sig_get(i);
        if (bench_name_selected(ctx, s->name)) {
            bench_sig_run(ctx, s);
        }
    }
#if BENCH_SCENARIOS
    for (size_t i = 0; i < bench_suite_count(); i++) {
        const bench_suite_t *su = bench_suite_get(i);
        if (bench_name_selected(ctx, su->name) && bench_kem_find(su->kem) &&
            bench_sig_find(su->sig)) {
            bench_session_run(ctx, su, 0);
            bench_session_run(ctx, su, 1);
        }
    }
    for (size_t i = 0; i < bench_sig_count(); i++) {
        const bench_sig_t *s = bench_sig_get(i);
        if (bench_name_selected(ctx, s->name)) {
            bench_fw_run(ctx, s);
        }
    }
#endif

    if (workload) {
        bhal_workload_stop();
    }
    out_begin("done");
    out_u64("failures", (uint64_t)ctx->failures);
    out_end();
}

int bench_main(const bench_config_t *cfg) {
    static bench_ctx_t ctx;
    memset(&ctx, 0, sizeof ctx);
    ctx.cfg = cfg;
    if (bhal_run_on_stack(bench_body, &ctx, &g_stack_lo, &g_stack_hi,
                         BENCH_HEAP_RESERVE_BYTES) != 0) {
        out_begin("error");
        out_str("what", "stack_alloc");
        out_end();
        return -1;
    }
    return ctx.failures;
}
