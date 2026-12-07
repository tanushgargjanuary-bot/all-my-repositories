# GitHub security findings, in plain words

You asked what three scary-looking names mean, and why security matters in a private
repository. Both are fair questions, and the second one has a real answer that is
**not** "you should care anyway".

## The short version

| Name | One sentence |
| --- | --- |
| `unpinned-uses` | A workflow borrows someone else's helper program by its **label**. The owner of that program can change what runs tomorrow, and the person who broke that program for 23,000 projects in 2025 did exactly that. |
| `template-injection` | A value **you type when you start a workflow** is pasted directly into a command, so text you typed can make the computer do something you did not ask for. |
| `artipacked` | One borrowed helper is told to save a **password** in the folder, and that folder can be packaged up and uploaded. |

None of these is "someone broke into your account". They are all about **borrowed
code and pasted text**, which is why they appear in a private repository too.

## Why security still matters when the repository is private

Your repository being private hides the **code**. It does not hide these three things:

1. **A workflow is not your code.** `uses: actions/checkout@v4` means "download
   `v4` of a program written by someone else, and run it with your token inside".
   Privacy of your repository does not change who wrote that program.
2. **Your token is the target, not your code.** Nine of your eleven workflows use a
   token called `ODP_PORTFOLIO_TOKEN` and can push, commit and open pull requests.
   A borrowed program that misbehaves does not need to read your source: it needs
   the token, and then it can act as you. That is the whole business model of the
   thing that happened in March 2025.
3. **The safest-looking features are the ones that leak.** The `artipacked` finding
   is about the checkout helper storing a password in the working folder. If a later
   step uploads a diagnostic bundle (common, and one of your workflows is named
   `dispatch-bundle`), the password goes with it.

So: private protects you from *strangers reading your code*. It does not protect you
from *the code you run*, and that is exactly what these three findings are about.

## The middle box: how the 2025 incident actually worked

It is worth knowing one real story, because it explains all of this in one minute.

A helper program called `tj-actions/changed-files` was used by **23,000** projects. It
did something boring: tell a workflow which files changed. Projects referred to it as
`@v45` — a **label**, like "version 45", not a fixed copy.

On 14 March 2025 someone got write access to that helper and **moved the labels**.
Every project saying "give me v45" started receiving malicious code on its next run.
That code read the memory of the machine running the job, found the passwords, and
printed them into the workflow log — where they were readable. Then CISA put it in its
list of actively exploited vulnerabilities (CVE-2025-30066).

Nothing about that attack needed the victim's code to be public. It needed one thing:
the victims said "v45" instead of naming one exact, unchangeable copy.

**Naming the exact copy is what "pinning" means.** A label can be moved; a commit
number cannot. Your `ci.yml` already does this —

```yaml
- uses: actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683   # exact copy
```

— while the other workflows say `actions/checkout@v4` (a label). It is the same
program either way; the difference is whether tomorrow's version can arrive without
you asking.

## How much of this actually applies to you

Read honestly, in your own numbers:

| Finding | Count | Real risk in your setup |
| --- | --- | --- |
| `unpinned-uses` | 24 | **The real one.** Every one is `actions/checkout@v4` (19) or `actions/setup-python@v5` (5). Both are official GitHub programs, so this is a *low* probability and a *high* cost — your token. Cheap to fix: reuse the exact pins `ci.yml` already uses. |
| `template-injection` | 35 | **Real but only for you.** All 35 are in workflows that only *you* can start (there is no button for the public to press). So the "attacker" is a mistyped value, not a stranger. The worst case is a folder written outside where you meant, or a command doing something odd. Still worth fixing: it is text-pasting hygiene. |
| `artipacked` | 20 | **Currently harmless.** I checked every workflow: **none uploads files**. This finding is a warning about a future change. Fix it with one line (`persist-credentials: false`) and it can never bite. |

And the one finding that *is* public-facing — a workflow that anyone could trigger —
is `ci.yml`. It is also the only one already fully pinned and with read-only
permissions. That is not luck; it is the house pattern being applied where it mattered
most.

## What I recommend, in order

1. **Add `permissions: contents: read` to the workflows that do not need to write.**
   Several currently ask for write access they do not use. This is the single
   smallest change with the largest effect: a token that cannot write cannot be
   abused to write.
2. **Pin `actions/checkout` and `actions/setup-python` to the same commit numbers
   `ci.yml` uses.** Mechanical, 24 lines, no behaviour change. `dependabot.yml`
   already watches `github-actions`, so the pins will be kept current for you.
3. **Pass typed values through `env:` instead of pasting them into commands.** Fix the
   three worst spots first: `batch-fleet.yml` (a comma-separated list), `inspect-repo.yml`
   (a repository name used in a filename) and `code-review.yml` (a name used in a path).
4. **Add `persist-credentials: false` to the checkouts that do not push.** Free, and it
   closes the whole `artipacked` class.

## The one-line test you can apply yourself

When you see a workflow line, ask: **"is this a label or an exact copy, and does it
need a password?"**

- `@v4` → a label. Someone else decides what runs.
- `@11bd7190…` → an exact copy. Nobody can change it.
- `persist-credentials: false` → "do not leave the password in the folder".

That is the entire skill. Everything else in this document is the same idea applied
with more words.
