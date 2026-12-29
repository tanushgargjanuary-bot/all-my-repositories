#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$repo_root"

cargo test -p ultron-supervisor restart_gate_03_kill_during_call_restarts_under_200ms -- --exact --nocapture
