# The hybrid architecture: where it wins, and why it was not missed

You asked why I did not think of combining the two approaches. Two honest answers:
one about the words, one about the work.

## 1. The words: the hybrid was already the recommendation

The workspace model **is** the hybrid. Look at what it actually is:

| The monorepo gives | The hybrid keeps it |
| --- | --- |
| one place to look | one parent folder, one `status` table |
| one standard | one manifest, enforced by `--strict` |
| cross-project search | `workspace.py grep` |
| edit a dependency and its caller together | both are folders on the same disk |

What it refuses is the one thing a full merge adds that the workspace cannot fake:
**one commit spanning two projects**. So the real comparison was never
"monorepo vs workspace" — it was "how much of the monorepo do we take", and the
answer I gave was "all of it except the shared history".

`DECISION_PROMPT_MONOREPO.md` already listed this as **Option C, hybrid**, and the
independent review scored it **15** — between the merge (11) and the workspace (17).
It lost to plain B because a hybrid costs more per pair than B costs for everything,
and B already delivers seven of the eight wants. That is a scoring decision, not an
oversight.

## 2. The work: the missing piece was *which* pairs

This is the part that deserved your push, and it is now built. A hybrid is only an
upgrade for two projects that are **genuinely coupled**. Apply it too widely and you
get the merge's blast radius without the merge's unity. So the question is not
"hybrid or not", it is "which pairs", and that question has an evidence-based answer:

```bash
python tools/coupling.py find  ~/workspace
python tools/coupling.py plan  ~/workspace DONOR CONSUMER
```

`find` looks for proof of coupling, not opinion:

- **a vendored copy already there** — git records a subtree merge as
  `Squashed '<prefix>/' content from commit <sha>`, so a pair that is already
  coupled is visible in the graph;
- **a cross-reference** — the consumer's files name the donor's repository;
- **a declaration** — `coupled_with` in the manifest, the one field only a human can
  fill, because intent is not discoverable.

`plan` then writes the exact commands — and **refuses the pair** when any of these
is true:

| Refusal | Why |
| --- | --- |
| visibility split (public donor, private consumer, or the reverse) | vendoring publishes one history inside the other |
| donor over 50 MB | it is copied into every clone of the consumer |
| donor is a public product with its own CI and releases | keep it independent; it has its own users |
| no coupling evidence at all | a hybrid for an uncoupled pair is just a copy that drifts |

Nothing is executed. A `git subtree add` writes a permanent merge commit into the
consumer, so it stays your decision — the tool gives you the command and the cost,
not a surprise.

## 3. What it costs, stated plainly

- The donor is **copied** at its current commit. The two can drift; `subtree pull`
  reconciles them, and a conflicted pull is a merge conflict *inside* the consumer.
- The donor's history enters the consumer as a squashed commit, not as first-class
  commits. You keep `subtree split` as an escape hatch, but it is no longer a normal
  operation.
- One direction only. A library may live inside its consumer; never a cycle.

## 4. Why this must not be measured once and forgotten

A project that is a library today becomes a product tomorrow. The refusal rules are
re-run by `find` every time, so the day a donor grows past the ceiling or gains its
own releases, the pair stops being a candidate. **The decision has an expiry date,
and the tool re-reads it.**

## 5. Was it worth it? The test that matters

Run `find` on the real workspace when the clones are on the laptop.

- **It prints no pairs** — the portfolio is independent, the hybrid buys nothing, and
  the workspace model stands as the whole answer. That is a *successful* result, and
  the tool says so instead of inventing work.
- **It prints one or two** — vendor those, one at a time, and keep the rest separate.
  That is the scenario you were pointing at, and it is now one command away.

Either answer is better than a blanket merge, which is the one option that cannot be
undone cheaply and cannot express your public/private split at all.
