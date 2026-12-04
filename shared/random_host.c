/*
 * Host entropy for randombytes(): /dev/urandom. Fails (non-zero) rather than
 * falling back to anything weaker.
 */
#define _POSIX_C_SOURCE 200809L /* O_CLOEXEC under -std=c11 on glibc */
#include <fcntl.h>
#include <stddef.h>
#include <stdint.h>
#include <unistd.h>
#include <errno.h>

#include "crypto_adapter.h"

int randombytes(uint8_t *out, size_t n) {
    int fd = open("/dev/urandom", O_RDONLY | O_CLOEXEC);
    if (fd < 0) {
        return -1;
    }
    while (n > 0) {
        ssize_t r = read(fd, out, n);
        if (r < 0 && errno == EINTR) {
            continue;
        }
        if (r <= 0) {
            close(fd);
            return -1;
        }
        out += r;
        n -= (size_t)r;
    }
    close(fd);
    return 0;
}
