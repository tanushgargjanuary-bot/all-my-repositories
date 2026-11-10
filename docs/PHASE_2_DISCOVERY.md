# Phase 2 — Read-only Resource Discovery

## Scope
The first discovery adapter reads repository metadata from GitHub. It does not clone repositories, read source files, change refs, open pull requests, alter settings or write to GitHub.

## Access control
- A token must be supplied at runtime. No token is stored in this repository.
- The caller must provide an explicit `owner/repository` allowlist.
- Only allowlisted repositories are persisted.
- Use a fine-grained GitHub token with read-only Metadata permission and access only to the repositories in the allowlist.
- Do not use a classic token or broad account token for a routine discovery run.
- The adapter has GET-only methods and rejects non-`api.github.com` pagination links.

## Provenance and freshness
Each resource has a stable platform ID derived from the provider and provider-native ID. Each observation records its source URL, time, payload hash and status. Private repositories are classified as confidential and remain disabled. Public repositories are classified as public and remain disabled. Discovery never grants synchronisation or write permission.

The registry labels observations current, outdated or unknown based on a configurable freshness window. A partial scan or rate limit is reported as partial, not as a complete inventory.

## Limitations
- Repository listing uses the authenticated user's `/user/repos` endpoint. The token can see only repositories granted to it.
- Discovery is metadata-only. No code, issues, pull requests, secrets, workflow logs or personal profile data are collected.
- Repository transfers, renames and ambiguous identities require manual reconciliation.
- The initial adapter is synchronous and single-process. It does not schedule scans.
- The token owner must verify the token's actual permissions in GitHub settings.
