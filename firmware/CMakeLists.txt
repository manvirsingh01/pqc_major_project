# ESP-IDF v5.5.1 project.
#   selftest image : Stage A (primitives) + Stage D (firmware verify) + Stage B (1 Hz sensor task)
#   net image      : the above + Stage C (fresh sessions) + Stage E (sessions with injected interruptions)
#                    built with env PQC_NET_BUILD=1 PQC_GATEWAY_PK_DIR=<dir with pqc_gateway_pk.h>
#                    and SDKCONFIG_DEFAULTS="sdkconfig.defaults;sdkconfig.net"
#   python3 scripts/run_qemu.py [--profile net]   builds and boots either in Espressif QEMU.
cmake_minimum_required(VERSION 3.16)
if("$ENV{PQC_NET_BUILD}" STREQUAL "1")
    list(APPEND EXTRA_COMPONENT_DIRS "$ENV{IDF_PATH}/examples/common_components/protocol_examples_common")
endif()
include($ENV{IDF_PATH}/tools/cmake/project.cmake)
project(pqc_iot_selftest)
