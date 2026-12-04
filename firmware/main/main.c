/*
 * PQC-IoT firmware: Stage A primitives, Stage D firmware-manifest verification,
 * Stage B (primitives + concurrent 1 Hz sensor task) and, in the networked image
 * (CONFIG_PQC_NET), Stage C fresh sessions and Stage E sessions with injected
 * interruptions. Everything is printed as RESULT/INFO lines on UART0.
 *
 * The firmware does not know whether it runs on silicon or in QEMU; the
 * collector (scripts/run_qemu.py, hardware-lab/esp32) labels the environment.
 *
 * Per-operation probes:
 *   cycles           CCOUNT delta of the core the task is pinned to (32-bit; ops here
 *                    are far below the ~17 s wrap at 240 MHz). In QEMU this is the
 *                    emulator's counter, not a physical cycle count.
 *   stack_hwm_bytes  painted-stack scan: bytes of this task's stack used below the
 *                    harness call site during the op (includes interrupt frames that
 *                    landed on it). Ops shallower than STACK_GAP cannot be resolved.
 *   heap_peak_bytes  not measured (null): the adapter does not allocate.
 */
#include <inttypes.h>
#include <stdio.h>
#include <string.h>

#include "esp_app_desc.h"
#include "esp_cpu.h"
#include "esp_timer.h"
#if CONFIG_PQC_POWER_MARKER_GPIO >= 0
#include "driver/gpio.h"
#endif
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "sdkconfig.h"

#include "bench.h"
#include "fixture.h"
#include "pqc_rng_esp.h"
#include "stages.h"

#ifdef CONFIG_PQC_NET
#define PQC_NET_ON 1
#else
#define PQC_NET_ON 0
#endif

#define STACK_BYTES (CONFIG_PQC_BENCH_STACK_KB * 1024)
#define STACK_GAP 256 /* left unpainted just below the probe's own frame */
#define PAINT 0xA5

static StackType_t s_stack[STACK_BYTES / sizeof(StackType_t)];
static StaticTask_t s_tcb;
static uintptr_t s_ref; /* approx. stack pointer at the harness call site */
static uint32_t s_c0;

static uint64_t now_ns(void) { return (uint64_t)esp_timer_get_time() * 1000u; }

static void emit(const char *line) {
    fputs(line, stdout);
    fputc('\n', stdout);
    fflush(stdout);
}

static void __attribute__((noinline)) probe_begin(void) {
    uintptr_t sp = (uintptr_t)__builtin_frame_address(0);
    uintptr_t lo = (uintptr_t)s_stack + 64;
    for (uintptr_t a = lo; a < sp - STACK_GAP; a++) *(volatile uint8_t *)a = PAINT;
    s_ref = sp;
#if CONFIG_PQC_POWER_MARKER_GPIO >= 0
    gpio_set_level(CONFIG_PQC_POWER_MARKER_GPIO, 1); /* energy window opens after the stack painting */
#endif
    s_c0 = esp_cpu_get_cycle_count();
}

static int probe_end(int64_t *cycles, int64_t *stack, int64_t *heap) {
    uint32_t c1 = esp_cpu_get_cycle_count();
#if CONFIG_PQC_POWER_MARKER_GPIO >= 0
    gpio_set_level(CONFIG_PQC_POWER_MARKER_GPIO, 0); /* and closes before the stack scan */
#endif
    (void)heap;
    *cycles = (int64_t)(uint32_t)(c1 - s_c0);
    uintptr_t a = (uintptr_t)s_stack + 64;
    while (a < s_ref && *(volatile const uint8_t *)a == PAINT) a++;
    *stack = (int64_t)(s_ref - a);
    return BENCH_HAVE_CYCLES | BENCH_HAVE_STACK;
}

static void bench_task(void *arg) {
    (void)arg;
    char line[384];
    const esp_app_desc_t *app = esp_app_get_description();
    char elf_sha[65];
    esp_app_get_elf_sha256(elf_sha, sizeof elf_sha);
#if CONFIG_PQC_POWER_MARKER_GPIO >= 0
    gpio_reset_pin(CONFIG_PQC_POWER_MARKER_GPIO);
    gpio_set_direction(CONFIG_PQC_POWER_MARKER_GPIO, GPIO_MODE_OUTPUT);
    gpio_set_level(CONFIG_PQC_POWER_MARKER_GPIO, 0); /* trace starts GPIO-low */
#endif
    if (pqc_rng_init() != 0) {
        emit("INFO {\"event\":\"error\",\"error\":\"rng_init_failed\"}");
        vTaskDelete(NULL);
    }
    snprintf(line, sizeof line,
             "INFO {\"event\":\"boot\",\"board\":\"esp32\",\"idf\":\"%s\",\"app_version\":\"%s\","
             "\"elf_sha256_prefix\":\"%s\",\"cpu_mhz\":%d,\"core\":%d,\"bench_stack_bytes\":%d,"
             "\"rng\":\"%s\",\"fixture_image_sha256\":\"%s\"}",
             app->idf_ver, app->version, elf_sha, CONFIG_ESP_DEFAULT_CPU_FREQ_MHZ, xPortGetCoreID(),
             STACK_BYTES, pqc_rng_name(), FIXTURE_IMAGE_SHA256);
    emit(line);

    bench_cfg_t cfg = {now_ns, probe_begin, probe_end, emit, "esp_timer_us", "esp32",
                       CONFIG_PQC_WARMUPS, CONFIG_PQC_ITERATIONS};
    int fa = bench_stage_a(&cfg);
    bench_fw_fixture_t fx = {fixture_pk, fixture_manifest, sizeof fixture_manifest, FIXTURE_TARGET,
                             FIXTURE_MIN_VERSION, FIXTURE_IMAGE_LEN, FIXTURE_IMAGE_SEED};
    int fd = bench_stage_d(&cfg, &fx);
    int fb = 0, fc = 0, fe = 0, net = 0;
#if CONFIG_PQC_STAGE_B
    fb = stage_b_run(&cfg);
#endif
#if CONFIG_PQC_NET
    net = net_up(&cfg);
    if (net == 0) {
        fc = stage_c_run(&cfg);
        fe = stage_e_run(&cfg);
    }
#endif

    /* No uxTaskGetStackHighWaterMark() here: the per-op painting uses FreeRTOS's own 0xA5 fill
     * byte, so its lifetime high-water mark is reset and would be misleading. */
    snprintf(line, sizeof line,
             "INFO {\"event\":\"selftest_done\",\"profile\":\"%s\",\"failures\":%d,\"failures_by_stage\":"
             "{\"A\":%d,\"B\":%d,\"C\":%d,\"D\":%d,\"E\":%d},\"net_up\":%s,\"bench_stack_capacity_bytes\":%d}",
             PQC_NET_ON ? "net" : "selftest", fa + fb + fc + fd + fe + (net != 0), fa, fb, fc, fd, fe,
             PQC_NET_ON ? (net == 0 ? "true" : "false") : "null", STACK_BYTES);
    emit(line);
    vTaskDelete(NULL);
}

void app_main(void) {
    /* Pinned to core 1 (APP CPU): nothing else is scheduled there in this image. */
    xTaskCreateStaticPinnedToCore(bench_task, "pqc_bench", STACK_BYTES / sizeof(StackType_t), NULL, 5, s_stack,
                                  &s_tcb, 1);
}
