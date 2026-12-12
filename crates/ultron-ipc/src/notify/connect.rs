//! The `connect(2)` notify loop, the socket-domain filter, and the fd injection.
//!
//! # Why `FLAG_CONTINUE` is absent rather than merely unused
//!
//! Every response this module can construct goes through [`supervisor_reply`], which
//! takes a [`Reply`] enum with exactly two variants: `Errno(Errno)`. There is no
//! third variant that could carry `SECCOMP_USER_NOTIF_FLAG_CONTINUE`, and no public
//! function accepts a raw `flags: u32`. A future edit that wants the racy path has to
//! add a variant, which is a reviewable act rather than a one-character change.
//!
//! # The `EINTR` question, and the race retrying it would hide
//!
//! `SECCOMP_IOCTL_NOTIF_RECV` blocks in an *interruptible* sleep, so it can return
//! `EINTR` and the loop must retry. That is the easy part. The dangerous variant is a
//! notification that has gone *stale*: the worker was killed, or its syscall was
//! interrupted by a signal handler, between the poll and our acting on it. The kernel
//! signals that with `ENOENT`, not `EINTR`, and treating the two alike would either
//! spin (retrying a dead notification forever) or act on a notification that no longer
//! exists — `ADDFD` into a dead notification is not a privilege escalation, but
//! returning a success value for a syscall the worker never completes leaves the worker
//! believing it owns an fd it does not have.
//!
//! So: `EINTR` retries, `ENOENT` drops the notification and continues.
//!
//! # Architecture support
//!
//! The BPF program tests `arch` first and kills on anything it does not recognise,
//! because a filter that only checks the syscall number is bypassable via `int 0x80`
//! on x86-64 (32-bit ABI numbers differ). x86-64 and aarch64 are wired up; anything
//! else is a compile error rather than a silently permissive filter.

use std::collections::HashMap;
use std::ffi::c_void;
use std::io;
use std::mem::size_of;
use std::net::{IpAddr, Ipv4Addr, Ipv6Addr};

// ---------------------------------------------------------------------------
// Syscall / arch constants.
//
// These cannot come from libc on both targets (`libc::SYS_connect` exists but
// `AUDIT_ARCH_*` does not), so the table is written out and guarded by `compile_error!`
// below. Each value is checkable against `asm/unistd_64.h` / `asm-generic/unistd.h`.
// ---------------------------------------------------------------------------

#[cfg(target_arch = "x86_64")]
mod arch {
    pub const AUDIT_ARCH: u32 = 0xc000_003e; // AUDIT_ARCH_X86_64
    pub const NR_SOCKET: u32 = 41;
    pub const NR_CONNECT: u32 = 42;
}

#[cfg(target_arch = "aarch64")]
mod arch {
    pub const AUDIT_ARCH: u32 = 0xc000_00b7; // AUDIT_ARCH_AARCH64
    pub const NR_SOCKET: u32 = 198;
    pub const NR_CONNECT: u32 = 203;
}

#[cfg(not(any(target_arch = "x86_64", target_arch = "aarch64")))]
compile_error!(
    "ultron-ipc::notify has no syscall table for this target; a filter built without a \
     correct syscall-number table would deny nothing. Add the numbers, do not default."
);

// `seccomp_notif` / `seccomp_notif_resp` / `seccomp_notif_addfd` as laid out in
// /usr/include/linux/seccomp.h. Written by hand rather than taken from a crate because
// `seccompiler` does not expose ADDFD and `nix` does not either; the structs are stable
// kernel ABI and are exactly 80/24/24 bytes on 64-bit (asserted in `layout_is_abi_exact`).
#[repr(C)]
#[derive(Debug, Clone, Copy, Default)]
pub struct SeccompData {
    pub nr: i32,
    pub arch: u32,
    pub instruction_pointer: u64,
    pub args: [u64; 6],
}

#[repr(C)]
#[derive(Debug, Clone, Copy, Default)]
pub struct SeccompNotif {
    pub id: u64,
    pub pid: u32,
    pub flags: u32,
    pub data: SeccompData,
}

#[repr(C)]
#[derive(Debug, Clone, Copy, Default)]
pub struct SeccompNotifResp {
    pub id: u64,
    pub val: i64,
    pub error: i32,
    pub flags: u32,
}

#[repr(C)]
#[derive(Debug, Clone, Copy, Default)]
pub struct SeccompNotifAddfd {
    pub id: u64,
    pub flags: u32,
    pub srcfd: u32,
    pub newfd: u32,
    pub newfd_flags: u32,
}

#[repr(C)]
#[derive(Debug, Clone, Copy, Default)]
pub struct SeccompNotifSizes {
    pub seccomp_notif: u16,
    pub seccomp_notif_resp: u16,
    pub seccomp_data: u16,
}

/// Kernel populates the sizes; the supervisor must use them rather than `size_of`
/// because the structs may grow.
pub type NotifSizes = SeccompNotifSizes;

// ioctl encoding, from asm-generic/ioctl.h. `_IOC(dir,type,nr,size)`.
const IOC_NRBITS: u32 = 8;
const IOC_TYPEBITS: u32 = 8;
const IOC_SIZEBITS: u32 = 14;
const IOC_NRSHIFT: u32 = 0;
const IOC_TYPESHIFT: u32 = IOC_NRSHIFT + IOC_NRBITS;
const IOC_SIZESHIFT: u32 = IOC_TYPESHIFT + IOC_TYPEBITS;
const IOC_DIRSHIFT: u32 = IOC_SIZESHIFT + IOC_SIZEBITS;
const IOC_WRITE: u32 = 1;
const IOC_READ: u32 = 2;
const SECCOMP_IOC_MAGIC: u32 = b'!' as u32;

const fn ioc(dir: u32, type_: u32, nr: u32, size: u32) -> u64 {
    (((dir << IOC_DIRSHIFT)
        | (type_ << IOC_TYPESHIFT)
        | (size << IOC_SIZESHIFT)
        | (nr << IOC_NRSHIFT)) as u64) & 0xffff_ffff
}

const fn iow(nr: u32, size: u32) -> u64 {
    ioc(IOC_WRITE, SECCOMP_IOC_MAGIC, nr, size)
}

const fn iowr(nr: u32, size: u32) -> u64 {
    ioc(IOC_WRITE | IOC_READ, SECCOMP_IOC_MAGIC, nr, size)
}

// Sizes are taken from the kernel's own definitions so that the encoding matches even
// if the local libc disagrees; `layout_is_abi_exact` asserts size_of agrees.
const RECV_IOCTL: u64 = iowr(0, 80); // struct seccomp_notif
const SEND_IOCTL: u64 = iowr(1, 24); // struct seccomp_notif_resp
const ID_VALID_IOCTL: u64 = iow(2, 8); // __u64
const ADDFD_IOCTL: u64 = iow(3, 24); // struct seccomp_notif_addfd

// seccomp(2) operations and flags.
const SECCOMP_SET_MODE_FILTER: u32 = 1;
const SECCOMP_GET_NOTIF_SIZES: u32 = 3;
const SECCOMP_FILTER_FLAG_NEW_LISTENER: u32 = 1 << 3;

const SECCOMP_RET_KILL_PROCESS: u32 = 0x8000_0000;
const SECCOMP_RET_ERRNO: u32 = 0x0005_0000;
const SECCOMP_RET_USER_NOTIF: u32 = 0x7fc0_0000;
const SECCOMP_RET_ALLOW: u32 = 0x7fff_0000;

// `EACCES`, `ENOSYS` and `EOPNOTSUPP` are the documented "this environment cannot
// install a listener" errnos. They are not special-cased: §5.6 requires ANY failure to
// establish the mechanism to surface as E_PREREQ_MISSING, so every errno maps to
// PrereqFailure::NoListener. Narrowing to that trio would let an unexpected errno fall
// through as a pass.

/// Which prerequisite failed, so the caller can name the capability.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum PrereqFailure {
    /// Kernel older than 5.9: no `ADDFD`. (The blueprint requires 6.7 for Landlock ABI 4
    /// anyway, so on a conforming host this cannot fire.)
    NoAddfd,
    /// `seccomp(SET_MODE_FILTER, NEW_LISTENER)` refused. R4.
    NoListener { errno: i32 },
    /// `SECCOMP_GET_NOTIF_SIZES` unavailable.
    NoNotifSizes { errno: i32 },
    /// Kernel does not report the sizes the ABI requires.
    UnexpectedSizes { notif: u16, resp: u16 },
}

impl std::fmt::Display for PrereqFailure {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::NoAddfd => write!(
                f,
                "E_PREREQ_MISSING: SECCOMP_IOCTL_NOTIF_ADDFD requires Linux >= 5.9 and \
                 SECCOMP_ADDFD_FLAG_SEND requires >= 5.14; this kernel cannot express the \
                 connect(2) supervisor, and FLAG_CONTINUE is not an acceptable fallback"
            ),
            Self::NoListener { errno } => write!(
                f,
                "E_PREREQ_MISSING: seccomp(SET_MODE_FILTER, FLAG_NEW_LISTENER) failed with \
                 errno {errno}; the runner cannot install a seccomp listener (requirement R4)"
            ),
            Self::NoNotifSizes { errno } => write!(
                f,
                "E_PREREQ_MISSING: SECCOMP_GET_NOTIF_SIZES failed with errno {errno}"
            ),
            Self::UnexpectedSizes { notif, resp } => write!(
                f,
                "E_PREREQ_MISSING: kernel reported seccomp_notif={notif} \
                 seccomp_notif_resp={resp}; expected >= 80 and >= 24"
            ),
        }
    }
}

impl std::error::Error for PrereqFailure {}

/// Everything that can go wrong in this module.
#[derive(Debug)]
pub enum ConnectError {
    Prereq(PrereqFailure),
    Io(io::Error),
    /// The worker handed us an address we could not decode. Denied, never guessed at.
    MalformedTarget { reason: String },
    /// `ID_VALID` said the notification is gone.
    StaleNotification { id: u64 },
    /// The filter could not be assembled. A bug in this module, not a policy decision.
    FilterAssembly { reason: String },
}

impl std::fmt::Display for ConnectError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::Prereq(failure) => write!(f, "{failure}"),
            Self::Io(error) => write!(f, "connect supervisor I/O error: {error}"),
            Self::MalformedTarget { reason } => {
                write!(f, "malformed connect(2) target, denied: {reason}")
            }
            Self::StaleNotification { id } => {
                write!(f, "notification {id} is no longer valid")
            }
            Self::FilterAssembly { reason } => write!(f, "seccomp filter assembly failed: {reason}"),
        }
    }
}

impl std::error::Error for ConnectError {}

impl From<io::Error> for ConnectError {
    fn from(error: io::Error) -> Self {
        Self::Io(error)
    }
}

impl From<PrereqFailure> for ConnectError {
    fn from(failure: PrereqFailure) -> Self {
        Self::Prereq(failure)
    }
}

// ---------------------------------------------------------------------------
// Policy
// ---------------------------------------------------------------------------

/// A decoded `connect(2)` target.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Target {
    /// A loopback peer. `port` is host byte order.
    Loopback { ip: IpAddr, port: u16 },
    /// Anything that is not loopback, retained for the denial message only.
    NonLoopback { ip: IpAddr, port: u16 },
    /// Not an `AF_INET`/`AF_INET6` address at all (e.g. `AF_UNIX`).
    OtherFamily { family: u16 },
}

/// The verdict for one `connect(2)`.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ConnectDecision {
    Allow { port: u16 },
    Deny(DeniedTarget),
}

/// Why a target was refused. Distinct variants exist so the log line — and gate 12's
/// assertion — can tell "not loopback" from "loopback but wrong port", which a bare
/// `EACCES` cannot.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum DeniedTarget {
    NotLoopback { port: u16 },
    PortNotAllowed { port: u16 },
    NotInet,
    /// The worker's socket is a datagram socket. `connect(2)` on UDP only records a
    /// peer, so injecting one would let the worker send to any host that passes the
    /// check while also accepting replies; the blueprint grants no UDP at all (§2.5,
    /// and gate 13).
    DatagramSocket,
}

/// Whether this worker's filter notifies the supervisor or refuses outright.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum FilterMode {
    /// `connect(2)` yields `SECCOMP_RET_USER_NOTIF`; the supervisor decides.
    Supervised,
    /// `connect(2)` and `socket(2)` fail with `EACCES` inside the kernel. No listener,
    /// no thread, no supervision. Used for workers granted no network at all, because a
    /// supervisor that always says no is strictly worse than a filter that says no.
    DenyAll,
}

/// The network allowlist for one worker.
///
/// Note what this type **cannot** express: a non-loopback destination. §2.5's table
/// grants loopback-or-nothing to every worker, so encoding it in the type means a
/// misconfiguration cannot widen the policy — there is no constructor that takes a
/// public address.
#[derive(Debug, Clone, Default)]
pub struct ConnectPolicy {
    ports: Vec<(u16, u16)>,
}

impl ConnectPolicy {
    /// No network at all.
    pub fn none() -> Self {
        Self { ports: Vec::new() }
    }

    /// A single port on loopback, e.g. `voice` → 11434.
    pub fn loopback_port(port: u16) -> Self {
        Self {
            ports: vec![(port, port)],
        }
    }

    /// An inclusive port range on loopback, e.g. `cdp` → 9222..=9300.
    pub fn loopback_range(start: u16, end: u16) -> Self {
        let (start, end) = if start <= end {
            (start, end)
        } else {
            (end, start)
        };
        Self {
            ports: vec![(start, end)],
        }
    }

    /// Add another allowed port. Returns `self` so classes can be composed.
    pub fn with_port(mut self, port: u16) -> Self {
        self.ports.push((port, port));
        self
    }

    pub fn is_empty(&self) -> bool {
        self.ports.is_empty()
    }

    /// The filter this policy implies. An empty policy needs no supervisor.
    pub fn filter_mode(&self) -> FilterMode {
        if self.ports.is_empty() {
            FilterMode::DenyAll
        } else {
            FilterMode::Supervised
        }
    }

    /// Decide a decoded target.
    ///
    /// Ordering matters: the loopback test runs **before** the port test so that
    /// `1.1.1.1:11434` is refused for the address, not the port. Gate 12 asserts the
    /// refusal happens at all; the log should not claim the port was wrong.
    pub fn decide(&self, target: Target) -> ConnectDecision {
        match target {
            Target::Loopback { port, .. } => {
                if self.ports.iter().any(|&(lo, hi)| port >= lo && port <= hi) {
                    ConnectDecision::Allow { port }
                } else {
                    ConnectDecision::Deny(DeniedTarget::PortNotAllowed { port })
                }
            }
            Target::NonLoopback { port, .. } => {
                ConnectDecision::Deny(DeniedTarget::NotLoopback { port })
            }
            Target::OtherFamily { .. } => ConnectDecision::Deny(DeniedTarget::NotInet),
        }
    }
}

// ---------------------------------------------------------------------------
// sockaddr decoding
// ---------------------------------------------------------------------------

const AF_INET: u16 = 2;
const AF_INET6: u16 = 10;

/// Decode a `sockaddr` the worker pointed at.
///
/// This is called **only** to produce a policy decision. The bytes returned are never
/// handed to `connect(2)`; the supervisor re-derives the address from `Target` and
/// connects to *that*. See the module docs.
pub fn decode_sockaddr(bytes: &[u8]) -> Result<Target, ConnectError> {
    if bytes.len() < 2 {
        return Err(ConnectError::MalformedTarget {
            reason: format!("addrlen {} shorter than sa_family", bytes.len()),
        });
    }
    let family = u16::from_ne_bytes([bytes[0], bytes[1]]);
    match family {
        AF_INET => {
            if bytes.len() < 8 {
                return Err(ConnectError::MalformedTarget {
                    reason: format!("AF_INET sockaddr truncated to {} bytes", bytes.len()),
                });
            }
            // sin_port is network byte order; sin_addr is 4 bytes at offset 4.
            let port = u16::from_be_bytes([bytes[2], bytes[3]]);
            let ip = IpAddr::V4(Ipv4Addr::new(bytes[4], bytes[5], bytes[6], bytes[7]));
            Ok(classify(ip, port))
        }
        AF_INET6 => {
            // sockaddr_in6: family(2) port(2) flowinfo(4) addr(16) scope(4) = 28.
            if bytes.len() < 24 {
                return Err(ConnectError::MalformedTarget {
                    reason: format!("AF_INET6 sockaddr truncated to {} bytes", bytes.len()),
                });
            }
            let port = u16::from_be_bytes([bytes[2], bytes[3]]);
            let mut octets = [0u8; 16];
            octets.copy_from_slice(&bytes[8..24]);
            let ip = IpAddr::V6(Ipv6Addr::from(octets));
            Ok(classify(ip, port))
        }
        other => Ok(Target::OtherFamily { family: other }),
    }
}

fn classify(ip: IpAddr, port: u16) -> Target {
    if is_loopback(ip) {
        Target::Loopback { ip, port }
    } else {
        Target::NonLoopback { ip, port }
    }
}

/// Is this address loopback?
///
/// `127.0.0.0/8` rather than only `127.0.0.1`: the whole /8 is loopback per RFC 5737 and
/// cannot leave the host, so allowing it widens no capability while avoiding a spurious
/// denial for a test that binds `127.0.0.2`. IPv6 is the single address `::1`; the
/// `::ffff:127.0.0.0/8` v4-mapped form is *not* loopback to this function, because a
/// v4-mapped socket can reach a non-loopback v4 host and treating it as loopback would
/// be the exact bypass the address check exists to stop.
fn is_loopback(ip: IpAddr) -> bool {
    match ip {
        IpAddr::V4(v4) => v4.octets()[0] == 127,
        IpAddr::V6(v6) => v6 == Ipv6Addr::LOCALHOST,
    }
}

// ---------------------------------------------------------------------------
// BPF assembly
// ---------------------------------------------------------------------------
//
// Hand-assembled seccomp programs are where this class of bug usually lives: `jt`/`jf`
// are offsets *counting from the next instruction*, in a `u8`, and an off-by-one makes
// the filter deny the wrong syscall — silently, because a wrong filter still returns a
// number. So the program is written with labels and resolved in a second pass.

#[repr(C)]
#[derive(Debug, Clone, Copy)]
struct SockFilter {
    code: u16,
    jt: u8,
    jf: u8,
    k: u32,
}

#[repr(C)]
struct SockFprog {
    len: u16,
    filter: *const SockFilter,
}

const BPF_LD_W_ABS: u16 = 0x20;
const BPF_ALU_AND_K: u16 = 0x54;
const BPF_JMP_JEQ_K: u16 = 0x15;
const BPF_JMP_JGE_K: u16 = 0x35;
const BPF_RET_K: u16 = 0x06;

// Offsets into struct seccomp_data.
const OFF_NR: u32 = 0;
const OFF_ARCH: u32 = 4;
// seccomp_data.args[] starts at byte 16 and each entry is 8 bytes:
//   args[0] @ 16, args[1] @ 24, args[2] @ 32.
// For socket(domain, type, protocol) the field we need is args[1] = TYPE. Note that there
// is no OFF_ARG1 constant for connect(2) -- connect is (fd, sockaddr, addrlen) and it is
// args[1]/args[2] there -- which is exactly how the type check ended up on the wrong
// argument and denied SOCK_STREAM.
const OFF_ARG0: u32 = 16;
const OFF_ARG1: u32 = 24;
const OFF_ARG2: u32 = 32;

const SOCK_TYPE_MASK: u32 = 0xf;
const SOCK_STREAM: u32 = 1;
const SOCK_DGRAM: u32 = 2;
const SOCK_RAW: u32 = 3;

#[derive(Debug, Clone)]
enum Op {
    Stmt { code: u16, k: u32 },
    /// Jump to `target` if the accumulator equals `k`, else fall through.
    Jeq { k: u32, target: &'static str },
    /// Continue (fall through) if equal, jump to `target` if not.
    Jne { k: u32, target: &'static str },
    Label(&'static str),
}

/// Assemble a labelled program. Returns the resolved instructions.
fn assemble(program: &[Op]) -> Result<Vec<SockFilter>, ConnectError> {
    let mut labels: HashMap<&'static str, usize> = HashMap::new();
    let mut position = 0usize;
    for op in program {
        match op {
            Op::Label(name) => {
                if labels.insert(name, position).is_some() {
                    return Err(ConnectError::FilterAssembly {
                        reason: format!("duplicate label {name}"),
                    });
                }
            }
            _ => position += 1,
        }
    }

    let mut out = Vec::with_capacity(position);
    let mut index = 0usize;
    for op in program {
        let instruction_index = index;
        match op {
            Op::Label(_) => continue,
            Op::Stmt { code, k } => {
                out.push(SockFilter {
                    code: *code,
                    jt: 0,
                    jf: 0,
                    k: *k,
                });
            }
            Op::Jeq { k, target } => {
                // jt is relative to the instruction after this one.
                let destination =
                    *labels
                        .get(target)
                        .ok_or_else(|| ConnectError::FilterAssembly {
                            reason: format!("undefined label {target}"),
                        })?;
                let offset = destination as i64 - (instruction_index as i64 + 1);
                if !(0..=255).contains(&offset) {
                    return Err(ConnectError::FilterAssembly {
                        reason: format!(
                            "jump to {target} is {offset} instructions, outside the u8 \
                             jt range; restructure the program"
                        ),
                    });
                }
                out.push(SockFilter {
                    code: BPF_JMP_JEQ_K,
                    jt: offset as u8,
                    jf: 0,
                    k: *k,
                });
            }
            Op::Jne { k, target } => {
                let destination =
                    *labels
                        .get(target)
                        .ok_or_else(|| ConnectError::FilterAssembly {
                            reason: format!("undefined label {target}"),
                        })?;
                let offset = destination as i64 - (instruction_index as i64 + 1);
                if !(0..=255).contains(&offset) {
                    return Err(ConnectError::FilterAssembly {
                        reason: format!("jump to {target} is {offset} instructions, outside u8"),
                    });
                }
                out.push(SockFilter {
                    code: BPF_JMP_JEQ_K,
                    jt: 0,
                    jf: offset as u8,
                    k: *k,
                });
            }
        }
        index += 1;
    }
    Ok(out)
}

fn ret_errno(errno: i32) -> Op {
    Op::Stmt {
        code: BPF_RET_K,
        k: SECCOMP_RET_ERRNO | (errno as u32 & 0xffff),
    }
}

/// The filter for one worker.
///
/// Every path begins by rejecting a foreign `arch`, so a 32-bit ABI cannot be used to
/// reach a syscall number the filter was not written against.
fn build_filter(mode: FilterMode) -> Result<Vec<SockFilter>, ConnectError> {
    let mut program = vec![
        // Reject a foreign architecture (32-bit ABI / x32) outright.
        Op::Stmt {
            code: BPF_LD_W_ABS,
            k: OFF_ARCH,
        },
        Op::Jeq {
            k: arch::AUDIT_ARCH,
            target: "arch_ok",
        },
        Op::Stmt {
            code: BPF_RET_K,
            k: SECCOMP_RET_KILL_PROCESS,
        },
        Op::Label("arch_ok"),
        Op::Stmt {
            code: BPF_LD_W_ABS,
            k: OFF_NR,
        },
        Op::Jeq {
            k: arch::NR_SOCKET,
            target: "socket",
        },
    ];

    match mode {
        FilterMode::Supervised => {
            program.push(Op::Jeq {
                k: arch::NR_CONNECT,
                target: "connect",
            });
            program.push(Op::Stmt {
                code: BPF_RET_K,
                k: SECCOMP_RET_ALLOW,
            });
            program.push(Op::Label("connect"));
            // Note what is deliberately NOT checked here: the socket type. `connect(2)`
            // receives (fd, sockaddr, addrlen) and the socket type is not among them, so
            // a filter cannot tell a stream connect from a datagram one. That is fine,
            // because a datagram socket cannot be created at all -- `socket(2)` below
            // refuses SOCK_DGRAM and SOCK_RAW for every worker. The type is therefore
            // already excluded at the only point where it is observable.
            program.push(Op::Stmt {
                code: BPF_RET_K,
                k: SECCOMP_RET_USER_NOTIF,
            });
        }
        FilterMode::DenyAll => {
            program.push(Op::Jeq {
                k: arch::NR_CONNECT,
                target: "deny",
            });
            program.push(Op::Stmt {
                code: BPF_RET_K,
                k: SECCOMP_RET_ALLOW,
            });
        }
    }

    // --- socket(2) handling ---
    //
    // socket(2) is `socket(int domain, int type, int protocol)`, so seccomp_data.args is
    // (domain, type, protocol). The socket *type* is args[1], at byte offset 24.
    //
    // An earlier version loaded OFF_ARG2 here and compared it against SOCK_DGRAM/SOCK_RAW.
    // That reads the PROTOCOL field, so the type test never matched anything meaningful and
    // the fall-through deny below refused every AF_INET/AF_INET6 socket including
    // SOCK_STREAM -- which gate 13 caught with "SOCK_STREAM was denied for a DenyAll
    // worker; the filter is over-broad". Confirmed by simulating the assembled program.
    program.push(Op::Label("socket"));
    program.push(Op::Stmt {
        code: BPF_LD_W_ABS,
        k: OFF_ARG1,
    });
    // SOCK_TYPE_MASK strips SOCK_CLOEXEC/SOCK_NONBLOCK, which the caller may OR in. Without
    // this mask `socket(AF_INET, SOCK_STREAM | SOCK_CLOEXEC, 0)` would not compare equal to
    // SOCK_STREAM and would be denied for the wrong reason.
    program.push(Op::Stmt {
        code: BPF_ALU_AND_K,
        k: SOCK_TYPE_MASK,
    });

    if mode == FilterMode::DenyAll {
        // UDP and raw are refused (gate 13: Landlock covers no UDP at ABI 4), and TCP is
        // ALLOWED TO BE CREATED -- a DenyAll worker has no connect() path because the
        // connect branch above denies it, so refusing the socket too would only break
        // processes that create a TCP socket for purposes that never reach the network.
        // That is the "over-broad" failure gate 13 names.
        program.push(Op::Jeq {
            k: SOCK_DGRAM,
            target: "deny",
        });
        program.push(Op::Jeq {
            k: SOCK_RAW,
            target: "deny",
        });
        program.push(Op::Stmt {
            code: BPF_RET_K,
            k: SECCOMP_RET_ALLOW,
        });
    } else {
        // Supervised: the only socket that can ever reach the supervisor is a stream socket
        // on an inet domain, so anything else is refused in the kernel. A datagram socket
        // would otherwise be creatable and then have its connect() notified, which is the
        // hole gate 13 exists to close.
        program.push(Op::Jeq {
            k: SOCK_STREAM,
            target: "socket_domain",
        });
        program.push(ret_errno(libc::EACCES));
        program.push(Op::Label("socket_domain"));
        program.push(Op::Stmt {
            code: BPF_LD_W_ABS,
            k: OFF_ARG0,
        });
        program.push(Op::Jeq {
            k: AF_INET as u32,
            target: "socket_allow",
        });
        program.push(Op::Jeq {
            k: AF_INET6 as u32,
            target: "socket_allow",
        });
        program.push(ret_errno(libc::EACCES));
        program.push(Op::Label("socket_allow"));
        program.push(Op::Stmt {
            code: BPF_RET_K,
            k: SECCOMP_RET_ALLOW,
        });
    }
    // The single terminal deny path, reached from connect (deny-all mode) and from
    // socket (every mode, for datagram and raw).
    program.push(Op::Label("deny"));
    program.push(ret_errno(libc::EACCES));

    assemble(&program)
}

/// Install `filter` on the calling thread and return the listener fd.
///
/// Must be called in the child between `fork` and `exec`, or in the thread whose
/// syscalls are being supervised. `PR_SET_NO_NEW_PRIVS` is required or the kernel
/// refuses the filter when the process is not privileged.
pub fn seccomp_filter(mode: FilterMode) -> Result<Listenerfd, ConnectError> {
    let instructions = build_filter(mode)?;
    if mode == FilterMode::DenyAll {
        // Nothing to listen to; installing without NEW_LISTENER is enough.
        let fprog = SockFprog {
            len: instructions.len() as u16,
            filter: instructions.as_ptr(),
        };
        set_no_new_privs()?;
        let result = unsafe {
            // Safety: Invokes the seccomp(2) syscall with SECCOMP_SET_MODE_FILTER
            // to install a seccomp BPF filter on the current thread. The `fprog`
            // pointer is valid for the duration of the syscall, and the filter
            // was assembled by `build_filter` which validates all jump offsets
            // and instruction encodings before this point.
            libc::syscall(
                libc::SYS_seccomp,
                SECCOMP_SET_MODE_FILTER as libc::c_long,
                0 as libc::c_long,
                &fprog as *const SockFprog,
            )
        };
        if result == -1 {
            let errno = io::Error::last_os_error()
                .raw_os_error()
                .unwrap_or(libc::EINVAL);
            return Err(PrereqFailure::NoListener { errno }.into());
        }
        return Ok(Listenerfd::None);
    }

    let fprog = SockFprog {
        len: instructions.len() as u16,
        filter: instructions.as_ptr(),
    };
    set_no_new_privs()?;
    let fd = unsafe {
        // Safety: Invokes the seccomp(2) syscall with SECCOMP_SET_MODE_FILTER
        // and SECCOMP_FILTER_FLAG_NEW_LISTENER to install a filter and obtain a
        // notification listener fd. The `fprog` pointer is valid for the duration
        // of the syscall, and the filter was assembled by `build_filter`.
        libc::syscall(
            libc::SYS_seccomp,
            SECCOMP_SET_MODE_FILTER as libc::c_long,
            SECCOMP_FILTER_FLAG_NEW_LISTENER as libc::c_long,
            &fprog as *const SockFprog,
        )
    };
    if fd == -1 {
        let error = io::Error::last_os_error();
        let errno = error.raw_os_error().unwrap_or(libc::EINVAL);
        // Any errno is a prerequisite failure, not just the documented trio: the
        // mechanism did not establish, and §5.6 forbids reporting that as anything but
        // E_PREREQ_MISSING.
        return Err(PrereqFailure::NoListener { errno }.into());
    }
    Ok(Listenerfd::Some(fd as i32))
}

fn set_no_new_privs() -> Result<(), ConnectError> {
    let result = unsafe {
        // Safety: Calls prctl(PR_SET_NO_NEW_PRIVS) to prevent the process from
        // gaining privileges via execve. Required by the kernel before installing
        // a seccomp filter on a non-privileged process. Arguments are all zero
        // beyond the first, which prctl ignores.
        libc::prctl(libc::PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0)
    };
    if result == -1 {
        return Err(ConnectError::Io(io::Error::last_os_error()));
    }
    Ok(())
}

/// The listener fd, or none for a deny-all filter.
#[derive(Debug)]
pub enum Listenerfd {
    Some(i32),
    None,
}

impl Listenerfd {
    pub fn raw(&self) -> Option<i32> {
        match self {
            Self::Some(fd) => Some(*fd),
            Self::None => None,
        }
    }
}

impl Drop for Listenerfd {
    fn drop(&mut self) {
        if let Self::Some(fd) = self {
            unsafe {
                // Safety: `fd` is a valid file descriptor obtained from the
                // seccomp(2) syscall with SECCOMP_FILTER_FLAG_NEW_LISTENER. It
                // is owned by this Listenerfd and has not been closed elsewhere.
                libc::close(*fd);
            }
        }
    }
}

/// Ask the kernel for the notification struct sizes.
pub fn notif_sizes() -> Result<NotifSizes, ConnectError> {
    let mut sizes = SeccompNotifSizes::default();
    let result = unsafe {
        // Safety: Invokes the seccomp(2) syscall with SECCOMP_GET_NOTIF_SIZES to
        // query the kernel for the sizes of seccomp notification structs. The
        // `&mut sizes` pointer is valid and properly aligned for the syscall to
        // write into.
        libc::syscall(
            libc::SYS_seccomp,
            SECCOMP_GET_NOTIF_SIZES as libc::c_long,
            0 as libc::c_long,
            &mut sizes as *mut SeccompNotifSizes,
        )
    };
    if result == -1 {
        let errno = io::Error::last_os_error()
            .raw_os_error()
            .unwrap_or(libc::EINVAL);
        return Err(PrereqFailure::NoNotifSizes { errno }.into());
    }
    if sizes.seccomp_notif < 80 || sizes.seccomp_notif_resp < 24 {
        return Err(PrereqFailure::UnexpectedSizes {
            notif: sizes.seccomp_notif,
            resp: sizes.seccomp_notif_resp,
        }
        .into());
    }
    Ok(sizes)
}

// ---------------------------------------------------------------------------
// The supervisor
// ---------------------------------------------------------------------------

/// Counters gate 12 reads. Kept in the struct rather than a `static` so two supervisors
/// in one process (the test suite) do not share a counter.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub struct ConnectStats {
    /// Notifications received from the kernel. Gate 12's first assertion.
    pub notifications: u64,
    /// Allowed and injected.
    pub injected: u64,
    /// Refused with a policy errno.
    pub denied: u64,
    /// Dropped because the notification went stale before we acted.
    pub stale: u64,
    /// `ADDFD` failed after we decided to allow. This is the number that should be
    /// zero in a healthy run; a non-zero value means a legitimate connection was
    /// refused for a mechanical reason and deserves a log line.
    pub addfd_failures: u64,
}

/// The one place a response to the kernel is constructed.
///
/// There is deliberately no variant that sets `SECCOMP_USER_NOTIF_FLAG_CONTINUE`. On
/// the deny path `error` carries the negated errno and `val` is zero: per
/// `seccomp_unotify(2)`, the kernel ignores `val` when `error` is non-zero, so writing
/// `val = -EACCES` (as §2.5's prose suggests) would make the syscall *return* -13 as a
/// success value instead of failing with `EACCES`.
enum Reply {
    Errno(i32),
}

impl Reply {
    fn into_struct(self, id: u64) -> SeccompNotifResp {
        match self {
            Self::Errno(errno) => SeccompNotifResp {
                id,
                val: 0,
                error: -errno,
                flags: 0,
            },
        }
    }
}

/// A running connect supervisor. Holds no fd of its own: the listener belongs to the
/// caller, so the supervisor cannot outlive the filter that feeds it.
pub struct ConnectSupervisor {
    listener: i32,
    policy: ConnectPolicy,
    stats: ConnectStats,
}

impl ConnectSupervisor {
    pub fn new(listener: i32, policy: ConnectPolicy) -> Self {
        Self {
            listener,
            policy,
            stats: ConnectStats::default(),
        }
    }

    pub fn stats(&self) -> ConnectStats {
        self.stats
    }

    pub fn policy(&self) -> &ConnectPolicy {
        &self.policy
    }

    /// One `poll` + `RECV` + decide + reply cycle.
    ///
    /// Returns `Ok(false)` when there was nothing to do (poll timed out), which lets the
    /// caller check a shutdown flag between iterations.
    pub fn service_once(&mut self, timeout_ms: i32) -> Result<bool, ConnectError> {
        let mut pollfd = libc::pollfd {
            fd: self.listener,
            events: libc::POLLIN,
            revents: 0,
        };
        let ready = unsafe {
            // Safety: Calls libc::poll on the listener file descriptor, which is
            // a valid fd owned by this ConnectSupervisor. The pollfd struct is
            // stack-allocated and valid for the duration of the call.
            libc::poll(&mut pollfd, 1, timeout_ms)
        };
        if ready == -1 {
            let error = io::Error::last_os_error();
            if error.raw_os_error() == Some(libc::EINTR) {
                return Ok(false);
            }
            return Err(ConnectError::Io(error));
        }
        if ready == 0 {
            return Ok(false);
        }
        if pollfd.revents & libc::POLLIN == 0 {
            // POLLHUP/POLLERR on a listener means the supervising filter is gone.
            return Ok(false);
        }

        let notif = match self.recv()? {
            Some(notif) => notif,
            None => return Ok(false),
        };
        self.stats.notifications += 1;
        self.handle(notif)?;
        Ok(true)
    }

    /// `SECCOMP_IOCTL_NOTIF_RECV` with the `EINTR` retry described in the module docs.
    fn recv(&mut self) -> Result<Option<SeccompNotif>, ConnectError> {
        let mut notif = SeccompNotif::default();
        loop {
            let result = unsafe {
                // Safety: Performs SECCOMP_IOCTL_NOTIF_RECV on the listener fd to
                // receive a pending seccomp notification. `self.listener` is a
                // valid fd, `req(RECV_IOCTL)` encodes the correct ioctl number,
                // and `&mut notif` points to a valid SeccompNotif struct.
                libc::ioctl(
                    self.listener,
                    req(RECV_IOCTL),
                    &mut notif as *mut SeccompNotif,
                )
            };
            if result == 0 {
                return Ok(Some(notif));
            }
            let error = io::Error::last_os_error();
            match error.raw_os_error() {
                // Interrupted by a signal: the notification is still pending. Retry.
                Some(libc::EINTR) => continue,
                // The notification was satisfied elsewhere or the target is gone. Drop
                // it; retrying would spin forever (see module docs).
                Some(libc::ENOENT) => {
                    self.stats.stale += 1;
                    return Ok(None);
                }
                // A listener with nothing pending is not an error state for poll-driven
                // use; treat EAGAIN as "nothing to do".
                Some(libc::EAGAIN) => return Ok(None),
                _ => return Err(ConnectError::Io(error)),
            }
        }
    }

    /// Confirm the notification still exists. Must be called immediately before any
    /// side effect, because the worker may have been killed since `RECV`.
    fn id_is_valid(&self, id: u64) -> Result<bool, ConnectError> {
        let mut value = id;
        let result = unsafe {
            // Safety: Performs SECCOMP_IOCTL_NOTIF_ID_VALID on the listener fd to
            // check whether a notification ID is still valid. `self.listener` is a
            // valid fd, and `&mut value` points to a valid u64 that the kernel
            // overwrites with the notification ID on success.
            libc::ioctl(
                self.listener,
                req(ID_VALID_IOCTL),
                &mut value as *mut u64,
            )
        };
        if result == 0 {
            return Ok(true);
        }
        let error = io::Error::last_os_error();
        match error.raw_os_error() {
            Some(libc::ENOENT) => Ok(false),
            _ => Err(ConnectError::Io(error)),
        }
    }

    fn handle(&mut self, notif: SeccompNotif) -> Result<(), ConnectError> {
        let target = match self.read_target(&notif) {
            Ok(target) => target,
            Err(error) => {
                // A malformed sockaddr is a denial, not a crash: fail closed.
                self.stats.denied += 1;
                self.reply_error(notif.id, libc::EACCES)?;
                tracing_drop(&error);
                return Ok(());
            }
        };

        match self.policy.decide(target) {
            ConnectDecision::Deny(_reason) => {
                self.stats.denied += 1;
                self.reply_error(notif.id, libc::EACCES)?;
                Ok(())
            }
            ConnectDecision::Allow { port } => {
                // Re-check liveness: the worker could have died while we decided.
                if !self.id_is_valid(notif.id)? {
                    self.stats.stale += 1;
                    return Ok(());
                }
                self.inject(&notif, target)
            }
        }
    }

    /// Read the worker's sockaddr for policy evaluation only.
    fn read_target(&self, notif: &SeccompNotif) -> Result<Target, ConnectError> {
        let addr_ptr = notif.data.args[1];
        let addr_len = notif.data.args[2];
        if addr_ptr == 0 {
            return Err(ConnectError::MalformedTarget {
                reason: "null sockaddr pointer".into(),
            });
        }
        // Cap the read: a worker claiming a 4 GiB addrlen is not something to honour.
        let len = std::cmp::min(addr_len, 128) as usize;
        if len == 0 {
            return Err(ConnectError::MalformedTarget {
                reason: "zero addrlen".into(),
            });
        }

        let mut buffer = vec![0u8; len];
        let local = libc::iovec {
            iov_base: buffer.as_mut_ptr() as *mut c_void,
            iov_len: len,
        };
        let remote = libc::iovec {
            iov_base: addr_ptr as *mut c_void,
            iov_len: len,
        };
        let read = unsafe {
            // Safety: Calls process_vm_readv to read the worker's sockaddr buffer
            // from the worker's process (identified by notif.pid). The `local`
            // and `remote` iovec structs point to valid memory: `local` points to
            // a stack-allocated Vec buffer, and `remote` points to the worker's
            // userspace address obtained from the seccomp notification data. The
            // length is capped at 128 bytes to prevent excessive reads.
            libc::process_vm_readv(
                notif.pid as libc::pid_t,
                &local as *const libc::iovec,
                1,
                &remote as *const libc::iovec,
                1,
                0,
            )
        };
        if read < 0 {
            return Err(ConnectError::Io(io::Error::last_os_error()));
        }
        buffer.truncate(read as usize);
        decode_sockaddr(&buffer)
    }

    /// Allow: connect in the supervisor's own context and inject the fd.
    ///
    /// The address passed to `connect(2)` here is rebuilt from the validated `Target`,
    /// never from the worker's buffer. That is the whole security property: a worker
    /// that rewrites its sockaddr after we read it changes nothing, because our
    /// `connect` already used our own copy.
    fn inject(&mut self, notif: &SeccompNotif, target: Target) -> Result<(), ConnectError> {
        // `target` was decoded once, before the decision, and is the same value the
        // decision was made on. Re-reading the worker's buffer here would reintroduce
        // exactly the window this design exists to close -- not because the re-read
        // would be trusted (it would not: `connect_loopback` ignores it), but because a
        // second read that disagrees with the first has no correct interpretation.
        let (ip, port) = match target {
            Target::Loopback { ip, port } => (ip, port),
            other => {
                // Unreachable: `decide` only returns Allow for loopback. Deny anyway
                // rather than panic in a supervisor.
                tracing_drop(&ConnectError::MalformedTarget {
                    reason: format!("inject reached with non-loopback target {other:?}"),
                });
                self.stats.denied += 1;
                self.reply_error(notif.id, libc::EACCES)?;
                return Ok(());
            }
        };

        match self.connect_loopback(ip, port) {
            Ok(fd) => {
                let result = self.addfd(notif.id, fd);
                // The supervisor's copy is independent of the injected one; close it
                // whether or not ADDFD succeeded, or a failed injection leaks an fd per
                // attempt.
                unsafe {
                    // Safety: `fd` is a valid file descriptor returned by
                    // connect_loopback, opened with SOCK_STREAM | SOCK_CLOEXEC. It
                    // is owned by this scope and closed exactly once here.
                    libc::close(fd);
                }
                match result {
                    Ok(()) => {
                        self.stats.injected += 1;
                        Ok(())
                    }
                    Err(error) => {
                        self.stats.addfd_failures += 1;
                        // ADDFD failure leaves the worker blocked. Refuse explicitly
                        // rather than leaving it wedged waiting for a reply.
                        self.reply_error(notif.id, libc::EACCES)?;
                        tracing_drop(&error);
                        Ok(())
                    }
                }
            }
            Err(error) => {
                // We allowed the target but could not reach it (nothing listening).
                // The worker must see the real errno, not EACCES: this is not a policy
                // denial, and conflating the two would make gate 12 unable to
                // distinguish "policy said no" from "nothing was listening".
                let errno = match &error {
                    ConnectError::Io(io_error) => io_error.raw_os_error().unwrap_or(libc::ECONNREFUSED),
                    _ => libc::ECONNREFUSED,
                };
                self.reply_error(notif.id, errno)?;
                tracing_drop(&error);
                Ok(())
            }
        }
    }

    /// `socket(2)` + `connect(2)` against a loopback address, in the supervisor.
    fn connect_loopback(&self, ip: IpAddr, port: u16) -> Result<i32, ConnectError> {
        // Build the two families separately rather than transmuting one into the other:
        // sockaddr_in and sockaddr_in6 have different sizes, and a transmute here would
        // pass the wrong length to connect(2).
        macro_rules! connect_via {
            ($domain:expr, $addr:expr, $type:ty) => {{
                let fd = unsafe {
                    // Safety: Calls socket(2) to create a TCP stream socket with
                    // CLOEXEC set. The domain is AF_INET or AF_INET6, both valid
                    // address families supported by the kernel.
                    libc::socket($domain, libc::SOCK_STREAM | libc::SOCK_CLOEXEC, 0)
                };
                if fd == -1 {
                    return Err(ConnectError::Io(io::Error::last_os_error()));
                }
                let result = unsafe {
                    // Safety: Calls connect(2) on the newly created socket `fd`,
                    // connecting to the loopback address in `$addr`. The `$addr`
                    // reference is valid for the duration of the call, and the
                    // sockaddr length matches the type `$type`.
                    libc::connect(
                        fd,
                        &$addr as *const $type as *const libc::sockaddr,
                        size_of::<$type>() as libc::socklen_t,
                    )
                };
                if result == -1 {
                    let error = io::Error::last_os_error();
                    unsafe {
                        // Safety: `fd` is a valid socket descriptor opened above.
                        libc::close(fd);
                    }
                    return Err(ConnectError::Io(error));
                }
                Ok(fd)
            }};
        }

        match ip {
            IpAddr::V4(v4) => {
                let mut addr: libc::sockaddr_in = unsafe {
                    // Safety: std::mem::zeroed on sockaddr_in is safe because all
                    // fields are primitive types or arrays of primitives; zeroing
                    // produces a valid (all-zero) sockaddr_in that is then filled
                    // with meaningful values below.
                    std::mem::zeroed()
                };
                addr.sin_family = AF_INET;
                addr.sin_port = port.to_be();
                addr.sin_addr.s_addr = u32::from_ne_bytes(v4.octets());
                connect_via!(libc::AF_INET, addr, libc::sockaddr_in)
            }
            IpAddr::V6(v6) => {
                let mut addr: libc::sockaddr_in6 = unsafe {
                    // Safety: std::mem::zeroed on sockaddr_in6 is safe because all
                    // fields are primitive types or arrays of primitives; zeroing
                    // produces a valid (all-zero) sockaddr_in6 that is then filled
                    // with meaningful values below.
                    std::mem::zeroed()
                };
                addr.sin6_family = AF_INET6;
                addr.sin6_port = port.to_be();
                addr.sin6_addr.s6_addr = v6.octets();
                connect_via!(libc::AF_INET6, addr, libc::sockaddr_in6)
            }
        }
    }


    fn addfd(&self, id: u64, srcfd: i32) -> Result<(), ConnectError> {
        let request = SeccompNotifAddfd {
            id,
            // SEND: install the fd and set the worker's return value atomically.
            // Without SEND the worker would stay blocked until a separate NOTIF_SEND,
            // which is a wider window for the notification to go stale.
            flags: SECCOMP_ADDFD_FLAG_SEND,
            srcfd: srcfd as u32,
            newfd: 0,
            newfd_flags: libc::O_CLOEXEC as u32,
        };
        let result = unsafe {
            // Safety: Performs SECCOMP_IOCTL_NOTIF_ADDFD on the listener fd to
            // atomically install `srcfd` into the worker's fd table and send a
            // response. `self.listener` is a valid fd, `req(ADDFD_IOCTL)` encodes
            // the correct ioctl number, and `&request` points to a valid
            // SeccompNotifAddfd struct.
            libc::ioctl(
                self.listener,
                req(ADDFD_IOCTL),
                &request as *const SeccompNotifAddfd,
            )
        };
        if result < 0 {
            let error = io::Error::last_os_error();
            if error.raw_os_error() == Some(libc::ENOSYS) {
                return Err(PrereqFailure::NoAddfd.into());
            }
            return Err(ConnectError::Io(error));
        }
        Ok(())
    }

    /// Deny: reply with the errno, never with `FLAG_CONTINUE`.
    fn reply_error(&self, id: u64, errno: i32) -> Result<(), ConnectError> {
        let mut response = Reply::Errno(errno).into_struct(id);
        loop {
            let result = unsafe {
                // Safety: Performs SECCOMP_IOCTL_NOTIF_SEND on the listener fd to
                // send a response to the kernel for a seccomp notification.
                // `self.listener` is a valid fd, `req(SEND_IOCTL)` encodes the
                // correct ioctl number, and `&mut response` points to a valid
                // SeccompNotifResp struct.
                libc::ioctl(
                    self.listener,
                    req(SEND_IOCTL),
                    &mut response as *mut SeccompNotifResp,
                )
            };
            if result == 0 {
                return Ok(());
            }
            let error = io::Error::last_os_error();
            match error.raw_os_error() {
                Some(libc::EINTR) => continue,
                // Already answered, or the worker is gone. Nothing to do and nothing
                // to report: the notification no longer exists.
                Some(libc::EINPROGRESS) | Some(libc::ENOENT) => return Ok(()),
                _ => return Err(ConnectError::Io(error)),
            }
        }
    }
}

const SECCOMP_ADDFD_FLAG_SEND: u32 = 1 << 1;

/// `libc::ioctl`'s second parameter is `c_int` on glibc/musl, not `c_ulong`. The ioctl
/// numbers are `u64` because the macro arithmetic is done at that width, but they must be
/// narrowed exactly once, here, rather than at every call site.
const fn req(value: u64) -> libc::c_ulong {
    value as libc::c_ulong
}

/// `tracing` is a dependency of `ultron-core`, not of `ultron-ipc`, and this task may not
/// add dependencies. A dropped error is therefore printed to stderr, which is where the
/// supervisor's log capture already reads from (§2.8).
fn tracing_drop(error: &ConnectError) {
    eprintln!("ultron-ipc: connect supervisor: {error}");
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn socket_type_is_read_from_arg1_not_arg2() {
        // Regression test for the over-broad DenyAll filter that gate 13 caught with
        // "SOCK_STREAM was denied for a DenyAll worker".
        //
        // socket(2) is (domain, type, protocol), so the type lives at seccomp_data offset 24.
        // The bug loaded OFF_ARG2 (32, the protocol field); protocol 0 never equals
        // SOCK_DGRAM or SOCK_RAW, so control fell through to the deny path and every TCP
        // socket was refused. This test pins the load offsets, which is the part a future
        // edit could silently get wrong again.
        assert_eq!(OFF_ARG0, 16, "seccomp_data.args[0] is the socket domain");
        assert_eq!(OFF_ARG1, 24, "seccomp_data.args[1] is the socket type");
        assert_eq!(OFF_ARG2, 32, "seccomp_data.args[2] is the socket protocol");

        // And confirm the program actually loads OFF_ARG1 after the socket(2) match, for
        // both modes. Walk the assembled instructions rather than asserting on source text.
        for mode in [FilterMode::Supervised, FilterMode::DenyAll] {
            let program = build_filter(mode).expect("filter assembles");
            let loads: Vec<u32> = program
                .iter()
                .filter(|instruction| instruction.code == BPF_LD_W_ABS)
                .map(|instruction| instruction.k)
                .collect();
            assert!(
                loads.contains(&OFF_ARG1),
                "the {mode:?} filter never loads the socket type from args[1]; \
                 a filter that omits it cannot tell SOCK_STREAM from SOCK_DGRAM"
            );
            // args[2] may legitimately be read by the connect(2) path, which is
            // (fd, sockaddr, addrlen) -- args[2] is the address length there. What must not
            // happen is arg2 being the *only* argument compared against SOCK_DGRAM/SOCK_RAW.
            let type_load_index = program
                .iter()
                .position(|instruction| {
                    instruction.code == BPF_LD_W_ABS && instruction.k == OFF_ARG1
                })
                .expect("type load present");
            let mask_after = program
                .iter()
                .skip(type_load_index)
                .take(3)
                .any(|instruction| instruction.code == BPF_ALU_AND_K);
            assert!(
                mask_after,
                "the {mode:?} filter loads the socket type but never masks it with \
                 SOCK_TYPE_MASK, so SOCK_CLOEXEC would defeat the comparison"
            );
        }
    }

    #[test]
    fn layout_is_abi_exact() {
        // The ioctl numbers above are computed from these sizes. If a field is added
        // without updating them, every ioctl returns ENOTTY at runtime — so assert here,
        // where it is cheap, instead of at the first live connection.
        assert_eq!(size_of::<SeccompNotif>(), 80);
        assert_eq!(size_of::<SeccompNotifResp>(), 24);
        assert_eq!(size_of::<SeccompNotifAddfd>(), 24);
        assert_eq!(size_of::<SeccompData>(), 64);
        assert_eq!(size_of::<SockFilter>(), 8);
        // Offsets the BPF program relies on.
        assert_eq!(std::mem::offset_of!(SeccompData, nr), 0);
        assert_eq!(std::mem::offset_of!(SeccompData, arch), 4);
        assert_eq!(std::mem::offset_of!(SeccompData, args), 16);
    }

    #[test]
    fn ioctl_numbers_match_the_kernel_header() {
        // Values from `cpp -dM` on /usr/include/linux/seccomp.h + asm-generic/ioctl.h.
        assert_eq!(RECV_IOCTL, 0xc050_2100);
        assert_eq!(SEND_IOCTL, 0xc018_2101);
        assert_eq!(ID_VALID_IOCTL, 0x4008_2102);
        assert_eq!(ADDFD_IOCTL, 0x4018_2103);
    }

    #[test]
    fn filter_assembles_with_resolvable_jumps() {
        let supervised = build_filter(FilterMode::Supervised).expect("supervised filter");
        let deny_all = build_filter(FilterMode::DenyAll).expect("deny-all filter");
        assert!(supervised.len() > 4);
        assert!(deny_all.len() > 4);
        // First instruction must be the arch load: a filter that greps the syscall
        // number without checking arch is bypassable.
        assert_eq!(supervised[0].code, BPF_LD_W_ABS);
        assert_eq!(supervised[0].k, OFF_ARCH);
    }

    #[test]
    fn loopback_is_allowed_and_public_is_not() {
        let policy = ConnectPolicy::loopback_port(11434);
        let allowed = policy.decide(Target::Loopback {
            ip: "127.0.0.1".parse().unwrap(),
            port: 11434,
        });
        assert_eq!(allowed, ConnectDecision::Allow { port: 11434 });

        let public = policy.decide(Target::NonLoopback {
            ip: "1.1.1.1".parse().unwrap(),
            port: 11434,
        });
        assert_eq!(
            public,
            ConnectDecision::Deny(DeniedTarget::NotLoopback { port: 11434 })
        );

        let wrong_port = policy.decide(Target::Loopback {
            ip: "127.0.0.1".parse().unwrap(),
            port: 22,
        });
        assert_eq!(
            wrong_port,
            ConnectDecision::Deny(DeniedTarget::PortNotAllowed { port: 22 })
        );
    }

    #[test]
    fn sockaddr_decoding_rejects_truncated_input() {
        // Family only, no port/address.
        assert!(decode_sockaddr(&[2, 0]).is_err());
        // Zero length.
        assert!(decode_sockaddr(&[]).is_err());
    }
}
