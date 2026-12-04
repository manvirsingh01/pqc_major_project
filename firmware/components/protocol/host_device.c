/*
 * Host build of the C device peer, for scripts/check_c_interop.py only (never
 * part of the firmware image). Runs the C protocol over a POSIX TCP socket
 * against the Python gateway (host/gateway.py).
 *
 *   c_device HOST PORT GATEWAY_PK_FILE RECORDS [hello-only]
 *
 * Prints one JSON line: {"rc":..,"error":"..","acks":[[seq,status],...],"session_id":".."}
 * Exit status 0 only if the handshake completed and every record was ACKed.
 */
#include <arpa/inet.h>
#include <netinet/in.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <unistd.h>

#include "pqc_protocol.h"

static int s_send(void *ctx, const uint8_t *b, size_t n) {
    int fd = *(int *)ctx;
    while (n) {
        ssize_t k = send(fd, b, n, 0);
        if (k <= 0) return -1;
        b += k;
        n -= (size_t)k;
    }
    return 0;
}

static int s_recv(void *ctx, uint8_t *b, size_t n) {
    int fd = *(int *)ctx;
    while (n) {
        ssize_t k = recv(fd, b, n, 0);
        if (k <= 0) return -1;
        b += k;
        n -= (size_t)k;
    }
    return 0;
}

static pqc_device_hs_t hs;

int main(int argc, char **argv) {
    if (argc < 5) {
        fprintf(stderr, "usage: %s HOST PORT GATEWAY_PK_FILE RECORDS [hello-only]\n", argv[0]);
        return 2;
    }
    uint8_t pk[PQC_SIG_PUBLICKEYBYTES];
    FILE *f = fopen(argv[3], "rb");
    if (!f || fread(pk, 1, sizeof pk, f) != sizeof pk) {
        fprintf(stderr, "cannot read %zu-byte public key from %s\n", sizeof pk, argv[3]);
        return 2;
    }
    fclose(f);
    int records = atoi(argv[4]);
    int hello_only = argc > 5 && strcmp(argv[5], "hello-only") == 0;

    int fd = socket(AF_INET, SOCK_STREAM, 0);
    struct sockaddr_in a = {0};
    a.sin_family = AF_INET;
    a.sin_port = htons((uint16_t)atoi(argv[2]));
    inet_pton(AF_INET, argv[1], &a.sin_addr);
    if (fd < 0 || connect(fd, (struct sockaddr *)&a, sizeof a) != 0) {
        printf("{\"rc\":%d,\"error\":\"connect failed\"}\n", PQC_PROTO_ERR_IO);
        return 1;
    }
    pqc_io_t io = {s_send, s_recv, &fd};

    if (hello_only) { /* deliberate interruption: send the hello, then close */
        int rc = pqc_device_hello(&hs, pk);
        if (rc == PQC_OK) rc = s_send(&fd, PQC_DEVICE_HELLO_FRAME(&hs), PQC_PROTO_HELLO_FRAME) ? PQC_PROTO_ERR_IO : 0;
        pqc_proto_wipe(&hs, sizeof hs);
        close(fd);
        printf("{\"rc\":%d,\"error\":\"%s\",\"hello_only\":true}\n", rc, pqc_proto_strerror(rc));
        return rc == PQC_OK ? 0 : 1;
    }

    pqc_channel_t ch;
    int rc = pqc_device_connect(&io, pk, &hs, &ch);
    if (rc != PQC_OK) {
        close(fd);
        printf("{\"rc\":%d,\"error\":\"%s\"}\n", rc, pqc_proto_strerror(rc));
        return 1;
    }
    char sid[33];
    for (int i = 0; i < 16; i++) snprintf(sid + 2 * i, 3, "%02x", ch.session_id[i]);
    printf("{\"rc\":0,\"session_id\":\"%s\",\"acks\":[", sid);
    uint8_t pt[128], frame[256], ackpt[64];
    int ok = 1;
    for (int i = 0; i < records; i++) {
        int n = snprintf((char *)pt + 1, sizeof pt - 1, "{\"sensor\":\"c-device\",\"i\":%d}", i);
        pt[0] = PQC_REC_TELEMETRY;
        size_t flen, alen;
        rc = pqc_channel_seal(&ch, pt, (size_t)n + 1, frame, sizeof frame, &flen);
        if (rc == PQC_OK) rc = s_send(&fd, frame, flen) ? PQC_PROTO_ERR_IO : PQC_OK;
        if (rc == PQC_OK) rc = pqc_proto_read_frame(&io, frame, sizeof frame, &flen);
        if (rc == PQC_OK) rc = pqc_channel_open(&ch, frame, flen, ackpt, sizeof ackpt, &alen);
        if (rc != PQC_OK || alen != 10 || ackpt[0] != PQC_REC_ACK) {
            ok = 0;
            break;
        }
        unsigned long long seq = 0;
        for (int b = 0; b < 8; b++) seq = (seq << 8) | ackpt[1 + b];
        printf("%s[%llu,%u]", i ? "," : "", seq, ackpt[9]);
        if (ackpt[9] != PQC_ACK_ACCEPTED) ok = 0;
    }
    pqc_channel_close(&ch);
    close(fd);
    printf("],\"final_rc\":%d,\"error\":\"%s\"}\n", rc, pqc_proto_strerror(rc));
    return ok ? 0 : 1;
}
