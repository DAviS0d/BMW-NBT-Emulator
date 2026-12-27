/* © 2026 davisod & JEtsKi
 * nbt-glhost-v2 (bridge v2, host): PPM frame publication (atomic replace) and direct window display, one off-thread worker.
 */
#include "glh.h"
#include <stdio.h>
#include <stdlib.h>
#ifndef _WIN32
#include <errno.h>
#include <pthread.h>
#include <unistd.h>
#endif

#define PATH_LIMIT 4095

/* Converts bottom-up RGBA to a top-down P6 file and atomically replaces path. 1 on success. */
int glh_publish_sync(const uint8_t *rgba, int w, int h, const char *path)
{
    if (!path || !*path || w <= 0 || h <= 0) return 0;
    char header[64];
    int hl = snprintf(header, sizeof header, "P6\n%d %d\n255\n", w, h);
    size_t row = (size_t)w * 3, total = (size_t)hl + row * (size_t)h;
    uint8_t *file = (uint8_t *)malloc(total);
    if (!file) return 0;
    memcpy(file, header, (size_t)hl);
    uint8_t *dst = file + hl;
    for (int y = 0; y < h; y++) {
        const uint8_t *src = rgba + (size_t)(h - 1 - y) * (size_t)w * 4;
        for (int x = 0; x < w; x++) {
            dst[0] = src[0]; dst[1] = src[1]; dst[2] = src[2];
            dst += 3; src += 4;
        }
    }
    size_t plen = strlen(path);
    char *tmp = (char *)malloc(plen + 5);
    if (!tmp) { free(file); return 0; }
    memcpy(tmp, path, plen);
    memcpy(tmp + plen, ".tmp", 5);
    int ok = 0;
#ifdef _WIN32
    HANDLE f = CreateFileA(tmp, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    if (f != INVALID_HANDLE_VALUE) {
        DWORD put = 0;
        BOOL wr = WriteFile(f, file, (DWORD)total, &put, NULL) && put == total;
        BOOL cl = CloseHandle(f);
        if (wr && cl) ok = MoveFileExA(tmp, path, MOVEFILE_REPLACE_EXISTING) != 0;
    }
#else
    FILE *f = fopen(tmp, "wb");
    if (f) {
        int written = fwrite(file, 1, total, f) == total;
        int closed = fclose(f) == 0;
        ok = written && closed && rename(tmp, path) == 0;
    }
    if (!ok) glh_log("GLHOST_PUBLICATION_ERROR path=%s error=%d", path, errno);
#endif
    free(tmp);
    free(file);
    return ok;
}

/* ------------------------------------------------------------------ worker
 * File only: at most one pending frame, the GL thread waits for the previous one (none skipped).
 * Direct window (present.c, Windows): the GL thread never waits; the worker draws the newest frame and
 * replaces the file at most every PPM_WINDOW_MS (the viewer then only needs it for status/proofs).
 */
#ifdef _WIN32
#define PPM_WINDOW_MS 250

static struct {
    CRITICAL_SECTION lock;
    CONDITION_VARIABLE changed;
    HANDLE thread;
    uint8_t *buf;            /* pending frame, handed over by the GL thread */
    size_t cap;
    uint8_t *work;           /* frame owned by the worker */
    size_t work_cap;
    int w, h, ww, wh;
    char path[PATH_LIMIT + 1];
    int pending, busy, stop, ready, window;
    int dirty;               /* window mode: newest frame not yet in the file */
    ULONGLONG last_file, stats_start;
    uint32_t presented, stats_frames, dropped;
    double present_seconds;
    LARGE_INTEGER qpf;
} P;

static void write_stats(ULONGLONG now)
{
    double secs = (double)(now - P.stats_start) / 1000.0;
    if (secs < 1.0 || !P.path[0]) return;
    char text[160], file[PATH_LIMIT + 16], tmp[PATH_LIMIT + 20];
    double fps = P.stats_frames / secs;
    double ms = P.stats_frames ? P.present_seconds * 1000.0 / P.stats_frames : 0.0;
    int n = snprintf(text, sizeof text, "frames=%u fps=%.1f present_ms=%.2f dropped=%u\n",
                     P.presented, fps, ms, P.dropped);
    snprintf(file, sizeof file, "%s.stats", P.path);
    snprintf(tmp, sizeof tmp, "%s.stats.tmp", P.path);
    HANDLE f = CreateFileA(tmp, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    if (f != INVALID_HANDLE_VALUE) {
        DWORD put = 0;
        BOOL ok = WriteFile(f, text, (DWORD)n, &put, NULL);
        CloseHandle(f);
        if (ok) MoveFileExA(tmp, file, MOVEFILE_REPLACE_EXISTING);
    }
    P.stats_start = now;
    P.stats_frames = 0;
    P.present_seconds = 0.0;
}

static DWORD WINAPI publish_main(LPVOID arg)
{
    (void)arg;
    EnterCriticalSection(&P.lock);
    for (;;) {
        if (P.pending) {
            /* take the newest frame: exchange the pending buffer with the worker's own */
            uint8_t *t = P.work; size_t tc = P.work_cap;
            P.work = P.buf; P.work_cap = P.cap;
            P.buf = t; P.cap = tc;
            P.ww = P.w; P.wh = P.h;
            P.pending = 0;
            P.busy = 1;
            LeaveCriticalSection(&P.lock);
            int shown = 0;
            ULONGLONG now = GetTickCount64();
            if (P.window) {
                LARGE_INTEGER a, b;
                QueryPerformanceCounter(&a);
                shown = glh_present_frame(P.work, P.ww, P.wh);
                QueryPerformanceCounter(&b);
                if (shown) {
                    P.presented++;
                    P.stats_frames++;
                    P.present_seconds += (double)(b.QuadPart - a.QuadPart) / (double)P.qpf.QuadPart;
                }
            }
            if (!shown || now - P.last_file >= PPM_WINDOW_MS) {
                glh_publish_sync(P.work, P.ww, P.wh, P.path);
                P.last_file = GetTickCount64();
                P.dirty = 0;
            } else {
                P.dirty = 1;
            }
            if (shown) write_stats(GetTickCount64());
            EnterCriticalSection(&P.lock);
            P.busy = 0;
            WakeAllConditionVariable(&P.changed);
            continue;
        }
        if (P.stop) break;
        if (P.dirty || P.window) {
            /* window mode: bring the file up to date and keep the frame rate file fresh */
            ULONGLONG now = GetTickCount64();
            ULONGLONG due = P.dirty ? P.last_file + PPM_WINDOW_MS : P.stats_start + 1000;
            if (now >= due) {
                LeaveCriticalSection(&P.lock);
                if (P.dirty) {
                    glh_publish_sync(P.work, P.ww, P.wh, P.path);
                    P.last_file = GetTickCount64();
                    P.dirty = 0;
                } else {
                    write_stats(now);
                }
                EnterCriticalSection(&P.lock);
                continue;
            }
            SleepConditionVariableCS(&P.changed, &P.lock, (DWORD)(due - now));
        } else {
            SleepConditionVariableCS(&P.changed, &P.lock, INFINITE);
        }
    }
    if (P.dirty) {
        LeaveCriticalSection(&P.lock);
        glh_publish_sync(P.work, P.ww, P.wh, P.path);
        EnterCriticalSection(&P.lock);
        P.dirty = 0;
    }
    LeaveCriticalSection(&P.lock);
    return 0;
}

void glh_publish_init(void)
{
    InitializeCriticalSection(&P.lock);
    InitializeConditionVariable(&P.changed);
    QueryPerformanceFrequency(&P.qpf);
    P.window = glh_present_init();
    P.stats_start = GetTickCount64();
    P.thread = CreateThread(NULL, 0, publish_main, NULL, 0, NULL);
    P.ready = P.thread != NULL;
}

/* *pixels holds w*h*4 bytes read back on the GL thread. The buffer may be exchanged with the worker's. */
void glh_publish_async(uint8_t **pixels, int w, int h, const char *path)
{
    size_t need = (size_t)w * (size_t)h * 4;
    if (!P.ready || !path || strlen(path) > PATH_LIMIT) { glh_publish_sync(*pixels, w, h, path); return; }
    EnterCriticalSection(&P.lock);
    if (P.window) {
        if (P.pending) P.dropped++;                  /* the display only needs the newest frame */
    } else {
        while (P.pending || P.busy) SleepConditionVariableCS(&P.changed, &P.lock, INFINITE);
    }
    if (P.cap != need) {
        uint8_t *nb = (uint8_t *)realloc(P.buf, need);
        if (!nb) { LeaveCriticalSection(&P.lock); glh_publish_sync(*pixels, w, h, path); return; }
        P.buf = nb;
        P.cap = need;
    }
    /* hand the freshly read frame to the worker and take the pending buffer back (same size) */
    uint8_t *mine = *pixels;
    *pixels = P.buf;
    P.buf = mine;
    P.w = w;
    P.h = h;
    memcpy(P.path, path, strlen(path) + 1);
    P.pending = 1;
    WakeAllConditionVariable(&P.changed);
    LeaveCriticalSection(&P.lock);
}

void glh_publish_shutdown(void)
{
    if (!P.ready) return;
    EnterCriticalSection(&P.lock);
    while (P.pending || P.busy) SleepConditionVariableCS(&P.changed, &P.lock, INFINITE);
    P.stop = 1;
    WakeAllConditionVariable(&P.changed);
    LeaveCriticalSection(&P.lock);
    WaitForSingleObject(P.thread, INFINITE);
    CloseHandle(P.thread);
    P.thread = NULL;
    P.ready = 0;
    glh_present_shutdown();
}
#else
static struct {
    pthread_mutex_t lock;
    pthread_cond_t changed;
    pthread_t thread;
    uint8_t *buf;
    size_t cap;
    int w, h, pending, busy, stop, ready;
    char path[PATH_LIMIT + 1];
} P = {.lock = PTHREAD_MUTEX_INITIALIZER, .changed = PTHREAD_COND_INITIALIZER};

static void *publish_main(void *arg)
{
    (void)arg;
    pthread_mutex_lock(&P.lock);
    for (;;) {
        while (!P.pending && !P.stop) pthread_cond_wait(&P.changed, &P.lock);
        if (!P.pending) break;
        P.pending = 0;
        P.busy = 1;
        pthread_mutex_unlock(&P.lock);
        if (!glh_publish_sync(P.buf, P.w, P.h, P.path)) {
            glh_log("GLHOST_PUBLICATION_ERROR frame publication failed");
            exit(1);
        }
        pthread_mutex_lock(&P.lock);
        P.busy = 0;
        pthread_cond_broadcast(&P.changed);
    }
    pthread_mutex_unlock(&P.lock);
    return NULL;
}

void glh_publish_init(void)
{
    int error = pthread_create(&P.thread, NULL, publish_main, NULL);
    if (error) { glh_log("GLHOST_PUBLICATION_ERROR thread=%d", error); exit(1); }
    P.ready = 1;
}

void glh_publish_async(uint8_t **pixels, int w, int h, const char *path)
{
    if (!path) return;
    if (strlen(path) > PATH_LIMIT || w <= 0 || h <= 0) {
        glh_log("GLHOST_PUBLICATION_ERROR invalid path or dimensions");
        exit(1);
    }
    pthread_mutex_lock(&P.lock);
    while (P.pending || P.busy) pthread_cond_wait(&P.changed, &P.lock);
    size_t size = (size_t)w * h * 4;
    if (P.cap != size) {
        uint8_t *buf = realloc(P.buf, size);
        if (!buf) { glh_log("GLHOST_PUBLICATION_ERROR out of memory"); exit(1); }
        P.buf = buf;
        P.cap = size;
    }
    uint8_t *mine = *pixels;
    *pixels = P.buf;
    P.buf = mine;
    P.w = w;
    P.h = h;
    strcpy(P.path, path);
    P.pending = 1;
    pthread_cond_broadcast(&P.changed);
    pthread_mutex_unlock(&P.lock);
}

void glh_publish_shutdown(void)
{
    if (!P.ready) return;
    pthread_mutex_lock(&P.lock);
    while (P.pending || P.busy) pthread_cond_wait(&P.changed, &P.lock);
    P.stop = 1;
    pthread_cond_broadcast(&P.changed);
    pthread_mutex_unlock(&P.lock);
    pthread_join(P.thread, NULL);
    free(P.buf);
    P.buf = NULL;
    P.ready = 0;
}
#endif
