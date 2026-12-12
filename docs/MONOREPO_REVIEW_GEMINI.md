# Independent review of the monorepo decision: what it changed

The owner asked a second model (Gemini) to judge the monorepo call with no prior
context, using `DECISION_PROMPT_MONOREPO.md`. This records the verdict, what it
changed here, and — more usefully — where the review itself was wrong.

## Verdict received

- **Option B (workspace model), confidence 99%.**
- Score totals: merge 11, workspace 17, hybrid 15. A merge wins **only** on atomic
  cross-project commits (#8) and natively on one-standard CI (#4); it loses entirely
  on per-project visibility/fork/delete (#7).
- **"Massive upgrade" was rejected as the right phrase.** Its argument: the tooling
  must maintain itself, or the owner has swapped a folder of repos for a ledger of
  repos. It named **auto-discovery** as the single change that would earn the phrase.
- It listed three flip conditions: visibility converges (everything private), the
  ~200 MB media leaves git history, or atomic cross-repo commits become a weekly
  habit.

## What that changed here (both were real gaps)

**1. Auto-discovery — now built, as `sync`.**

```bash
python tools/workspace.py sync PATH     # manifest from evidence, not from memory
```

It reads name, visibility, size and last push from the GitHub CLI, keys them to each
local project by its `.git` remote, and writes the manifest. Owner and notes stay a
human's to set. Stale projects (no push in 180 days) are flagged, so the
archive-dead-repos list writes itself.

Two defects were found *by running it*, not by reading it:

- `gh repo list @me --limit 500` returned **`[]` with exit code 0** in this
  environment. Taken at face value that would have marked all 30 projects
  "undeclared" and called it a fact. An empty list is now treated as **unknown**,
  never as "no repositories", and the summary says so out loud.
- The owner is now read from the projects' own remotes, because `@me` is exactly
  the account that can answer emptily. Silent misattribution is worse than an error.

**2. The maintenance objection — answered by subtraction, not by argument.**

The review is right that a bespoke script plus a hand-kept manifest is a chore. The
answer is not to promise discipline; it is to remove the work: `sync` regenerates
the machine facts, and only two fields per project (owner, notes) are ever a human's
to type. Anything the tools cannot prove is written as `undeclared` and surfaced by
`status --strict` as exit code 4 — so forgetting is loud, not silent.

## Where the review was wrong (stated plainly)

- **"Option A is fundamentally impossible."** It is not. It is *worse*, for reasons
  this repository measured (visibility split, ~200 MB media, blast radius). A merge
  with the media extracted and the projects made private is entirely possible; it
  just costs the open-source work and reversibility. Overstating the case makes the
  argument easier to dismiss, not stronger.
- **"You must then bump dependency pins in every consumer."** Nothing in this
  portfolio has published dependencies with pins across repositories; the shared
  code is copied or referenced by URL. The friction described is real in npm/pip
  monorepos and absent here.
- **Score table errors:** #9 and #10 appear twice (as the reviewer's own added rows
  and inside the totals), and the hybrid was credited 2 for atomic commits, which a
  `git subtree` pair gives only partially. Totals should be treated as ordering, not
  arithmetic.

## What survives

The conclusion survives both attacks, and the phrase "massive upgrade" still does not
apply yet — it is earned when the manifest is populated for all 30 projects and
`status --strict` runs as a gate. That step is now one command, which was the whole
point of the review.
