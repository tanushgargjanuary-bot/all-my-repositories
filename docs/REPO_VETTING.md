# Vetting a repository before believing it

A repeatable checklist for "this repo looks amazing, can we use it?".

The question is never *is this impressive* — impressive is cheap. The question is:

> **Can I run it, is it maintained, may I use it, and does anyone check it?**

Answer those four honestly and most decisions make themselves.

---

## 1. Can I run it? (5 minutes)

| Signal | Means | Look at |
| --- | --- | --- |
| A build file (`package.json`, `pyproject.toml`, `Cargo.toml`, `Makefile`) | it is software | root of the repository |
| Tests, and a way to run them | claims can be checked | `tests/`, `npm test`, `pytest` |
| CI that actually runs the tests | someone checks it, automatically | `.github/workflows/` |
| A release or a tagged version | someone intends others to use it | releases page |
| **No build file, no tests, no CI** | **it is a document, not software** | — |

This is the single most useful filter. A repository with 5,000 lines of TypeScript
and no `package.json` is not a program; it is an essay in a programming font.

## 2. Is it maintained? (2 minutes)

| Signal | Meaning |
| --- | --- |
| commits spread over months, not one dump | real evolution |
| ≥ 20 commits, recent activity | maintained |
| **6 commits, all within a few weeks, nothing since** | **an abandoned sketch** |
| open issues answered | someone is home |
| releases with dates and notes | usable artifacts |
| a single author, no forks, no stars | not necessarily bad, but no external checking |

Abandonment and completion look identical from the outside. They are not: a
finished project has releases, docs that match the code, and issues that get
answers.

## 3. May I use it? (read the LICENCE, not the badge)

| Licence | What it allows | What it costs you |
| --- | --- | --- |
| MIT / ISC / BSD / Apache-2.0 | use, modify, ship, keep it closed | attribution (and a NOTICE for Apache) |
| LGPL | use, modify, ship | modifications to *that library* stay LGPL |
| GPL-3.0 | use, modify, ship | **your whole program becomes GPL** |
| **AGPL-3.0** | same as GPL | **plus §13: if people use your program over a network, they must get the source** |
| CC BY-NC | non-commercial use with attribution | not a software licence; no commercial use |
| **no licence file at all** | technically all rights reserved | **do not copy. Read it, learn from it, reimplement** |

Two traps:

- **A badge is markup.** It is a picture with a URL. Check the `LICENSE` file
  exists and says what the badge claims.
- **"Open source" is not "free of conditions".** Open source means the conditions
  are published, not that there are none.

## 4. Does anyone check it? (the hard one)

| Claim | Minimum evidence | What is not evidence |
| --- | --- | --- |
| "X tests pass" | the tests exist and run | a number in a README |
| "proven" | a published, peer-reviewed paper, or a complete machine-checked formalisation | a markdown file with the word "Theorem" |
| "works on Windows" | CI on Windows, or a recorded run on Windows | a badge saying Windows |
| "production grade" | users, issues, releases | adjectives |

**A placeholder is a signal.** A link to `arXiv-2501.xxxxx` is not a paper. A
citation to a venue that does not exist is not a publication. A repository
claiming several of the hardest open problems in mathematics at once is evidence
*against* the author's rigour, however carefully the maths is typeset.

## 5. Worked example: `bthornemail/theory-of-everything`

Measured, on 2026-12-05:

| Check | Result |
| --- | --- |
| What it is | ~7,800 lines of markdown and one 4,825-line TypeScript file |
| Build file | **none** (no `package.json`, no `tsconfig.json`) |
| Tests | **none** |
| CI | **none** |
| Licence file | **none** — a MIT badge and a MIT text block in the README, no `LICENSE` |
| Commits | **6**, all within about two weeks (Oct 2025), nothing since |
| Paper | README links `arXiv-2501.xxxxx`, a placeholder, not a publication |
| Its claims | a "rigorous proof of computational consciousness"; a `speculations/` folder tackling several Millennium Prize Problems |
| The author's own note | inside `speculations/`: *"This is **NOT a mathematical proof**… a speculative philosophical exploration"* |

**Verdict:** an interesting personal essay in mathematical language. Not software,
not a proof, not maintained, and not safely reusable (no licence file). The
author is more careful in the subdirectory than in the README — which is itself
the lesson: read the subdirectory.

**What it is good for:** reading, for ideas, and for practice at telling a
framework from a proof. Nothing in it can be *used*.

---

## 6. Where actively maintained, verifiable knowledge bases actually are

If the goal is "a big body of knowledge my project can rely on", the reliably
maintained places are libraries and standards, not personal theory-of-everything
repositories:

- **Distributions and standards** with a licence and a release process
  (Python docs, MDN, IETF RFCs, W3C specs, Arch Wiki).
- **Peer-reviewed literature** with a DOI, or preprint servers with real IDs
  (arXiv, and the venue's own page — check it was accepted).
- **Well-maintained reference corpora** with versioning and authors, e.g.
  Wikipedia's dumps (CC BY-SA — which has its own share-alike condition),
  Project Gutenberg (public domain, jurisdiction-dependent).
- **Formal mathematics** where claims are machine-checked: Lean's `mathlib`,
  Isabelle's archive, Coq's libraries. This is the one place where "it is proven"
  means something you can verify yourself.

For an assistant like Ultron, the safe pattern is **trusted sources with
attribution, fetched live or pinned with a version**, not a large static dump of
someone's private reading. A knowledge base is only as good as its ability to be
wrong in a visible way.

## 7. Checklist to paste into a review

```
[ ] runs? build file, tests, CI, release
[ ] maintained? commit spread, issues, releases
[ ] licence? LICENSE file exists and matches the badge
[ ] verified? claim has real evidence, not adjectives
[ ] safe to reuse? (licence + supply chain + whose code runs)
[ ] honestly described? says what it does NOT prove
```
