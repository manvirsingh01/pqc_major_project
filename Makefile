# Thin wrapper around the host build, tests, demo and benchmark.
# Firmware (ESP-IDF) and board CLIs live in firmware/ and hardware-lab/.
#
#   make             build/libpqc.so (+ build/libpqc_test.so for known-answer tests)
#   make test        dependency check, upstream KAT vectors, unit tests
#   make demo        two host peers: handshake, protected record, signed/tampered firmware
#   make benchmark   host pilot -> results/raw/host_<...>/ and results/processed/host-pilot.csv
#   make qemu        Phase 3: build ESP32 self-test, boot in Espressif QEMU (environment=simulation)
#   make interop     C protocol (firmware/components/protocol) vs the Python reference, on the host
#   make qemu-net    networked ESP32 image (Stages A-E) vs an in-process gateway (simulation)
#   make simavr      Uno classical P-256 baseline under simavr (simulation) + PQC deficit entry
#   make renode      shared adapter on the fabricated Cortex-M4 profile under Renode (simulation)
#   make sweep       Renode reference runs + per-role RAM boundaries (pilot for the campaign)
#   make campaign    plan -> freeze -> run -> evaluate the simulation campaign (see docs below)
#   make energy      labelled energy ESTIMATES for simulated runs (needs cited datasheet currents)
#   make clean

CC      ?= cc
PYTHON  ?= $(if $(wildcard .venv/bin/python),.venv/bin/python,python3)
BUILD   := build
OPT     ?= -O3

TP      := third_party
DEFS    := -DMLK_CONFIG_PARAMETER_SET=512 -DMLK_CONFIG_NAMESPACE_PREFIX=mlkem \
           -DMLK_CONFIG_INTERNAL_API_QUALIFIER=static \
           -DMLD_CONFIG_PARAMETER_SET=44 -DMLD_CONFIG_NAMESPACE_PREFIX=mldsa \
           -DMLD_CONFIG_INTERNAL_API_QUALIFIER=static
INCS    := -Ishared -I$(TP)/mlkem-native/mlkem -I$(TP)/mldsa-native/mldsa -I$(TP)/micro-ecc
CFLAGS  ?= $(OPT) -std=c11 -fPIC -Wall -Wextra
LDFLAGS ?=

LIB_SRC := $(TP)/mlkem-native/mlkem/mlkem_native.c \
           $(TP)/mldsa-native/mldsa/mldsa_native.c \
           $(TP)/micro-ecc/uECC.c \
           shared/crypto_adapter.c \
           shared/firmware_verify.c \
           shared/sha256_portable.c \
           shared/random_host.c

.PHONY: bench-sim bench-sim-smoke
.PHONY: hw-uno hw-esp32-net hw-campaign-plan hw-campaign-freeze hw-campaign-run hw-evaluate
.PHONY: all test demo benchmark qemu qemu-net interop simavr renode sweep campaign-plan campaign-freeze \
        campaign-run evaluate campaign energy clean report hw-esp32 dashboard
all: $(BUILD)/libpqc.so $(BUILD)/libpqc_test.so $(BUILD)/pqc_bench

# Production library: no deterministic entry points.
$(BUILD)/libpqc.so: $(LIB_SRC) $(wildcard shared/*.h) Makefile
	@mkdir -p $(BUILD)
	$(CC) $(CFLAGS) $(DEFS) $(INCS) -shared -o $@ $(LIB_SRC) $(LDFLAGS)

# Test library: adds the *_derand / *_internal KAT entry points. Used only by tests/.
$(BUILD)/libpqc_test.so: $(LIB_SRC) $(wildcard shared/*.h) Makefile shared/bench.c
	@mkdir -p $(BUILD)
	$(CC) $(CFLAGS) $(DEFS) $(INCS) -DPQC_ADAPTER_TEST_API -shared -o $@ $(LIB_SRC) shared/bench.c $(LDFLAGS)

# Native benchmark (Stage A) for the host pilot; same harness the firmware uses.
$(BUILD)/pqc_bench: $(LIB_SRC) $(wildcard shared/*.h) Makefile shared/bench.c shared/bench.h shared/bench_host.c
	@mkdir -p $(BUILD)
	$(CC) $(filter-out -fPIC,$(CFLAGS)) $(DEFS) $(INCS) -o $@ $(LIB_SRC) shared/bench.c shared/bench_host.c $(LDFLAGS)

# ---- C protocol on the host (needs ESP-IDF's mbedTLS source tree in .toolchains/) ----
PROTO    := firmware/components/protocol
MBEDTLS  ?= .toolchains/esp-idf/components/mbedtls/mbedtls
MBED_SRC := $(addprefix $(MBEDTLS)/library/,aes.c aesni.c aesce.c gcm.c cipher.c cipher_wrap.c \
            block_cipher.c constant_time.c platform.c platform_util.c)
PROTO_SRC := $(PROTO)/protocol.c $(PROTO)/aead_mbedtls.c
PROTO_INC := -I$(PROTO) -I$(MBEDTLS)/include -I$(MBEDTLS)/library -DMBEDTLS_CONFIG_FILE=\"host_mbedtls_config.h\"

$(BUILD)/libpqc_proto.so: $(LIB_SRC) $(PROTO_SRC) $(MBED_SRC) $(wildcard shared/*.h) $(PROTO)/pqc_protocol.h Makefile
	@mkdir -p $(BUILD)
	$(CC) $(CFLAGS) -w $(DEFS) $(INCS) $(PROTO_INC) -shared -o $@ $(LIB_SRC) $(PROTO_SRC) $(MBED_SRC) $(LDFLAGS)

$(BUILD)/c_device: $(LIB_SRC) $(PROTO_SRC) $(MBED_SRC) $(PROTO)/host_device.c $(wildcard shared/*.h) $(PROTO)/pqc_protocol.h Makefile
	@mkdir -p $(BUILD)
	$(CC) $(filter-out -fPIC,$(CFLAGS)) -w $(DEFS) $(INCS) $(PROTO_INC) -o $@ $(LIB_SRC) $(PROTO_SRC) $(MBED_SRC) $(PROTO)/host_device.c $(LDFLAGS)

interop: all $(BUILD)/libpqc_proto.so $(BUILD)/c_device
	$(PYTHON) -m unittest tests.test_c_protocol -v
	$(PYTHON) scripts/check_c_interop.py

test: all
	$(PYTHON) scripts/fetch_dependencies.py --check
	$(PYTHON) -m unittest discover -s tests -t . -v

demo: all
	$(PYTHON) -m host.demo

benchmark: all
	$(PYTHON) scripts/benchmark_host.py

qemu: all
	$(PYTHON) scripts/run_qemu.py

qemu-net: all
	$(PYTHON) scripts/run_qemu.py --profile net

# ---- Phases 5-8, simulated (environment=simulation; none of this is a hardware gate) ----
CAMPAIGN := experiments/simulation

simavr:
	$(PYTHON) scripts/run_simavr.py
	$(PYTHON) scripts/uno_pqc_boundary.py --force

renode:
	$(PYTHON) scripts/run_renode.py --profile cm4-256k --role all

sweep:
	$(PYTHON) scripts/renode_sweep.py
	$(PYTHON) scripts/renode_sweep.py --skip-reference --merge --roles all

campaign-plan:
	$(PYTHON) scripts/sim_campaign.py plan

# Refuses if the frozen plan already exists: a changed plan is a new plan (rename it).
campaign-freeze:
	$(PYTHON) scripts/campaign_method.py freeze $(CAMPAIGN)/campaign-draft.json $(CAMPAIGN)/campaign-frozen.json

campaign-run:
	$(PYTHON) scripts/sim_campaign.py run --plan $(CAMPAIGN)/campaign-frozen.json

evaluate:
	$(PYTHON) scripts/evaluate_campaign.py --plan $(CAMPAIGN)/campaign-frozen.json

campaign: campaign-plan campaign-freeze campaign-run evaluate

energy:
	$(PYTHON) scripts/estimate_energy.py $(wildcard results/raw/sim_*)

clean:
	rm -rf $(BUILD)

# Results report with figures (needs matplotlib for the PNGs): results/processed/report/REPORT.md
report:
	$(PYTHON) scripts/make_report.py
	$(PYTHON) scripts/make_perf_report.py

# REAL ESP32 (environment=hardware): flash the selftest image and capture one boot.
# ESP32_PORT=/dev/cu.usbserial-XXXX, or from a sandbox rfc2217://host.docker.internal:4000?ign_set_control
ESP32_PORT ?=
hw-esp32:
	@test -n "$(ESP32_PORT)" || (echo "set ESP32_PORT" && exit 2)
	$(PYTHON) scripts/run_hw_esp32.py --port '$(ESP32_PORT)'

# REAL Arduino Uno R3 (environment=hardware): flash the P-256 baseline and capture one boot (~28 min).
UNO_PORT ?=
hw-uno:
	@test -n "$(UNO_PORT)" || (echo "set UNO_PORT=/dev/cu.usbmodem..." && exit 2)
	$(PYTHON) scripts/run_hw_uno.py --port '$(UNO_PORT)'
	$(PYTHON) scripts/uno_pqc_boundary.py --force

# REAL ESP32 over Wi-Fi (Phase 4 check-full): needs .secrets/esp32-wifi.env (PQC_WIFI_SSID / PQC_WIFI_PASSWORD).
hw-esp32-net:
	@test -n "$(ESP32_PORT)" || (echo "set ESP32_PORT" && exit 2)
	$(PYTHON) scripts/run_hw_esp32_net.py --port '$(ESP32_PORT)'

# Physical campaign (Phase 8): three operator power cycles per image; evaluation needs PASS on all three.
HW_CAMPAIGN := experiments/hardware
hw-campaign-plan:
	$(PYTHON) scripts/hw_campaign.py plan
hw-campaign-freeze:
	$(PYTHON) scripts/campaign_method.py freeze $(HW_CAMPAIGN)/campaign-draft.json $(HW_CAMPAIGN)/campaign-frozen.json
hw-campaign-run:
	$(PYTHON) scripts/hw_campaign.py run --plan $(HW_CAMPAIGN)/campaign-frozen.json \
		$(if $(ESP32_PORT),--esp32-port '$(ESP32_PORT)') $(if $(UNO_PORT),--uno-port '$(UNO_PORT)')
hw-evaluate:
	$(PYTHON) scripts/evaluate_campaign.py --plan $(HW_CAMPAIGN)/campaign-frozen.json

# Local black/white dashboard: progress, results, figures, run buttons -> http://127.0.0.1:8800
dashboard:
	$(PYTHON) dashboard/server.py

# Complete simulated benchmark (every simulated device, PQC + classical, all raw data):
# benchmarks/simulation/results/<suite>/  (see benchmarks/simulation/README.md). ~15 min.
bench-sim:
	$(PYTHON) scripts/sim_benchmark_suite.py run

bench-sim-smoke:
	$(PYTHON) scripts/sim_benchmark_suite.py run --only renode-cm0p-32k,unor3-simavr --warmups 1 --iterations 2 \
	    --raw-root build/suite-smoke/raw --out build/suite-smoke
