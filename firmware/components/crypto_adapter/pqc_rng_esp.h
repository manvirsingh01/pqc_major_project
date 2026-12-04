#pragma once
/* Must be called once before any key generation. Returns 0 on success. */
int pqc_rng_init(void);
const char *pqc_rng_name(void);
