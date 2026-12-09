/* Keep the existing ring-contract scenarios identical on both host platforms. */
#ifndef RING_PLATFORM_H
#define RING_PLATFORM_H
#ifndef _WIN32
#include <errno.h>
#include <pthread.h>
#include <sched.h>
#include <stdlib.h>
#include <unistd.h>

typedef unsigned long DWORD;
typedef void *LPVOID;
typedef glh_flag LONG;
#define WINAPI
#define INFINITE 0xffffffffu
#define WAIT_OBJECT_0 0u
#define WAIT_TIMEOUT 258u
#define MemoryBarrier() glh_barrier()
#define YieldProcessor() glh_spin()
#define SwitchToThread() sched_yield()
#define InterlockedExchange(p, v) atomic_exchange(p, v)
#define Sleep(ms) usleep((ms) * 1000)

typedef struct test_thread {
    pthread_t thread;
    DWORD (*run)(LPVOID);
    LPVOID argument;
    DWORD result;
    int joined;
} *HANDLE;

static void *test_thread_main(void *argument)
{
    HANDLE t = argument;
    t->result = t->run(t->argument);
    return NULL;
}

static HANDLE CreateThread(void *security, size_t stack, DWORD (*run)(LPVOID),
                           LPVOID argument, DWORD flags, void *identifier)
{
    (void)security; (void)stack; (void)flags; (void)identifier;
    HANDLE t = calloc(1, sizeof *t);
    if (!t) abort();
    t->run = run;
    t->argument = argument;
    if (pthread_create(&t->thread, NULL, test_thread_main, t)) abort();
    return t;
}

static DWORD WaitForSingleObject(HANDLE t, DWORD milliseconds)
{
    if (t->joined) return WAIT_OBJECT_0;
    int error;
    if (milliseconds == INFINITE) {
        error = pthread_join(t->thread, NULL);
    } else {
        struct timespec deadline;
        clock_gettime(CLOCK_REALTIME, &deadline);
        deadline.tv_sec += milliseconds / 1000;
        deadline.tv_nsec += (milliseconds % 1000) * 1000000;
        deadline.tv_sec += deadline.tv_nsec / 1000000000;
        deadline.tv_nsec %= 1000000000;
        error = pthread_timedjoin_np(t->thread, NULL, &deadline);
    }
    if (error == ETIMEDOUT) return WAIT_TIMEOUT;
    if (error) abort();
    t->joined = 1;
    return WAIT_OBJECT_0;
}

static void CloseHandle(HANDLE t) { if (!t->joined) abort(); free(t); }
static void GetExitCodeThread(HANDLE t, DWORD *code) { *code = t->result; }
#endif
#endif
