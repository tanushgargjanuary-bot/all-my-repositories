#!/usr/bin/env bash
set -euo pipefail

cargo test -p ultron-memory migration_monotonic_gappy_sequence
