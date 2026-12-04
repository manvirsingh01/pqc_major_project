/*
 * fwsign: sign and verify firmware images with ML-DSA (or Ed25519 as the
 * classical baseline), matching the device-side fw-verify scenario:
 * digest = SHAKE256(image)[0..64], signature over the digest.
 *
 *   fwsign keygen <alg> <key-prefix>             -> <prefix>.pk, <prefix>.sk
 *   fwsign sign   <alg> <prefix>.sk <image> <manifest>
 *   fwsign verify <prefix>.pk <image> <manifest> (exit 0 = valid, 1 = invalid)
 *   fwsign algs
 *
 * Manifest (little endian): "PQFW" | u8 version=1 | u8 name_len | name |
 *                           u32 image_len | 64-byte digest | u16 sig_len | sig
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "bench_internal.h"
#include "common/fips202.h"

#define DIGEST 64

static uint8_t *read_file(const char *path, size_t *len) {
    FILE *f = fopen(path, "rb");
    if (!f) { perror(path); exit(2); }
    fseek(f, 0, SEEK_END);
    long n = ftell(f);
    fseek(f, 0, SEEK_SET);
    uint8_t *buf = malloc(n > 0 ? (size_t)n : 1);
    if (!buf || fread(buf, 1, (size_t)n, f) != (size_t)n) { fprintf(stderr, "%s: read error\n", path); exit(2); }
    fclose(f);
    *len = (size_t)n;
    return buf;
}

static void write_file(const char *path, const uint8_t *buf, size_t len) {
    FILE *f = fopen(path, "wb");
    if (!f || fwrite(buf, 1, len, f) != len || fclose(f) != 0) { perror(path); exit(2); }
}

static const bench_sig_t *alg_or_die(const char *name) {
    const bench_sig_t *s = bench_sig_find(name);
    if (!s) { fprintf(stderr, "unknown algorithm %s (see: fwsign algs)\n", name); exit(2); }
    return s;
}

static void digest_of(const char *image, uint8_t d[DIGEST], uint32_t *len) {
    size_t n;
    uint8_t *img = read_file(image, &n);
    if (n > 0xffffffffu) { fprintf(stderr, "image too large\n"); exit(2); }
    shake256(d, DIGEST, img, n);
    *len = (uint32_t)n;
    free(img);
}

static int cmd_keygen(const char *alg, const char *prefix) {
    const bench_sig_t *s = alg_or_die(alg);
    uint8_t *pk = malloc(s->pk_bytes), *sk = malloc(s->sk_bytes);
    char path[1024];
    s->keypair(pk, sk);
    snprintf(path, sizeof path, "%s.pk", prefix);
    write_file(path, pk, s->pk_bytes);
    snprintf(path, sizeof path, "%s.sk", prefix);
    write_file(path, sk, s->sk_bytes);
    printf("%s: public key %zu bytes, secret key %zu bytes\n", s->name, s->pk_bytes, s->sk_bytes);
    free(pk); free(sk);
    return 0;
}

static int cmd_sign(const char *alg, const char *skpath, const char *image, const char *out) {
    const bench_sig_t *s = alg_or_die(alg);
    size_t sklen;
    uint8_t *sk = read_file(skpath, &sklen);
    if (sklen != s->sk_bytes) { fprintf(stderr, "%s: not a %s secret key\n", skpath, s->name); return 2; }
    uint8_t d[DIGEST];
    uint32_t ilen;
    digest_of(image, d, &ilen);
    uint8_t *sig = malloc(s->sig_bytes);
    size_t siglen = 0;
    if (s->sign(sig, &siglen, d, DIGEST, sk) != 0) { fprintf(stderr, "signing failed\n"); return 2; }

    size_t nlen = strlen(s->name);
    size_t mlen = 4 + 1 + 1 + nlen + 4 + DIGEST + 2 + siglen;
    uint8_t *m = malloc(mlen), *p = m;
    memcpy(p, "PQFW", 4); p += 4;
    *p++ = 1;
    *p++ = (uint8_t)nlen;
    memcpy(p, s->name, nlen); p += nlen;
    for (int i = 0; i < 4; i++) *p++ = (uint8_t)(ilen >> (8 * i));
    memcpy(p, d, DIGEST); p += DIGEST;
    *p++ = (uint8_t)siglen;
    *p++ = (uint8_t)(siglen >> 8);
    memcpy(p, sig, siglen);
    write_file(out, m, mlen);
    printf("%s: signed %u-byte image, manifest %zu bytes (signature %zu)\n", s->name, ilen, mlen, siglen);
    free(sk); free(sig); free(m);
    return 0;
}

static int cmd_verify(const char *pkpath, const char *image, const char *manifest) {
    size_t mlen, pklen;
    uint8_t *m = read_file(manifest, &mlen);
    uint8_t *pk = read_file(pkpath, &pklen);
    if (mlen < 6 || memcmp(m, "PQFW", 4) != 0 || m[4] != 1) { fprintf(stderr, "bad manifest\n"); return 1; }
    size_t nlen = m[5];
    if (mlen < 6 + nlen + 4 + DIGEST + 2) { fprintf(stderr, "truncated manifest\n"); return 1; }
    char name[256];
    memcpy(name, m + 6, nlen);
    name[nlen] = '\0';
    const bench_sig_t *s = alg_or_die(name);
    const uint8_t *p = m + 6 + nlen;
    uint32_t ilen = (uint32_t)p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24;
    const uint8_t *md = p + 4;
    size_t siglen = (size_t)md[DIGEST] | (size_t)md[DIGEST + 1] << 8;
    const uint8_t *sig = md + DIGEST + 2;
    if ((size_t)(sig - m) + siglen != mlen || pklen != s->pk_bytes) { fprintf(stderr, "malformed manifest or key\n"); return 1; }

    uint8_t d[DIGEST];
    uint32_t actual;
    digest_of(image, d, &actual);
    int ok = actual == ilen && memcmp(d, md, DIGEST) == 0 && s->verify(sig, siglen, d, DIGEST, pk) == 0;
    printf("%s: %s\n", s->name, ok ? "VALID" : "INVALID");
    free(m); free(pk);
    return ok ? 0 : 1;
}

int main(int argc, char **argv) {
    if (argc == 2 && !strcmp(argv[1], "algs")) {
        for (size_t i = 0; i < bench_sig_count(); i++) {
            const bench_sig_t *s = bench_sig_get(i);
            printf("%-10s pk %5zu  sk %5zu  sig %5zu\n", s->name, s->pk_bytes, s->sk_bytes, s->sig_bytes);
        }
        return 0;
    }
    if (argc == 4 && !strcmp(argv[1], "keygen")) return cmd_keygen(argv[2], argv[3]);
    if (argc == 6 && !strcmp(argv[1], "sign")) return cmd_sign(argv[2], argv[3], argv[4], argv[5]);
    if (argc == 5 && !strcmp(argv[1], "verify")) return cmd_verify(argv[2], argv[3], argv[4]);
    fprintf(stderr,
            "usage: fwsign algs\n"
            "       fwsign keygen <alg> <key-prefix>\n"
            "       fwsign sign <alg> <key>.sk <image> <manifest>\n"
            "       fwsign verify <key>.pk <image> <manifest>\n");
    return 2;
}
