# Workflow hardening: the full ledger, and the one thing you must do

This file records every scan that was run, what it found, and what was done. It exists
because "the scanner says zero" is only meaningful if you know **which** scanner, at
**which** strictness.

## 1. How to reproduce every claim here

```bash
# The GitHub Actions scanner, at all three strictness levels, over all input kinds:
zizmor --persona=regular  --collect all --format plain .
zizmor --persona=pedantic --collect all --format plain .
zizmor --persona=auditor  --collect all --strict-collection --format plain .

# This repository's own gates:
python tools/check_workflow_hygiene.py     # 7 rules, no network
python tools/check_workflow_safety.py      # no ungated merges / force-pushes / deletes
python tools/check_secrets.py              # credential-shaped content
```

Current result: **no findings** from all three personas, and all three gates pass.

## 2. What each round found

| Round | Scanner setting | Findings | What they were |
| --- | --- | --- | --- |
| 1 | `zizmor` (default) | **91** | injections, unpinned actions, credentials in checkouts, broad permissions |
| 2 | `--persona=pedantic` | **22 more** | missing version comments, no concurrency limits, unexplained scopes, `contents: write` that was never needed, unnamed jobs |
| 3 | `--persona=auditor --collect all` | **21 more** | every secret read outside a dedicated environment |

Round 3 was the important one to reach, because it scans **more kinds of file**: not
just workflows but composite actions and the Dependabot configuration. A workflow-only
scan cannot see a defect inside `action.yml`.

## 3. Round 3: what was done

**Secrets now require an environment.** Every workflow that reads
`secrets.ODP_PORTFOLIO_TOKEN` names `environment: fleet` on that job (21 references
across 10 workflows). This is not cosmetic:

- an environment is where a secret is **scoped**, so the value can exist only for jobs
  that declare it;
- it is where **protection rules** live (a required reviewer, a wait timer, a limit on
  which branches may deploy).

> ### ⚠️ One step for you, once
>
> Create the environment **`fleet`** in the repository settings, then store
> `ODP_PORTFOLIO_TOKEN` as an **environment** secret there instead of a repository
> secret. Until you do, workflows that name a non-existent environment still run, but
> the secret resolves from the repository scope — so the scoping is declared and not yet
> enforced.
>
> Settings → Environments → New environment → `fleet` → add secret
> `ODP_PORTFOLIO_TOKEN` → (recommended) add yourself as a required reviewer on the
> three workflows that mutate other repositories.

## 4. Beyond workflows: the other three things fixed

**1. A composite action, so the toolchain has one answer.** `.github/actions/setup`
installs the Python version and the hash-pinned tooling in one place. Eleven files no
longer each decide their own base. It is used by nothing yet — that is deliberate: it
should be adopted one workflow at a time, and it exists so the duplication has somewhere
to go.

**2. Dependencies are pinned by hash, not just by version.** *(This one caught me.)*
`requirements-dev.txt` pins `ruff==0.17.6` **and the SHA-256 of all 17 wheels**, installed
with `--require-hashes --only-binary=:all:`. A version number stops the wrong release; a
hash stops the right release being replaced under the same name.

**The mistake worth recording:** the first version of this file had a platform comment
after each hash, on a backslash continuation. pip ends a logical line at `#`, so it
silently ignored every hash after the first comment — and `--require-hashes` then refused
the install. My local `pip --dry-run` said "valid" because ruff was *already installed*,
so pip short-circuited and never parsed the hashes. **CI caught it; the local check could
not.** The lesson is in `MISTAKE_CATALOGUE.md`, and the guard is a test that creates a
pristine virtual environment and installs the file in it — the only way to know a pin file
works is to start from an empty machine, which a test can do in five seconds.

**3. Shell blocks are clean at a stricter level.** All 33 `run:` blocks are extracted and
checked with `bash -n` and `shellcheck -S info`: clean. Five `cd` calls were unguarded —
an unbounded `cd` keeps running in the wrong directory if it fails — and are now
`cd X || exit 1`.

**4. Generated pull requests now record their provenance.** Every PR opened by
`rollout-standards`, `batch-fleet`, `dispatch-patch` and `dispatch-bundle` states the
commit it was generated from and the run that produced it. A PR that cannot say which
commit produced it cannot be audited a month later.

## 5. What was measured and deliberately not changed

| Candidate | Verdict |
| --- | --- |
| `pip-audit` | reports CVEs only for the sandbox's system `setuptools`, which this project does not ship and does not pin. Adding it to CI would fail on noise, and a gate that cries wolf gets ignored. |
| `mypy` | 44 errors, 39 inference noise (`argparse`, untyped dicts). Adopt per module, never as one global gate. |
| Unpinned shell variables | 57 occurrences, almost all quoted `"$VAR"` already. shellcheck at `-S info` reports nothing, which is the better evidence. |
| `interrogate` (docstrings) | rejected: 39% would become a target that rewards docstrings on getters. |
| `vulture` | 2 findings, both `http.server` overrides whose signatures are fixed by the base class. |
| `check_secrets.py` exclusions | `tests/` is excluded because fixtures contain fake credentials on purpose; a filter that refuses to be tested is a broken filter. |

## 6. The rule this whole exercise produced

**A scanner's silence is only as good as its threshold.** Round 1 said zero. Round 3
found 21 more. The lesson is in `MISTAKE_CATALOGUE.md`: before believing a clean scan,
ask what the scan was configured *not* to look at — then look there.
