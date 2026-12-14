/* © 2026 davisod & JEtsKi
 * POSIX socket/stdio transport. The inherited stdin pipe owns session lifetime. */
#include "glh.h"
#include <sys/socket.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <poll.h>
#include <pthread.h>
#include <unistd.h>
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

struct glh_channel {
    int socket_mode, sock, have_thread;
    pthread_t control;
    volatile LONG cancel, closing, control_eof;
    uint64_t rx_bytes, tx_bytes;
    glh_dma *dma;
};
static void *control_main(void *arg) {
    glh_channel *c = arg; char data[4096];
    while (!__atomic_load_n(&c->closing, __ATOMIC_ACQUIRE)) {
        struct pollfd p = {STDIN_FILENO, POLLIN, 0};
        int r = poll(&p, 1, 50);
        if (r < 0 && errno == EINTR) continue;
        if (r < 0 || (r > 0 && (p.revents & (POLLIN|POLLHUP|POLLERR|POLLNVAL)) &&
                               read(STDIN_FILENO,data,sizeof data) <= 0)) {
            __atomic_store_n(&c->control_eof, 1, __ATOMIC_RELEASE);
            __atomic_store_n(&c->cancel, 1, __ATOMIC_RELEASE);
            shutdown(c->sock, SHUT_RDWR); break;
        }
    }
    return NULL;
}
int glh_channel_open(glh_channel **out) {
    glh_channel *c = calloc(1, sizeof *c); if (!c) return 1;
    c->sock = -1; *out = c;
    const char *env = getenv("GLHOST_QEMU_PORT");
    if (!env || !*env) return 0;
    char *end; long port = strtol(env, &end, 10);
    if (*end || port < 1 || port > 65535 || env[0]<'0' || env[0]>'9') {
        glh_log("GLHOST_SOCKET_ERROR invalid GLHOST_QEMU_PORT"); return 2;
    }
    c->socket_mode = 1;
    struct sockaddr_in address = {.sin_family=AF_INET, .sin_port=htons((uint16_t)port),
                                  .sin_addr={htonl(INADDR_LOOPBACK)}};
    for (int tries = 0; tries < 400; ++tries) {
        c->sock = socket(AF_INET, SOCK_STREAM, 0);
        if (c->sock < 0) return 2;
        if (connect(c->sock, (struct sockaddr *)&address, sizeof address) == 0) break;
        close(c->sock); c->sock = -1;
        struct timespec delay={0,25000000}; nanosleep(&delay,NULL);
    }
    if (c->sock < 0) { glh_log("GLHOST_SOCKET_ERROR connect failed"); return 2; }
    int one = 1; setsockopt(c->sock, IPPROTO_TCP, TCP_NODELAY, &one, sizeof one);
    if (pthread_create(&c->control, NULL, control_main, c)) return 2;
    c->have_thread = 1; glh_log("GLHOST_NATIVE_SOCKET_CONNECTED port=%ld", port); return 0;
}
int glh_channel_read_exact(glh_channel *c, void *dst, size_t n) {
    uint8_t *p=dst;
    while (n) {
        long long r = c->dma ? glh_dma_read(c->dma,p,n) :
            c->socket_mode ? recv(c->sock,p,n,0) : read(STDIN_FILENO,p,n);
        if (r < 0 && !c->dma && errno == EINTR && !__atomic_load_n(&c->cancel,__ATOMIC_ACQUIRE)) continue;
        if (r <= 0) return 0;
        if (!c->dma) c->rx_bytes += r;
        p += r; n -= r;
    }
    return 1;
}
int glh_channel_write_base(glh_channel *c, const void *src, size_t n) {
    const uint8_t *p=src;
    while (n) {
        ssize_t r = c->socket_mode ? send(c->sock,p,n,MSG_NOSIGNAL) : write(STDOUT_FILENO,p,n);
        if (r < 0 && errno == EINTR && !__atomic_load_n(&c->cancel,__ATOMIC_ACQUIRE)) continue;
        if (r <= 0) return -1;
        c->tx_bytes += r; p += r; n -= r;
    }
    return 0;
}
int glh_channel_write(glh_channel *c, const void *src, size_t n) {
    return c->dma ? (glh_dma_write(c->dma,src,n)==(long long)n ? 0 : -1) :
                    glh_channel_write_base(c,src,n);
}
int glh_channel_is_socket(glh_channel *c) { return c->socket_mode; }
volatile LONG *glh_channel_cancel_flag(glh_channel *c) { return &c->cancel; }
void glh_channel_use_dma(glh_channel *c, glh_dma *d) { c->dma=d; }
glh_dma *glh_channel_dma(glh_channel *c) { return c->dma; }
void glh_channel_shutdown(glh_channel *c) {
    if (!c) return;
    __atomic_store_n(&c->closing,1,__ATOMIC_RELEASE);
    __atomic_store_n(&c->cancel,1,__ATOMIC_RELEASE);
    if (c->sock >= 0) shutdown(c->sock,SHUT_RDWR);
    if (c->have_thread) pthread_join(c->control,NULL);
    if (c->sock >= 0) close(c->sock);
    glh_log("GLHOST_NATIVE_SOCKET_COUNTS rx=%llu tx=%llu",(unsigned long long)c->rx_bytes,(unsigned long long)c->tx_bytes);
    glh_log("GLHOST_NATIVE_SOCKET_STOP control_eof=%d control_joined=%d",c->control_eof,c->have_thread);
    /* render_release_dma still references the channel after this call. */
}
