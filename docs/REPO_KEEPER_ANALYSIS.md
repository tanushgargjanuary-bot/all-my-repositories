# Which Ultron repo to keep: `ultron` vs `Ultron-Jarvis`

## TL;DR — read this first

| Repo | One-line truth | Verdict |
|---|---|---|
| `ultron` (private) | The original Rust core (8 crates). | Diff it against Jarvis's copy, fold in fixes, then archive. Never delete. |
| `Ultron-Jarvis` (public) | The Jarvis you can actually run — voice, HUD, desktop control — with a *copy* of those crates inside. | Recommended single private keeper, after the diff and your approval. |
| `JARVIS-v1` (public) | Old small assistant you never worked on. | Already archived on GitHub. Nothing to salvage. |

Working arrangement: this workspace runs from the Hub, and the Hub
session cannot read the private `ultron` repo (403) — no reconnect is
needed or requested. Its column below is from Hub records, marked
unverified. The crate diff runs on the owner's own machine with
`tools/compare_ultron_crates.py` (see checklist); the report can be
shared back here. Still needed from the owner: approve the keeper
recommendation.

Readable living version of this documentation (all projects, no code):
Notion — https://app.notion.com/p/GitHub-Projects-Documentation-Summaries-4427855d70f1815a89cff9c32c7aedbf

Corrected comparison (supersedes an earlier Hub-vs-Jarvis draft): the pair
is the owner's two Ultron repos — private **`ultron`** and public
**`Ultron-Jarvis`** — plus archived ancestor `JARVIS-v1` for context.
Goal: keep **one** repo for private personal use; decide the other's fate.

**Access limit, stated plainly:** Arena's GitHub connection gets HTTP 403
("Resource not accessible by integration") for `tanushgargjanuary-bot/ultron`
on every route (REST, GraphQL, git clone — all tried 2026-12-25). Facts
about `ultron` below therefore come from this Hub's own records
(`docs/PROJECT_STATUS.md`, `docs/WORK_LOG.md`, `repos.toml`, `docs/TASKS/`
blueprint crate map, Notion PIS-8 verification record) and are marked as
such. Everything about `Ultron-Jarvis` and `JARVIS-v1` was verified by
cloning them today. Working from the Hub is the arrangement — no
reconnect is requested. To finish this comparison with verified numbers
for `ultron`, run `tools/compare_ultron_crates.py` on a machine where
both repos are cloned (the owner's PC) and share the report back; the
missing cells can then be filled exactly.

## The relationship (why there are two Ultron repos)

- **`ultron`** (private, tier `tier-2-mono` in `repos.toml`): per Hub
  records of 2026-12-16, "the canonical Rust workspace lives in
  `tanushgargjanuary-bot/ultron`" — 8 crates: `ultron-authority`,
  `ultron-core` (Tokio runtime, DAG planner, Cedar policy, Ed25519, nonce
  store, leases), `ultron-ipc` (frame codec, ring lifecycle),
  `ultron-memory` (SQLite single-writer queue, bitemporal queries),
  `ultron-proto` (protobuf, deterministic serialization),
  `ultron-supervisor` (Erlang-style supervisor, reaper, OOM guard),
  `ultron-execution`, `ultron-cdp`. Hub already deleted *its* copy of
  this workspace in Dec 2026 (74 Rust files, PRs #53/#57) for exactly
  this reason — duplicate copies diverge.
- **`Ultron-Jarvis`** (public): the runnable Python Jarvis product —
  and it **embeds a copy of the same 8 crates** under `crates/`
  (verified today: 66 `.rs` files, ~17.6k lines, plus 22 more under
  `native/`). Same names, same layout as the canonical workspace.
  Whether the embedded copy still matches canonical `ultron` is exactly
  what cannot be checked until access is granted — divergence risk is
  the core finding of this comparison.
- `ULTRON---AGI-like-JARVIS` is simply Ultron-Jarvis's former name
  (GitHub API redirects it there); `...-owner-dev` is listed in
  `repos.toml` as private + archived.
- **`JARVIS-v1`** (public, **already archived on GitHub — verified
  2026-12-25**, last push 2026-11-09, 9 commits total): the small
  ancestor the owner never worked on — CustomTkinter HUD, persistent
  SQLite chat, PC/app control, and a ChromaDB RAG document-Q&A
  (`jarvis_rag.py`). Its tree is duplicated verbatim into a nested
  `workspace-019f…/` folder inside itself. Superseded; not a keeper
  candidate. Salvage verdict: nothing needs porting — its one
  capability absent from Ultron-Jarvis (vector document Q&A) is
  governed by the PAI context-gateway rule (no vector sidecar without
  measured justification), so `jarvis_rag.py` stays a frozen reference
  inside the archived repo, not a port.

## Measured comparison

| | `ultron` (private) | `Ultron-Jarvis` (public) | `JARVIS-v1` (public, archived) |
|---|---|---|---|
| What it is | Canonical Rust workspace (8 crates) | Runnable Windows voice Jarvis: Python app + embedded Rust crates copy | First small Python voice assistant |
| Files / lines | **Not measurable today (403)**; Hub's deleted copy had 74 Rust files / 8 crates | 1,686 files; Python 410 files ~136k lines; Rust 89 files ~19k lines (crates 17.6k + native) | 35 files but only ~17 unique: the whole tree is duplicated verbatim into a nested `workspace-019f…/` folder (identity verified); root Python ~6.4k lines incl. test |
| Runnable Jarvis | No evidence of Python UI/voice app in Hub records (described as Rust workspace); **unverified — main uncertainty** | Yes: `main.py` (3,573 lines), PyQt HUD (`ui_hud.py`), `run.bat`/`run.ps1`, bounded `requirements.txt` | Yes historically: CustomTkinter HUD, `run.bat`/`run_text_mode.bat`; frozen — last commit "Remove duplicate Google site verification file" |
| Local-model scan + switching | n/a (Rust cores; no detector recorded) | Partial: `core/local_detector.py` probes 6 loopback servers + Ollama/LM Studio/Jan disk; **no context-length field, no HF cache, no load verification; `local_models` plugin read-only** | none (Groq/cloud-oriented config) |
| Low-context handling | `ultron-memory` is the bitemporal store design; no prompt budgeting recorded | Fixed 24,000-char carryover regardless of model (`core/conversation_context.py`) | none (persistent SQLite chat DB only) |
| Computer control | `ultron-execution`/`ultron-cdp` crates (browser/CDP side) | `actions/computer_control.py` (858 lines pyautogui) + 32 more tools; new safety-gated loop in this PR | 25+ app control, volume/brightness/screenshot, multi-agent tools incl. Python execution (574-line `jarvis_rag.py` is its largest file) |
| Tests / CI | Notion PIS-8 record (18–19 Dec): default-branch commit `d14e9e3…`, PR #4 open/unmerged then, its workflow run succeeded | 152 test modules; 8 workflows (`fast-checks`, `verify`, `install-check`, `native-build`, `rust`, …); Dec-05 measured review: ~1,737 tests, CI green, hardware paths untested | 1 test file (378 lines); no CI workflows; floating `>=` dependency pins |
| Commits / activity | unknown (403); active in Dec per PIS-8 record | ~807 commits; last push 2026-12-20 | **9 commits total**; created 2026-07-21; last push 2026-11-09 |
| Secrets hygiene | unknown (403) | no keys tracked (example config only) | clean: no key-shaped strings in config/core; `.env` gitignored, only `.env.example` tracked |
| Licence / visibility | unknown (403); private per `repos.toml` | CC BY-NC 4.0; public | no licence file; public but **already archived on GitHub (verified 2026-12-25)** |

## Score against the current goals

| Goal | `ultron` | `Ultron-Jarvis` |
|---|---|---|
| Run Jarvis manually | Cannot be shown to run Jarvis (Rust workspace per all Hub records) | **Yes, today** |
| Scan computer for local models + switch | No | Partially built; this PR's `model_discovery.py` closes the gaps (GGUF context, HF homes, bounded whole-disk scan, load verification, between-task switching) |
| Survive low-context models | Memory-store design only | Weak today (fixed carryover); this PR's `context_manager.py` is the fix, portable in |
| Smart features breadth | Depth in cores (supervisor, memory, authority, IPC) | Breadth in product (voice, HUD, routing, 33 actions, plugins, self-healing) |
| Single-source-of-truth (PAI PIS-9) | **Canonical by owner's own Dec-16 decision** | Holds a possibly-diverged copy of the canonical crates |

## Recommendation

**Keep `Ultron-Jarvis` as the one private keeper — but only after a
crate-by-crate diff against canonical `ultron`. Retire `ultron` after
that diff (archive, never delete).**

Why Jarvis wins despite `ultron` being canonical for Rust:

1. The owner's goal is *running Jarvis*. Only Ultron-Jarvis can do that;
   choosing `ultron` strands the entire Python product (136k lines)
   unless `ultron` secretly contains it too — unverifiable today, and
   every Hub record describes `ultron` as the Rust workspace.
2. Jarvis already embeds the Rust workspace, so "keep Jarvis" loses no
   Rust *capability* — it only risks losing canonical-only *fixes*.
   That risk is bounded and checkable: diff the 8 crates (and `native/`)
   against `ultron`, fold in anything canonical-only (including whatever
   PR #4 carried), then archive `ultron`.
3. This reverses the Dec-16 Hub decision (canonical = `ultron`) purely
   because the keeper question changed: one-repo personal use means the
   product repo absorbs the core repo, with the diff as the safeguard.
   If the diff shows `ultron` has substantially newer core work,
   flip the order: merge Jarvis's Python product *into* `ultron`
   instead and keep that as keeper. The diff decides; guesses don't.

### Fate of the other repo

- `ultron`: archive read-only after the crate diff + fold-in. No
  deletion — it is the canonical history of the cores.
- `JARVIS-v1`: **already archived** (verified) — the requested end
  state; no action needed. Optionally flip it private alongside the
  keeper for tidiness, or leave the public archive as a frozen record.
  Nothing unique must be salvaged first (see salvage verdict above).
- Nothing is flipped, archived, or deleted until the owner approves
  this recommendation and the crate-diff report (owner-run, see
  checklist) is available.

### Immediate checklist

1. Owner confirms the keeper pair is `ultron` vs `Ultron-Jarvis`
   (`JARVIS-v1` checked as third repo: already archived, excluded).
2. Run the crate diff where both repos are cloned (owner's PC — this
   Hub workspace cannot read `ultron`, 403, and no reconnect is needed):
   `python tools/compare_ultron_crates.py <ultron> <Ultron-Jarvis> --out crate-diff.md`
3. Re-run this comparison with verified `ultron` numbers; diff
   `ultron/crates/*` + `native/` vs Ultron-Jarvis copies; check PR #4.
4. Owner approval → make keeper private; fold canonical-only fixes in.
5. Archive `ultron` (`JARVIS-v1` is already archived — verified).
6. Port this PR's modules into the keeper (identical `python/ultron_workers/`
   layout): `computer_use.py`, `model_discovery.py` (add `context_tokens`
   to Jarvis `LocalModelInfo`), `context_manager.py` (replace fixed
   carryover via `build_carryover(turns, model.context_tokens)`),
   `emergencies.py` (supervisor ladder; PIS-10 autonomy stays gated).

## PAI fit

- **PIS-9** (one canonical authority, no second store): a copied Rust
  workspace inside Jarvis *is* a second source of truth today; the
  diff-and-archive steps are exactly the unification PIS-9 asks for,
  with the keeper's authority stack (crates + `core/policy.py`) as the
  single survivor. This PR adds no store — stateless modules only.
- **PIS-10** (event loop after foundations; fault-injection before
  autonomy): unchanged — `emergencies.py` is the decision design, not
  enabled autonomy.
- **Context gateway**: retrieval-side criteria (freshness, supersession,
  negative knowledge, measured precision/recall) remain open work;
  `context_manager.py` covers the consumption side only.

## Risks and honest limits

- `ultron` numbers above are from Hub records, not inspection — the
  "Rust-only" description could be incomplete (label `tier-2-mono`
  hints at more). The recommendation explicitly branches on the diff.
- Embedded-crate divergence is assumed possible, not proven — Jarvis's
  copy may be identical and newer. The diff settles it.
- Licence mismatch for any future public copy: Jarvis is CC BY-NC 4.0;
  `ultron`'s licence is unknown until access is granted.
- No visibility, archive, or merge action has been taken on any repo.
