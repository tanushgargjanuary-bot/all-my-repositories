# Mistake Catalogue

Companion to `AGENT_MISTAKE_LOG.md`.

The log records mistakes **that actually happened here**, with their root causes.
This file covers the mistakes that have **not happened yet but reliably do
happen** — in this kind of repository, to this kind of agent, with this kind of
owner. Its purpose is to be read before the mistake, not after.

Two rules for this file:

- **Generalise every item.** "Don't delete DistroBridge" is useless beyond one
  case. "Never delete something the owner did not name" prevents a hundred.
- **Prefer a check to a sentence.** A rule with a test behind it survives; a
  rule with only good intentions does not.

Read this before: deleting anything, taking code from another repository,
believing a repository's own claims, or reporting that something works.

---

## A. Dangerous instruction handling

| # | Mistake | Why it happens | Do this instead |
| --- | --- | --- | --- |
| A1 | Treating "forget X", "later", "for now" as "delete X" | Scope words and artifact words look alike | "Forget / ignore / leave out" = conversation only. **Park it.** Only *remove / delete / stop supporting* touch the artifact |
| A2 | Deleting first, asking never | Action feels like progress; asking feels like stalling | Ask when a destructive and a reversible reading both exist. If you cannot ask, take the reversible one and say which you chose |
| A3 | Folding a deletion into a feature change | It makes the feature tidy | Destructive work goes last, in its own small change, described before it happens |
| A4 | Writing a test or a document that certifies a guess | It makes a guess look verified | Never encode an assumption as a passing assertion. A test is a statement about intent |

## B. Reporting and honesty

| # | Mistake | Why it happens | Do this instead |
| --- | --- | --- | --- |
| B1 | Reporting a plan as implemented | The difference is invisible in prose | Label every claim: planned / partial / implemented / tested / verified on the target machine |
| B2 | Trusting a project's own badges, README or "1,700 tests" | Repositories describe ambitions as facts | Measure: counts of files, tests, configs; what CI actually runs; last commit; whether a build system exists at all |
| B3 | Blaming the owner's environment for a failure you cannot explain | It is the easiest explanation | Say "I do not know why yet" and list what you ruled out. Never invent a cause |
| B4 | Saying "should work" about hardware, drivers or another OS | Testing it is impossible from a sandbox | Say what was tested, what was simulated, and what only the target machine can answer |

## C. Taking things from other repositories

| # | Mistake | Why it happens | Do this instead |
| --- | --- | --- | --- |
| C1 | Copying code before reading the licence | The code is the interesting part | Read `LICENSE` **first**. MIT/ISC/Apache = usable with attribution; GPL/AGPL = viral; none = do not touch |
| C2 | Assuming a badge means a licence exists | Badges are markup | Check the file exists and what it says. Markdown in a README is not a licence file |
| C3 | Confusing "open source" with "free to reuse" | Both are called "free" | Open source has conditions. AGPL's condition reaches network use |
| C4 | Building an auto-import pipeline from an external repository | It sounds like a feature | Automate the **notice**, never the code. A human applies the change |
| C5 | Taking *behaviour* as if it needs a licence | Ideas feel like property | Behaviour and ideas can be reimplemented freely. Only the expression needs a licence. Reimplement, do not copy |
| C6 | Porting between stacks as if it were a copy | "It's just JavaScript" | A different language or framework means a rewrite. Budget it as one |

## D. Evaluating impressive-looking repositories

This class matters most here, because the owner keeps finding impressive
repositories and asking whether they are useful.

| # | Mistake | Why it happens | Do this instead |
| --- | --- | --- | --- |
| D1 | Judging by size, vocabulary or confidence | Length and jargon read as rigour | Ask: what can I **run**? Is there a build file, tests, CI? If none, it is a document, not software |
| D2 | Believing a proof claim | A proof is a social object; a claim is not | Check for a real venue: a published paper, a peer-reviewed DOI, a complete formalisation. A placeholder link (e.g. `arXiv-2501.xxxxx`) means no paper |
| D3 | Believing a project about hard problems solves them | The hard problems are hard | Extraordinary claims need extraordinary evidence. A repo claiming several Millennium Prize Problems is evidence *against* rigour, not for it |
| D4 | Missing the author's own disclaimers | They are buried in subdirectories | Read the `speculations/` and `archive/` folders, not just the README. A good author often says "this is not a proof" where the README does not |
| D5 | Treating "no updates" as "complete" | Abandonment and completion look the same | Check commit count and dates, open issues, releases. 6 commits ending months ago is an abandoned sketch |
| D6 | Treating a knowledge base as knowledge | Volume is not accuracy | The useful question is not "how much text" but "who checks it, and how would I know it is wrong" |

## E. Technical work on a codebase you did not write

| # | Mistake | Why it happens | Do it instead |
| --- | --- | --- | --- |
| E1 | Assuming the sandbox is the target machine | The tests pass here | Windows/macOS behaviour, hardware, permissions and drivers need the real machine |
| E2 | Trusting a green CI badge without reading what CI runs | Green is green | Read the workflow: which rules, which files, which platform. A "ratchet" that fails only on new findings can be green over 2,000 existing ones |
| E3 | Confusing "tests pass" with "the feature works" | Tests encode assumptions | Ask what the tests cannot reach: real audio, real screen, real network |
| E4 | Believing a coverage or test count | Big numbers reassure | A count says nothing about what is covered. One test of the failure mode beats fifty of the happy path |
| E5 | Making a guard that cannot fail | It is written to pass | Break the thing deliberately once and confirm the guard fails. Never ship an unproven check |

## F. Communication

| # | Mistake | Why it happens | Do it instead |
| --- | --- | --- | --- |
| F1 | Answering with code, file lists or hashes to a non-programmer | It is the native format | Simple English; put detail in a document and mention where it is |
| F2 | Burying the decision the owner must make | Technical narrative is easier to write | Say plainly what needs deciding, what each option costs, and what you recommend |
| F3 | Agreeing with an impressive repo because the owner likes it | Enthusiasm is contagious | Separate "this is interesting" from "this is usable". Both can be true, but they are different claims |

---

## The one-line version

If you remember nothing else:

1. **Ask, or take the reversible branch.**
2. **Measure; do not believe.**
3. **Read the licence before the code.**
4. **A check that cannot fail is not a check.**
5. **Label what is proven, and what is only planned.**

## Adding an item

Add a row with: the mistake, *why it happens* (the trap, not the guilt), and the
action that avoids it. If a row can be checked mechanically, add the check to
`tests/test_agent_rules.py` and reference it here.
