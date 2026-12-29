/* A native process with one global that a userspace-eBPF hook would modify.
 * No eBPF, no libraries: it is the control, and it builds with plain cc. */
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>

volatile long g_counter = 0;

__attribute__((noinline)) void increment(void) {
    g_counter += 1;
}

int main(int argc, char **argv) {
    int n = (argc > 1) ? atoi(argv[1]) : 1000;
    for (int i = 0; i < n; i++) increment();
    printf("%ld\n", g_counter);
    return 0;
}
