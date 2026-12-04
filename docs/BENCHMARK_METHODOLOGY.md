# Benchmark methodology

This is the measurement discipline from the research manuscript, applied to
the two real boards (ESP32, Uno) and every simulated board.

## Stages

| Stage | Timed workload | Interpretation |
|---|---|---|
| A | Primitive only, radio and sensor workload off | Per-operation CPU cost under the benchmark scheduler |
| B | Same primitive with a 1 Hz sensor task running | Concurrent latency and cumulative sensor-deadline misses |
| C | Fresh TCP connection, authenticated exchange, protected ACK, Wi-Fi already associated | End-to-end session cost (association itself is measured separately, outside this timer) |
| D | Manifest verification + streaming image hashing, valid and tampered images as separate operations | Firmware-update validation cost |
| E | Repeated fresh sessions; a deliberately closed connection after the first hello every 100th measured trial | Recovery and reliability under a defined interruption schedule |

Negative iteration numbers are warm-ups; omit them from timed statistics but
keep their count in the run manifest. Each Stage-D decision is checked after
its own timer stops. PHY/link-layer byte counts need a separate instrument
and are not inferred from these timers.

Minimum run sizes: 10 warm-ups + **at least 100** measured iterations per
primitive per stage per boot for a pilot; **at least 1,000** for a final
plan; endurance (Stage E) needs **at least 1,000** measured sessions per
boot. Refine sample size upward after pilot variance and the chosen
reliability target are known — never downward from these floors.

## Freeze → capture → join → evaluate

1. Fix board, workload settings, repetition counts, and approved budgets in
   a draft plan (`experiments/hardware/methodology-pilot.json`). Include the
   firmware SHA-256 from the build.
2. Freeze it: `python3 scripts/campaign_method.py freeze draft.json frozen.json`
   — this snapshots the plan and its digest before any data is collected. A
   changed plan has a different digest; a frozen output path is created
   exclusively (never silently overwritten).
3. Capture **at least three independent power cycles** per board unit per
   configuration. Opening the serial port or pressing a reset button alone
   is **not** an independent power cycle — the operator must actually cycle
   power with the serial adapter connected. Different physical units of the
   same board model are kept as separate campaigns, never pooled.
4. Join and summarize:
   ```sh
   python3 scripts/campaign_method.py report BOOT1 BOOT2 BOOT3 \
     --plan frozen.json --resources measured-resources.json \
     --output results/processed/campaign/my-configuration
   ```
   Pooling requires three distinct, complete, power-cycled boots with
   matching ELF hash, matching frozen plan, the full stage sequence, and
   complete iteration coverage. A failed or interrupted capture stays part
   of the dataset — never drop it and keep only the clean retries.
5. Evaluate against declared budgets (`scripts/evaluate_campaign.py`).
   Missing counters or budgets mean "cannot award a pass," not "assume it's
   fine."

## Metrics and how to compute them

**Execution time.** Monotonic clock, `t_i = t_end - t_start`. On ESP32,
`esp_timer_get_time()` for microseconds; a 32-bit cycle counter
(`cpu_hal_get_cycle_count()`, one core, pinned task) is also acceptable but
must be checked for wraparound on long intervals. Never present
`elapsed_time × nominal_frequency` as a measured cycle count — label it an
estimate if you compute it that way. Report, per operation: median,
nearest-rank p95 at index `ceil(0.95n)` among timed successes, and the
timed-success count.

**Reliability.** `failure_fraction = f / N` over all eligible attempts,
failures and timeouts included. Under independent Bernoulli trials, the
exact one-sided 95% upper failure bound after zero observed failures is
`1 - 0.05^(1/N)` — about 0.299% at N=1,000. This independence assumption is
weaker within one boot or one network episode; report individual boot
distributions and only pool across boots/boards when that independence is
actually justified.

**Memory.** Peak live RAM under the declared workload = static (.data/.bss)
+ stack high-water mark + heap peak + buffers, counted without overlap.
Record minimum free heap and stack watermark **separately** — a lifetime
heap minimum is not the same thing as an operation-local peak, and a
reserved stack size (capacity) is not the same thing as observed high-water
use. Incremental flash = `F_suite - F_control` under otherwise matched
builds; also report total flashed/linked footprint.

**Energy.** Calibrated instrument + synchronized GPIO markers around each
primitive (including warm-ups), one continuous trace per boot, starting and
ending GPIO-low. Trapezoidal integration:

```
E ≈ Σⱼ ½(Vⱼ·Iⱼ + Vⱼ₊₁·Iⱼ₊₁)(tⱼ₊₁ − tⱼ)      [joules]
```

Store the raw trace as `trace.csv` (`time_s,voltage_v,current_a,marker`)
plus `energy_manifest.json` (run_id, instrument, boundary, calibration,
sample_rate_hz, dropped_samples). The join walks measured edges in
acquisition order, matches each pulse to the firmware's marker sequence and
operation identity, and integrates from the first to the last high sample —
reject missing/extra pulses, overlapping measurements, sample gaps, nonzero
dropped-sample counts, or incompatible durations rather than silently
averaging through them. Report gross energy and, where an equivalent idle
trace exists, incremental energy, keeping the two definitions distinct.
**Simulated boards never get a real energy trace** — only an explicitly
labeled estimate from active/idle cycle counts × datasheet current; never
blend this with a measured hardware number in the same column.

**Communication overhead.** Count application bytes, captured TCP/IP bytes,
and link-layer bytes separately where available. For matched captures,
`extra_bytes = B_suite - B_control`. Goodput = unique received payload bytes
÷ elapsed observation time.

**Minimum workable configuration.** For each required cost `j`, a
conservative upper estimate `U_j(c)` for configuration `c` against a
positive budget `B_j` from the deployment profile. A configuration is
eligible only when every required policy condition holds and
`U_j(c) ≤ B_j` for every required cost. Missing or incompatible evidence →
`INSUFFICIENT_EVIDENCE`. A broken policy/budget → `INFEASIBLE`. Classify
every attempted configuration as one of:
`PASS | FAIL_MEMORY | FAIL_DEADLINE | FAIL_CORRECTNESS | FAIL_RELIABILITY |
UNSUPPORTED | NOT_MEASURED`. A supported port that runs out of RAM is a
useful negative result; a port that was never attempted is not evidence
about the chip. Report separate minima for KEM use, firmware verification,
device signing, and the combined application — a device able to verify an
update may not be able to generate signatures under the same budget.

## Recommendation model (Pareto / weighted ranking)

Compare eligible configurations on a Pareto frontier: option A dominates B
when A is no worse on every selected metric and strictly better on at least
one. If the application supplies nonnegative weights `w_j` summing to one,
rank feasible options by `Σ w_j · U_j(c) / B_j`. Always disclose the input
budgets, policy, uncertainty, and weights so the ranking is reproducible.
Publish the full frontier when the application hasn't stated weights —
don't collapse it to one number by default.

Freeze the recommendation model after pilot data, then validate it against
held-out physical boots or board units it has not seen, reporting
false-feasible decisions, false-infeasible decisions, coverage, and
abstention rate, compared against a naive fastest-median baseline rule. For
an unseen board or a changed workload, the model returns
`INSUFFICIENT_EVIDENCE` rather than extrapolating, unless a validated
transfer procedure says otherwise.

## Classical comparison (fairness rules)

Same board, same clock policy, same compiler optimization level, same
sensor workload, same transport, same repetition methodology as the PQC run
it's compared against. Record whether SDK hardware acceleration (e.g. MPI/
SHA acceleration on ESP32) was active for each operation — don't assume it
from the config flag alone. ECDH P-256 is the key-establishment baseline for
ML-KEM; ECDSA P-256 is the signature baseline for ML-DSA, verifying the
same manifest format and image. State plainly that these are different
operations with different security properties — never claim they are
"equivalent," and report both absolute numbers and ratios.

## check-factor: isolating one variable

Before comparing any config-flag variant (e.g. `CONFIG_PQC_LOW_RAM` on vs.
off), run:
```sh
python3 scripts/campaign_method.py check-factor base.sdkconfig variant.sdkconfig --factor CONFIG_PQC_LOW_RAM
```
to confirm only the intended option actually changed between the two
effective configs. Hold everything else (board unit, workload, stage plan,
compiler, link conditions, measurement boundary) constant — a preset that
flips multiple settings at once cannot be read as a clean one-factor
comparison.
