/*
 * Stage B: the Stage-A primitive loop with a 1 Hz periodic "sensor" task running
 * concurrently on the same core (priority above the benchmark task).
 *
 * Release and measurement use ONE clock (esp_timer). A periodic esp_timer alarm
 * (drift-free: next alarm = previous alarm + period) notifies the sensor task;
 * job k's nominal release is anchor + k * 1 s, where anchor is read just before
 * the timer is armed, so the true alarm is never earlier than the nominal one.
 * Response time = completion - nominal release (it includes alarm dispatch latency,
 * which is part of what the job experiences). A job misses its deadline when the
 * response time exceeds CONFIG_PQC_SENSOR_DEADLINE_MS.
 *
 * (The previous version released jobs with vTaskDelayUntil on the FreeRTOS tick
 * clock but scored them against esp_timer, so tick/timer drift could make a job
 * "complete before its release"; that was clamped to 0. Two clocks, never again:
 * a negative response is now reported as a clock anomaly with t_ns null.)
 *
 * The job body is a fixed synthetic workload (no physical sensor is attached;
 * stated in every record). Samples are buffered and printed only after the
 * primitive loop has finished, so printing never perturbs the measurement.
 */
#include <stdio.h>
#include <string.h>

#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "sdkconfig.h"

#include "bench.h"
#include "stages.h"

#define MAX_SAMPLES 1024
#define PERIOD_US 1000000LL

static int64_t s_resp_us[MAX_SAMPLES];
static volatile int s_count, s_run, s_dropped;
static volatile uint32_t s_sink;
static StackType_t s_stack[4096 / sizeof(StackType_t)];
static StaticTask_t s_tcb;
static TaskHandle_t s_task;
static volatile int s_exited;

static esp_timer_handle_t s_timer;
static int64_t s_anchor;

static void release_cb(void *arg) {
    (void)arg;
    xTaskNotifyGive(s_task); /* counting notification: a late job is never merged with the next */
}

static void sensor_task(void *arg) {
    (void)arg;
    for (int k = 1;; k++) {
        ulTaskNotifyTake(pdFALSE, portMAX_DELAY);
        if (!s_run) break;
        /* Synthetic sensor read + filter: fixed work, stands in for a real driver. */
        uint32_t x = 0x9E3779B9u ^ (uint32_t)k;
        for (int i = 0; i < 256; i++) {
            x ^= x << 13;
            x ^= x >> 17;
            x ^= x << 5;
        }
        s_sink = x;
        int64_t done = esp_timer_get_time();
        if (s_count < MAX_SAMPLES) {
            s_resp_us[s_count] = done - (s_anchor + k * PERIOD_US);
            s_count = s_count + 1;
        } else {
            s_dropped = s_dropped + 1;
        }
    }
    s_exited = 1;
    vTaskDelete(NULL);
}

int stage_b_run(const bench_cfg_t *cfg) {
    char extra[160];
    s_count = 0;
    s_dropped = 0;
    s_run = 1;
    s_exited = 0;
    s_task = xTaskCreateStaticPinnedToCore(sensor_task, "sensor_1hz", sizeof s_stack / sizeof(StackType_t), NULL,
                                           6, s_stack, &s_tcb, 1);
    const esp_timer_create_args_t targs = {.callback = release_cb, .name = "sensor_release"};
    if (esp_timer_create(&targs, &s_timer) != ESP_OK) {
        cfg->emit("INFO {\"event\":\"error\",\"stage\":\"B\",\"detail\":\"esp_timer_create failed\"}");
        return 1;
    }
    s_anchor = esp_timer_get_time();
    ESP_ERROR_CHECK(esp_timer_start_periodic(s_timer, PERIOD_US));
    int failures = bench_stage_b(cfg);
    esp_timer_stop(s_timer);
    esp_timer_delete(s_timer);
    s_run = 0;
    xTaskNotifyGive(s_task); /* wake it so it sees s_run == 0 */
    while (!s_exited) vTaskDelay(pdMS_TO_TICKS(50));

    const int64_t deadline_us = (int64_t)CONFIG_PQC_SENSOR_DEADLINE_MS * 1000;
    int misses = 0, anomalies = 0;
    int64_t worst = 0;
    char line[320];
    for (int k = 0; k < s_count; k++) {
        if (s_resp_us[k] < 0) {
            /* Cannot happen with one clock; if it does, it is a measurement fault, not a value. */
            anomalies++;
            snprintf(line, sizeof line,
                     "RESULT {\"stage\":\"B\",\"alg\":\"sensor-1Hz\",\"op\":\"job_response\",\"iter\":%d,"
                     "\"ok\":false,\"t_ns\":null,\"cycles\":null,\"stack_hwm_bytes\":null,\"heap_peak_bytes\":null,"
                     "\"clock_anomaly_us\":%lld,\"workload\":\"synthetic (no physical sensor)\"}",
                     k, (long long)s_resp_us[k]);
            cfg->emit(line);
            continue;
        }
        int ok = s_resp_us[k] <= deadline_us;
        misses += !ok;
        if (s_resp_us[k] > worst) worst = s_resp_us[k];
        snprintf(extra, sizeof extra,
                 ",\"deadline_ns\":%lld,\"period_ns\":1000000000,\"release\":\"esp_timer periodic\","
                 "\"workload\":\"synthetic (no physical sensor)\"",
                 (long long)deadline_us * 1000);
        bench_emit_unprobed(cfg, "B", "sensor-1Hz", "job_response", k, ok, (uint64_t)s_resp_us[k] * 1000u, extra);
    }
    snprintf(line, sizeof line,
             "INFO {\"event\":\"sensor_summary\",\"stage\":\"B\",\"jobs\":%d,\"deadline_misses\":%d,"
             "\"clock_anomalies\":%d,\"worst_response_us\":%lld,\"deadline_us\":%lld,\"dropped\":%d,"
             "\"release_clock\":\"esp_timer\"}",
             s_count, misses, anomalies, (long long)worst, (long long)deadline_us, s_dropped);
    cfg->emit(line);
    return failures + misses + anomalies;
}
