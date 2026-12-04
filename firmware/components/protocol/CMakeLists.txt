# C device side of the wire protocol (byte-compatible with host/protocol.py).
idf_component_register(SRCS "protocol.c" "aead_mbedtls.c"
                       INCLUDE_DIRS "."
                       REQUIRES crypto_adapter
                       PRIV_REQUIRES mbedtls)
