# Which repo to keep: `all-my-repositories` (Hub) vs `Ultron-Jarvis`

Owner decision needed: keep **one** repo for private personal use. This note
compares both repos on measured facts (2026-12-25), scores them against the
current goals, recommends a keeper, and lists exactly what must move before
the other repo is retired. **No visibility has been changed yet** — flipping
either repo waits for the owner's approval of the recommendation below.

## Measured comparison

| | `all-my-repositories` (Hub) | `Ultron-Jarvis` |
|---|---|---|
| Purpose (own README) | Central control plane: inventory all repos, grants, approvals, audit, context packets for agents | Runnable local-first voice desktop assistant for Windows (Jarvis itself) |
| Visibility today | **Public** (despite README calling it private) | **Public** |
| Files | 1,441 tracked | 1,686 files |
| Python | 188 files, ~33k lines | 410 files, ~136k lines |
| Rust | 4 files, ~0.6k lines (only the `odp-scanner` crate) | 89 files, ~19k lines, 8 crates (authority, core, execution, ipc, memory, proto, supervisor, cdp) |
| Docs | 141 markdown files (~2 MB) | 92 markdown files |
| Tests | 50 test modules + `tests/phase1` fixtures | 152 test modules + the **same** `tests/phase1` fixtures (1,004 `.bin`, byte-identical — verified by hash) |
| Commits | ~347 | ~807 |
| Last push | 2026-12-25 | 2026-12-20 |
| CI workflows | 5: `ci`, `portfolio-sync`, `remote-dispatch`, `repo-lifecycle`, `rollout-standards` (fleet management of *other* repos) | 8: `fast-checks`, `verify`, `install-check`, `native-build`, `rust`, `reviewdog`, `upstream-watch`, `archive-reviewed-branches` |
| Licence | none | CC BY-NC 4.0 badge + third-party notices |
| Secrets tracked | none found (checker exists) | no `api_keys.json` tracked (example pricing only) |

### Identical overlap (duplication already present)

- `python/ultron_workers/` (`base.py`, `echo.py`, `ring.py`, `proto/`) is
  byte-identical in both repos, except the safety-gated `computer_use.py`
  added here (see `docs/COMPUTER_USE.md`).
- `tests/phase1/` — 1,004 `.bin` canonical fixtures, identical in both.
- Blueprint lineage: Hub `docs/BLUEPRINT*.md` family vs Jarvis
  `ARCHITECTURE.md`/`docs/specifications/` describe the same system at
  different dates.

### Unique to Hub

- `src/odp_core/` (35 modules): portfolio inventory of all repos
  (`registry/`, 55 files, `repos.toml`), GitHub discovery/writes, durable
  SQLite grants/approvals/audit (`security_store.py`, `fleet_ops.py`),
  **Synapse** memory import/search/context packets
  (`src/odp_core/synapse/`: token-budgeted, redacted, provenance-linked).
- `src/meta_tools/` self-healing suite; fleet workflows that operate on
  the owner's other repositories.
- The Notion PAI tasks (PIS-9/10, context gateway) are written against
  this Hub architecture.

### Unique to Ultron-Jarvis

- The runnable product: `main.py` (3,573 lines), PyQt HUD (`ui_hud.py`),
  `run.bat`/`run.ps1`, bounded `requirements.txt`.
- `core/` (108 files): provider ladder/routing (`routing.py`, `gemini.py`),
  `local_detector.py`, memory manager, tool gateway, crash/reconnect policy.
- `actions/` (33 tools incl. `computer_control.py`, 858 lines of pyautogui
  screen control), `providers/` (audio/STT/TTS/LLM), `plugins/` (18),
  `custom_jarvis/` (39, incl. consent-gated Ollama fallback), `memory/`,
  `packaging/` (Inno installer), `native/`, and the full 8-crate Rust
  workspace.
- Hub history explicitly *removed* its copy of this workspace
  ("chore: remove extracted ultron workspace from Hub" #53; "remove
  orphaned ULTRON Rust workspace copy" #57) because Ultron-Jarvis is its
  home. Re-importing it into Hub would undo that decision and move ~136k
  Python lines + 8 Rust crates.

## Score against the current goals

Goals: run Jarvis manually · private personal use · many smart features ·
scan the computer for local models + switch · survive low-context local
models · PAI alignment.

| Goal | Hub | Ultron-Jarvis |
|---|---|---|
| Run Jarvis today | **Cannot** — no UI, voice, actions, or providers; library/CLI only | **Yes** — `run.bat`, live session, HUD |
| Local-model scan | none | Partial: loopback servers + Ollama manifests/LM Studio/Jan disk; **no context-length field, no HF cache, no whole-disk bounded scan, no load verification** |
| Model switching | none | Routing per purpose + voice switch (next request); consent-gated local fallback; `local_models` plugin is read-only and **cannot activate** a model |
| Low-context handling | Synapse packets are token-budgeted (better design) | Fixed 24,000-char carryover regardless of model (`core/conversation_context.py`); memory trim deletes oldest at 200k chars |
| Smart features | fleet/meta-tools | large existing surface (routing, self-healing, computer control) |
| PAI PIS-9 (one canonical authority) | Designed as the authority (grants/security stores) | Competing stores exist here too: `core/policy.py`, `secret_store.py`, `ultron-authority` crate |

## Recommendation

**Keep `Ultron-Jarvis` as the single private repo. Retire Hub after porting.**

Why: the owner's immediate goal is *running Jarvis*. Hub cannot do that at
all, and making it the keeper means moving the entire Jarvis product
(136k lines + Rust workspace) into it — reversing Hub PRs #53/#57 and
maximally risking breakage. The reverse direction is small and already
partly done: the shared `python/ultron_workers/` layout is identical in
both repos, so portable single-file modules drop in unchanged.

Where Hub genuinely wins (context packets, authority design, fleet
registry), the port list below carries those pieces over instead of
keeping a second live repo — which is also exactly what PAI PIS-9 demands
(one canonical authority, no second store).

### What happens to the other repo (Hub)

1. **Do not delete.** Archive (read-only) once the port checklist is done;
   frozen history and the fleet registry stay available for reference.
2. Until then Hub stays public-but-frozen-in-practice: no new features
   land there except ports *out*.
3. If a public edition is wanted later, it is made as a clean copy from
   the archived Hub at that time — not by keeping two live repos now.

### Port checklist (Hub → Ultron-Jarvis), in order

1. `python/ultron_workers/computer_use.py` + tests, `docs/COMPUTER_USE.md`
   (already written here; identical destination layout in Jarvis).
2. `python/ultron_workers/model_discovery.py` — adds GGUF `context_length`
   extraction, HF/generic homes, bounded whole-disk scan with honest
   truncation reporting, load verification, and between-task switch
   governance. Port step: add `context_tokens` to Jarvis
   `LocalModelInfo` and read it in `_scan_gguf_folder`.
3. `python/ultron_workers/context_manager.py` — replaces the fixed
   24,000-char carryover: budget derived from the detected model's
   context, protected system/goal text never trimmed, summarise/drop
   ladder fully counted, task-split handoff. Port step: use
   `build_carryover(turns, model.context_tokens)` in session changes.
4. `python/ultron_workers/emergencies.py` — 24-entry emergency catalogue
   + deterministic supervisor decisions + circuit breaker. Port step:
   call `evaluate(HealthSignals(...))` from the supervisor/heartbeat loop;
   recurring autonomy remains gated per PIS-10 until fault-injection
   tests pass against live models.
5. Synapse essence: provenance/budget/redaction rules from
   `src/odp_core/synapse/packet.py` into Jarvis memory recall. The
   context-gateway acceptance criteria (freshness/expiry, supersession,
   negative knowledge, retrieval-failure behaviour, precision/recall
   gold set) are **not yet implemented anywhere** — tracked there, not
   claimed here.
6. Authority decision (PIS-9): pick Jarvis's `ultron-authority`/policy
   stack *or* Hub's SQLite grant/approval store as the single canonical
   authority, with scoped revocable grants, stable task IDs, idempotency,
   and negative tests (spoofed actors, replayed tasks, prompt injection,
   out-of-scope writes). No second store survives the port.
7. Fleet registry snapshot: export `registry/` + `repos.toml` findings
   into Jarvis `docs/` as a frozen inventory; stop `portfolio-sync`.

### PAI fit (Notion: PIS-9, PIS-10, context gateway)

- **PIS-9** (unify task/grant/approval/audit authority; approval required;
  not started): the keeper choice above is the prerequisite decision.
  This PR creates **no new store** — the three new modules are stateless
  libraries — so it does not add a competing authority.
- **PIS-10** (event-driven execution/recovery; only after context-gateway
  and control-plane foundations pass; fault-injection before recurring
  autonomy): `emergencies.py` supplies the decision ladder such a loop
  needs, but recurring autonomous execution is **not** enabled by it.
- **Context gateway** (task-scoped Notion retrieval, provenance, freshness,
  supersession, negative knowledge, measured precision@k/recall@k):
  `context_manager.py` covers the local-model consumption side (budget,
  protected text, counted compaction, split handoff). Retrieval-side
  criteria remain open work listed in port step 5.

## Manual Jarvis run — readiness checklist (owner, on Windows)

Verified in Ultron-Jarvis `main`: `run.bat` exists, `core/launch_guard.py`
refuses unpackable starts in words, providers are lazy-imported, and
`custom_jarvis/local_fallback.py` is consent-gated (`local_fallback_consent`
in `config/api_keys.json`, never written by code). Before the first manual
run: install with `python setup.py` / `run.bat` path per its README,
confirm Python 3.11–3.13, place keys only in the untracked config the app
expects, and start with cloud quota healthy. Local-model trial order:
(1) ask Jarvis for the local-model inventory, (2) verify one small Ollama
model answers, (3) only then try local fallback with consent enabled.
Note: the new discovery/context modules are not wired into Jarvis yet —
port steps 2–4 above are the wiring; until then Jarvis's own detector and
its fixed-size carryover are what run, with the low-context caveat above.

## Risks and honest limits

- Jarvis is large and fast-moving (807 commits, ~136k Python lines):
  private use removes public-contribution pressure but not sprawl; the
  port-into-Jarvis route should add modules without new parallel systems.
- Hub's fleet workflows (`remote-dispatch`, `repo-lifecycle`) operate on
  other repos from Hub; archiving Hub stops that automation — decide
  whether any of it must move before archiving.
- Licence mismatch to resolve before any future public copy: Hub has no
  licence file; Jarvis is CC BY-NC 4.0 (non-commercial) — a later public
  edition cannot silently relicense either.
- Nothing in this change flips visibility, archives either repo, or
  touches Ultron-Jarvis itself. Those are owner-approved follow-ups.
