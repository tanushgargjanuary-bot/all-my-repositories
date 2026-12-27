# Computer use for Ultron (Skydive-inspired, personal Jarvis)

Researched 2026-12-25. Status: first safe slice implemented in
`python/ultron_workers/computer_use.py`; porting into the separate
Ultron-Jarvis repository is the next step (§6), not done by this change.

## 1. What OpenAI Skydive actually is

Skydive launched 2026-12-14 inside the ChatGPT desktop app (macOS first,
Windows following). The documented behaviour, from OpenAI's own pages:

- Instead of the classic loop (screenshot → model reply → one action →
  new screenshot), Skydive streams **live desktop video and microphone
  audio continuously** into a single model, so it can see and hear while
  acting, and can start the first step while the user is still talking.
- Voice and text can be mixed mid-session. The user can steer, interrupt,
  or take over at any time: moving the mouse or typing takes priority,
  and Stop / double-Escape halts it.
- It can annotate the user's screen (e.g. circle where to click) rather
  than only acting silently.
- Speed/accuracy figures (17×/26× response-time claims; ~2 min vs ~11 min
  per OSWorld 2.1 task at similar accuracy) are OpenAI-reported and not
  independently audited here.
- **Safety is redesigned for the speed:** checks run ahead of the model's
  output to block or stop unsafe responses/actions in real time, and the
  agent pauses for review before consequential actions such as sending a
  message or permanently deleting files.
- **Privacy:** screen video and microphone audio are stated never to be
  stored or retained, and not used for training; transcripts, text
  summaries, and flagged-action records may be kept.
- Platform cost: macOS Screen Recording + Accessibility permissions;
  usage is metered against the subscription allowance by the minute.

Sources: <https://openai.com/index/meet-skydive/>,
<https://help.openai.com/en/articles/20001745-using-skydive-on-your-mac>,
<https://www.macstories.net/stories/openais-skydive-redefines-computer-use-again/>

The honest translation for an open-source/personal build: **nobody can
clone the streaming-video model.** Every clone below uses the classic
screenshot → one-action loop (~1 step/second). What *is* clonable is the
product shape: continuous watchfulness, voice+text, human takeover,
pre-action safety pauses, and no-retention privacy. Ultron targets that
shape with the loop it can actually run.

## 2. The clone landscape (checked on GitHub, 2026-12-25; FlashCUA/MiniSkydive added 2026-12-27)

Star counts are volatile launch-week numbers, not quality evidence.
Licences below are what GitHub reported; re-verify before reusing code.

| Project | Lang / licence | Safety-relevant design | Fit for Ultron-Jarvis |
|---|---|---|---|
| `walidboulanouar/freefall` | Python, MIT | Model-agnostic; fast decision model hands judgments to the planner; warns about look-alike download sites | macOS-first, Windows/Linux still preview — wrong centre of gravity for a Windows-first Jarvis |
| `lymvista/DeskDive` | Rust, MIT/Apache-2.0 | Single native binary; physical input instantly pauses automation; local Confirm gate kept outside its MCP surface | Best *capture/execution* candidate for later: a measured Rust capture helper fits the selective-Rust policy; evaluate, don't vendor yet |
| `web-casa/divemakeup` | Go, Apache-2.0 | **Read-only by default** (see-but-can't-touch tutor mode), explicit opt-in for writes, undo journal of actions | Borrow the *defaults*: read-only first, opt-in writes, reviewable action journal |
| `ReallyFloppyPenguin/OpenSkydive` (UltraDive) | Python, MIT | Mouse movement = instant back-off; Esc-Esc stop; confirm states in its HUD; works via locally logged-in Claude CLI or free-tier models | Borrow takeover semantics; Windows/Linux story is real but it is a full product, not a library |
| `saadkamal/opensky`, `Anil-matcha/open-skydive`, `NafiGit/skydive-clone`, `rakun-droid/skydive-clone`, `EschatiaLabs/localdive` | Python/Node, mostly MIT/Apache-2.0 | Screenshot loops with step caps, FAILSAFE corner-abort, small policy gates (NafiGit blocks a "Delete account" click in its demo) | Useful pattern source for gates/caps; none matches Ultron's existing architecture |
| `Pranjal2041/FlashCUA` | Python, Apache-2.0 | QUIC streaming client, changed-tile upload (Linux), Escape interrupt; results on Modal B300/B200 GPUs or a Linux RTX 5090 + custom ninfer fork | Cloud-GPU serving stack — architecture mismatch for a local-first Jarvis; tile-diff idea ported at loop level only (frame-change signal, §5) |
| `MiG-NJU/MiniSkydive` | Python, Apache-2.0 | Full-duplex streaming (voice+screen), fast/planning modes, on-device SenseVoice ASR, MCP skill | Benchmark partly lab-built (own caveat); duplex AV belongs to the Jarvis voice stack, not this loop; its planning-mode success check is covered cheaper by the frame-change signal |

Supply-chain warning that applies to all of them: several READMEs warn
about look-alike sites/repos trading on the same names. Anything adopted
later must come from the project's own GitHub releases, checksum-verified.

## 3. Reuse decision

**Do not vendor any clone wholesale.** Reasons: platform mismatch
(mac-first vs our Windows-first Jarvis), each is a whole competing
product rather than a component, and their safety models differ in ways
we must choose deliberately rather than inherit. MIT/Apache-2.0 licences
would *permit* reuse with notices for a personal build, but permission
is not a reason.

What we take instead, as design:

1. DiveMakeup's **read-only default** with explicit supervised opt-in.
2. DeskDive/OpenSkydive's **instant human takeover** (mouse/keys interrupt).
3. NafiGit-style **pre-action policy gate** (approve / review / block
   before every single action, not after a plan).
4. Skydive's **privacy contract**: no retained screenshots or audio by
   default; audit holds hashes and decisions, not content.
5. Classic clone guardrails: one validated action per screenshot, hard
   step cap, FAILSAFE corner abort, full action audit trail.

## 4. What Ultron-Jarvis already has (the gap this fills)

The separate `Ultron-Jarvis` repository already ships
`actions/computer_control.py` (~860 lines): pyautogui mouse/keyboard,
screenshots, window focus/close, and "find on screen by description" via
a Gemini call, inside a local-first voice assistant with streaming audio.
So the gap to Skydive-class computer use is **not** "can it click" — it
is the loop and the safety shape around it:

- no continuous see→act→see session loop with a step budget;
- no read-only mode or pre-action gate (actions execute when asked);
- screenshots default to being **saved** (`jarvis_screenshot.png`) —
  the opposite of Skydive's no-retention contract;
- no structured human-takeover interrupt or hash-only audit trail.

## 5. What was built here (`python/ultron_workers/computer_use.py`)

A stdlib-only, platform-neutral session loop embodying §3:

- `parse_action` — strict validation of one model-proposed action
  (normalized 0..1000 coordinates, typed text/key/scroll/wait/done,
  unknown fields and bad types rejected).
- `PolicyGate` — `read_only` default blocks all mutations; `supervised`
  allows ordinary ones but routes sensitive categories
  (delete/send/pay/auth/system, plus Delete/Backspace keys) to an
  approver; no approver ⇒ block. Fail closed everywhere.
- `ComputerUseSession` — capture → propose → validate → gate → approve
  if needed → execute → audit, with interrupt checks before capture and
  before execution — and, via the executor's chunk polling, during long
  actions too — a hard step cap, and stop-on-any-fault (no blind retries).
  Each history entry also carries `frame_changed` (whether this frame's
  hash differs from the previous step's), so the model need not re-read a
  static screen; each audit record carries `step_ms` timing.
  Screenshots stay in memory; audit records contain frame and text
  **hashes and lengths only**.
- `PyAutoGuiScreen` / `PyAutoGuiExecutor` — explicit opt-in real adapters
  (lazy import, `FAILSAFE` on). Long `type`/`wait` actions run in
  interruptible chunks and raise `ExecutionInterrupted`, which the session
  reports as a human takeover rather than an execution fault. Importing
  the module captures nothing and moves nothing.
- Tests (`python/ultron_workers/tests/test_computer_use.py`, stdlib
  unittest, fake screen/model/executor) pin the gate, approval,
  interrupt, step-limit, invalid-action, and no-retention behaviour.

Known residual risk, stated plainly: the model's `category` field is a
hint supplied by the same model being gated — a confused or manipulated
model can omit it. Mitigations in place are the read-only default, the
Delete/Backspace key rule, treating all screen text as untrusted
instruction-like content, and human supervision in supervised mode. The
approver remains the real control; do not run `supervised` unattended.

## 6. Porting path into Ultron-Jarvis (next steps, in order)

1. Map `PyAutoGuiExecutor` onto Ultron-Jarvis's existing
   `computer_control` functions (they already solve quoting, clipboard,
   and platform quirks) behind this module's `Executor` protocol; keep
   the gate *above* them so no Jarvis action path can bypass it.
2. Change Jarvis screenshot defaults to memory-only for computer-use
   sessions (explicit user request can still save one).
3. Reuse Jarvis's existing streaming-audio pipeline for voice input
   instead of adding a second speech stack; text remains a first-class
   input at all times, as in Skydive.
4. Wire the session into the Ultron ring-worker lifecycle carefully: a
   session can run for minutes, so a future `Worker.handle()` must not
   block heartbeats — run sessions off the ring loop with explicit
   cancellation, or keep computer use as a Jarvis-side loop first.
5. Only then consider a DeskDive-style Rust capture helper, measured
   against `PyAutoGuiScreen.capture` on the target Windows machine
   (selective-Rust rule: profile first, port second).
6. Platform realities to re-check at port time: Windows UI Automation
   beats raw coordinates for reliability; macOS needs Screen Recording
   + Accessibility grants; Linux/Wayland blocks synthetic input from
   pyautogui/xdotool-class tools (X11 only) — do not promise it there.
