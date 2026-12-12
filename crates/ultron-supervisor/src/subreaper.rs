use std::collections::HashSet;
use std::fs;
use std::io;
use std::sync::{Mutex, OnceLock};

static MANAGED_CHILDREN: OnceLock<Mutex<HashSet<u32>>> = OnceLock::new();
static REAPER_LOCK: Mutex<()> = Mutex::new(());

fn managed_children() -> &'static Mutex<HashSet<u32>> {
    MANAGED_CHILDREN.get_or_init(|| Mutex::new(HashSet::new()))
}

pub(crate) fn register_child(pid: u32) -> io::Result<()> {
    managed_children()
        .lock()
        .map_err(|_| io::Error::other("managed-child registry poisoned"))?
        .insert(pid);
    Ok(())
}

pub(crate) fn unregister_child(pid: u32) {
    if let Ok(mut children) = managed_children().lock() {
        children.remove(&pid);
    }
}

pub fn enable_child_subreaper() -> io::Result<()> {
    let result = unsafe {
        // Safety: Calls prctl(PR_SET_CHILD_SUBREAPER) to mark the current
        // process as a subreaper, so orphaned child processes are reparented
        // to it instead of init. Arguments beyond the first are zero, which
        // prctl ignores for this option.
        libc::prctl(libc::PR_SET_CHILD_SUBREAPER, 1, 0, 0, 0)
    };
    if result == -1 {
        return Err(io::Error::last_os_error());
    }
    Ok(())
}

pub fn reap_adopted_children(excluded: &HashSet<u32>) -> io::Result<Vec<u32>> {
    let _reaper_guard = REAPER_LOCK
        .lock()
        .map_err(|_| io::Error::other("child reaper lock poisoned"))?;
    let pid = std::process::id();
    let children_path = format!("/proc/{pid}/task/{pid}/children");
    let children = fs::read_to_string(children_path)?;
    let managed = managed_children()
        .lock()
        .map_err(|_| io::Error::other("managed-child registry poisoned"))?
        .clone();
    let mut reaped = Vec::new();

    for child in children
        .split_ascii_whitespace()
        .filter_map(|value| value.parse::<u32>().ok())
        .filter(|child| !excluded.contains(child) && !managed.contains(child))
    {
        let mut status = 0;
        let result = unsafe {
            // Safety: Calls waitpid(2) with WNOHANG|WUNTRACED on a managed child
            // PID to reap it without blocking. The PID comes from /proc/self/task/
            // self/children, which lists existing child processes. WNOHANG ensures
            // the call returns immediately if the child hasn't changed state.
            libc::waitpid(
                child as libc::pid_t,
                &mut status,
                libc::WNOHANG | libc::WUNTRACED,
            )
        };
        if result > 0 {
            if libc::WIFSTOPPED(status) {
                let killed = unsafe {
                    // Safety: Sends SIGKILL to a stopped child process to terminate
                    // it. The PID was observed from /proc, so it refers to a real
                    // process (or ESRCH if it already exited, which is handled).
                    libc::kill(child as libc::pid_t, libc::SIGKILL)
                };
                if killed == -1 {
                    let error = io::Error::last_os_error();
                    if error.raw_os_error() != Some(libc::ESRCH) {
                        return Err(error);
                    }
                }
                let waited = unsafe {
                    // Safety: Blocks on waitpid(2) to reap the killed child and
                    // collect its exit status, preventing a zombie.
                    libc::waitpid(child as libc::pid_t, &mut status, 0)
                };
                if waited == -1 {
                    let error = io::Error::last_os_error();
                    if error.raw_os_error() == Some(libc::ECHILD) {
                        continue;
                    }
                    return Err(error);
                }
            }
            reaped.push(child);
        } else if result == -1 {
            let error = io::Error::last_os_error();
            if error.raw_os_error() != Some(libc::ECHILD) {
                return Err(error);
            }
        }
    }

    Ok(reaped)
}
