"""Physical campaign (Phase 8): plan -> freeze -> run with operator power cycles -> evaluate.

  python3 scripts/hw_campaign.py plan                      # pins ELF hashes -> experiments/hardware/campaign-draft.json
  python3 scripts/campaign_method.py freeze experiments/hardware/campaign-draft.json \\
                                            experiments/hardware/campaign-frozen.json
  python3 scripts/hw_campaign.py run --esp32-port /dev/cu.usbserial-X --uno-port /dev/cu.usbmodem-Y
  python3 scripts/evaluate_campaign.py --plan experiments/hardware/campaign-frozen.json

`run` flashes each pinned image once, then for every boot asks the operator to UNPLUG the
board, wait, and plug it back in; it waits for the serial port to disappear and come back
(so a skipped replug is detected, not assumed), then captures that boot with
--no-flash --power-cycled. Each Uno classical boot takes ~28 min; the ESP32 self-test ~2 min.
Boots already captured after the freeze with the pinned ELF are counted, so an
interrupted campaign resumes. Nothing here is a minimum until evaluate_campaign says PASS
on three power-cycled boots.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import campaign_method  # noqa: E402
import run_simavr  # noqa: E402
import run_storage  # noqa: E402

ROOT = run_storage.ROOT
EXP = ROOT / "experiments" / "hardware"
ROLE_OPS = {
    "kem": ["ML-KEM-512/keygen", "ML-KEM-512/encaps", "ML-KEM-512/decaps"],
    "sign": ["ML-DSA-44/keygen", "ML-DSA-44/sign", "ML-DSA-44/verify"],
    "verify": ["ML-DSA-44+SHA-256/fw_verify_valid", "ML-DSA-44+SHA-256/fw_verify_tampered"],
    "classical": ["ECDH-P256/keygen", "ECDH-P256/shared", "ECDSA-P256/sign", "ECDSA-P256/verify"],
}
ESP_ELF = {"selftest": ROOT / "build" / "firmware" / "pqc_iot_selftest.elf",
           "net": ROOT / "build" / "firmware-wifi" / "pqc_iot_selftest.elf"}


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def plan(out: Path) -> dict:
    b = json.loads((EXP / "budgets.json").read_text())
    reps = b["repetitions"]
    configs = []
    for prof, elf in ESP_ELF.items():
        if not elf.exists():
            print(f"skip esp32/{prof}: {elf.relative_to(ROOT)} not built", file=sys.stderr)
            continue
        for role in ROLE_OPS:
            configs.append({
                "id": f"esp32/{prof}/{role}", "runner": f"esp32-{prof}", "board": "esp32", "run_profile": prof,
                "role": role, "kind": "nominal", "linked": True, "elf_sha256": sha(elf),
                "ram_kib": b["boards"]["esp32"]["sram_kib"],
                "memory_budget": {"stack_bytes": 65536, "note": b["boards"]["esp32"]["note"]}})
    elf, _ = run_simavr.build(reps["warmups"], reps["iterations"], simulator=False)
    configs.append({
        "id": "unor3/classical", "runner": "uno", "board": "unor3", "run_profile": "classical", "role": "classical",
        "kind": "nominal", "linked": True, "elf_sha256": sha(elf), "ram_kib": b["boards"]["unor3"]["sram_kib"],
        "memory_budget": {"ram_bytes": 2048, "flash_bytes": run_simavr.FLASH_USABLE}})
    for role in ("kem", "verify", "sign"):
        configs.append({
            "id": f"unor3/{role}", "runner": None, "board": "unor3", "role": role, "kind": "nominal",
            "ram_kib": b["boards"]["unor3"]["sram_kib"], "fixed_classification": "UNSUPPORTED",
            "evidence": "experiments/boundaries/unor3-pqc.json", "memory_budget": {"ram_bytes": 2048}})
    draft = {
        "name": b["name"], "environment": "hardware",
        "description": "Physical campaign: real ESP32-D0WD-V3 and Arduino Uno R3. A boot counts only after an "
                       "operator power cycle (USB unplug/replug) confirmed by scripts/hw_campaign.py.",
        "repetitions": reps, "reliability": b["reliability"], "deadline_budgets_ms": b["deadline_budgets_ms"],
        "budget_basis": b["_basis"], "role_ops": ROLE_OPS, "configurations": configs,
    }
    out.write_text(json.dumps(draft, indent=2) + "\n")
    print(f"wrote {out}: {len(configs)} configurations, digest {campaign_method.digest(draft)}")
    return draft


def wait_replug(port: str, label: str) -> None:
    input(f"\n>>> Power-cycle the {label}: UNPLUG its USB cable now, then press Enter. ")
    t = time.monotonic()
    while os.path.exists(port):
        if time.monotonic() - t > 60:
            raise SystemExit(f"{port} never disappeared: the board was not unplugged")
        time.sleep(0.2)
    print("    port gone. Wait ~5 s, then plug it back in...", flush=True)
    time.sleep(5)
    while not os.path.exists(port):
        time.sleep(0.2)
    time.sleep(1.5)  # let the USB-serial bridge enumerate
    print("    port back: capturing this boot", flush=True)


def done_boots(c: dict, frozen_utc: str) -> int:
    n = 0
    for m in ROOT.glob("results/raw/hw_*/manifest.json"):
        d = json.loads(m.read_text())
        if (d.get("board") == c["board"] and d.get("profile") == c["run_profile"] and d.get("power_cycle")
                and d.get("created_utc", "") > frozen_utc and d.get("status") in ("complete", "complete_with_failures")
                and (d.get("firmware") or {}).get("elf_sha256") == c["elf_sha256"]):
            n += 1
    return n


def run(frozen: Path, esp_port: str | None, uno_port: str | None) -> int:
    pf = campaign_method.load_verified(frozen)
    pl = pf["plan"]
    need = pl["repetitions"]["boots_required"]
    runners = {}
    for c in pl["configurations"]:
        if c.get("runner"):
            runners.setdefault(c["runner"], c)  # one capture serves every role of that image
    rc = 0
    for name, c in runners.items():
        have = done_boots(c, pf["frozen_utc"])
        print(f"\n== {name}: {have}/{need} power-cycled boots captured", flush=True)
        if have >= need:
            continue
        if name == "uno":
            if not uno_port:
                print("   no --uno-port: skipped"); continue
            import run_hw_uno as R
            port, label = uno_port, "Arduino Uno"
            elf, _ = run_simavr.build(pl["repetitions"]["warmups"], pl["repetitions"]["iterations"], simulator=False)
            if sha(elf) != c["elf_sha256"]:
                raise SystemExit("Uno build no longer matches the frozen ELF: re-plan and freeze a new plan")
            R.flash(elf, port)
            args = ["--port", port]
        else:
            if not esp_port:
                print("   no --esp32-port: skipped"); continue
            prof = c["run_profile"]
            if sha(ESP_ELF[prof]) != c["elf_sha256"]:
                raise SystemExit(f"esp32/{prof} build no longer matches the frozen ELF")
            import run_qemu
            env = run_qemu.idf_env()
            if prof == "net":
                import run_hw_esp32_net as R
                R.flash(env, esp_port)
                args = ["--port", esp_port, "--no-build"]
            else:
                import run_hw_esp32 as R
                R.flash(env, esp_port)
                args = ["--port", esp_port]
            port, label = esp_port, "ESP32"
        for k in range(have, need):
            print(f"-- {name} boot {k + 1}/{need}")
            wait_replug(port, label)
            rc |= R.main(args + ["--no-flash", "--power-cycled"])
    print("\nnext: python3 scripts/evaluate_campaign.py --plan", frozen)
    return rc


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan")
    p.add_argument("--out", type=Path, default=EXP / "campaign-draft.json")
    r = sub.add_parser("run")
    r.add_argument("--plan", type=Path, default=EXP / "campaign-frozen.json")
    r.add_argument("--esp32-port")
    r.add_argument("--uno-port")
    a = ap.parse_args(argv)
    if a.cmd == "plan":
        plan(a.out)
        return 0
    return run(a.plan, a.esp32_port, a.uno_port)


if __name__ == "__main__":
    sys.exit(main())
