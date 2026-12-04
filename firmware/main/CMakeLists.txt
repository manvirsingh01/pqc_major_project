# The net image is selected with environment variables (not -D cache variables):
# ESP-IDF evaluates component requirements in a separate CMake pass that only sees the environment.
set(reqs crypto_adapter esp_hw_support esp_timer esp_app_format freertos esp_driver_gpio)
if("$ENV{PQC_NET_BUILD}" STREQUAL "1")
    list(APPEND reqs protocol protocol_examples_common esp_netif esp_event nvs_flash lwip)
endif()
idf_component_register(SRCS "main.c" "stage_b.c" "stage_net.c" INCLUDE_DIRS "." PRIV_REQUIRES ${reqs})
if("$ENV{PQC_NET_BUILD}" STREQUAL "1")
    if("$ENV{PQC_GATEWAY_PK_DIR}" STREQUAL "")
        message(FATAL_ERROR "net build needs env PQC_GATEWAY_PK_DIR=<dir containing pqc_gateway_pk.h>")
    endif()
    target_include_directories(${COMPONENT_LIB} PRIVATE "$ENV{PQC_GATEWAY_PK_DIR}")
endif()
