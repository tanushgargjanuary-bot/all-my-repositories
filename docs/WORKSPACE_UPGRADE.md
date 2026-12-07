# From downgrade to upgrade: the workspace model

You pushed back, correctly. "More control when they become files" is a real want,
and my previous answer only explained why *one repository* is a bad idea. It did
not give you the thing you were actually asking for.

This document does. The short version:

> **You can have the control of a monorepo without the drawbacks of one, because
> almost all of that control comes from *layout and tooling*, not from shared git
> history.** The only thing a real merge adds is cross-project atomic commits —
> and that is one feature, not the package.

---

## 1. What "more control" breaks down into

| What you want | Needs a merge? | How the workspace gives it |
| --- | --- | --- |
| edit any project's file in one place | **no** | they are already folders on one disk |
| grep / search everything at once | **no** | `tools/workspace.py grep` — done |
| see every project's state in one view | **no** | `tools/workspace.py status` — done |
| one standard (AGENTS.md, CI, secret scan) everywhere | **no** | manifest + dispatch, partly existing |
| know which project depends on which | **no** | manifest + import scanning |
| one command to build/test a subset | **no** | manifest-driven runner |
| change a shared library and its caller together | **only for atomicity** | still possible; just two commits, or a local branch per project |
| atomic cross-project commit | **yes** | see §4 — do this only for coupled pairs |

So: one row out of eight needs a merge. That is why the merge is not the upgrade;
**the workspace is**, and the merge is a small optional add-on for specific pairs.

## 2. What is built now

`tools/workspace.py` — three commands, tested against real git repositories:

```bash
python tools/workspace.py manifest ~/workspace   # learn what is there, and record it
python tools/workspace.py status   ~/workspace   # one table, exit 4 if anything needs you
python tools/workspace.py grep     ~/workspace "some_call"   # search every project at once
```

`status` reports, per project: kind, branch, uncommitted files, drift against its
remote, whether it has CI, whether it has `AGENTS.md`, and its declared visibility
— with a note wherever something is *not* declared. `--strict` makes it an exit
code, so it can be a gate rather than a report.

Verified behaviour (from the tests, using throwaway real repositories):

- a folder that is not a git repo is **flagged, not crashed**;
- a project without `AGENTS.md` is flagged, because an agent working there will
  otherwise invent its own rules;
- a broken `.git` directory does not stop the scan of the others;
- regenerating `manifest.json` **keeps** visibility, owner and notes that only a
  human knows;
- a corrupt manifest is ignored, not fatal.

## 3. The manifest is the upgrade, not the merge

A directory of clones is just a folder. What makes it a **system** is one file
that states, for every project:

```json
{
  "path": "ultron",
  "name": "ULTRON",
  "visibility": "public",
  "owner": "owner",
  "notes": "the assistant; private credentials never leave the laptop"
}
```

Because it is a file in this repository, it is:

- **reviewable** — a change of visibility is a diff, not a surprise;
- **checkable** — `status --strict` fails when reality disagrees with the record;
- **authoritative for agents** — a new agent reads the manifest before touching
  anything, instead of guessing what is public.

That last one is the real control gain. Today an agent has to *discover* which
repos are public; with a manifest it *knows*, and a wrong guess becomes a test
failure rather than an incident. **This repo is private; the manifest states which
projects are public. That is exactly the separation a merged repo cannot express.**

## 4. If you still want atomic commits for a coupled pair

The legitimate case is a library and its consumer moving together. Then, and only
then:

- **`git subtree`** keeps both histories and lets one commit touch both;
- keep **one direction** (library inside consumer), never cycles;
- do it for **one pair**, live with it for a week, then decide about the next.

Never for: a public project into this private repo, anything over ~50 MB (your
`youtube-automation-pipeline` is 202 MB of media — it belongs in its own repo,
referenced, not copied), or a project you might want to hand to someone else.

## 5. Where this is heading (the actual "massive upgrade")

The workspace model unlocks things a monorepo does not, because each project keeps
its own identity while the hub sees all of them:

1. **One dashboard** — `workspace.py status --json` for every machine, one page.
2. **One standard, enforced** — the manifest says which projects must have CI and
   `AGENTS.md`; `status --strict` fails where they do not. Today that is advice;
   it becomes a gate.
3. **Cross-project answers** — "which of my projects import this abandoned
   library?", "which use the API key format I just changed?"
4. **Capability history per project** — the tracker from `AUTO_CHANNEL.md`, one
   snapshot per project, so "what changed everywhere this month" is one command.
5. **A safe place to experiment** — a project can be made public, forked, or
   deleted on its own. In a monorepo those become surgery.

Points 3 and 5 are the ones a merged repo cannot do at all.

## 6. Honest limits

- **Two clones of the same project** cannot both be edited safely; the workspace
  has no locking. One working copy per project is the rule.
- **Cross-project refactoring is two commits**, not one. That is the price, and it
  is small.
- **The manifest can lie** if nobody updates it. That is why `status --strict`
  compares it with the filesystem instead of trusting it.
- **This does not move any of your code.** Nothing is cloned, merged or deleted by
  these tools; they only read. Moving projects is a decision for you, and the
  recommendation in `MONOREPO_DECISION.md` still stands: hub, not merge, archive
  the dead ones.
