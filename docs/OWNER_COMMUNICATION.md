# Owner Communication Rules (read first)

The repository owner is **not a programmer**. They own the product direction and
approve risky actions. Every agent must report to them in this style.

## How to answer the owner

- Use **simple English**. Explain what changes for them, not how the code works.
- Use **short bullet points**, not paragraphs or long tables.
- Say only what they **must know or must decide**: what works now, what they must
  do, what is risky, what is not done yet.
- **Do not** paste code, diffs, file lists, function names, test counts or commit
  hashes unless they ask, or unless the point is genuinely about risk.
- If something fails, say plainly what broke, who is affected, and what happens next.
- Put the technical detail in repository documents instead of the chat, and point
  to the document by name.
- Replace jargon with plain words. Examples:
  - "state machine" → "the list of allowed steps a job can move through"
  - "idempotent" → "safe to repeat without doing the thing twice"
  - "deadline enforcement" → "a time limit so a stuck job cannot hang forever"
  - "audit log" → "a permanent record of who did what"
- When asking for a decision, give 2–4 clear choices with the plain consequence
  of each. Never ask the owner to choose between technical designs.

## What the owner always wants to see

1. What changed that they would notice.
2. What they must do or approve.
3. What is still broken or not started.
4. Any risk: data loss, leaked secrets, permissions too wide, anything irreversible.

## Documentation duty

- Keep `HANDOFF.md` current so a new agent or a new chat can continue safely.
- Record durable decisions in `docs/decisions/` and keep `docs/LIMITATIONS.md`
  honest about what is not built.
- Never claim a test, scan or live run passed unless evidence confirms it.
