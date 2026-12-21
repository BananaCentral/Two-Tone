// Linux/glibc diagnostic sampler. backtrace in a signal handler is best effort.
#define _GNU_SOURCE
#include <execinfo.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/time.h>

static volatile sig_atomic_t count;
static void *samples[60000][16];

static void sample(int signal_number) {
    (void)signal_number;
    int i = count;
    if (i >= 60000) return;
    backtrace(samples[i], 16);
    count = i + 1;
}

__attribute__((constructor)) static void start(void) {
    void *warm[16];
    backtrace(warm, 16);
    struct sigaction action = {0};
    action.sa_handler = sample;
    action.sa_flags = SA_RESTART;
    sigemptyset(&action.sa_mask);
    sigaction(SIGPROF, &action, NULL);
    struct itimerval timer = {{0, 2000}, {0, 2000}};
    setitimer(ITIMER_PROF, &timer, NULL);
}

__attribute__((destructor)) static void finish(void) {
    struct itimerval off = {0};
    setitimer(ITIMER_PROF, &off, NULL);
    const char *path = getenv("TWOTONE_SAMPLE_PATH");
    if (!path) return;
    FILE *file = fopen(path, "w");
    if (!file) return;
    for (int i = 0; i < count; i++) {
        for (int j = 0; j < 16; j++) fprintf(file, "%p ", samples[i][j]);
        fputc('\n', file);
    }
    fclose(file);
}
