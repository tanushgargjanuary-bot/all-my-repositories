# Should every repo move inside this one?

**Short answer: no — not as a merge. But there is a version of the idea that is
genuinely good, and it is not what you described.**

Measured on the account (2026-12-05): **30 repositories**, ~225 MB in total, of
which one — `youtube-automation-pipeline` — is 202 MB.

---

## 1. What merging would actually mean

"Delete the other repos and keep everything in this one" has four consequences
that are not obvious:

| Consequence | What it costs |
| --- | --- |
| **History** | `git subtree`/`submodule` can preserve it; a folder copy loses it. Every commit, blame line and issue reference in 29 repos stops pointing anywhere |
| **Visibility** | GitHub permissions are per repository. A monorepo is one visibility. Public projects become part of a private repo (they effectively disappear) or private ones become public (worse) |
| **Size** | 225 MB, mostly media. Cloning this repo to fix a typo in a small tool would download 200 MB of streaming assets |
| **Blast radius** | one broken workflow, one secret leak, one bad force-push touches everything at once |

The visibility problem is the one you already spotted, and it is the fatal one:
this repository is **private**, and most of yours are **public**. Merging them here
would take public projects offline. Making this repo public to compensate would
expose the control plane, which is the thing that should be private.

## 2. What is already there, and is better

This repo is *already* a hub — it just keeps the projects at arm's length:

- `registry/portfolio_snapshot.json` and `registry/repositories.md` list every repo.
- `odp repos-list`, `inspect-github`, `portfolio-summary` read them live.
- `tools/promote.py` and the lease/policy work govern merges across them.
- Workflows dispatch into other repositories rather than copying their code.

That is a **control plane**, which is what you actually want: one place that knows
about everything, without owning everything. Moving the code in would not add a
capability; it would remove the isolation that makes the control plane safe.

## 3. The version of the idea that *is* good

Two things people mean by "monorepo", and only one of them fits here.

### Not this: one repository holding everything

Rejected for the four reasons above, plus it makes the private control plane carry
public project code.

### This: one *place* to see everything, one *standard* for all of it

Already partly built, and worth finishing:

1. **One dashboard** listing every repo, its visibility, last push, CI state and
   what it does — from the API, not from a copied folder. (`portfolio-summary`
   nearly does this.)
2. **One standard** applied by dispatch: the same `AGENTS.md`, the same CI gates,
   the same secret scan, pushed into each repo as a PR. The `rollout-standards`
   workflow is the beginning of exactly this.
3. **One snapshot** of each project's capabilities (see `docs/AUTO_CHANNEL.md`),
   so "what can Ultron do this month" is answerable without opening it.

That gives the benefit you are after — *everything visible and consistent from
one place* — without losing history, visibility, or safety.

## 4. If you still want it, the least-bad way

If the goal is genuinely fewer repositories to maintain, do it in this order:

1. **Start with the small, private, dead ones.** 30 repos with 225 MB means the
   problem is not the count, it is 200 MB of streaming assets. Move nothing large.
2. **Use `git subtree add --squash`** so the history stays recoverable, and keep
   each project in its own top-level folder with its own `AGENTS.md`.
3. **Never merge a public repo into this private one.** Instead, if a project
   should be public, keep it public and reference it — that is what a hub is for.
4. **Archive, do not delete.** GitHub archiving keeps the URL, the history, the
   issues and the stars, and makes it read-only. "Delete" is irreversible and this
   repository's own rules already say deletion is owner-only.
5. **Do one repository first, and live with it for a week** before doing the
   second. Merges are the one change here that is expensive to undo.

## 5. There is a version that is a genuine upgrade

See `docs/WORKSPACE_UPGRADE.md`. Almost all the control you get from a monorepo
comes from layout and tooling, not from shared history: one place to grep, one
view of every project's state, one standard enforced everywhere, cross-project
answers. The workspace tool provides that while each project keeps its own
identity, visibility and history — and it makes the public/private split explicit
in a reviewable file instead of impossible.

Only *atomic cross-project commits* need a real merge, and only for tightly
coupled pairs. That is one feature, not the package.

## 6. Recommendation

- **Keep the hub model.** It already exists and it is the right shape.
- **Do not merge the code.** The visibility split makes it a downgrade.
- **Spend the effort on the three "one place" items instead:** dashboard, standard
  rollout, capability snapshots.
- **Archive what is dead.** That is the part of "fewer repos" that is safe and
  immediate, and it is the only part that solves a real problem.
