# Checking tools: what I ran on this repository, and what each one found

Every tool below was **actually run against this checkout** on 2026-12-05, not
recommended from memory. The numbers are what it printed. Where a tool was not
usable, that is recorded too — a tool you cannot run is not a control.

Run order = value per minute. Nothing here needs an account or a paid service.

## 1. Adopt an existing gate: already in CI

| Tool | What it checks | Status here |
| --- | --- | --- |
| `ruff` | fast static analysis: undefined names, unused imports, syntax | **in CI**, clean |
| `unittest` | behaviour | **in CI**, 440 tests |
| `tools/check_secrets.py` | credential-shaped strings in tracked files | **in CI**, 224 files clean |
| `tools/check_workflow_safety.py` | ungated merges, force-pushes, deletes in workflows | **in CI**, clean |

These stay. The tools below are candidates for the same gate.

## 2. The best find: `zizmor` — GitHub Actions security

This is the only tool that found **high-severity** issues, and it is the tool this
repository was missing. GitHub Actions is where the credentials live; the scorecard
workflows are code that runs with a token.

```
zizmor --format plain .github/workflows/
```

| Finding | Count | Real risk |
| --- | --- | --- |
| `template-injection` | **35** | an input value interpolated into a shell `run:` block can execute commands |
| `unpinned-uses` | **24** | `uses: actions/checkout@v4` — a moved tag runs new code with your token |
| `artipacked` | 20 | checkout leaves credentials in the workspace, which can reach artifacts |
| `excessive-permissions` | 5 | a workflow that can write more than it needs |

**The concrete example** (`.github/workflows/batch-fleet.yml:27`):

```yaml
run: python3 -c '...' "${{ inputs.repos }}"
```

`inputs.repos` comes from whoever starts the run, and it lands inside a shell
command. It should be passed through `env:` and referenced as `"$REPOS"`. Same
pattern at `code-review.yml:43` with `github.event.inputs.target_repo`, which is
written into a **path** (`registry/reports/<name>_review.txt`) — a value containing
`../` writes outside the intended folder.

**Status: fixed, all 91 findings → 0 — and 0 again under the strictest persona.**

The default run reports nothing. That is not the end of the check: `--persona=pedantic`
(fewer suppressions) found **22 more that the default had hidden**, all real:

| Extra finding | Count | What it was |
| --- | --- | --- |
| `ref-version-mismatch` | 26 | a pinned SHA with no version comment, so a reader cannot tell what it is |
| `concurrency-limits` | 9 | two runs of the same workflow could race the same registry paths |
| `undocumented-permissions` | 9 | a scope with no reason written next to it |
| `excessive-permissions` | 8 | `contents: write` granted where every push actually uses `ODP_PORTFOLIO_TOKEN` |
| `anonymous-definition` | 11 | unnamed jobs, i.e. CI checks called "job" in the UI |

Those are fixed too: version comments, job-level `concurrency` with `cancel-in-progress:
false`, `contents: read` wherever the token is not the thing that pushes (with the reason
inline), and a name on every job. `zizmor --persona=pedantic .` now also reports
"No findings to report".

Because a one-time fix decays, the rules are enforced by
`tools/check_workflow_hygiene.py` in CI: pinning, no expression inside a `run:` block,
an explicit `permissions:` block, no credential left in the workspace, and no
`contents: write` on the workflow token (the exception carries its reason inline). The gate is
tested by planting each defect (`tests/test_workflow_hygiene.py`), and the shell of
every changed step was extracted and checked with `bash -n` and `shellcheck`.

## 3. `bandit` — security in Python code

```
bandit -q -r src tools
```

25 findings, and the honest reading is: **mostly noise, three worth a decision.**

| Finding | Verdict |
| --- | --- |
| `B603`/`B607` subprocess with a partial path (13×) | expected: these tools call `git` and `gh` with literal argument lists, no shell |
| `B310` urlopen (2×) | worth a check: the URL is built from a validated `owner/repo`, not from free text |
| **`B104` binding to all interfaces (2×)** | **fixed** — `odp serve` and `serve_portfolio` defaulted to `0.0.0.0`; now `127.0.0.1` |
| `B101` use of `assert` (1×) | **fixed** — an `assert` in a transition invariant disappears under `python -O`; now a real `ODPError` |

The `B104` fix matters for the owner constraint, not just for style: this is a
single-user tool, and a default bind of `0.0.0.0` puts the portfolio dashboard on
every device on the network.

## 4. `coverage` — what the tests actually reach

```
coverage run --source=src -m unittest discover -s tests && coverage report
```

**83% of 4,211 statements.** Good, and the interesting part is what is *not*
covered: `terminal.py` 67%, `server.py` 86%, `security_store.py` 90%. Those are the
places where a gap is a real risk rather than a line that never runs.

Do **not** turn this into a CI threshold yet. A coverage gate on 4,000 statements
turns into writing tests for getters. Use it as a target list: `terminal.py` first.

## 5. `radon` — complexity, where the bugs actually live

```
radon cc src tools -s -n C
```

Highest-ranked functions:

| Function | Score | Meaning |
| --- | --- | --- |
| `cli.py:646 main` | **F (49)** | the argument parser and every subcommand in one function |
| `operations.py:207 consistency_check` | D (29) | a big branch tree |
| `orchestration.py:412 ExecutionService.execute` | D (27) | the execution path |
| `github_discovery.py:178 discover` | D (21) | pagination plus parsing |

`main` at F is the one worth acting on: it is a dispatcher, the least-tested kind of
code, and it is where the `%` of uncovered lines in `cli.py` lives. Splitting it into
`_cmd_*` functions with a table is a mechanical change with no behaviour risk.

## 6. `mypy` — types: not ready, and saying so

```
mypy src/odp_core --ignore-missing-imports      # 44 errors
```

**Do not adopt yet.** 21 are in `cli.py` (because `argparse` and dynamic imports
defeat inference) and 18 are in `portfolio_workflows.py` from a dict typed as
`dict[str, Any]` (mypy widens untyped dict access to `int | str | None`). They are
mostly *inference noise*, not bugs — adopting now would mean 44 disables, which is
worse than no type check, because the disables become permanent.

The honest plan: type the two data-carrying modules first (`models.py`,
`state_machine.py`), then enable `mypy` **per module** in CI rather than globally.

## 7. `vulture` — dead code

```
vulture src tools --min-confidence 80      # 2 findings
```

Both are **false positives**, and the reason is instructive: `log_message(self, fmt,
*args)` overrides a `http.server` method that nothing in this repo calls. The
parameter name is fixed by the base class, and the body deliberately returns nothing
so headers are never logged. That is correct code that a dead-code scanner cannot
understand. Left alone.

## 8. `interrogate` — docstring coverage: rejected

```
interrogate src tools        # RESULT: FAILED (actual: 39.2%, target 80%)
```

Rejected as a gate, on evidence. This repository's tests **are** its specification
and its modules carry real prose docstrings; a percentage target would reward
docstrings on `__init__` and one-line getters. 39% is not a defect, it is the
measurement not fitting the project.

## 9. `codespell` — 0 findings

```
codespell src tools docs      # 0
```

Free, and it found nothing. Worth keeping in CI precisely because it is at zero: it
catches the typo that reaches a document the owner reads. Exit code only, no config.

## 10. `yamllint` — 0 findings on the workflows

Free, clean, and cheap to keep. It would have caught the tab/indent mistake that
makes a workflow silently not run.

## 11. Not usable here

| Tool | Why |
| --- | --- |
| `actionlint` | no release download from this sandbox (`SSL_ERROR_SYSCALL`); it is the better Actions linter, worth installing on the laptop |
| `shellcheck` | **installed and used** for this change: every modified `run:` block was extracted and checked; only benign `cd` warnings remain |
| `pyright` | needs Node; `mypy` covers the same ground |
| `semgrep` | strong, but its useful rulesets need an account, which breaks the zero-cost rule |
| `dbt`/`sqlfluff` | this repo has SQLite via `sqlite3`, not a warehouse |
| Lean / TLA+ | see `FORMAL_METHODS.md` — the state here is finite, so exhaustive checking is the same proof for free |

## 12. The recommendation, in priority order

1. **`zizmor` in CI** — it is the only tool that found real security risk, and
   Actions is where the tokens are. Fix the 35 injections and 24 unpinned uses
   first, then add the gate so they cannot return.
2. **`codespell` + `yamllint`** — zero findings now, so they are free regression
   protection.
3. **Split `cli.py:main`** — an F-rank dispatcher is the largest single complexity
   win, and mechanical.
4. **`coverage` as a target list, not a gate** — start with `terminal.py` at 67%.
5. **`mypy` per module, starting with `models.py`** — never as one global gate with
   44 disables.
6. **Do not add `interrogate`, do not act on `vulture`'s two hits.**

The rule that keeps this list honest: a check that cannot fail is not a check, and a
check whose findings nobody reads is the same thing with extra CI minutes.
