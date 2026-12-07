# Owner Guide: Your `.deb` File, DistroBridge, and Stronger Control

Two plain answers the owner asked for, kept here so a new agent or chat can
reuse them. Technical detail is deliberately left out.

## 1. You downloaded a Debian `.deb` file. How does DistroBridge handle it?

> **Status (2026-12-05): DistroBridge is parked, not cancelled.** It is kept out
> of current work and will be picked up later. Nothing here is removed. Today,
> convert the package or unpack it (see `TLAUNCHER_ON_ARCH.md`); come back to
> this section when you want the container route again.

**What DistroBridge is:** a helper on your own Linux machine that decides whether
a package can run safely on your current system, or should run inside a small
private "mini Linux" (a container) instead of changing your real system.

**The safe order of steps:**

- **Step 1 — Look, don't touch.** `detect`, `inspect` and `compatibility` only
  read the package's label and requirements. They do not install, extract or run
  anything. This gives you a report saying `native`, `container`, `blocked` or
  `unknown`.
- **Step 2 — Prepare a sandbox (only if needed).** If the report says
  `container`, you create a private Debian environment once. It lives separately
  from your real system.
- **Step 3 — Install, with your approval.** The install step asks you before it
  does anything serious (downloading an image, creating a container, updating
  packages, installing). Your real system's packages and libraries are **not**
  changed.
- **Step 4 — Run it.** You start the app inside that private environment.

**Things you must know before trying it:**

- You need Linux with Python 3.10+ and a rootless container tool (Podman for
  Fedora-type packages; Podman or Docker for Debian). No sudo is used.
- The app downloads big container images the first time, so it needs internet and
  disk space.
- Only terminal-style apps are supported for running inside the sandbox today.
  Desktop apps, graphics acceleration, clipboard, sound beyond the opt-in
  PipeWire option, and X11 are **not** supported.
- A sandbox is a big safety improvement, not a perfect shield. Treat a package
  from an untrusted place as untrusted even inside it.
- The project calls itself a "preview". It has not passed full real-world
  testing on Debian and Fedora hosts yet.

**What not to do:** do not install the `.deb` directly on your real Debian
system with `dpkg`/`apt` just to see if it works. That is the exact change
DistroBridge exists to avoid.

## 2. How can this control repository become more powerful over your other repos?

**Already possible today (via GitHub workflows):** run commands in another repo,
copy files in or out, apply a set of file changes, run that repo's tests, and
open a pull request. Your central robot account (`ODP_PORTFOLIO_TOKEN`) does the
work.

**What real power needs, in plain terms:**

- **A gatekeeper, not a bypass.** Every action should pass this repo's rules
  first: which repo, which action, whose approval, and a stop if the repo changed
  since it was inspected. Without that, "more power" also means "more damage from
  one mistake".
- **A receipt for every action.** We keep the log of what was run, on what repo,
  with what result, so a new chat can continue without guessing.
- **Stopping duplicate work.** If two chats act on the same repo, one should back
  off. The repo already has a starting version of this ("leases") that needs to be
  wired into the workflows.
- **A safe sandbox for running other people's code.** Today it runs on GitHub's
  machines with full access to the robot account. That is the biggest real risk.
- **Rollback and recovery.** Every change should be reversible, and an unclear
  result should stop and ask a human instead of retrying blindly.
- **Approval before anything irreversible.** Merge, delete, change permissions,
  deploy — always human-approved. This is a deliberate brake, not a missing feature.

**Status of those steps after 2026-12-05:** step 1 (gatekeeper + receipts) and
step 2's foundation are in place: merges now go through a allowlist + lease +
checks gate, fleet workflows no longer auto-merge or blind force-push, and CI
fails if they come back. Steps 3-5 are still open.

**Ranked next steps (recommended order):**

1. Make centrally-dispatched actions go through the repo's own permission and
   approval checks, with a written receipt. *Biggest gain in power with less risk.*
2. Wire the existing lease (lock) system into the workflows so two chats cannot
   collide. *Cheap, removes a real failure.*
3. Add one-click "make a safe branch + draft pull request" for any repo, so a
   change is always easy to review and undo. *Most useful day to day.*
4. Then: shared tests, dependency checks, and a daily health summary for all repos.
5. Later: run untrusted code in a real isolated sandbox, not on a full-access
   runner.

**The brake to keep:** merge, deletion, permission changes and deployment stay
human-approved forever. More automation there would be more danger, not more power.
