#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$repo_root"

cargo test -p ultron-supervisor landlock_abi_3_rejects_network_worker_before_spawn -- --nocapture
