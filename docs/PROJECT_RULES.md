# Rules the project holds to

These are hard constraints, not style preferences. Violating any of them
invalidates the research conclusion, so they are checked at every phase,
not just at the end.

1. **Never invent or fill in a measurement.** Unavailable RAM, cycles,
   energy, or sensor values are `null` or empty — never estimated and
   written in as if measured, and never silently dropped from the schema.
2. **Keep host, simulation, and hardware results separate and explicitly
   labeled.** A result's `environment` field is never inferred from how it
   was compiled; it is set deliberately and defaults to `unclassified` so an
   unconfigured run can never accidentally become hardware evidence.
3. **Failed and interrupted runs are retained, never filtered out.** A
   dataset with only the clean retries is a biased dataset. Reliability
   statistics are computed over all eligible attempts, failures included.
4. **No result claims a minimum viable hardware configuration** until the
   full campaign discipline in BENCHMARK_METHODOLOGY has actually run:
   frozen plan, three independent power cycles, complete stage coverage.
   A single successful boot is a pilot observation, not a conclusion.
5. **Do not rewrite historical files** under `results/raw/` or their
   manifests. A later change to `dependencies.lock` does not retroactively
   change what an old manifest recorded as true at the time.
6. **Do not overwrite secret keys.** Key-generation commands refuse to
   clobber an existing key file; a fresh key for a fresh environment is a
   deliberate, explicit action.
7. **Secrets never enter source control**: `.secrets/`, `firmware/sdkconfig`,
   any file holding a Wi-Fi password or private key, build directories, and
   raw result trees are all gitignored.
8. **A missing port is not evidence of infeasibility, and a supported port
   that runs out of memory is a useful result, not a failure to hide.**
   Classify every attempted configuration explicitly
   (`PASS`/`FAIL_MEMORY`/`FAIL_DEADLINE`/`FAIL_CORRECTNESS`/
   `FAIL_RELIABILITY`/`UNSUPPORTED`/`NOT_MEASURED`) rather than omitting it
   from the report.
9. **Simulator timing/energy is never presented as physical timing/energy.**
   Every number carries its `environment` and, for energy, whether it was
   `measured` or `estimated`.
10. **Classical and PQC comparisons must hold everything else constant**
    (board unit, clock policy, compiler flags, workload, repetition method)
    — a comparison across different stages, different ELF hashes, or
    different sensor workloads is reported as not comparable, not quietly
    presented as a ratio.
11. **State uncertainty rather than hiding it.** A campaign with no passing
    configuration is reported as exactly that — not omitted, not reframed as
    "inconclusive" without the specifics of which budget failed and by how
    much.

## What "done" means for this project

The research deliverable is never just working code. It is: reproducible
firmware with pinned sources, a build hash; a functional simulation; a
wireless demonstration with the gateway; a firmware-verification
demonstration; a raw benchmark dataset that keeps failures; a classical-vs-
PQC comparison on matched hardware and workload; and a minimum-configuration
result that states its passing and failing configurations, their
requirements, and the explicit limits of the conclusion. A build that
compiles and runs once is the start of Phase 1, not the finish line — see
`docs/IMPLEMENTATION_PLAN.md`.
