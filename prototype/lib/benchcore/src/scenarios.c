/*
 * End-to-end scenarios that reflect how an IoT device would use PQC:
 *
 *  1. Session handshake (secure wireless communication). Only the device's
 *     computation is timed; the server's side runs untimed on the same chip
 *     so the result can be checked end to end. Two variants:
 *
 *     ephemeral  (mutual auth, signed ephemeral KEM; TLS-1.3-like)
 *        D -> S : epk, Sig_dev(H(epk))                 device: KEM.keypair + Sig.sign
 *        S -> D : ct,  Sig_srv(H(epk || ct))           device: Sig.verify + KEM.decaps
 *        key = H(ss || transcript)
 *
 *     static     (server KEM key pre-provisioned; KEMTLS-like, cheaper for the device)
 *        D -> S : ct = Encaps(spk_srv), Sig_dev(H(ct)) device: KEM.encaps + Sig.sign
 *        S -> D : 32-byte key confirmation tag         device: compare tag
 *
 *     Public keys are assumed pre-provisioned (no certificate chain), so the
 *     byte counts are the minimum on-air payload of the handshake.
 *
 *  2. Firmware verification: SHAKE256 over a firmware image held in flash,
 *     then signature verification of the 64-byte digest.
 */
#include <string.h>

#include "bench_internal.h"
#include "common/fips202.h"

#define TH_BYTES 32
#define KEY_BYTES 32

/* H(label || a || b) -> out (SHAKE256). */
static void hash3(uint8_t *out, size_t outlen, const char *label, const uint8_t *a,
                  size_t alen, const uint8_t *b, size_t blen) {
    shake256incctx st;
    shake256_inc_init(&st);
    shake256_inc_absorb(&st, (const uint8_t *)label, strlen(label));
    if (alen) shake256_inc_absorb(&st, a, alen);
    if (blen) shake256_inc_absorb(&st, b, blen);
    shake256_inc_finalize(&st);
    shake256_inc_squeeze(out, outlen, &st);
    shake256_inc_ctx_release(&st);
}

/* ------------------------------------------------------------------ */
/* Session handshake                                                    */
/* ------------------------------------------------------------------ */
typedef struct {
    uint8_t *kpk, *ksk, *kct, *ss_d, *ss_s;
    uint8_t *dpk, *dsk, *spk, *ssk;
    uint8_t *sig_d, *sig_s;
    uint8_t *th1, *th2, *th2_s, *key_d, *key_s, *tag;
} sess_buf_t;

/* Lays the session buffers out in the arena; with b == NULL it only
 * computes the total size. */
static size_t sess_layout(const bench_kem_t *k, const bench_sig_t *s, uint8_t *base,
                          sess_buf_t *b) {
    size_t off = 0;
#define TAKE(F, N) do { if (b) b->F = base + off; off += (N); } while (0)
    TAKE(kpk, k->pk_bytes);
    TAKE(ksk, k->sk_bytes);
    TAKE(kct, k->ct_bytes);
    TAKE(ss_d, k->ss_bytes);
    TAKE(ss_s, k->ss_bytes);
    TAKE(dpk, s->pk_bytes);
    TAKE(dsk, s->sk_bytes);
    TAKE(spk, s->pk_bytes);
    TAKE(ssk, s->sk_bytes);
    TAKE(sig_d, s->sig_bytes);
    TAKE(sig_s, s->sig_bytes);
    TAKE(th1, TH_BYTES);
    TAKE(th2, TH_BYTES);
    TAKE(th2_s, TH_BYTES);
    TAKE(key_d, KEY_BYTES);
    TAKE(key_s, KEY_BYTES);
    TAKE(tag, KEY_BYTES);
#undef TAKE
    return off;
}

size_t bench_session_need(const bench_suite_t *suite) {
    const bench_kem_t *k = bench_kem_find(suite->kem);
    const bench_sig_t *s = bench_sig_find(suite->sig);
    if (!k || !s) {
        return 0;
    }
    return sess_layout(k, s, NULL, NULL);
}

/* Times one device step and meters its stack/heap into op. */
#define DEVICE_STEP(OP, MS, ACC_NS, STMTS)                              \
    do {                                                                \
        size_t hb_ = bench_heap_current();                              \
        bench_heap_reset_peak();                                        \
        if (MS) stackmeter_paint();                                     \
        uint32_t t0_ = bhal_ticks();                                     \
        STMTS;                                                          \
        uint32_t t1_ = bhal_ticks();                                     \
        (ACC_NS) += ticks_to_ns(t1_ - t0_);                             \
        size_t hp_ = bench_heap_peak() - hb_;                           \
        if (hp_ > (OP)->heap_peak) (OP)->heap_peak = hp_;               \
        if (MS) {                                                       \
            int of_;                                                    \
            size_t sp_ = stackmeter_peak(&of_);                         \
            if (sp_ > (OP)->stack_peak) (OP)->stack_peak = sp_;         \
            (OP)->stack_overflow |= of_;                                \
        }                                                               \
    } while (0)

void bench_session_run(bench_ctx_t *ctx, const bench_suite_t *suite, int static_server_key) {
    const bench_config_t *c = ctx->cfg;
    const bench_kem_t *k = bench_kem_find(suite->kem);
    const bench_sig_t *s = bench_sig_find(suite->sig);
    const char *mode = static_server_key ? "static" : "ephemeral";
    size_t need = sess_layout(k, s, NULL, NULL);
    size_t est = (k->est_stack > s->est_stack ? k->est_stack : s->est_stack) + need;
    size_t avail;
    if (!bench_stack_ok(ctx, est, &avail)) {
        out_begin("session");
        out_str("suite", suite->name);
        out_str("mode", mode);
        out_str("status", "skipped");
        out_str("reason", "stack_estimate");
        out_u64("est_stack", est);
        out_u64("avail_stack", avail);
        out_end();
        return;
    }

    uint8_t arena[need];
    sess_buf_t b;
    sess_layout(k, s, arena, &b);

    /* Provisioning (untimed): long-term signature keys for both ends, and
     * for the static variant the server's long-term KEM key. */
    s->keypair(b.dpk, b.dsk);
    s->keypair(b.spk, b.ssk);
    if (static_server_key) {
        k->keypair(b.kpk, b.ksk);
    }

    bench_op_t op;
    bench_op_init(&op);
    size_t tx = 0, rx = 0;
    uint64_t elapsed = 0;

    for (uint32_t i = 0; bench_should_continue(ctx, i, elapsed); i++) {
        int ms = i < c->stack_iters;
        uint64_t dev_ns = 0;
        size_t sl_d = 0, sl_s = 0;
        int r = 0, ok;

        if (!static_server_key) {
            /* Device: ephemeral key pair, sign its hash. */
            DEVICE_STEP(&op, ms, dev_ns,
                        r |= k->keypair(b.kpk, b.ksk);
                        hash3(b.th1, TH_BYTES, "pqc-iot/eph/1", b.kpk, k->pk_bytes, NULL, 0);
                        r |= s->sign(b.sig_d, &sl_d, b.th1, TH_BYTES, b.dsk));
            /* Server (untimed). */
            int srv_ok = s->verify(b.sig_d, sl_d, b.th1, TH_BYTES, b.dpk) == 0;
            k->encaps(b.kct, b.ss_s, b.kpk);
            hash3(b.th2_s, TH_BYTES, "pqc-iot/eph/2", b.th1, TH_BYTES, b.kct, k->ct_bytes);
            s->sign(b.sig_s, &sl_s, b.th2_s, TH_BYTES, b.ssk);
            hash3(b.key_s, KEY_BYTES, "pqc-iot/key", b.ss_s, k->ss_bytes, b.th2_s, TH_BYTES);
            /* Device: check the server, decapsulate, derive the session key. */
            int dev_ok = 0;
            DEVICE_STEP(&op, ms, dev_ns,
                        hash3(b.th2, TH_BYTES, "pqc-iot/eph/2", b.th1, TH_BYTES, b.kct, k->ct_bytes);
                        dev_ok = s->verify(b.sig_s, sl_s, b.th2, TH_BYTES, b.spk) == 0;
                        r |= k->decaps(b.ss_d, b.kct, b.ksk);
                        hash3(b.key_d, KEY_BYTES, "pqc-iot/key", b.ss_d, k->ss_bytes, b.th2, TH_BYTES));
            ok = r == 0 && srv_ok && dev_ok && memcmp(b.key_d, b.key_s, KEY_BYTES) == 0;
            tx = k->pk_bytes + sl_d;
            rx = k->ct_bytes + sl_s;
        } else {
            /* Device: encapsulate to the server's static key, sign, derive. */
            DEVICE_STEP(&op, ms, dev_ns,
                        r |= k->encaps(b.kct, b.ss_d, b.kpk);
                        hash3(b.th1, TH_BYTES, "pqc-iot/static/1", b.kct, k->ct_bytes, NULL, 0);
                        r |= s->sign(b.sig_d, &sl_d, b.th1, TH_BYTES, b.dsk);
                        hash3(b.key_d, KEY_BYTES, "pqc-iot/key", b.ss_d, k->ss_bytes, b.th1, TH_BYTES));
            /* Server (untimed): authenticate device, decapsulate, confirm. */
            hash3(b.th2_s, TH_BYTES, "pqc-iot/static/1", b.kct, k->ct_bytes, NULL, 0);
            int srv_ok = s->verify(b.sig_d, sl_d, b.th2_s, TH_BYTES, b.dpk) == 0;
            k->decaps(b.ss_s, b.kct, b.ksk);
            hash3(b.key_s, KEY_BYTES, "pqc-iot/key", b.ss_s, k->ss_bytes, b.th2_s, TH_BYTES);
            hash3(b.tag, KEY_BYTES, "pqc-iot/confirm", b.key_s, KEY_BYTES, NULL, 0);
            /* Device: check the key confirmation. */
            int dev_ok = 0;
            DEVICE_STEP(&op, ms, dev_ns,
                        hash3(b.th2, KEY_BYTES, "pqc-iot/confirm", b.key_d, KEY_BYTES, NULL, 0);
                        dev_ok = memcmp(b.th2, b.tag, KEY_BYTES) == 0);
            ok = r == 0 && srv_ok && dev_ok;
            tx = k->ct_bytes + sl_d;
            rx = KEY_BYTES;
        }

        stats_add(&op.time, dev_ns);
        elapsed += dev_ns;
        if (ok) op.ok++; else op.fail++;
        bench_emit_sample(ctx, suite->name, mode, i, dev_ns);
        bhal_yield();
    }

    ctx->failures += (int)op.fail + op.stack_overflow;
    uint64_t mean = stats_mean_ns(&op.time);
    out_begin("session");
    out_str("suite", suite->name);
    out_str("mode", mode);
    out_str("kem", k->name);
    out_str("sig", s->name);
    out_str("status", op.stack_overflow ? "stack_overflow" : (op.fail ? "fail" : "ok"));
    out_str("device_ops", static_server_key ? "kem.encaps+sig.sign" :
                                              "kem.keypair+sig.sign+sig.verify+kem.decaps");
    out_u64("n", op.time.n);
    out_u64("ok", op.ok);
    out_u64("fail", op.fail);
    out_u64("mean_ns", mean);
    out_u64("min_ns", op.time.n ? op.time.min_ns : 0);
    out_u64("max_ns", op.time.max_ns);
    out_u64("sd_ns", stats_sd_ns(&op.time));
    out_u64("cycles", ns_to_cycles(mean));
    out_u64("stack", op.stack_peak);
    out_u64("heap", op.heap_peak);
    out_u64("buffers", bench_session_need(suite));
    out_u64("tx_bytes", tx);
    out_u64("rx_bytes", rx);
    out_end();
}

/* ------------------------------------------------------------------ */
/* Firmware verification                                                */
/* ------------------------------------------------------------------ */

/* Stand-in firmware: a 1 KiB block in flash/rodata, hashed repeatedly up to
 * the configured image size. SHAKE256 throughput does not depend on the
 * data, and reading from flash keeps flash wait states in the measurement. */
static const uint8_t fw_block[1024] = { 0x7f, 0x45, 0x4c, 0x46, 0x01, 0x01, 0x01 };

#define FW_DIGEST_BYTES 64

static void fw_hash(uint8_t digest[FW_DIGEST_BYTES], uint32_t image_bytes) {
    shake256incctx st;
    shake256_inc_init(&st);
    uint32_t left = image_bytes;
    while (left) {
        uint32_t n = left < sizeof fw_block ? left : (uint32_t)sizeof fw_block;
        shake256_inc_absorb(&st, fw_block, n);
        left -= n;
    }
    shake256_inc_finalize(&st);
    shake256_inc_squeeze(digest, FW_DIGEST_BYTES, &st);
    shake256_inc_ctx_release(&st);
}

size_t bench_fw_need(const bench_sig_t *s) {
    return s->pk_bytes + s->sk_bytes + s->sig_bytes + 2 * FW_DIGEST_BYTES;
}

void bench_fw_run(bench_ctx_t *ctx, const bench_sig_t *s) {
    const bench_config_t *c = ctx->cfg;
    size_t avail, need = bench_fw_need(s);
    if (!bench_stack_ok(ctx, s->est_stack + need, &avail)) {
        out_begin("fw");
        out_str("alg", s->name);
        out_str("status", "skipped");
        out_str("reason", "stack_estimate");
        out_u64("est_stack", s->est_stack + need);
        out_u64("avail_stack", avail);
        out_end();
        return;
    }
    uint8_t arena[need];
    uint8_t *pk = arena;
    uint8_t *sk = pk + s->pk_bytes;
    uint8_t *sig = sk + s->sk_bytes;
    uint8_t *ref = sig + s->sig_bytes;
    uint8_t *dig = ref + FW_DIGEST_BYTES;
    size_t siglen = 0;

    /* Vendor side (untimed): sign the image digest. In a deployment this is
     * done offline, e.g. with build/host/fwsign. */
    s->keypair(pk, sk);
    fw_hash(ref, c->fw_image_bytes);
    s->sign(sig, &siglen, ref, FW_DIGEST_BYTES, sk);

    bench_op_t hash_op, ver_op;
    bench_op_init(&hash_op);
    bench_op_init(&ver_op);
    uint32_t neg_ok = 0, neg_n = 0;
    uint64_t elapsed = 0;

    for (uint32_t i = 0; bench_should_continue(ctx, i, elapsed); i++) {
        int ms = i < c->stack_iters;
        uint64_t ns;
        int r = -1;
        {
            size_t hb = bench_heap_current();
            bench_heap_reset_peak();
            if (ms) stackmeter_paint();
            uint32_t t0 = bhal_ticks();
            fw_hash(dig, c->fw_image_bytes);
            uint32_t t1 = bhal_ticks();
            ns = ticks_to_ns(t1 - t0);
            stats_add(&hash_op.time, ns);
            elapsed += ns;
            size_t hp = bench_heap_peak() - hb;
            if (hp > hash_op.heap_peak) hash_op.heap_peak = hp;
            if (ms) {
                int of;
                size_t sp = stackmeter_peak(&of);
                if (sp > hash_op.stack_peak) hash_op.stack_peak = sp;
                hash_op.stack_overflow |= of;
            }
        }
        {
            size_t hb = bench_heap_current();
            bench_heap_reset_peak();
            if (ms) stackmeter_paint();
            uint32_t t0 = bhal_ticks();
            r = s->verify(sig, siglen, dig, FW_DIGEST_BYTES, pk);
            uint32_t t1 = bhal_ticks();
            ns = ticks_to_ns(t1 - t0);
            stats_add(&ver_op.time, ns);
            elapsed += ns;
            size_t hp = bench_heap_peak() - hb;
            if (hp > ver_op.heap_peak) ver_op.heap_peak = hp;
            if (ms) {
                int of;
                size_t sp = stackmeter_peak(&of);
                if (sp > ver_op.stack_peak) ver_op.stack_peak = sp;
                ver_op.stack_overflow |= of;
            }
        }
        int good = r == 0 && memcmp(dig, ref, FW_DIGEST_BYTES) == 0;
        if (good) { hash_op.ok++; ver_op.ok++; } else { hash_op.fail++; ver_op.fail++; }

        /* Negative test: a tampered image (digest) must be rejected. */
        dig[(size_t)i % FW_DIGEST_BYTES] ^= 0x01;
        neg_n++;
        if (s->verify(sig, siglen, dig, FW_DIGEST_BYTES, pk) != 0) neg_ok++;
        bhal_yield();
    }

    int overflow = hash_op.stack_overflow | ver_op.stack_overflow;
    ctx->failures += (int)ver_op.fail + (int)(neg_n - neg_ok) + overflow;
    uint64_t hmean = stats_mean_ns(&hash_op.time);
    uint64_t vmean = stats_mean_ns(&ver_op.time);
    out_begin("fw");
    out_str("alg", s->name);
    out_str("status", overflow ? "stack_overflow" : ((ver_op.fail || neg_ok != neg_n) ? "fail" : "ok"));
    out_u64("image_bytes", c->fw_image_bytes);
    out_u64("n", ver_op.time.n);
    out_u64("ok", ver_op.ok);
    out_u64("fail", ver_op.fail);
    out_u64("neg_ok", neg_ok);
    out_u64("neg_n", neg_n);
    out_u64("hash_mean_ns", hmean);
    out_u64("hash_sd_ns", stats_sd_ns(&hash_op.time));
    out_u64("verify_mean_ns", vmean);
    out_u64("verify_min_ns", ver_op.time.n ? ver_op.time.min_ns : 0);
    out_u64("verify_max_ns", ver_op.time.max_ns);
    out_u64("verify_sd_ns", stats_sd_ns(&ver_op.time));
    out_u64("total_mean_ns", hmean + vmean);
    out_u64("hash_bytes_per_s", hmean ? (uint64_t)c->fw_image_bytes * 1000000000ull / hmean : 0);
    out_u64("stack", hash_op.stack_peak > ver_op.stack_peak ? hash_op.stack_peak : ver_op.stack_peak);
    out_u64("heap", hash_op.heap_peak > ver_op.heap_peak ? hash_op.heap_peak : ver_op.heap_peak);
    out_u64("sig_bytes", siglen);
    out_u64("pk_bytes", s->pk_bytes);
    out_end();
}
