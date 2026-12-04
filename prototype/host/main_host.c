/* Host benchmark runner. Prints the same "@@{json}" lines as the firmware,
 * so tools/collect.py and tools/analyze.py treat it as one more board. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "bench.h"

void bhal_host_set_board(const char *name);

static void usage(const char *argv0) {
    fprintf(stderr,
            "usage: %s [options]\n"
            "  -n N      iterations per algorithm (default %u)\n"
            "  -m N      minimum iterations when the time budget runs out (default %u)\n"
            "  -t MS     time budget per algorithm in ms, 0 = none (default %u)\n"
            "  -f LIST   only algorithms whose name contains one of LIST (comma-separated)\n"
            "  -F BYTES  firmware image size for the fw scenario (default %u)\n"
            "  -M BYTES  message size for the signature benchmark (default %u)\n"
            "  -b NAME   board name to report (default host)\n"
            "  -s        emit every timing sample\n"
            "  -i        ignore stack estimates\n",
            argv0, BENCH_ITERATIONS, BENCH_MIN_ITERATIONS, BENCH_TIME_BUDGET_MS,
            (unsigned)BENCH_FW_IMAGE_BYTES, BENCH_SIG_MSG_BYTES);
}

int main(int argc, char **argv) {
    bench_config_t cfg;
    bench_config_defaults(&cfg);
    for (int i = 1; i < argc; i++) {
        const char *a = argv[i];
        const char *v = (i + 1 < argc) ? argv[i + 1] : NULL;
        if (!strcmp(a, "-s")) { cfg.emit_samples = 1; continue; }
        if (!strcmp(a, "-i")) { cfg.ignore_stack_estimates = 1; continue; }
        if (!strcmp(a, "-h") || !strcmp(a, "--help")) { usage(argv[0]); return 0; }
        if (v == NULL) { usage(argv[0]); return 2; }
        if (!strcmp(a, "-n")) cfg.iterations = (uint32_t)strtoul(v, NULL, 0);
        else if (!strcmp(a, "-m")) cfg.min_iterations = (uint32_t)strtoul(v, NULL, 0);
        else if (!strcmp(a, "-t")) cfg.time_budget_ms = (uint32_t)strtoul(v, NULL, 0);
        else if (!strcmp(a, "-f")) cfg.filter = v;
        else if (!strcmp(a, "-F")) cfg.fw_image_bytes = (uint32_t)strtoul(v, NULL, 0);
        else if (!strcmp(a, "-M")) cfg.sig_msg_bytes = (uint32_t)strtoul(v, NULL, 0);
        else if (!strcmp(a, "-b")) bhal_host_set_board(v);
        else { usage(argv[0]); return 2; }
        i++;
    }
    int failures = bench_main(&cfg);
    if (failures != 0) {
        fprintf(stderr, "pqcbench: %d failed check(s)\n", failures);
        return 1;
    }
    return 0;
}
