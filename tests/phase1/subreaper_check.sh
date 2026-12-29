#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$repo_root"

cargo test -p ultron-supervisor handoff_subreaper_adopts_and_reaps_grandchild -- --exact
