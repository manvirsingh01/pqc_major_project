#!/bin/sh
# fwsign round trip: sign, verify, and reject a tampered image, for every
# signature algorithm. Usage: fwsign_roundtrip.sh <fwsign-binary> <workdir>
set -e
FW="$1"
DIR="$2"
rm -rf "$DIR"
mkdir -p "$DIR"
head -c 70000 /dev/urandom > "$DIR/image.bin"
for alg in Ed25519 ML-DSA-44 ML-DSA-65 ML-DSA-87; do
    "$FW" keygen "$alg" "$DIR/$alg" > /dev/null
    "$FW" sign "$alg" "$DIR/$alg.sk" "$DIR/image.bin" "$DIR/$alg.manifest" > /dev/null
    "$FW" verify "$DIR/$alg.pk" "$DIR/image.bin" "$DIR/$alg.manifest" > /dev/null
    cp "$DIR/image.bin" "$DIR/tampered.bin"
    printf 'X' | dd of="$DIR/tampered.bin" bs=1 seek=1234 conv=notrunc 2>/dev/null
    if "$FW" verify "$DIR/$alg.pk" "$DIR/tampered.bin" "$DIR/$alg.manifest" > /dev/null; then
        echo "fwsign: $alg accepted a tampered image" >&2
        exit 1
    fi
done
echo "fwsign round trip: ok"
