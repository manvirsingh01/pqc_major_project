/*
 * Output: one JSON object per line, prefixed with "@@" so the host
 * collector can separate records from other serial noise. Built without
 * printf (newlib-nano lacks 64-bit and float formatting).
 */
#include <string.h>

#include "bench_internal.h"

#define OUT_BUF 640

static char g_buf[OUT_BUF];
static size_t g_len;
static int g_first;

static void put(const char *s, size_t n) {
    if (g_len + n >= OUT_BUF - 3) { /* keep room for "}\n" */
        n = OUT_BUF - 3 - g_len;
    }
    memcpy(g_buf + g_len, s, n);
    g_len += n;
}

static void puts_(const char *s) { put(s, strlen(s)); }

static void put_escaped(const char *s) {
    for (; *s; s++) {
        char c = *s;
        if (c == '"' || c == '\\') {
            put("\\", 1);
            put(&c, 1);
        } else if ((unsigned char)c < 0x20) {
            put("?", 1);
        } else {
            put(&c, 1);
        }
    }
}

size_t fmt_u64(char *buf, uint64_t v) {
    char tmp[21];
    size_t n = 0;
    do {
        tmp[n++] = (char)('0' + (v % 10u));
        v /= 10u;
    } while (v);
    for (size_t i = 0; i < n; i++) {
        buf[i] = tmp[n - 1 - i];
    }
    buf[n] = '\0';
    return n;
}

static void key(const char *k) {
    if (!g_first) {
        put(",", 1);
    }
    g_first = 0;
    put("\"", 1);
    put_escaped(k);
    put("\":", 2);
}

void out_begin(const char *type) {
    g_len = 0;
    g_first = 1;
    puts_("@@{");
    out_str("t", type);
}

void out_str(const char *k, const char *val) {
    key(k);
    if (val == NULL) {
        puts_("null");
        return;
    }
    put("\"", 1);
    put_escaped(val);
    put("\"", 1);
}

void out_u64(const char *k, uint64_t v) {
    char b[21];
    key(k);
    put(b, fmt_u64(b, v));
}

void out_i64(const char *k, int64_t v) {
    char b[21];
    key(k);
    if (v < 0) {
        put("-", 1);
        put(b, fmt_u64(b, (uint64_t)(-(v + 1)) + 1u));
    } else {
        put(b, fmt_u64(b, (uint64_t)v));
    }
}

void out_end(void) {
    g_buf[g_len++] = '}';
    g_buf[g_len++] = '\n';
    bhal_write(g_buf, g_len);
}
