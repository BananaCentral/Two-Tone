#define _GNU_SOURCE
#include <signal.h>
#include <stdint.h>
#include <ucontext.h>
#include <sys/time.h>
#include <dlfcn.h>
#include <stdio.h>

static unsigned int count;
static uintptr_t ips[200000];
static struct sigaction previous;

static void sample(int sig, siginfo_t *info, void *ctx) {
    (void)sig; (void)info;
    unsigned int n = __atomic_fetch_add(&count, 1, __ATOMIC_RELAXED);
    if (n < 200000)
        ips[n] = (uintptr_t)((ucontext_t *)ctx)->uc_mcontext.gregs[REG_RIP];
}

int start_sampling(void) {
    struct itimerval current;
    if (getitimer(ITIMER_PROF, &current) || current.it_value.tv_sec || current.it_value.tv_usec)
        return -1;
    struct sigaction sa = {0};
    sa.sa_sigaction = sample;
    sa.sa_flags = SA_SIGINFO | SA_RESTART;
    sigemptyset(&sa.sa_mask);
    if (sigaction(SIGPROF, &sa, &previous)) return -1;
    count = 0;
    struct itimerval timer = {{0, 2000}, {0, 2000}};
    if (setitimer(ITIMER_PROF, &timer, 0)) {
        sigaction(SIGPROF, &previous, 0);
        return -1;
    }
    return 0;
}

void stop_sampling(const char *path) {
    struct itimerval off = {0};
    setitimer(ITIMER_PROF, &off, 0);
    sigaction(SIGPROF, &previous, 0);
    FILE *file = fopen(path, "w");
    if (!file) return;
    unsigned int n = count < 200000 ? count : 200000;
    for (unsigned int i = 0; i < n; ++i) {
        Dl_info info = {0};
        if (dladdr((void *)ips[i], &info) && info.dli_fname)
            fprintf(file, "%s %lx\n", info.dli_fname,
                    (unsigned long)(ips[i] - (uintptr_t)info.dli_fbase));
    }
    fclose(file);
}
