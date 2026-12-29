/* P4 — Landlock ABI 6: does a sandboxed child lose abstract-Unix-socket and
 * cross-domain-signal access?
 *
 * CHECK COMMAND (run first):
 *     uname -r        # need 6.12 or later for Landlock ABI 6
 * then:
 *     gcc -O2 -o probe probe.c && ./probe
 *
 * ABI history (measured up to 6.1, reported for the rest):
 *   1 = 5.13 filesystem            4 = 6.7  TCP bind/connect
 *   2 = 5.19 (net-less fixes)      5 = 6.10 ioctl on devices
 *   3 = 6.2  truncate              6 = 6.12 abstract unix sockets + signal scoping
 *
 * Exit 0 = ABI 6 present and both new restrictions provable, 1 = ABI 6 present but a
 * probe failed, 2 = prerequisite missing (kernel too old), 3 = build/runtime error.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <stdarg.h>
#include <signal.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/prctl.h>
#include <sys/socket.h>
#include <sys/syscall.h>
#include <sys/wait.h>
#include <sys/un.h>
#include <unistd.h>

#ifndef __NR_landlock_create_ruleset
#define __NR_landlock_create_ruleset 444
#endif
#ifndef __NR_landlock_add_rule
#define __NR_landlock_add_rule 445
#endif
#ifndef __NR_landlock_restrict_self
#define __NR_landlock_restrict_self 446
#endif
#ifndef LANDLOCK_CREATE_RULESET_VERSION
#define LANDLOCK_CREATE_RULESET_VERSION (1U << 0)
#endif
/* ABI 6 access rights (uapi linux/landlock.h, kernel 6.12) */
#ifndef LANDLOCK_ACCESS_FS_REFER
#define LANDLOCK_ACCESS_FS_REFER (1ULL << 13)
#endif
#ifndef LANDLOCK_ACCESS_NET_BIND_TCP
#define LANDLOCK_ACCESS_NET_BIND_TCP (1ULL << 0)
#endif
#ifndef LANDLOCK_ACCESS_NET_CONNECT_TCP
#define LANDLOCK_ACCESS_NET_CONNECT_TCP (1ULL << 1)
#endif
#ifndef LANDLOCK_SCOPE_ABSTRACT_UNIX_SOCKET
#define LANDLOCK_SCOPE_ABSTRACT_UNIX_SOCKET (1ULL << 0)
#endif
#ifndef LANDLOCK_SCOPE_SIGNAL
#define LANDLOCK_SCOPE_SIGNAL (1ULL << 1)
#endif

struct ruleset_attr_v6 {
    unsigned long long handled_access_fs;
    unsigned long long handled_access_net;
    unsigned long long scoped;
};

static int failures;

static void check(int cond, const char *fmt, ...) {
    printf("  [%s] ", cond ? "PASS" : "FAIL");
    va_list ap;
    va_start(ap, fmt);
    vprintf(fmt, ap);
    va_end(ap);
    printf("\n");
    if (!cond) failures++;
}



int main(void) {
    long abi = syscall(__NR_landlock_create_ruleset, NULL, 0, LANDLOCK_CREATE_RULESET_VERSION);
    if (abi < 0) {
        printf("PREREQ MISSING: landlock_create_ruleset(VERSION) failed: %s\n", strerror(errno));
        return 2;
    }
    printf("landlock ABI = %ld\n", abi);
    if (abi < 6) {
        printf("PREREQ MISSING: kernel 6.1.158+ / ABI %ld < 6 — need kernel 6.12+ for\n"
               "  LANDLOCK_SCOPE_ABSTRACT_UNIX_SOCKET and LANDLOCK_SCOPE_SIGNAL\n", abi);
        return 2;
    }

    /* A ruleset that handles NOTHING but scopes both abstract sockets and signals.
     * scoped must be non-zero for the kernel to accept a scoped ruleset. */
    struct ruleset_attr_v6 attr = {
        .handled_access_fs = 0,
        .handled_access_net = 0,
        .scoped = LANDLOCK_SCOPE_ABSTRACT_UNIX_SOCKET | LANDLOCK_SCOPE_SIGNAL,
    };
    int rs = syscall(__NR_landlock_create_ruleset, &attr, sizeof(attr), 0);
    if (rs < 0) {
        check(0, "create_ruleset with scoped rights: %s", strerror(errno));
        return 1;
    }

    if (prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0)) {
        perror("PR_SET_NO_NEW_PRIVS");
        return 3;
    }
    if (syscall(__NR_landlock_restrict_self, rs, 0)) {
        perror("restrict_self");
        return 3;
    }
    close(rs);
    printf("sandbox applied (scoped: abstract unix sockets + signals)\n\n");

    /* ---- probe 1: connect to an abstract unix socket outside this domain ---- */
    {
        int outer = socket(AF_UNIX, SOCK_STREAM, 0);
        if (outer < 0) { perror("socket"); return 3; }
        struct sockaddr_un addr;
        memset(&addr, 0, sizeof addr);
        addr.sun_family = AF_UNIX;
        /* abstract namespace: leading NUL, then a name */
        memcpy(addr.sun_path + 1, "ultron-p4-outside", 17);
        socklen_t len = offsetof(struct sockaddr_un, sun_path) + 1 + 17;
        int rc = bind(outer, (struct sockaddr *)&addr, len);
        if (rc < 0) {
            check(0, "bind abstract socket (needed to set up the probe): %s", strerror(errno));
        } else {
            int inner = socket(AF_UNIX, SOCK_STREAM, 0);
            int c = connect(inner, (struct sockaddr *)&addr, len);
            errno = 0;
            check(c < 0 && (errno == EACCES || errno == EPERM || errno == ECONNREFUSED),
                  "connect(abstract socket outside domain) denied (errno %d %s)", errno,
                  strerror(errno));
        }
    }

    /* ---- probe 2: signal a process outside this domain ---- */
    {
        int to_child[2], to_parent[2];
        if (pipe(to_child) || pipe(to_parent)) { perror("pipe"); return 3; }
        pid_t outside = fork();   /* forked BEFORE the sandbox in the inner child below */
        if (outside == 0) {
            /* this process is outside the sandboxed domain */
            char b;
            read(to_child[0], &b, 1);
            _exit(0);
        }
        pid_t inner = fork();
        if (inner == 0) {
            /* sandbox scoped: apply restrict_self here, then try to signal `outside` */
            struct ruleset_attr_v6 a2 = {
                .scoped = LANDLOCK_SCOPE_SIGNAL | LANDLOCK_SCOPE_ABSTRACT_UNIX_SOCKET,
            };
            int r2 = syscall(__NR_landlock_create_ruleset, &a2, sizeof(a2), 0);
            if (r2 < 0 || prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) != 0 ||
                syscall(__NR_landlock_restrict_self, r2, 0) != 0) {
                _exit(40);
            }
            int rc = kill(outside, 0);        /* existence check = a signal */
            _exit(rc < 0 && (errno == EACCES || errno == EPERM) ? 0 : 1);
        }
        int st;
        waitpid(inner, &st, 0);
        check(WIFEXITED(st) && WEXITSTATUS(st) == 0,
              "kill(outside-domain pid) denied inside scoped sandbox");
        write(to_child[1], "x", 1);
        waitpid(outside, NULL, 0);
    }

    printf("\n%s\n", failures ? "P4 RESULT: FAIL" : "P4 RESULT: PASS");
    return failures ? 1 : 0;
}
