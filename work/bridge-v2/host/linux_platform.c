/* © 2026 davisod & JEtsKi
 * Linux host runtime: logging, idle scheduling and atomic frame publication. */
#include "glh.h"
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <stdarg.h>
#include <time.h>
#include <unistd.h>

static int64_t monotonic_ns(void) {
    struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t);
    return (int64_t)t.tv_sec * 1000000000 + t.tv_nsec;
}
void glh_log_init(void) { setvbuf(stderr, NULL, _IONBF, 0); }
void glh_log(const char *fmt, ...) {
    va_list ap; va_start(ap, fmt); flockfile(stderr);
    vfprintf(stderr, fmt, ap); fputc('\n', stderr); funlockfile(stderr); va_end(ap);
}
void glh_idle_init(glh_idle *w) { memset(w, 0, sizeof *w); glh_idle_touch(w); }
void glh_idle_touch(glh_idle *w) { w->last_activity.QuadPart = monotonic_ns(); }
void glh_idle_wait(glh_idle *w) {
    if (monotonic_ns() - w->last_activity.QuadPart < 3000000) { YieldProcessor(); return; }
    struct timespec delay = {0, 1000000}; nanosleep(&delay, NULL);
}
void glh_idle_close(glh_idle *w) { (void)w; }

int glh_publish_sync(const uint8_t *rgba, int w, int h, const char *path) {
    if (!path || !*path || w <= 0 || h <= 0) return 0;
    size_t len = strlen(path); char *tmp = malloc(len + 5);
    uint8_t *row = malloc((size_t)w * 3);
    if (!tmp || !row) { free(tmp); free(row); return 0; }
    memcpy(tmp, path, len); memcpy(tmp + len, ".tmp", 5);
    FILE *f = fopen(tmp, "wb"); int ok = f != NULL;
    if (f) {
        if (fprintf(f, "P6\n%d %d\n255\n", w, h) < 0) ok = 0;
        for (int y = h - 1; y >= 0 && ok; --y) {
            const uint8_t *src = rgba + (size_t)y * w * 4;
            for (int x = 0; x < w; ++x) memcpy(row + x * 3, src + x * 4, 3);
            if (fwrite(row, 3, w, f) != (size_t)w) ok = 0;
        }
        if (fclose(f) != 0) ok = 0;
        if (ok && rename(tmp, path) != 0) ok = 0;
        if (!ok) unlink(tmp);
    }
    free(tmp); free(row); return ok;
}
static struct {
    pthread_mutex_t lock;
    pthread_cond_t changed;
    pthread_t thread;
    uint8_t *buf;
    size_t capacity;
    char path[4096];
    int w, h, pending, busy, stop, ready;
} P = {.lock = PTHREAD_MUTEX_INITIALIZER, .changed = PTHREAD_COND_INITIALIZER};
static void *publisher(void *unused) {
    (void)unused; pthread_mutex_lock(&P.lock);
    for (;;) {
        while (!P.pending && !P.stop) pthread_cond_wait(&P.changed, &P.lock);
        if (!P.pending) break;
        P.pending = 0; P.busy = 1; pthread_mutex_unlock(&P.lock);
        glh_publish_sync(P.buf, P.w, P.h, P.path);
        pthread_mutex_lock(&P.lock); P.busy = 0; pthread_cond_broadcast(&P.changed);
    }
    pthread_mutex_unlock(&P.lock); return NULL;
}
void glh_publish_init(void) { P.ready = pthread_create(&P.thread, NULL, publisher, NULL) == 0; }
void glh_publish_async(uint8_t **pixels, int w, int h, const char *path) {
    if (!P.ready || !path || strlen(path) >= sizeof P.path) {
        glh_publish_sync(*pixels, w, h, path); return;
    }
    pthread_mutex_lock(&P.lock);
    while (P.pending || P.busy) pthread_cond_wait(&P.changed, &P.lock);
    size_t need = (size_t)w * h * 4;
    if (P.capacity != need) {
        uint8_t *next = realloc(P.buf, need);
        if (!next) { pthread_mutex_unlock(&P.lock); glh_publish_sync(*pixels,w,h,path); return; }
        P.buf = next; P.capacity = need;
    }
    uint8_t *mine = *pixels; *pixels = P.buf; P.buf = mine;
    P.w = w; P.h = h; strcpy(P.path, path); P.pending = 1;
    pthread_cond_broadcast(&P.changed); pthread_mutex_unlock(&P.lock);
}
void glh_publish_shutdown(void) {
    if (!P.ready) return;
    pthread_mutex_lock(&P.lock);
    while (P.pending || P.busy) pthread_cond_wait(&P.changed, &P.lock);
    P.stop = 1; pthread_cond_broadcast(&P.changed); pthread_mutex_unlock(&P.lock);
    pthread_join(P.thread, NULL); P.ready = 0; free(P.buf); P.buf = NULL;
}
