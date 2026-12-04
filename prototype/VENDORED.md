# Vendored third-party code

| Library | Upstream | Commit | Files | License |
|---|---|---|---|---|
| PQClean | https://github.com/PQClean/PQClean | `0586a824fc0d49df0b6b6e9179d8d15d06d0974f` | `lib/pqclean/ml-kem-{512,768,1024}` and `lib/pqclean/ml-dsa-{44,65,87}` (the `clean` implementations, with `META.yml`), `lib/pqclean/common/{fips202.c,fips202.h,compat.h,crypto_declassify.h,randombytes.h}` | Public domain / CC0 (see each `LICENSE`) |
| Monocypher | https://github.com/LoupVaillant/Monocypher | `cb85237e5c149221c2c527ac22d4b6ca523b80d6` | `lib/monocypher/monocypher.{c,h}`, `lib/monocypher/monocypher-ed25519.{c,h}` | BSD-2-Clause or CC0 (`LICENCE.md`) |

## Local changes

The vendored files are unmodified except for one line:

- `lib/pqclean/common/fips202.c` includes `bench_alloc.h` (added, not upstream), which maps
  `malloc`/`free` to the benchmark's heap tracker so peak heap per operation can be reported.

`common/randombytes.c` is not vendored: `lib/benchcore/src/randombytes.c` provides
`PQCLEAN_randombytes` from the platform HAL.

## Updating

Copy the same files from a newer PQClean / Monocypher checkout, re-apply the
`bench_alloc.h` include in `fips202.c`, update the commits above, then run `make test`
(the size checks in `tests/test_main.c` catch parameter changes) and rebuild the firmware.
