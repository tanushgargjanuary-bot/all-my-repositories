"""Core primitives for the Personal Digital Operations Platform (ODP).

Philosophy & Architecture
-------------------------
This repository is a private central control plane ("terminal") for the owner's
software portfolio and authorized AI agents. Its design follows five core rules:

1. **Fail-Closed Authorization**: Agent registration is never authorization.
   Every action requires an explicit, scoped grant (resource IDs, allowed actions,
   data classes, and expiry) enforced by deterministic Python code—never by an LLM.
2. **Untrusted External Input**: Repository contents, issues, PRs, comments, and
   CI outputs are treated as untrusted data. Discovery and analysis never execute
   target repository code.
3. **Immutable & Evidence-Backed State**: Project knowledge, scan history, and
   audit logs are append-only/hash-chained where applicable, and context packets
   link claims to observed evidence.
4. **Human-Gated Writes**: Production writes, proposal publishing, and branch
   mutations require explicit owner approval of an exact proposal digest and
   an explicit confirmation phrase.
5. **Pure-Stdlib Local Foundation**: Core policy, SQLite persistence, CLI,
   interactive terminal (`odp shell`), and read-only HTTP dashboard (`odp serve`)
   run with zero external runtime dependencies.
"""

__version__ = "0.1.0"
