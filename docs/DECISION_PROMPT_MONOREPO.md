# Decision prompt: should this 30-repository portfolio become one monorepo?

Status: copy-paste ready. This file is written **to be given to another AI model
that has no context** beyond what is written here. Send it whole; do not summarise
it first. The facts below were measured on 2026-12-05; the reasoning and the
requested output format are at the end.

---

You are a senior software architect and engineering manager. You are being asked
to arbitrate a real decision for a solo developer. You have no access to the code
and no other context: everything you need is in this brief. Do not assume missing
details; where you need a fact that is not stated, name the assumption explicitly
and say how much the answer depends on it.

Do not flatter the owner and do not flatter the assistant whose conclusion is
described at the end. If the conclusion is wrong, say so and show the reasoning.
If it is right, say what would still have to be true for it to stay right.

## 1. The situation

- One developer, working alone, on a Windows laptop. Occasionally a Linux
  sandbox/VM. Not a team. No customers, no multi-tenancy, no paid infrastructure.
- 30 GitHub repositories: **29 public, 1 private**.
- Total size on disk: **≈ 224.7 MB**. The size is very unevenly distributed:

  | Repository | Size | What it is |
  |---|---|---|
  | `youtube-automation-pipeline` | ≈ 198–202 MB | 24/7 RTMP video streamer; the bulk is media |
  | `win2lin` | ≈ 10.5 MB | Windows-to-Linux related tooling |
  | `ULTRON---AGI-like-JARVIS` | ≈ 9 MB | a personal voice-assistant program |
  | remaining 27 repositories | small | tools, experiments, notes, small apps |

- The **one private repository** is `all-my-repositories`. It is a control plane /
  hub: it holds policy, tooling, agent instructions, workflows that operate *on*
  the other repositories, and documentation. It is deliberately private because it
  contains the decisions about what else is public.
- The other 29 repositories are the actual products and experiments. Each has its
  own history, CI, README, issues. Most are small; several are dormant.
- The owner's stated goal, verbatim in meaning: **"I want all the other repos
  directly inside this one, and the rest deleted."** The motivation is *control*:
  fewer places to look, everything as files in one place, and an agent that cannot
  get confused about where things are.

## 2. What "more control" was decomposed into

Before the decision, the desire was broken into eight concrete wants and each was
checked against the question "does this actually require shared git history?"

| # | Want | Requires one merged repository? |
|---|---|---|
| 1 | Edit any project's file in one place on disk | No — they are already folders on one disk |
| 2 | Search every project at once, with attribution | No — a search tool over folders |
| 3 | See every project's state in one view | No — a status tool over folders |
| 4 | One enforced standard (CI, agent rules, secret scan) everywhere | No — a manifest + a gate |
| 5 | Know which project depends on which | No — a manifest + import scanning |
| 6 | One command to build/test a subset | No — a manifest-driven runner |
| 7 | Be able to make one project public, forked, or deleted on its own | No — and a merge actively *destroys* this |
| 8 | Commit one change across two projects atomically (one commit, one revert) | **Yes** |

Only want #8 requires a merge. Want #7 is *violated* by a merge.

## 3. The three candidate options

**Option A — full monorepo (what the owner originally asked for).**
Copy all 30 repositories into `all-my-repositories` as subdirectories, then delete
the originals. One repository, one history, one CI, one issue tracker.

- Sub-variants: (A1) plain directory copy, discarding the other histories;
  (A2) `git subtree` / history-rewriting merge that preserves each project's
  commits in one combined history; (A3) keep the other repos read-only on GitHub
  but treat the copy as canonical.

**Option B — workspace model (the assistant's proposal, partly built).**
Leave every repository where it is. On the laptop, place all clones under one
parent directory. Add a single committed file, `manifest.json`, that declares for
each project: path, name, visibility (public/private), owner, notes. Add three
commands (already written and tested, 18 tests, run against real throwaway git
repositories):

- `workspace.py manifest <dir>` — scan the folder tree, write/refresh the manifest,
  **preserving** human-only fields (visibility, owner, notes) across regeneration.
- `workspace.py status <dir>` — one table per project: kind, branch, uncommitted
  file count, drift against the remote, whether CI exists, whether agent rules
  (`AGENTS.md`) exist, declared visibility, and a flag wherever something is
  undeclared. `--strict` turns any problem into exit code 4 so it can be a CI gate.
  Verified to survive: a folder that is not a git repository, a broken `.git`
  directory, a corrupt manifest, an invalid regex.
- `workspace.py grep <dir> <pattern>` — search every project at once, every hit
  attributed to its project.

Nothing is moved, merged, or deleted by these tools. They only read.

**Option C — hybrid.** Workspace model as the default, plus `git subtree` for one
or two genuinely coupled pairs (a library and its only consumer), one direction
only (library inside consumer), never for public-into-private and never for
anything large.

## 4. Evidence and technical facts to weigh

- **Visibility split.** 1 private repo holds the decisions; 29 public repos are the
  work. In a merged repository, every project inherits the repository's single
  visibility. Making the merged repo private would take 29 working public projects
  offline. Making it public would publish the policy, agent instructions, and
  control-plane material. A merge cannot express "these 29 are public, this layer
  is not."
- **Size.** ≈ 225 MB total, of which ≈ 200 MB is media inside one project. That
  media is regenerable and must not be in the same history as small source
  projects: every clone, every CI checkout, and every backup would carry it.
- **Blast radius.** Today a bad commit, a leaked secret, a broken workflow, or a
  corrupt `.git` affects one project. After a merge, it affects all 30 at once.
  A single CI configuration and a single issue tracker also mean a failure or a
  flood in one project is noise in all of them.
- **History.** Option A2 (`subtree`) can preserve all histories, but rewrites them
  into one graph; the per-project history is then no longer independently
  cloneable, and reverting a project to a state from before the merge is no longer
  a normal operation. Option A1 loses history entirely.
- **Duplication risk.** Some projects already reference each other by URL (workflows
  clone sibling repositories, pins live in files). After a merge those references
  either break or silently point at a second copy.
- **Owner's actual day-to-day.** Solo developer; the realistic operations are
  "find where something lives", "is anything broken/unpushed", "make one project
  public", "delete or archive a dead experiment", and occasionally "change a shared
  library and its one caller". Frequency of #8 (atomic cross-project commits) is
  low; consequence of losing #7 (per-project visibility/delete/fork) is high.
- **Tooling cost.** Option B requires a manifest that can rot if nobody updates it;
  the mitigation is that `status --strict` compares the manifest against the
  filesystem rather than trusting it. Option A requires a repository that will
  keep growing and can never be split cleanly again.
- **Precedent that is relevant, and its limits:** monorepos are the right answer
  for large organisations with shared build infrastructure, many coupled packages,
  and dedicated tooling teams (Google, Meta). Those conditions — many contributors,
  heavy code sharing, dedicated build engineering — are absent here. Treat this as
  analogy, not evidence.

## 5. The conclusion already reached (to be judged, not accepted)

The assistant concluded that **the merge is a downgrade and the workspace model is
the upgrade**, summarised as: "you can have the control of a monorepo without the
drawbacks, because almost all of that control comes from layout and tooling rather
than shared history; the one thing a merge adds is atomic cross-project commits,
and that is one feature, not the package." It rated the concept as a genuine
upgrade but "massive" as unproven until the manifest is populated with all 30
projects and `status --strict` runs as a CI gate.

## 6. What you are asked to produce

Answer in this structure, and keep it under about 900 words. Be concrete and
quantitative where the brief allows.

1. **Verdict.** One of: *fulfil the merge (A)*, *workspace model (B)*, *hybrid (C)*
   — and a one-sentence justification. State your confidence as a percentage.
2. **Score the options.** Reproduce the eight wants from §2 as rows and score each
   option 0–2 on each want (0 = does not deliver, 1 = partly, 2 = fully), plus two
   extra rows you consider important (e.g. failure blast radius, reversibility).
   Give totals. Say plainly whether a merge wins on any row other than #8, and
   whether it loses on #7.
3. **Attack the assistant's reasoning.** Name the strongest argument *for* the
   merge that the brief under-sells, and the strongest argument *against* the
   workspace model that the brief under-sells. If the assistant's conclusion
   survives both, say so explicitly.
4. **Is "massive upgrade" the right phrase?** Yes/no, and what single change would
   earn that description. Do not accept the phrase just because the tools exist.
5. **Conditions that would flip the decision.** List the specific, checkable
   conditions under which you would reverse your verdict (e.g. a size threshold, a
   number of coupled pairs, a change in visibility needs, acquisition/handover).
6. **Cheapest decisive next step.** One action, with the exact artefact or command
   it produces, that would most reduce uncertainty — within the constraints:
   zero cost, no paid services, personal use only, Windows is a first-class
   platform, nothing destructive without explicit confirmation.
7. **What you had to assume.** Bullet list of assumptions and how sensitive your
   verdict is to each one.

Constraints that bind any recommendation: no paid services; personal, single-user
use with no multi-tenant hosting; nothing deleted without an explicit decision;
archiving a dormant project is preferred to deleting it; the developer's time is
the scarcest resource, so prefer the option that needs the least ongoing
maintenance for the same control.
