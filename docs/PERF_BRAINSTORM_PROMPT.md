# Prompt for a strategy model: how much faster can this workflow get?

> **How to use this file.** Paste everything below the line into a fresh session with
> a strong reasoning model. It is written to be self-contained: the model needs no
> access to the repository and no tools. It includes every measurement, the current
> design, the constraint set, and the specific questions worth arguing about.

---

You are a systems performance strategist. A Python CLI discovers and inspects
repositories across a GitHub account (a personal "portfolio ops" tool). It was
recently optimised once, with measured results. Your job is to find what is *left*,
rank the remaining options by expected payoff against cost and risk, and say clearly
where the honest ceiling is.

**Argue with the numbers. Do not assume the previous optimisation was the right one.**

## 1. What the tool does

Two commands matter:

1. **`discover-github`** — lists every repo visible to a token, following GitHub's
   paginated `GET /user/repos?per_page=100` endpoint. 100 repos per page. Result is
   upserted into a local SQLite registry.
2. **`inspect-github OWNER/REPO`** — reads one repo's git tree at an immutable commit,
   then fetches a bounded set of interesting files (README, manifests, CI workflows)
   via `GET /repos/{o}/{r}/contents/{path}?ref={sha}`, and writes a local JSON
   snapshot. Files are fetched one HTTP call each; there is no bulk API.

Everything is read-only. No cloning.

## 2. Measured baseline (simulation: 200 ms per API call, 12 pages × 100 repos)

| Configuration | Wall time | HTTP calls |
|---|---|---|
| Serial, no cache — the original | 2.41 s | 12 |
| Parallel ×4, no cache | 0.83 s | 13 |
| Parallel ×8, no cache | 0.61 s | 13 |
| **Parallel ×4 + ETag cache, cold — shippped** | **0.81 s** | 13 |
| **Parallel ×4 + ETag cache, warm — shipped** | **0.30 s** | 13 |

Second workload — reading 13 manifests from one repo:

| Configuration | Wall time |
|---|---|
| Serial reads | 0.78 s |
| Concurrent reads (8) — shipped | 0.13 s |

Derived floors (same simulation):

| Bound | Time |
|---|---|
| Page 1 alone (unavoidable: page count unknown until it returns) | 200 ms |
| 12 pages, 4-way, cold, no speculation | 800 ms |
| 12 pages, 8-way, warm (all 304 at ~15% cost) | 90 ms |
| Single request floor | 30 ms |

## 3. What the shipped implementation does

- **ETag response cache.** Sends `If-None-Match`; a `304 Not Modified` costs no
  GitHub quota. Cache stores body **and headers** (the `Link` header must be replayed
  or pagination truncates). In-memory dict + optional SQLite. TTL 900 s.
- **Per-thread keep-alive** `http.client.HTTPSConnection`, falling back to `urllib`.
- **Speculative parallel pagination.** Fetch page 1; then request the *next k pages
  concurrently* (k = `--jobs`, default 4, max 8) by deriving `?page=N` URLs. A page
  past the end returns `[]`, and an empty page terminates enumeration. Surplus
  requests are wasted but harmless.
- **Concurrent manifest reads** in the inspection path, bounded at 8.

## 4. Observed inefficiency in the shipped code (verified this session)

A warm run of a 12-page account makes **13** requests: pages 1–12 return `304` in
~30 ms each, then **page 13 returns `200 []` in 200 ms** — full price, every run,
because an empty page is not cached. This single wasted call is ~67% of the 297 ms
warm time. The known page count is not persisted, so every run re-discovers where
the list ends.

## 5. Hard constraints (do not propose violating these)

- GitHub REST quota: **5,000 requests/hour** authenticated. Concurrency finishes
  sooner; it does not grant more quota.
- **Secondary (burst) rate limits** punish concurrency. Above roughly 8–10 in flight
  GitHub starts returning `403`/`429`, and ignoring `Retry-After` gets the token
  throttled harder. Any proposal must state its worst-case burst.
- Read-only: no writes to GitHub, no cloning.
- Must degrade gracefully offline / behind a proxy (the `urllib` fallback exists for
  this reason).
- Private repo metadata may land in the cache — any new persistence must be opt-in
  and must never store a token.
- Results must stay **byte-identical** to the serial path; there is a test that
  asserts it.

## 6. Questions to answer, in order

**Q1 — The cheap wins.** Fixing the wasted page-13 call by persisting the known page
count (or caching empty pages) takes warm time from ~297 ms to ~120 ms at `--jobs 4`
(~90 ms at 8). Is that the best next move, or is there something with a better
payoff/effort ratio? Estimate effort in hours and risk in "what breaks".

**Q2 — Is there a fundamentally better data source?** The tool enumerates repos with
`/user/repos` then fetches files one call at a time. Consider, and give a verdict on
each:
  - **Git Trees API with `recursive=1`** (already used for the tree) versus N ×
    `/contents/` calls for files. Is there a bulk read that avoids per-file calls?
  - **Git Data API blobs**: fetch the tree once, then `GET /git/blobs/{sha}` — is
    that cheaper than `/contents/`? Does it change the quota arithmetic?
  - **Conditional requests on every level**, and `Last-Modified` vs `ETag`.
  - **GraphQL** (`/graphql`) to batch many repos' metadata into one call. Note the
    cost model differs: GraphQL charges by **node count** against a separate 5,000
    points/hour budget, not by request. Does batching repos via GraphQL beat REST on
    quota *and* latency? What breaks (pagination, partial failures, ETag support)?
  - **Git protocol / partial clone** over HTTPS: is `git ls-remote` or a shallow
    partial clone ever cheaper than the API for "what files exist"? Which quota does
    it consume?

**Q3 — Concurrency policy.** Given secondary rate limits, is 8 the right ceiling?
Would an adaptive policy (start at 4, ramp on success, back off on 403/429) buy
anything real, or is it over-engineering? What is the *measured* signal to ramp on?

**Q4 — Local-side optimisation.** Where does CPU time actually go once the network is
warm (JSON parsing, SQLite upserts, hashing/redaction of file contents)? Is any of it
material versus a 30 ms floor? If material, what is the fix — and is it worth it?

**Q5 — The ceiling, stated honestly.** With all constraints honoured, what is the
best achievable wall time for (a) a cold 12-page discovery, (b) a warm one, (c) a
50-file repo inspection? Give numbers, and state which are physics (network round
trips) versus which are removable (design).

**Q6 — What would you NOT do?** Name the tempting optimisations that are not worth
it and say why. Include at least: rewriting in Rust, aggressive caching of private
data, raising concurrency past the burst limit, and any change that breaks the
byte-identical guarantee.

## 7. Output format

For each proposal:

```
ID        | short name
Payoff    | estimated speedup on which workload, with the arithmetic
Effort    | hours, and which files change
Risk      | what breaks; failure mode; blast radius
Verdict   | DO NOW / DO LATER / SKIP, with one sentence of reasoning
```

Then a ranked table by payoff÷effort, and a closing paragraph answering Q5 with a
single honest number per workload.

## 8. What "good" looks like

The best answer will:
- Do the arithmetic on quota, not just latency. A change that halves latency but
  doubles request count is usually a loss.
- Notice that the largest remaining win may be *fewer requests*, not *faster ones*.
- Treat the byte-identical guarantee as a hard wall, not a nice-to-have.
- Refuse to recommend a language rewrite for an I/O-bound workload, but say so with
  numbers rather than assertion.
- Distinguish "12 sequential 200 ms round trips" (removable through concurrency) from
  "1 round trip that must happen before anything else is knowable" (physics).
