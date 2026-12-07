# The bug hotline: say the bug, get the fix into the running app

You asked: "can I open Ultron, tell you what the bugs are, and you make changes in
the repo and my Ultron is automatically updated?"

Short answer: **yes, with one human step in the middle that cannot be removed** —
and that step is worth understanding before you rely on the loop.

This document is the design and the honest limit. `tools/bugfix.py` is the part
that is built.

## 1. The loop, as it works

```
you notice a bug
   → you tell it (or Ultron writes it down itself)
   → tools/bugfix.py intake        numbers it, redacts secrets, stores it
   → tools/bugfix.py brief         writes a self-contained task for an agent
   → an agent fixes it on a branch, with a test
   → CI passes, PR merged to main
   → Ultron's own apply_update     pulls main --ff-only, verifies, reloads
   → tools/bugfix.py classify      says whether a restart is needed
   → tools/bugfix.py close         records what actually fixed it
```

Everything except the fixing step is a command you or an agent can run. The
fixing step is where judgement lives: an agent that "just fixes it" without a
reproduction is how bugs come back.

## 2. Why Ultron cannot fix itself from your voice alone

Three separate reasons, and each one is a wall, not a limitation of effort:

1. **A sentence is not a diagnosis.** "Spotify opened Steam" has dozens of causes.
   Ultron's log has the answer; the sentence does not. So the report must capture
   evidence, and `brief` exists to force that.
2. **Code that writes code needs a reviewer.** Ultron already has a self-change
   referee layer (protected paths including `scripts/proof_gate.py` and
   `.github/`) precisely because unattended self-editing is how a project dies.
   A bug fix landing in `core/` is exactly the kind of change that layer gates.
3. **Python cannot replace imported code in a running process.** Ultron's own
   `custom_jarvis/selfupdate.py` says this plainly. Some changes apply live; the
   rest need a restart, and a restart must be *asked for*, never forced
   mid-conversation.

So the honest product is: **fast, safe, and one click away from done**, not
"hands-free". The saving is not the merge — it is that the report, the brief, the
fix, and the evidence are all one command apart instead of a chat archaeology
exercise.

## 3. What "automatically updated" really means, per change type

This is the part most people get wrong, and it is measurable, so `classify`
measures it:

| What changed | What happens | Restart? |
| --- | --- | --- |
| `actions/*.py`, `plugins/*.py` (a "leaf") | staged at the next provider reconnect boundary | **no** |
| `config/`, skill packs, `*.json` settings | read from disk on demand | **no** |
| `core/`, `custom_jarvis/`, `main.py`, `ui.py` | on disk after the pull, but the old code keeps running | **yes** |
| mixed (leaf + core) | the leaf waits too, so behaviour is never half-updated | **yes** |
| anything unrecognised | treated as core | **yes** (fails safe) |

A restart is cheap, not scary: Ultron's state lives in files, so the next start
continues the session instead of beginning a new one. `classify` exits **4** when
a restart is needed, so a script can react without parsing English.

## 4. The three ways to report a bug

Pick whichever you will actually do. The tool does not care which.

**a. You type one line.** Lowest friction:

```bash
python tools/bugfix.py intake bugs "loud beep when I say stop"
```

A `.md`/`.txt`/`.json` file works too, and JSON is the only way to set severity and
suspected files. Everything is redacted on the way in: an API key pasted into a
stack trace does not reach disk.

**b. Ultron writes it itself.** Recommended for real use, because it needs no
discipline from you. Add one action that appends a JSON report to a folder when you
say "that was wrong". Ultron already has the writing tools; this is a template, and
it is not installed in that repository by this one:

```python
# actions/bug_log.py  — sketch, not deployed
"""Write a bug report to the inbox so an agent can pick it up later."""
import json, time
from pathlib import Path

INBOX = Path.home() / "ultron-bugs"

def bug_log(title: str, detail: str = "") -> str:
    """Record that something went wrong, with what was on screen at the time."""
    INBOX.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    path = INBOX / f"{stamp}.json"
    path.write_text(json.dumps({"title": title, "symptom": detail,
                                "severity": "unknown"}), encoding="utf-8")
    return f"Noted: {path.name}"
```

**c. GitHub issue with a template.** Works when you are away from the laptop. Any
issue labelled `bug` can be exported to a JSON report and fed to `intake`; the
brief is then identical.

## 5. The rule that keeps this from becoming a mess

**One bug, one report, one test, one outcome.** A closed report must say what
fixed it, because a fix without a recorded cause teaches nothing and the same bug
returns three weeks later. `close --outcome` is not optional paperwork; it is the
only thing that turns a stream of fixes into a system that stops repeating itself.

## 6. What is built, and what is honest about it

Built and tested (44 tests, no network, no third-party dependencies):

- `intake` — numbers reports, redacts credentials, refuses empty or malformed ones,
  and cannot be tricked into writing outside its folder by a hostile title.
- `brief` — a complete task for an agent that has no conversation history, with the
  codebase rules that break generated code most often.
- `classify` — mirrors Ultron's own leaf/core rule, verified against real git
  repositories; fails safe to "restart needed"; also runs the same cheap parse
  check Ultron runs on a pull.
- `close` / `list` — the record of what was fixed and why.

Not built, deliberately:

- **No automatic merge to Ultron's main.** That repository has its own CI, its own
  referee files and its own rules; the fix arrives as a PR and its own gate decides.
- **No code written into the Ultron repository from here.** Ultron is a separate
  repository with its own history. The one thing this document offers is a sketch
  in §4b, which you or an agent can adapt there.
- **No unattended restart.** A fix that requires a restart says so and waits.

## 7. What it costs

Nothing. No server, no account, no third-party package: one Python file, a folder
of Markdown, and the git and GitHub you already use.

## 8. The next step that makes it real

Do this once, on the laptop, where Ultron's clone lives:

```bash
mkdir -p ~/ultron-bugs
python tools/bugfix.py intake ~/ultron-bugs "the exact thing that went wrong"
python tools/bugfix.py brief  ~/ultron-bugs BUG-0001
```

If the brief is good enough that an agent could start from it with no chat history,
the loop works. If it is not, that is a defect in the report, not in the tool — and
that is exactly the failure worth fixing first.
