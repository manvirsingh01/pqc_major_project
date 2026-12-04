/*
 * Bare-metal start-up for the Renode profiles: copy .data, zero .bss, call main.
 * Cortex-M: vector table (initial SP, Reset, HardFault, SysTick). RV32: _start in asm.
 * No heap: _sbrk is instrumented and always refuses (see pqc_heap_requested).
 */
#include <stddef.h>
#include <stdint.h>

extern uint32_t _sidata, _sdata, _edata, _sbss, _ebss, _estack;
int main(void);

volatile uint32_t pqc_heap_requested; /* bytes any caller tried to allocate (expected 0) */

void *_sbrk(ptrdiff_t incr) {
    if (incr > 0) pqc_heap_requested += (uint32_t)incr;
    return (void *)-1; /* no heap on these profiles: an allocation fails visibly */
}

void pqc_reset(void) {
    uint32_t *src = &_sidata, *dst = &_sdata;
    while (dst < &_edata) *dst++ = *src++;
    for (dst = &_sbss; dst < &_ebss; dst++) *dst = 0;
    main();
    for (;;) {}
}

#if defined(__ARM_ARCH)
void pqc_hardfault(void);
void pqc_systick(void);
static void default_handler(void) { for (;;) {} }

__attribute__((section(".vectors"), used)) static void (*const vectors[16])(void) = {
    (void (*)(void))(&_estack), pqc_reset, default_handler, pqc_hardfault,
    default_handler, default_handler, default_handler, 0, 0, 0, 0,
    default_handler, default_handler, 0, default_handler, pqc_systick,
};
#elif defined(__riscv)
__asm__(
    ".section .text.start\n"
    ".global _start\n"
    "_start:\n"
    "  .option push\n  .option norelax\n  la gp, __global_pointer$\n  .option pop\n"
    "  la sp, _estack\n"
    "  call pqc_reset\n"
    "1: j 1b\n");
#endif
