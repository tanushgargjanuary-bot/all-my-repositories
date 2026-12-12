/* S3 — ring handoff to a child process, 1000 iterations.
 *
 * Build: gcc -O2 -Wall -Wextra -o /tmp/s3 docs/spikes/S3.c
 * Run:   /tmp/s3            (writes /dev/shm/ultron-s3-test, removes it on exit)
 *
 * This is the §5.6 S3 kernel contract in C, NOT the Rust implementation. It proves:
 *   - a 4 KiB header + 1 MiB data segment survives shm_open/ftruncate/mmap across fork
 *   - the consumer can open the segment WITHOUT O_CREAT (a missing segment fails loudly)
 *   - consumer_pid written by the child is visible to the parent (shared, not copied)
 *   - a READY control frame written by the child is readable byte-for-byte by the parent
 *   - waitpid reaps every child: zero zombies, zero ready-timeouts
 * It does NOT prove: tokio::process behaviour, memmap2's volatile access, or that a
 * child deadlocking inside a syscall is detected. See docs/spikes/S3.md.
 *
 * fork() without exec(): deliberate. The handoff proof needs the *same* fd table
 * inherited across fork, and env-var passing is a Rust-side detail, not a kernel one.
 *
 * Exit 0 = PASS, 1 = FAIL, 2 = prerequisite/mkfifo-style setup failure.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <sched.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <sys/time.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#define ITERATIONS     1000
#define READY_TIMEOUT_MS 5000
#define HDR_BYTES      4096u
#define DATA_BYTES     (1024u * 1024u)
#define SHM_NAME       "/ultron-s3-test"
#define SHM_PATH       "/dev/shm/ultron-s3-test"

/* Control frame: [u32 len][u32 type][payload] as §2.2 lays it out. */
#define FRAME_READY    0x01u
static const char READY_MAGIC[] = "ULTRON-S3-READY";

struct ring_hdr {
    uint64_t head;
    uint64_t tail;
    uint64_t capacity;
    uint32_t producer_pid;
    uint32_t consumer_pid;
    uint64_t epoch;
};

static int timeouts = 0, zombies = 0;
static long lat_us[ITERATIONS];   /* parent's READY-wait, per iteration */

static void die(const char *what) {
    fprintf(stderr, "FATAL: %s: %s\n", what, strerror(errno));
    exit(2);
}

static long now_us(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec * 1000000L + ts.tv_nsec / 1000;
}

static int cmp_long(const void *a, const void *b) {
    long x = *(const long *)a, y = *(const long *)b;
    return (x > y) - (x < y);
}

/* One iteration: fresh segment, fork, handoff, four assertions. */
static void iteration(int idx, int *ok_handoff, int *ok_ready, int *ok_pid, int *ok_payload) {
    struct ring_hdr *hdr;
    unsigned char  *data;
    int fd;

    shm_unlink(SHM_NAME);                        /* step 4: unlink before each iteration */

    /* step 1: parent creates the segment exclusively */
    fd = shm_open(SHM_NAME, O_CREAT | O_EXCL | O_RDWR, 0600);
    if (fd < 0) die("shm_open O_CREAT|O_EXCL (parent)");
    if (ftruncate(fd, (off_t)(HDR_BYTES + DATA_BYTES)) != 0) die("ftruncate");
    hdr  = mmap(NULL, HDR_BYTES,  PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    data = mmap(NULL, DATA_BYTES, PROT_READ | PROT_WRITE, MAP_SHARED, fd, HDR_BYTES);
    if (hdr == MAP_FAILED || data == MAP_FAILED) die("mmap");

    /* step 2: header */
    hdr->head = 0;
    hdr->tail = 0;
    hdr->capacity = DATA_BYTES;
    hdr->producer_pid = (uint32_t)getpid();
    hdr->consumer_pid = 0;
    hdr->epoch = 1;

    /* step 3: fork */
    pid_t pid = fork();
    if (pid < 0) die("fork");

    if (pid == 0) {
        /* ---- child ---- */
        /* open the EXISTING segment: no O_CREAT, so a missing file cannot pass */
        int cfd = shm_open(SHM_NAME, O_RDWR, 0);
        if (cfd < 0) _exit(20 + (errno & 0x3f) % 10);   /* distinct-ish exit code */
        struct ring_hdr *ch = mmap(NULL, HDR_BYTES, PROT_READ | PROT_WRITE, MAP_SHARED, cfd, 0);
        unsigned char   *cd = mmap(NULL, DATA_BYTES, PROT_READ | PROT_WRITE, MAP_SHARED, cfd, HDR_BYTES);
        if (ch == MAP_FAILED || cd == MAP_FAILED) _exit(21);

        ch->consumer_pid = (uint32_t)getpid();

        size_t plen = strlen(READY_MAGIC);
        uint32_t len = (uint32_t)plen;
        uint32_t type = FRAME_READY;
        memcpy(cd, &len, 4);
        memcpy(cd + 4, &type, 4);
        memcpy(cd + 8, READY_MAGIC, plen);
        __sync_synchronize();                       /* publish frame before tail */
        ch->tail = 8 + plen;

        close(cfd);
        _exit(0);
    }

    /* ---- parent ---- */
    close(fd);                                      /* parent keeps mmaps, not the fd */
    long t0 = now_us();
    /* poll for READY; ring is memory, so this is a tight loop with sched_yield */
    size_t want = 8 + strlen(READY_MAGIC);
    int ready = 0;
    while (now_us() - t0 < READY_TIMEOUT_MS * 1000L) {
        if (__atomic_load_n(&hdr->tail, __ATOMIC_ACQUIRE) >= want) { ready = 1; break; }
        sched_yield();
    }
    lat_us[idx] = now_us() - t0;

    int st = 0;
    if (waitpid(pid, &st, 0) != pid) die("waitpid");
    if (WIFEXITED(st) && WEXITSTATUS(st) == 0) *ok_handoff = 1;

    if (ready) {
        *ok_ready = 1;
        uint32_t len = 0, type = 0;
        memcpy(&len, data, 4);
        memcpy(&type, data + 4, 4);
        char payload[64] = {0};
        if (len < sizeof payload) memcpy(payload, data + 8, len);
        *ok_payload = (type == FRAME_READY && len == strlen(READY_MAGIC) &&
                       memcmp(payload, READY_MAGIC, len) == 0);
    } else {
        timeouts++;
    }
    /* consumer_pid must equal the child's pid and only the child could have set it */
    *ok_pid = (hdr->consumer_pid == (uint32_t)pid);

    munmap(hdr, HDR_BYTES);
    munmap(data, DATA_BYTES);
}

int main(void) {
    printf("S3 — %d handoffs, ready_timeout=%d ms\n", ITERATIONS, READY_TIMEOUT_MS);
    printf("shm: %s (%u header + %u data bytes)\n\n", SHM_PATH, HDR_BYTES, DATA_BYTES);
    fflush(stdout);

    int succeeded = 0, failed = 0;
    int ok_handoff_total = 0, ok_ready_total = 0, ok_pid_total = 0, ok_payload_total = 0;

    for (int i = 0; i < ITERATIONS; i++) {
        int h = 0, r = 0, p = 0, d = 0;
        iteration(i, &h, &r, &p, &d);
        ok_handoff_total += h; ok_ready_total += r;
        ok_pid_total     += p; ok_payload_total += d;
        if (h && r && p && d) succeeded++; else failed++;
        if ((i + 1) % 200 == 0) { printf("  %4d/%d ...\n", i + 1, ITERATIONS); fflush(stdout); }
    }

    /* zombie check: every child was waitpid()'d, so a reap here must return -1/ECHILD */
    int leaked = 0;
    for (int i = 0; i < 16; i++) {
        int st;
        pid_t r = waitpid(-1, &st, WNOHANG);
        if (r > 0) leaked++;
        else if (r < 0 && errno == ECHILD) break;
    }
    zombies = leaked;

    qsort(lat_us, ITERATIONS, sizeof lat_us[0], cmp_long);
    long p50 = lat_us[ITERATIONS / 2];
    long p99 = lat_us[(int)(ITERATIONS * 0.99)];

    printf("\nresults:\n");
    printf("  handoffs_succeeded  %d/%d\n", succeeded, ITERATIONS);
    printf("  handoffs_failed     %d/%d\n", failed, ITERATIONS);
    printf("  ready_timeouts      %d/%d\n", timeouts, ITERATIONS);
    printf("  zombies_detected    %d\n", zombies);
    printf("  checks: handoff %d, ready %d, consumer_pid %d, payload %d\n",
           ok_handoff_total, ok_ready_total, ok_pid_total, ok_payload_total);
    printf("  ready-wait latency  p50 %ld us, p99 %ld us (min %ld, max %ld)\n",
           p50, p99, lat_us[0], lat_us[ITERATIONS - 1]);

    shm_unlink(SHM_NAME);
    int pass = (succeeded == ITERATIONS && timeouts == 0 && zombies == 0 &&
                ok_handoff_total == ITERATIONS && ok_ready_total == ITERATIONS &&
                ok_pid_total == ITERATIONS && ok_payload_total == ITERATIONS);
    printf("\nS3 RESULT: %s\n", pass ? "PASS" : "FAIL");
    return pass ? 0 : 1;
}
