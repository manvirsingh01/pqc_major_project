# ESP32 hardware guide (the "full track" board)

Assumes an ESP32-WROOM-class DevKit with onboard USB-UART and regulator
(Xtensa LX6, dual-core, 520 KB SRAM). Confirm the exact module marking —
ESP32-C3/S3 use different firmware targets than classic ESP32.

## Wiring

```
Computer USB port ── USB data cable ── ESP32 DevKit
                                        └─ Onboard USB/UART + regulator
     │  flash + serial                           │
     │                                            └─ Wi-Fi 2.4 GHz
     └─ Python gateway :8765 ── local router/AP ──────┘
         ML-DSA private key          Encrypted TCP
```

No external sensor needed at first — firmware generates synthetic telemetry.
Leave GPIO headers free until a power-marker measurement is wired up
(see BENCHMARK_METHODOLOGY energy section).

## One-time setup

```sh
# find the port
python -m serial.tools.list_ports -v     # look for usbserial / usbmodem / SLAB_USBtoUART / wchusbserial

# ESP-IDF v5.5.1, pinned
export IDF_TOOLS_PATH="$PWD/.toolchains/espressif"
. .toolchains/esp-idf/export.sh
idf.py --version

# host build + pinned crypto fetch
python scripts/fetch_dependencies.py --check
make

# generate the gateway keypair once, keep the secret on this computer
python -m host.signer keygen .secrets/gateway
python scripts/provision_gateway.py .secrets/gateway/public.key
```

On Linux, if the serial device needs permission:
```sh
ls -l "$PORT"                              # check owning group
sudo usermod -aG dialout "$USER"           # then log out and back in
```

## Offline (no Wi-Fi) profile — run this first

```sh
hardware-lab/esp32 ports
hardware-lab/esp32 build
PORT=/dev/ttyUSB0         # or /dev/cu.usbserial-...
hardware-lab/esp32 flash "$PORT"
hardware-lab/esp32 capture "$PORT"      # reset the board to capture a full boot; Ctrl-C to stop
hardware-lab/esp32 summary
```

Confirms: KEM keygen/encapsulation/decapsulation, valid/modified ML-DSA
signature checks, valid/modified firmware-image checks — all tagged
`hardware`, not `simulation`.

## Classical baseline on the same board

```sh
hardware-lab/esp32 install-classical "$PORT"   # mbedTLS P-256 ECDSA keygen/sign/verify
hardware-lab/esp32 bench-classical "$PORT"
hardware-lab/esp32 install-pqc "$PORT"         # restore the PQC application afterward
```

Classical image covers signatures only (no key-exchange timing) — note that
explicitly in any comparison table rather than implying full parity.

## Full profile: Wi-Fi + gateway session

1. Put the computer and board on the same trusted 2.4 GHz LAN. Get the
   computer's LAN IP.
2. Start the gateway in its own terminal and keep it running:
   ```sh
   hardware-lab/esp32 gateway 192.168.1.20
   ```
3. Configure and flash the full profile:
   ```sh
   hardware-lab/esp32 configure full     # enter SSID, password, gateway LAN IP; keep simulation disabled
   hardware-lab/esp32 install-full "$PORT"
   hardware-lab/esp32 check-full "$PORT"
   ```
   `check-full` waits for all measured operations across every repetition,
   both firmware-verification decisions, and a successful gateway session,
   then saves serial/JSONL/CSV evidence.

Diagnose a failed gateway session by checking, in order: the board's serial
log, the gateway terminal, LAN reachability on TCP 8765 (guest networks with
client isolation will block this), and whether the flashed public key
matches the gateway's actual keypair.

## QEMU and Wokwi (simulated ESP32, for cross-checking the real board)

```sh
idf.py -C firmware build
python scripts/run_qemu.py --qemu build/qemu/qemu/bin/qemu-system-xtensa
```
Open `firmware/` in VS Code with the Wokwi extension for an interactive
run; `wokwi.toml` points at the built ELF/flash-args. **Simulator timing is
never hardware timing** — use it for functional/logic checks and as a cheap
cross-check, label every result from it `simulation`, and never substitute
it for a physical capture in a campaign.

## Physical campaign capture (for the minimum-configuration sweep)

- Minimum **three independent power cycles** per configuration (see
  BENCHMARK_METHODOLOGY — opening the serial port is not a power cycle).
- Record board model, power source, build SHA-256 from the serial log,
  Wi-Fi profile, sample counts, latency, sensor-deadline misses, stack/heap
  observations alongside the CSV.
- Energy requires an external voltage/current trace with GPIO markers — the
  firmware's own logs give timing and memory only, never energy.

```sh
python scripts/collect_serial.py "$PORT" results/raw --profile network
python scripts/merge_board_results.py
```
