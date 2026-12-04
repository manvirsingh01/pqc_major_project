# Host build: the benchmark, unit tests and the firmware-signing tool.
# Device firmware is built with PlatformIO (see platformio.ini).
#
#   make            build build/host/{pqcbench,tests,fwsign}
#   make test       run C unit tests, the fwsign round trip and Python tool tests
#   make bench      run the full host benchmark into results/raw/host-<time>.jsonl
#   make report     analyse everything in results/ into results/report.md
#   make clean

CC      ?= cc
OPT     ?= -O2
CFLAGS  ?= $(OPT) -g -std=c11 -Wall -Wextra -Wno-unused-parameter
CFLAGS  += -DBENCH_OPT='"$(OPT)"'
LDLIBS  += -lm -lpthread
PYTHON  ?= python3

BUILD   := build/host
OBJDIR  := $(BUILD)/obj

PQ_ALGS := ml-kem-512 ml-kem-768 ml-kem-1024 ml-dsa-44 ml-dsa-65 ml-dsa-87

PQ_SRC   := lib/pqclean/common/fips202.c $(foreach a,$(PQ_ALGS),$(wildcard lib/pqclean/$(a)/*.c))
MONO_SRC := lib/monocypher/monocypher.c lib/monocypher/monocypher-ed25519.c
CORE_SRC := $(wildcard lib/benchcore/src/*.c) host/hal_host.c

INCLUDES := -Ilib/benchcore/include -Ilib/pqclean -Ilib/pqclean/common -Ilib/monocypher

LIB_OBJ  := $(patsubst %.c,$(OBJDIR)/%.o,$(PQ_SRC) $(MONO_SRC) $(CORE_SRC))

.PHONY: all host test bench report clean
all host: $(BUILD)/pqcbench $(BUILD)/tests $(BUILD)/fwsign

# PQClean is compiled exactly as vendored, with its own warning set relaxed.
$(OBJDIR)/lib/pqclean/%.o: lib/pqclean/%.c
	@mkdir -p $(dir $@)
	$(CC) $(OPT) -g -std=c99 -Ilib/pqclean/common -c $< -o $@

$(OBJDIR)/%.o: %.c
	@mkdir -p $(dir $@)
	$(CC) $(CFLAGS) $(INCLUDES) -c $< -o $@

$(BUILD)/pqcbench: $(LIB_OBJ) $(OBJDIR)/host/main_host.o
	$(CC) $(CFLAGS) $^ -o $@ $(LDLIBS)

$(BUILD)/tests: $(LIB_OBJ) $(OBJDIR)/tests/test_main.o
	$(CC) $(CFLAGS) $^ -o $@ $(LDLIBS)

$(BUILD)/fwsign: $(LIB_OBJ) $(OBJDIR)/tools/fwsign/fwsign.c.o
	$(CC) $(CFLAGS) $^ -o $@ $(LDLIBS)

$(OBJDIR)/tools/fwsign/fwsign.c.o: tools/fwsign/fwsign.c
	@mkdir -p $(dir $@)
	$(CC) $(CFLAGS) $(INCLUDES) -c $< -o $@

test: $(BUILD)/tests $(BUILD)/fwsign
	$(BUILD)/tests
	sh tests/fwsign_roundtrip.sh $(BUILD)/fwsign $(BUILD)/fwsign-test
	$(PYTHON) -m unittest discover -s tools/tests -t tools

bench: $(BUILD)/pqcbench
	$(BUILD)/pqcbench | $(PYTHON) tools/collect.py --stdin --board host

report:
	$(PYTHON) tools/analyze.py

clean:
	rm -rf build/host
