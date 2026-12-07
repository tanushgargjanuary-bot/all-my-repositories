//! `connect(2)` supervision (§2.5, task 010b).
//!
//! # The property this module exists to provide
//!
//! Landlock cannot express "loopback only" — it matches ports, never addresses
//! (verified against `landlock(7)`: ABI 4 `NET_CONNECT_TCP` rules carry a port and no
//! address). So the address half of the network policy has to live in a
//! `SECCOMP_RET_USER_NOTIF` supervisor.
//!
//! A supervisor built on `SECCOMP_USER_NOTIF_FLAG_CONTINUE` is **not** a security
//! mechanism. The worker's `connect(2)` blocks inside the kernel; the supervisor reads
//! the sockaddr out of the worker's address space and allows it; the kernel then
//! performs the syscall using the address **as it is at that moment**, which the worker
//! may have rewritten while it was blocked. The kernel's own header says so
//! (`/usr/include/linux/seccomp.h`, the `SECCOMP_USER_NOTIF_FLAG_CONTINUE` comment):
//! *"It should be absolutely clear that this means that the seccomp notifier cannot be
//! used to implement a security policy."*
//!
//! So this module never sets that flag. Instead the supervisor performs the connect
//! itself — so the address that connects is the one the *supervisor* read and
//! validated — and transfers the connected socket into the worker with
//! `SECCOMP_IOCTL_NOTIF_ADDFD` + `SECCOMP_ADDFD_FLAG_SEND`, which installs the fd and
//! sets the worker's return value atomically.
//!
//! # Structure
//!
//! - [`connect::ConnectPolicy`] — the allowlist, as data.
//! - [`connect::seccomp_filter`] — builds the BPF program per worker class.
//! - [`connect::ConnectSupervisor`] — the notify loop.
//!
//! The flag is made *unrepresentable* rather than merely omitted: [`connect`] builds
//! every response through private constructors, and no public API accepts a flags
//! value. See `ConnectSupervisor::reply_error`.

pub mod connect;

pub use connect::{
    ConnectDecision, ConnectError, ConnectPolicy, ConnectStats, ConnectSupervisor, DeniedTarget,
    FilterMode, NotifSizes, PrereqFailure,
};
