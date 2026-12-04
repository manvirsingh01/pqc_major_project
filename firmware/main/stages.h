#ifndef PQC_FW_STAGES_H
#define PQC_FW_STAGES_H
#include "bench.h"

/* Stage B (stage_b.c): Stage-A primitives with a concurrent 1 Hz sensor task. */
int stage_b_run(const bench_cfg_t *cfg);

/* Network stages (stage_net.c), only with CONFIG_PQC_NET. */
int net_up(const bench_cfg_t *cfg);
int stage_c_run(const bench_cfg_t *cfg);
int stage_e_run(const bench_cfg_t *cfg);

#endif
