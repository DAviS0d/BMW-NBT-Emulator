/* POSIX transport and cancellation for the shared GLES renderer. */
#include "glh.h"
#include <arpa/inet.h>
#include <errno.h>
#include <netinet/tcp.h>
#include <poll.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/socket.h>
#include <unistd.h>

struct glh_channel {
    int socket_mode, sock, port, wake[2], thread_started;
    pthread_t control_thread;
    glh_flag closing, control_eof, cancel;
    uint64_t rx_bytes, tx_bytes;
    glh_dma *dma;
};

static void *control_main(void *arg)
{
    glh_channel *c = arg;
    struct pollfd fds[] = {{STDIN_FILENO, POLLIN, 0}, {c->wake[0], POLLIN, 0}};
    while (!c->closing) {
        int ready = poll(fds, 2, -1);
        if (ready < 0 && errno == EINTR) continue;
        if (ready < 0 || fds[1].revents) break;
        if (fds[0].revents) {
            char buffer[4096];
            ssize_t n = read(STDIN_FILENO, buffer, sizeof buffer);
            if (n < 0 && errno == EINTR) continue;
            if (n <= 0) {
                c->control_eof = 1;
                c->cancel = 1;
                shutdown(c->sock, SHUT_RDWR);
                break;
            }
        }
    }
    return NULL;
}

int glh_channel_open(glh_channel **out)
{
    glh_channel *c = calloc(1, sizeof *c);
    if (!c) return 1;
    *out = c;
    c->sock = c->wake[0] = c->wake[1] = -1;
    const char *port = getenv("GLHOST_QEMU_PORT");
    if (!port || !*port) return 0;
    char *end;
    long parsed = strtol(port, &end, 10);
    if (*end || parsed < 1 || parsed > 65535) {
        glh_log("GLHOST_SOCKET_ERROR invalid GLHOST_QEMU_PORT");
        return 2;
    }
    c->socket_mode = 1;
    c->port = (int)parsed;
    struct sockaddr_in address = {.sin_family = AF_INET, .sin_port = htons(c->port),
                                  .sin_addr.s_addr = htonl(INADDR_LOOPBACK)};
    for (int attempt = 0; attempt < 400; attempt++) {
        c->sock = socket(AF_INET, SOCK_STREAM | SOCK_CLOEXEC, 0);
        if (c->sock >= 0 && connect(c->sock, (struct sockaddr *)&address, sizeof address) == 0) break;
        if (c->sock >= 0) close(c->sock);
        c->sock = -1;
        struct timespec delay = {0, 25000000};
        nanosleep(&delay, NULL);
    }
    int one = 1;
    if (c->sock < 0 || setsockopt(c->sock, IPPROTO_TCP, TCP_NODELAY, &one, sizeof one)
            || pipe(c->wake)) {
        glh_log("GLHOST_SOCKET_ERROR connect port=%d error=%d", c->port, errno);
        return 2;
    }
    int error = pthread_create(&c->control_thread, NULL, control_main, c);
    if (error) {
        glh_log("GLHOST_SOCKET_ERROR control thread=%d", error);
        return 2;
    }
    c->thread_started = 1;
    glh_log("GLHOST_NATIVE_SOCKET_CONNECTED port=%d", c->port);
    return 0;
}

static long long base_read(glh_channel *c, void *dst, size_t n)
{
    ssize_t got;
    do {
        got = c->socket_mode ? recv(c->sock, dst, n, 0) : read(STDIN_FILENO, dst, n);
    } while (got < 0 && errno == EINTR && !c->cancel);
    if (got > 0) c->rx_bytes += got;
    return got;
}

int glh_channel_read_exact(glh_channel *c, void *dst, size_t n)
{
    uint8_t *p = dst;
    while (n) {
        long long got = c->dma ? glh_dma_read(c->dma, p, n) : base_read(c, p, n);
        if (got <= 0) return 0;
        p += got;
        n -= (size_t)got;
    }
    return 1;
}

int glh_channel_write_base(glh_channel *c, const void *src, size_t n)
{
    const uint8_t *p = src;
    while (n) {
        ssize_t sent = c->socket_mode ? send(c->sock, p, n, MSG_NOSIGNAL) : write(STDOUT_FILENO, p, n);
        if (sent < 0 && errno == EINTR && !c->cancel) continue;
        if (sent <= 0) return -1;
        c->tx_bytes += sent;
        p += sent;
        n -= (size_t)sent;
    }
    return 0;
}

int glh_channel_write(glh_channel *c, const void *src, size_t n)
{
    return c->dma ? (glh_dma_write(c->dma, src, n) == (long long)n ? 0 : -1)
                  : glh_channel_write_base(c, src, n);
}
int glh_channel_is_socket(glh_channel *c) { return c->socket_mode; }
volatile glh_flag *glh_channel_cancel_flag(glh_channel *c) { return &c->cancel; }
void glh_channel_use_dma(glh_channel *c, glh_dma *d) { c->dma = d; }
glh_dma *glh_channel_dma(glh_channel *c) { return c->dma; }

void glh_channel_shutdown(glh_channel *c)
{
    if (!c) return;
    c->closing = c->cancel = 1;
    if (c->sock >= 0) shutdown(c->sock, SHUT_RDWR);
    if (c->thread_started) {
        char stop = 1;
        if (write(c->wake[1], &stop, 1) != 1) glh_log("GLHOST_SOCKET_ERROR waking control thread=%d", errno);
        pthread_join(c->control_thread, NULL);
    }
    if (c->sock >= 0) close(c->sock);
    for (int i = 0; i < 2; i++) if (c->wake[i] >= 0) close(c->wake[i]);
    if (c->socket_mode) {
        glh_log("GLHOST_NATIVE_SOCKET_COUNTS rx=%llu tx=%llu",
                (unsigned long long)c->rx_bytes, (unsigned long long)c->tx_bytes);
        glh_log("GLHOST_NATIVE_SOCKET_STOP control_eof=%d control_joined=%d",
                c->control_eof ? 1 : 0, c->thread_started);
    }
    free(c);
}
