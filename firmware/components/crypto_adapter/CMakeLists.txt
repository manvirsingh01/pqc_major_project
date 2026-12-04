# Wires the repository's shared adapter and pinned third_party code into ESP-IDF.
get_filename_component(REPO "${CMAKE_CURRENT_LIST_DIR}/../../.." ABSOLUTE)
set(TP "${REPO}/third_party")

idf_component_register(
    SRCS "${TP}/mlkem-native/mlkem/mlkem_native.c"
         "${TP}/mldsa-native/mldsa/mldsa_native.c"
         "${TP}/micro-ecc/uECC.c"
         "${REPO}/shared/crypto_adapter.c"
         "${REPO}/shared/firmware_verify.c"
         "${REPO}/shared/bench.c"
         "random_esp.c"
         "sha256_esp.c"
    INCLUDE_DIRS "${REPO}/shared" "."
    PRIV_INCLUDE_DIRS "${TP}/mlkem-native/mlkem" "${TP}/mldsa-native/mldsa" "${TP}/micro-ecc"
    PRIV_REQUIRES mbedtls bootloader_support esp_hw_support)

target_compile_definitions(${COMPONENT_LIB} PRIVATE
    MLK_CONFIG_PARAMETER_SET=512 MLK_CONFIG_NAMESPACE_PREFIX=mlkem MLK_CONFIG_INTERNAL_API_QUALIFIER=static
    MLD_CONFIG_PARAMETER_SET=44 MLD_CONFIG_NAMESPACE_PREFIX=mldsa MLD_CONFIG_INTERNAL_API_QUALIFIER=static)
# Vendored code is compiled as-is; don't let IDF's -Werror=all reject upstream warnings.
target_compile_options(${COMPONENT_LIB} PRIVATE -Wno-error)
