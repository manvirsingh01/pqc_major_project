"""Shared crypto adapter on fabricated Renode boards, and the RAM sweep (Phase 6, simulated).

  python3 scripts/run_renode.py --profile cm4-256k --role all            # one run, 10 + 100
  python3 scripts/run_renode.py --profile cm4-256k --role kem --ram-kib 24
  python3 scripts/run_renode.py --profile cm4-256k --role sign --boundary # binary search on RAM

Profiles live in sim/renode/profiles.json (core, clock, RAM, flash). Roles select
which operations are linked: kem | sign | verify | classical | all (see
sim/renode/main_renode.c). For every attempted configuration this writes
results/raw/sim_renode-<profile>_<role>-<ram>k_<ts>_<id>/, including the ones that fail:

  outcome  ok                   every measured operation succeeded
           FAIL_MEMORY_link     the image does not link into the profile's RAM/flash
           FAIL_MEMORY_runtime  the stack reached the guard band above .bss, or Renode logged
                                accesses just below the RAM origin (stack left RAM)
           failed               fault/trap, operation failure or no completion line
           interrupted          timeout
           simulator_hang       Renode printed nothing within 60 s (host-side hang; kept, retried)

`--boundary` bisects ram_kib (1 KiB steps) between --lo-kib and the profile's RAM
with a short iteration count, and every probe is kept as its own run. A boundary
found this way is a simulated FAIL_MEMORY boundary only: it does not reproduce
physical memory banks, RTOS overhead or real wait states (SIMULATION_GUIDE).

Everything is environment=simulation. Renode is an instruction-set simulator:
`cycles` is an executed-instruction count at IPC=1 (PerformanceInMips = clock MHz),
not a cycle-accurate figure, and `t_ns` is that count over the declared clock.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analyse_results  # noqa: E402
import run_storage  # noqa: E402

ROOT = run_storage.ROOT
SIM = ROOT / "sim" / "renode"
PROFILES = json.loads((SIM / "profiles.json").read_text())
ROLES = ("kem", "sign", "verify", "classical", "all")
STARTUP_TIMEOUT = 60  # s without any UART byte: the simulator hung while starting, not the firmware
HANG_RETRIES = 2
TP = ROOT / "third_party"
DEFS = ["-DMLK_CONFIG_PARAMETER_SET=512", "-DMLK_CONFIG_NAMESPACE_PREFIX=mlkem",
        "-DMLK_CONFIG_INTERNAL_API_QUALIFIER=static", "-DMLD_CONFIG_PARAMETER_SET=44",
        "-DMLD_CONFIG_NAMESPACE_PREFIX=mldsa", "-DMLD_CONFIG_INTERNAL_API_QUALIFIER=static"]
INCS = [f"-I{ROOT / 'shared'}", f"-I{TP / 'mlkem-native' / 'mlkem'}", f"-I{TP / 'mldsa-native' / 'mldsa'}",
        f"-I{TP / 'micro-ecc'}", f"-I{ROOT / 'firmware' / 'main'}"]
SRCS = [TP / "mlkem-native" / "mlkem" / "mlkem_native.c", TP / "mldsa-native" / "mldsa" / "mldsa_native.c",
        TP / "micro-ecc" / "uECC.c", ROOT / "shared" / "crypto_adapter.c", ROOT / "shared" / "bench.c",
        ROOT / "shared" / "firmware_verify.c", ROOT / "shared" / "sha256_portable.c",
        SIM / "startup.c", SIM / "main_renode.c", SIM / "random_renode.c", SIM / "mini_printf.c"]
ARCH = {
    "cortex-m": {"flash": 0x00000000, "ram": 0x20000000, "entry": "ENTRY(pqc_reset)",
                 # (compiler prefix, libc link flags), first found wins: PATH, then PlatformIO packages
                 "toolchains": [("arm-none-eabi-", ["--specs=nosys.specs"])]},
    "riscv": {"flash": 0x20000000, "ram": 0x80000000, "entry": "ENTRY(_start)",
              "toolchains": [("riscv64-unknown-elf-", ["--specs=picolibc.specs"]),
                             ("riscv32-esp-elf-", ["--specs=nosys.specs"]),
                             ("riscv-none-elf-", ["--specs=nosys.specs"])]},
}


def toolchain(arch: str) -> tuple[str, list[str]]:
    """Resolve (path prefix, libs) for an architecture. The compiler used is recorded per run."""
    pio = Path(os.environ.get("PLATFORMIO_CORE_DIR", str(ROOT / ".toolchains" / "platformio"))) / "packages"
    for prefix, libs in ARCH[arch]["toolchains"]:
        hit = shutil.which(prefix + "gcc")
        if hit:
            return hit[: -len("gcc")], libs
        for gcc in sorted(pio.glob(f"*/bin/{prefix}gcc")):
            return str(gcc)[: -len("gcc")], libs
    raise SystemExit(f"no {arch} cross compiler found (tried {[t[0] for t in ARCH[arch]['toolchains']]} on PATH "
                     f"and in {pio})")


def renode_bin() -> str:
    for c in (os.environ.get("RENODE"), shutil.which("renode"),
              str(ROOT / ".toolchains" / "Renode.app" / "Contents" / "MacOS" / "renode"),
              str(ROOT / ".toolchains" / "renode" / "renode")):
        if c and Path(c).exists():
            return c
    raise SystemExit("renode not found: set RENODE=/path/to/renode")


def cpu_block(p: dict) -> str:
    if p["arch"] == "cortex-m":
        return (f"nvic: IRQControllers.NVIC @ sysbus 0xE000E000\n    priorityMask: 0xF0\n"
                f"    systickFrequency: {p['mhz'] * 1_000_000}\n    IRQ -> cpu@0\n\n"
                f"cpu: CPU.CortexM @ sysbus\n    cpuType: \"{p['cpu']}\"\n    nvic: nvic\n")
    return ("clint: IRQControllers.CoreLevelInterruptor @ sysbus 0x2000000\n    frequency: 1000000\n"
            "    [0, 1] -> cpu@[3, 7]\n\n"
            f"cpu: CPU.RiscV32 @ sysbus\n    cpuType: \"{p['cpu']}\"\n"
            "    privilegedArchitecture: PrivilegedArchitecture.Priv1_10\n    timeProvider: clint\n")


def fill(template: Path, **kw) -> str:
    text = template.read_text()
    for k, v in kw.items():
        text = text.replace(f"@{k}@", str(v))
    return text


def build(name: str, p: dict, role: str, ram: int, flash: int, warmups: int, iterations: int,
          out: Path) -> dict:
    a = ARCH[p["arch"]]
    prefix, libs = toolchain(p["arch"])
    out.mkdir(parents=True, exist_ok=True)
    ld = out / "link.ld"
    ld.write_text(fill(SIM / "link.ld.in", FLASH_ORIGIN=hex(a["flash"]), FLASH_SIZE=flash,
                       RAM_ORIGIN=hex(a["ram"]), RAM_SIZE=ram, ENTRY=a["entry"]))
    elf = out / "fw.elf"
    cc = prefix + "gcc"
    flags = [*p["cflags"], "-O2", "-std=gnu11", "-ffunction-sections", "-fdata-sections", "-Wall",
             "-Wno-unused-function", *DEFS, f"-DPQC_ROLE_{role.upper()}", f'-DPQC_ROLE="{role}"',
             f'-DPQC_PROFILE="{name}"', f"-DPQC_CPU_MHZ={p['mhz']}", f"-DWARMUPS={warmups}",
             f"-DITERATIONS={iterations}"]
    cmd = [cc, *flags, *INCS, "-nostartfiles", *libs, f"-T{ld}", "-Wl,--gc-sections",
           f"-Wl,-Map={out / 'fw.map'}", "-o", str(elf), *map(str, SRCS)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    info = {"compiler": subprocess.run([cc, "--version"], capture_output=True, text=True).stdout.splitlines()[0],
            "flags": flags, "command": shlex.join(cmd), "linked": r.returncode == 0,
            "link_errors": [l for l in r.stderr.splitlines() if "error" in l.lower() or "overflow" in l.lower()]}
    if r.returncode != 0:
        if not any("overflow" in l or "FAIL_MEMORY" in l or "will not fit" in l for l in r.stderr.splitlines()):
            raise SystemExit(f"build failed for a reason other than memory:\n{r.stderr[-4000:]}")
        return info
    sz = subprocess.run([prefix + "size", "-A", str(elf)], capture_output=True, text=True, check=True).stdout
    s = {m[1]: int(m[2]) for m in re.finditer(r"^(\.\w+)\s+(\d+)", sz, re.M)}
    info.update(elf=elf, elf_sha256=hashlib.sha256(elf.read_bytes()).hexdigest(),
                sections={"text": s.get(".text", 0), "data": s.get(".data", 0), "bss": s.get(".bss", 0),
                          "flash_bytes": s.get(".text", 0) + s.get(".data", 0) + s.get(".ARM.exidx", 0),
                          "static_ram_bytes": s.get(".data", 0) + s.get(".bss", 0)})
    return info


def run_renode(p: dict, elf: Path, repl: Path, out: Path, timeout: float, ram_origin: int = 0) -> tuple[list[str], str, list[str], str]:
    uart = out / "uart.txt"
    uart.unlink(missing_ok=True)
    resc = out / "run.resc"
    resc.write_text(f'mach create "pqc"\nmachine LoadPlatformDescription @{repl}\n'
                    f"cpu PerformanceInMips {p['mhz']}\n"
                    f"sysbus LoadELF @{elf}\nsysbus.uart CreateFileBackend @{uart} true\nstart\n")
    cmd = [renode_bin(), "--disable-gui", "--plain", "-P", "-1", str(resc)]
    log = out / "renode.log"
    status = "interrupted"
    with open(log, "w") as lf:
        proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=lf, stderr=subprocess.STDOUT)
        started = time.monotonic()
        deadline = started + timeout
        try:
            while time.monotonic() < deadline:
                time.sleep(0.5)
                text = uart.read_text(errors="replace") if uart.exists() else ""
                if not text and time.monotonic() - started > STARTUP_TIMEOUT:
                    status = "simulator_hang"  # Renode never reached the firmware's first line
                    break
                if '"event":"selftest_done"' in text:
                    status = "complete"
                    break
                # An aborted machine (e.g. the stack ran out of RAM) leaves Renode alive but silent.
                tail = log.read_text(errors="replace")[-20000:]
                if "has aborted" in tail or below_ram(tail, ram_origin):
                    status = "failed"
                    break
                if '"event":"error"' in text:
                    status = "failed"
                    break
                if proc.poll() is not None:
                    status = "failed"
                    break
        finally:
            proc.terminate()
            try:
                proc.wait(10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
    lines = uart.read_text(errors="replace").splitlines() if uart.exists() else []
    return lines, status, cmd, log.read_text(errors="replace")


_UNMAPPED = re.compile(r"(?:Write|Read)\w* (?:to|from) non existing peripheral at 0x([0-9A-Fa-f]+)")


def below_ram(log: str, ram_origin: int, window: int = 1 << 20) -> list[int]:
    """Unmapped accesses just below the RAM origin: the stack grew out of RAM.

    The stack starts at the top of RAM and grows down through .bss/.data; with
    little static data it can leave RAM entirely before touching the guard band.
    Renode logs those accesses, which is direct evidence of the overflow."""
    return sorted({a for a in (int(m, 16) for m in _UNMAPPED.findall(log)) if ram_origin - window <= a < ram_origin})


def one(name: str, role: str, ram_kib: int, flash_kib: int | None, warmups: int, iterations: int,
        timeout: float, raw_root: Path, output: Path | None, quiet: bool = False) -> dict:
    p = PROFILES[name]
    step = p.get("ram_step_kib", 1)
    if ram_kib % step:
        raise SystemExit(f"{name}: ram_kib must be a multiple of {step} ({p.get('ram_step_reason', '')})")
    flash_kib = flash_kib or p["flash_kib"]
    ram, flash = ram_kib * 1024, flash_kib * 1024
    work = ROOT / "build" / "renode" / f"{name}_{role}_{ram_kib}k"
    a = ARCH[p["arch"]]
    bld = build(name, p, role, ram, flash, warmups, iterations, work)
    lines: list[str] = []
    renode_log = ""
    cmd: list[str] = []
    wall = 0.0
    if bld["linked"]:
        repl = work / "platform.repl"
        repl.write_text(fill(SIM / "platform.repl.in", FLASH_ORIGIN=hex(a["flash"]), FLASH_SIZE=hex(flash),
                             RAM_ORIGIN=hex(a["ram"]), RAM_SIZE=hex(ram), CPU_BLOCK=cpu_block(p)))
        t0 = time.monotonic()
        lines, status, cmd, renode_log = run_renode(p, bld["elf"], repl, work, timeout, a["ram"])
        wall = time.monotonic() - t0
    else:
        status = "failed"
    records, events = run_storage.parse_lines(lines)
    infos = [json.loads(e["detail"]) for e in events if e["kind"] == "info"]
    err = next((i for i in infos if i.get("event") == "error"), None)
    done = next((i for i in infos if i.get("event") == "selftest_done"), None)
    measured = [r for r in records if r["iter"] >= 0]
    escaped = below_ram(renode_log, a["ram"]) if renode_log else []
    if escaped:
        err = {"event": "error", "kind": "FAIL_MEMORY",
               "detail": f"stack grew below the RAM origin {hex(a['ram'])}: {len(escaped)} unmapped addresses "
                         f"down to {hex(escaped[0])} in renode.log", "firmware_reported": err}
    if not bld["linked"]:
        outcome = "FAIL_MEMORY_link"
    elif err and err.get("kind") == "FAIL_MEMORY":
        outcome = "FAIL_MEMORY_runtime"
    elif status == "complete" and measured and all(r["ok"] for r in measured):
        outcome = "ok"
    elif status == "simulator_hang":
        outcome = "simulator_hang"
    elif status == "interrupted":
        outcome = "interrupted"
    else:
        outcome = "failed"
    if status == "complete" and outcome != "ok":
        status = "complete_with_failures"
    static = bld.get("sections", {}).get("static_ram_bytes")
    peak_stack = done.get("peak_stack_bytes") if done else None

    run = run_storage.create_run(f"renode-{name}", f"{role}-{ram_kib}k", "simulation", root=raw_root)
    run.write("transcript.log", "\n".join(lines) + ("\n" if lines else ""))
    run.write("records.jsonl", run_storage.records_jsonl(records))
    run.write("events.csv", run_storage.events_csv(events))
    if renode_log:
        run.write("renode.log", renode_log)
    run.write_json("manifest.json", {
        "schema": 1, "run_id": run.run_id, "environment": "simulation", "board": f"renode-{name}",
        "profile": f"{role}-{ram_kib}k", "role": role, "stages": sorted({r["stage"] for r in records}),
        "created_utc": run.created_utc, "status": status, "outcome": outcome,
        "platform": {**p, "ram_kib": ram_kib, "flash_kib": flash_kib, "fabricated": True},
        "simulator": {"name": "renode", "version": renode_version(), "command": shlex.join(cmd) if cmd else None,
                      "performance_in_mips": p["mhz"]},
        "simulation_caveat": "Renode is an instruction-set simulator: cycles = executed instructions at IPC=1, "
                             "t_ns = cycles / declared clock (simulated time). Not physical timing; the platform "
                             "is fabricated (core + memory sizes only)",
        "emulation_host": {"os": platform.platform(), "machine": platform.machine()},
        "firmware": {k: (str(v) if isinstance(v, Path) else v) for k, v in bld.items()},
        "memory": {"ram_bytes": ram, "flash_bytes": flash, "static_ram_bytes": static,
                   "peak_stack_bytes": peak_stack,
                   "peak_ram_bytes": None if static is None or peak_stack is None else static + peak_stack,
                   "heap_requested_bytes": done.get("heap_requested_bytes") if done else None,
                   "stack_hwm_definition": "bytes below the top of RAM ever written during an op (includes "
                                           "start-up, main and harness frames)"},
        "error": err, "records": len(records), "warmup_records": sum(r["iter"] < 0 for r in records),
        "host_wall_seconds": round(wall, 1),
        "rng_caveat": "STM32 RNG peripheral model driven by Renode's PRNG; not entropy",
        "not_measured": {"energy_uj": "no power model; see scripts/estimate_energy.py for labelled estimates"},
    })
    run.write_json("summary.json", {"run_id": run.run_id, "environment": "simulation", "status": status,
                                    "outcome": outcome, "operations": analyse_results.summarize(records)})
    if output and records:
        analyse_results.write_csv(analyse_results.analyse([run.path]), output)
    res = {"run": run.path.name, "profile": name, "role": role, "ram_kib": ram_kib, "outcome": outcome,
           "status": status, "static_ram_bytes": static, "peak_stack_bytes": peak_stack,
           "flash_bytes": bld.get("sections", {}).get("flash_bytes"), "wall_s": round(wall, 1)}
    if not quiet:
        print(json.dumps(res), flush=True)
    return res


_RV = None


def renode_version() -> str:
    global _RV
    if _RV is None:
        out = subprocess.run([renode_bin(), "--version"], capture_output=True, text=True).stdout
        _RV = out.splitlines()[0] if out else "unknown"
    return _RV


def R_STEP(name: str) -> int:
    return PROFILES[name].get("ram_step_kib", 1)


def one_retrying(*args, **kw) -> dict:
    """one(), re-attempted when the simulator itself hangs at start-up. Every attempt keeps its run folder."""
    for _ in range(HANG_RETRIES + 1):
        r = one(*args, **kw)
        if r["outcome"] != "simulator_hang":
            return r
    return r


def boundary(name: str, role: str, lo: int, hi: int, warmups: int, iterations: int, timeout: float,
             raw_root: Path) -> dict:
    """Smallest ram_kib in (lo, hi] with outcome ok, assuming monotonicity; every probe is kept."""
    probes = []
    top = one_retrying(name, role, hi, None, warmups, iterations, timeout, raw_root, None)
    probes.append(top)
    step = R_STEP(name)
    if top["outcome"] != "ok":
        return {"profile": name, "role": role, "min_ok_kib": None, "max_fail_kib": hi, "resolution_kib": step,
                "probes": probes}
    ok, bad = hi, max(step, (lo // step) * step)  # bisect in units of the profile's RAM step
    while ok - bad > step:
        mid = bad + ((ok - bad) // step // 2) * step
        r = one_retrying(name, role, mid, None, warmups, iterations, timeout, raw_root, None)
        probes.append(r)
        if r["outcome"] == "ok":
            ok = mid
        elif r["outcome"].startswith("FAIL_MEMORY"):
            bad = mid
        else:
            raise SystemExit(f"non-memory failure at {mid} KiB ({r['outcome']}): bisection assumption broken")
    if not any(p["ram_kib"] == bad for p in probes):
        # The adjacent failure must be observed, never assumed from the search's lower bound.
        r = one_retrying(name, role, bad, None, warmups, iterations, timeout, raw_root, None)
        probes.append(r)
        if r["outcome"] == "ok":
            if bad > step:
                raise SystemExit(f"{bad} KiB passed below the search bound: lower --lo-kib")
            ok, bad = bad, None  # the smallest testable size passed: no adjacent failure exists to observe
    return {"profile": name, "role": role, "min_ok_kib": ok, "max_fail_kib": bad, "resolution_kib": step,
            "probes": probes}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--profile", choices=sorted(k for k in PROFILES if not k.startswith("_")), required=True)
    ap.add_argument("--role", choices=ROLES, default="all")
    ap.add_argument("--ram-kib", type=int)
    ap.add_argument("--flash-kib", type=int)
    ap.add_argument("--warmups", type=int, default=10)
    ap.add_argument("--iterations", type=int, default=100)
    ap.add_argument("--timeout", type=float, default=3600)
    ap.add_argument("--boundary", action="store_true", help="bisect RAM (KiB) for this role")
    ap.add_argument("--lo-kib", type=int, default=1)
    ap.add_argument("--raw-root", type=Path, default=run_storage.RAW)
    ap.add_argument("--output", type=Path, help="processed CSV for a single run")
    a = ap.parse_args(argv)
    p = PROFILES[a.profile]
    if a.boundary:
        res = boundary(a.profile, a.role, a.lo_kib, a.ram_kib or p["ram_kib"], a.warmups, a.iterations,
                       a.timeout, a.raw_root)
        print(json.dumps({k: v for k, v in res.items() if k != "probes"}))
        return 0 if res["min_ok_kib"] else 1
    res = one(a.profile, a.role, a.ram_kib or p["ram_kib"], a.flash_kib, a.warmups, a.iterations, a.timeout,
              a.raw_root, a.output)
    return 0 if res["outcome"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
