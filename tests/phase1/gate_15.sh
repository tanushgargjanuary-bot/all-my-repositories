#!/usr/bin/env bash
set -euo pipefail

cargo test -p ultron-memory migration_rejects_belief_without_crypto_key_and_accepts_purged_state
