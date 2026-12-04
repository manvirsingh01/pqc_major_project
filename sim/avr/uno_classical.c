/*
 * Arduino Uno R3 (ATmega328P, 2 KiB SRAM) classical baseline for simavr: Stage A's
 * P-256 operations through micro-ecc, nothing else. PQC is deliberately NOT built for
 * this board (docs/HARDWARE_UNO_GUIDE.md); its deficit is recorded by
 * scripts/uno_pqc_boundary.py instead.
 *
 * Bare metal (avr-libc, no Arduino core) so the SRAM accounting is exact:
 *   - cycles: Timer1 at clk/1 plus an overflow counter (48-bit). The ~30-cycle
 *     overflow ISR every 65,536 cycles is included in the count (<0.05 %).
 *   - t_ns: cycles * 62.5 at the declared 16 MHz; under simavr that is SIMULATED
 *     time (instruction-cycle model), never a physical Uno timing.
 *   - stack: the free SRAM between the end of .bss and SP is painted 0xA5 before
 *     every operation and scanned after it; the high-water mark is relative to
 *     RAMEND, so it includes the call frames above main().
 *   - heap: nothing calls malloc (the runner checks the ELF); emitted null.
 *
 * RNG: a fixed xorshift32 sequence, as HARDWARE_UNO_GUIDE prescribes, so the workload
 * repeats across runs. These keys/signatures are benchmark fixtures, NOT security
 * material, and the sequence is not entropy.
 */
#include <avr/interrupt.h>
#include <avr/io.h>
#include <avr/sleep.h>
#include <stdint.h>
#include <string.h>

#include "uECC.h"

#ifndef WARMUPS
#define WARMUPS 10
#endif
#ifndef ITERATIONS
#define ITERATIONS 100
#endif
#define PAINT 0xA5

/* Same digest Stage A signs (shared/bench.c), so the workload matches. */
static const uint8_t MSG[32] = {
    0x9f, 0x86, 0xd0, 0x81, 0x88, 0x4c, 0x7d, 0x65, 0x9a, 0x2f, 0xea, 0xa0, 0xc5, 0x5a, 0xd0, 0x15,
    0xa3, 0xbf, 0x4f, 0x1b, 0x2b, 0x0b, 0x82, 0x2c, 0xd1, 0x5d, 0x6c, 0x15, 0xb0, 0xf0, 0x0a, 0x08};

static uint8_t pk[64], sk[32], peer_pk[64], peer_sk[32], ss1[32], ss2[32], sig[64];

extern uint8_t __bss_end;
extern uint8_t __data_start;

/* ---- UART0 ---- */
static void uart_init(void) {
    UBRR0H = 0;
    UBRR0L = 16; /* 115200 baud with U2X at 16 MHz (simavr ignores baud) */
    UCSR0A = _BV(U2X0);
    UCSR0B = _BV(TXEN0);
    UCSR0C = _BV(UCSZ01) | _BV(UCSZ00);
}
static void putc_(char c) {
    while (!(UCSR0A & _BV(UDRE0))) {}
#ifndef PQC_SIMAVR /* real Uno only: in simavr every UCSR0A access per byte made runs 14x slower */
    UCSR0A |= _BV(TXC0); /* clear (write-1) so TXC0 marks the end of THIS frame */
#endif
    UDR0 = (uint8_t)c;
}
static void puts_(const char *s) {
    while (*s) putc_(*s++);
}
static void putu64(uint64_t v) {
    char b[21];
    int i = 20;
    b[i] = 0;
    do {
        b[--i] = (char)('0' + (v % 10));
        v /= 10;
    } while (v);
    puts_(b + i);
}
static void puti(int32_t v) {
    if (v < 0) {
        putc_('-');
        putu64((uint64_t)(-(int64_t)v));
    } else {
        putu64((uint64_t)v);
    }
}

/* ---- cycle counter ---- */
static volatile uint32_t t1_ovf;
ISR(TIMER1_OVF_vect) { t1_ovf++; }
static void timer_init(void) {
    TCCR1A = 0;
    TCCR1B = _BV(CS10); /* clk/1 */
    TIMSK1 = _BV(TOIE1);
}
static uint64_t cycles_now(void) {
    uint8_t sreg = SREG;
    cli();
    uint16_t lo = TCNT1;
    uint32_t hi = t1_ovf;
    if ((TIFR1 & _BV(TOV1)) && lo < 0x8000) hi++; /* overflow pending, not yet serviced */
    SREG = sreg;
    return ((uint64_t)hi << 16) | lo;
}

/* ---- painted stack ---- */
static void paint(void) {
    uint8_t *p = &__bss_end;
    uint8_t *sp = (uint8_t *)SP;
    while (p < sp - 16) *p++ = PAINT; /* leave a margin below the live frame */
}
static uint16_t stack_hwm(void) {
    const uint8_t *p = &__bss_end;
    while (p < (const uint8_t *)RAMEND && *p == PAINT) p++;
    return (uint16_t)((const uint8_t *)RAMEND - p + 1);
}

/* ---- fixed RNG (fixture, not entropy) ---- */
static uint32_t rng_state = 0x2545F491u;
static int fixed_rng(uint8_t *dest, unsigned size) {
    while (size--) {
        rng_state ^= rng_state << 13;
        rng_state ^= rng_state >> 17;
        rng_state ^= rng_state << 5;
        *dest++ = (uint8_t)rng_state;
    }
    return 1;
}

/* ---- emit ---- */
static void result(const char *alg, const char *op, int iter, int ok, uint64_t cyc, uint16_t stk) {
    puts_("RESULT {\"stage\":\"A\",\"alg\":\"");
    puts_(alg);
    puts_("\",\"op\":\"");
    puts_(op);
    puts_("\",\"iter\":");
    puti(iter);
    puts_(",\"ok\":");
    puts_(ok ? "true" : "false");
    puts_(",\"t_ns\":");
    putu64(cyc * 125u / 2u); /* 62.5 ns per cycle at 16 MHz */
    puts_(",\"cycles\":");
    putu64(cyc);
    puts_(",\"stack_hwm_bytes\":");
    putu64(stk);
    puts_(",\"heap_peak_bytes\":null}\n");
}

typedef int (*op_fn)(void);
static uECC_Curve curve;
static int op_keygen(void) { return uECC_make_key(pk, sk, curve); }
static int op_shared(void) { return uECC_shared_secret(peer_pk, sk, ss1, curve); }
static int op_sign(void) { return uECC_sign(sk, MSG, sizeof MSG, sig, curve); }
static int op_verify(void) { return uECC_verify(pk, MSG, sizeof MSG, sig, curve); }

/* Timer stops before the correctness check, as in shared/bench.c. */
static int run(const char *alg, const char *op, op_fn fn, int (*check)(void)) {
    int failures = 0;
    for (int i = -WARMUPS; i < ITERATIONS; i++) {
        paint();
        uint64_t t0 = cycles_now();
        int rc = fn();
        uint64_t t1 = cycles_now();
        uint16_t stk = stack_hwm();
        int ok = rc && (!check || check());
        result(alg, op, i, ok, t1 - t0, stk);
        if (!ok && i >= 0) failures++;
    }
    return failures;
}

static int check_shared(void) {
    /* peer side computes the same secret from our public key */
    return uECC_shared_secret(pk, peer_sk, ss2, curve) && memcmp(ss1, ss2, 32) == 0;
}

int main(void) {
    uart_init();
    timer_init();
    sei();
    curve = uECC_secp256r1();
    uECC_set_rng(fixed_rng);

    puts_("INFO {\"event\":\"boot\",\"board\":\"unor3\",\"mcu\":\"atmega328p\",\"f_cpu\":16000000,"
          "\"sram_bytes\":2048,\"static_ram_bytes\":");
    putu64((uint16_t)(&__bss_end - &__data_start));
    puts_(",\"warmups\":");
    puti(WARMUPS);
    puts_(",\"iterations\":");
    puti(ITERATIONS);
    puts_(",\"crypto\":\"micro-ecc (secp256r1 only)\",\"rng\":\"fixed xorshift32 fixture, NOT entropy\"}\n");

    int f = 0;
    uECC_make_key(peer_pk, peer_sk, curve);
    f += run("ECDH-P256", "keygen", op_keygen, 0);
    f += run("ECDH-P256", "shared", op_shared, check_shared);
    uECC_make_key(pk, sk, curve); /* fresh signing key for the ECDSA rows */
    f += run("ECDSA-P256", "sign", op_sign, 0);
    f += run("ECDSA-P256", "verify", op_verify, 0);

    /* A modified digest must be rejected. */
    uint8_t bad[32];
    memcpy(bad, MSG, 32);
    bad[0] ^= 1;
    int rejected = !uECC_verify(pk, bad, 32, sig, curve);
    if (!rejected) f++;
    puts_("INFO {\"event\":\"tamper_check\",\"modified_digest_rejected\":");
    puts_(rejected ? "true" : "false");
    puts_("}\nINFO {\"event\":\"classical_complete\",\"failures\":");
    puti(f);
    puts_("}\n");

    /* Wait until the last frame has left the shift register: power-down stops the
     * clock, and on a real Uno sleeping on UDRE alone truncated the final '}'. */
#ifndef PQC_SIMAVR /* simavr flushes the UART itself; this wait ran 96 s vs 7 s for 1+2 iterations */
    while (!(UCSR0A & _BV(TXC0))) {}
#endif
    cli();
    set_sleep_mode(SLEEP_MODE_PWR_DOWN);
    sleep_enable();
    sleep_cpu(); /* simavr exits on sleep with interrupts off */
    for (;;) {}
}
