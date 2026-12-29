/* S0 — SECCOMP_IOCTL_NOTIF_ADDFD of a connected AF_INET socket.
 *
 * Run: gcc -O1 -o s0_addfd_probe s0_addfd_probe.c && ./s0_addfd_probe
 * Exit 0 = both legs pass, 1 = an assertion failed, 2 = prerequisite missing.
 *
 * This is the §5.6 S0 mechanism in C, not in Rust: it proves the kernel contract on
 * this host. It does NOT replace the Rust spike; see docs/spikes/S0.md for the
 * distinction and for what remains unproven.
 *
 * Legs:
 *   allow  connect(127.0.0.1:PORT)  -> notification -> supervisor connect + ADDFD
 *          (SECCOMP_ADDFD_FLAG_SEND) -> child connect returns the injected fd, write ok
 *   deny   connect(127.0.0.1:PORT2) -> notification -> supervisor NOTIF_SEND with
 *          error = -EACCES       -> child connect returns EACCES, no fd exists
 *   no SECCOMP_USER_NOTIF_FLAG_CONTINUE is used anywhere.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/audit.h>
#include <linux/filter.h>
#include <linux/seccomp.h>
#include <netinet/in.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/prctl.h>
#include <sys/socket.h>
#include <sys/syscall.h>
#include <sys/wait.h>
#include <unistd.h>

#define ALLOW_PORT 47555
#define DENY_PORT  47556
#define AF_UNSPEC_ 0

static int failures = 0;

static void check(int cond, const char *what) {
    printf("  [%s] %s\n", cond ? "PASS" : "FAIL", what);
    if (!cond) failures++;
}

static int install_listener(void) {
    struct sock_filter f[] = {
        BPF_STMT(BPF_LD | BPF_W | BPF_ABS, offsetof(struct seccomp_data, arch)),
        BPF_JUMP(BPF_JMP | BPF_JEQ | BPF_K, AUDIT_ARCH_X86_64, 0, 3),
        BPF_STMT(BPF_LD | BPF_W | BPF_ABS, offsetof(struct seccomp_data, nr)),
        BPF_JUMP(BPF_JMP | BPF_JEQ | BPF_K, __NR_connect, 0, 1),
        BPF_STMT(BPF_RET | BPF_K, SECCOMP_RET_USER_NOTIF),
        BPF_STMT(BPF_RET | BPF_K, SECCOMP_RET_ALLOW),
    };
    struct sock_fprog prog = { .len = 6, .filter = f };
    if (prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0)) {
        perror("PR_SET_NO_NEW_PRIVS");
        return -1;
    }
    return syscall(__NR_seccomp, SECCOMP_SET_MODE_FILTER,
                   SECCOMP_FILTER_FLAG_NEW_LISTENER, &prog);
}

static int send_fd(int sock, int fd) {
    struct msghdr m = {0};
    char cbuf[CMSG_SPACE(sizeof(int))];
    char d = 'S';
    struct iovec io = { .iov_base = &d, .iov_len = 1 };
    m.msg_iov = &io; m.msg_iovlen = 1;
    m.msg_control = cbuf; m.msg_controllen = sizeof cbuf;
    struct cmsghdr *cm = CMSG_FIRSTHDR(&m);
    cm->cmsg_level = SOL_SOCKET; cm->cmsg_type = SCM_RIGHTS;
    cm->cmsg_len = CMSG_LEN(sizeof(int));
    memcpy(CMSG_DATA(cm), &fd, sizeof fd);
    return sendmsg(sock, &m, 0);
}

static int recv_fd(int sock) {
    struct msghdr m = {0};
    char cbuf[CMSG_SPACE(sizeof(int))];
    char d;
    struct iovec io = { .iov_base = &d, .iov_len = 1 };
    m.msg_iov = &io; m.msg_iovlen = 1;
    m.msg_control = cbuf; m.msg_controllen = sizeof cbuf;
    if (recvmsg(sock, &m, 0) < 0) return -1;
    struct cmsghdr *cm = CMSG_FIRSTHDR(&m);
    if (!cm) return -1;
    int fd = -1;
    memcpy(&fd, CMSG_DATA(cm), sizeof fd);
    return fd;
}

static int make_backend(int port) {
    int s = socket(AF_INET, SOCK_STREAM, 0);
    int one = 1;
    struct sockaddr_in a = { .sin_family = AF_INET, .sin_port = htons(port) };
    a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    setsockopt(s, SOL_SOCKET, SO_REUSEADDR, &one, sizeof one);
    if (bind(s, (void *)&a, sizeof a) || listen(s, 4)) { perror("backend"); return -1; }
    return s;
}

/* Child: install the filter, hand the listener up, run both connects. */
static void child(int sp, int allow_port, int deny_port) {
    int L = install_listener();
    if (L < 0) { printf("PREREQ_FAIL seccomp listener: %s\n", strerror(errno)); _exit(2); }
    if (send_fd(sp, L) < 0) _exit(2);

    struct sockaddr_in a = { .sin_family = AF_INET, .sin_port = htons(allow_port) };
    a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    int c = socket(AF_INET, SOCK_STREAM, 0);          /* blocking */
    int r = connect(c, (void *)&a, sizeof a);
    int inj = (r > 0) ? r : -1;                       /* kernel substitutes the fd */
    printf("  child: allow connect -> %d (errno %d)\n", r, errno);
    int wrote = -1;
    if (inj > 0) wrote = (int)write(inj, "hi", 2);
    printf("  child: write on injected fd -> %d\n", wrote);

    struct sockaddr_in b = { .sin_family = AF_INET, .sin_port = htons(deny_port) };
    b.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    int c2 = socket(AF_INET, SOCK_STREAM, 0);
    errno = 0;
    int r2 = connect(c2, (void *)&b, sizeof b);
    printf("  child: deny connect -> %d (errno %d %s)\n", r2, errno, strerror(errno));

    /* report as three small ints over the socketpair */
    fflush(stdout);   /* _exit() would drop the buffered child log */
    int rep[3] = { inj, wrote, (r2 == -1 ? -errno : 0) };
    if (write(sp, rep, sizeof rep) != sizeof rep) _exit(2);
    _exit(0);
}

int main(void) {
    int allow_port = ALLOW_PORT, deny_port = DENY_PORT;
    int srv = make_backend(allow_port);
    if (srv < 0) return 2;

    int sp[2];
    if (socketpair(AF_UNIX, SOCK_STREAM, 0, sp)) { perror("socketpair"); return 2; }

    pid_t pid = fork();
    if (pid == 0) { close(sp[0]); child(sp[1], allow_port, deny_port); }

    close(sp[1]);
    int L = recv_fd(sp[0]);
    if (L < 0) { printf("PREREQ_FAIL no listener fd\n"); return 2; }

    struct seccomp_notif *n = calloc(1, sizeof *n);
    int allow_inj = -1;

    for (int i = 0; i < 2; i++) {
        /* the struct must be zeroed before every RECV; the kernel rejects it otherwise */
        memset(n, 0, sizeof *n);
        if (ioctl(L, SECCOMP_IOCTL_NOTIF_RECV, n)) { perror("NOTIF_RECV"); return 2; }
        struct sockaddr_in sa;
        memset(&sa, 0, sizeof sa);
        /* read the child's sockaddr out of its memory */
        char path[64];
        snprintf(path, sizeof path, "/proc/%d/mem", n->pid);
        int mem = open(path, O_RDONLY);
        if (mem < 0) { perror("open /proc/pid/mem"); return 2; }
        if (pread(mem, &sa, sizeof sa, (off_t)n->data.args[1]) != sizeof sa) {
            perror("pread sockaddr"); return 2;
        }
        close(mem);
        int port = ntohs(sa.sin_port);
        int allowed = (sa.sin_family == AF_INET && port == allow_port);
        printf("sup: notif nr=%d pid=%d target=127.0.0.1:%d -> %s\n",
               n->data.nr, n->pid, port, allowed ? "ALLOW" : "DENY");

        if (allowed) {
            int conn = socket(AF_INET, SOCK_STREAM, 0);
            if (connect(conn, (void *)&sa, sizeof sa)) { perror("sup connect"); return 2; }
            struct seccomp_notif_addfd af = {
                .id = n->id, .flags = SECCOMP_ADDFD_FLAG_SEND,
                .srcfd = conn, .newfd = 0, .newfd_flags = O_CLOEXEC,
            };
            int rc = ioctl(L, SECCOMP_IOCTL_NOTIF_ADDFD, &af);
            printf("sup: ADDFD(SEND) rc=%d errno=%d\n", rc, errno);
            if (rc > 0) allow_inj = rc;   /* rc is the new fd; af.newfd only when SETFD is set */
            close(conn);
        } else {
            struct seccomp_notif_resp resp = {
                .id = n->id, .val = 0, .error = -EACCES, .flags = 0,
            };
            int rc = ioctl(L, SECCOMP_IOCTL_NOTIF_SEND, &resp);
            printf("sup: NOTIF_SEND(-EACCES) rc=%d errno=%d\n", rc, errno);
        }
    }

    int rep[3] = {0};
    if (read(sp[0], rep, sizeof rep) != sizeof rep) { printf("no child report\n"); return 2; }
    int st; waitpid(pid, &st, 0);

    printf("\nverdicts:\n");
    check(rep[0] > 0, "allow leg: child connect returned an injected fd > 0");
    check(rep[1] == 2, "allow leg: child wrote 2 bytes on the injected fd");
    check(rep[2] == -EACCES, "deny leg: child connect returned EACCES");   /* stored negated */
    check(allow_inj > 0, "supervisor: ADDFD(SEND) returned a new fd");
    check(WIFEXITED(st) && WEXITSTATUS(st) == 0, "child exited 0");

    printf("\nS0 RESULT: %s (%d failure%s)\n", failures ? "FAIL" : "PASS",
           failures, failures == 1 ? "" : "s");
    return failures ? 1 : 0;
}
