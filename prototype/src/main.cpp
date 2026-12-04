/*
 * Device entry point (Arduino framework, all boards). Runs the benchmark
 * once at boot and prints "@@{json}" lines on the serial port; send 'r' to
 * run it again. Capture with: python3 tools/collect.py --port <port>
 */
#include <Arduino.h>

#include "bench.h"

#ifndef BENCH_BAUD
#define BENCH_BAUD 115200
#endif

void bhal_platform_init(void);

static void run_suite(void) {
    bench_config_t cfg;
    bench_config_defaults(&cfg);
    int failures = bench_main(&cfg);
    Serial.print("# run finished, failures=");
    Serial.println(failures);
    Serial.println("# send 'r' to run again");
}

void setup() {
    Serial.begin(BENCH_BAUD);
    uint32_t t0 = millis();
    while (!Serial && millis() - t0 < 5000) {
        delay(10); /* USB CDC boards: wait (briefly) for the host to open the port */
    }
    bhal_platform_init();
    delay(BENCH_START_DELAY_MS);
    run_suite();
}

void loop() {
    if (Serial.available() > 0 && Serial.read() == 'r') {
        run_suite();
    }
    delay(10);
}
