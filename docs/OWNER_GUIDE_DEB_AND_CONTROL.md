# Owner Guide: Your `.deb` File, and Stronger Control

Two plain answers the owner asked for, kept here so a new agent or chat can
reuse them. Technical detail is deliberately left out.

## 1. You downloaded a Debian `.deb` file. What now?

**Decision taken (2026-12-05): no DistroBridge, no container.** The owner moves
between Windows and Arch and switches systems when a program needs the other
one. That removes the thing that created the complications below.

**The honest order of steps:**

- **Step 1 — Look, don't touch.** Run the read-only report. It reads the
  package's label, requirements and install scripts without installing,
  extracting or running anything. On Windows or Arch, same command.
- **Step 2 — Decide.** If the report says it ships install scripts, or needs
  libraries Arch does not have, converting it is still possible but you should
  expect to fix things by hand. If it needs a full Debian system, run it on a
  Debian or Ubuntu machine instead of forcing it onto Arch.
- **Step 3 — Convert, or unpack.** Convert to an Arch package when you want it
  installed properly and removable again in one command. Unpack it when you only
  want to try it without anything touching your system.
- **Step 4 — Remove it if it misbehaves.** An installed conversion is undone with
  one command; an unpacked one is undone by deleting a folder.

**What none of this gives you:** translated dependencies, install scripts, or a
guarantee the program works. Those are the real limits, and no tool has removed
them.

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
