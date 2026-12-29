#!/usr/bin/env bash
# verify_ultron.sh -- One-command Ultron verification for your Codespace.
#
# Usage:
#   ./verify_ultron.sh
#
# Checks environment, runs all CDP + workspace tests, and writes a full
# report to .meta_tools/reports/VERIFY_REPORT.md
set -euo pipefail

cd "$(dirname "$0")"

python3 codespace_verify.py
EXIT=$?

echo ""
echo "========================================"
echo "Ultron verification exit code: $EXIT"
echo "========================================"
echo ""
echo "  0 = all checks passed"
echo "  1 = tests failed (see report)"
echo "  2 = environment missing (cargo, Chromium, crates.io)"
echo "  3 = needs human review"
echo ""
echo "Reports:"
echo "  .meta_tools/reports/codespace_verify.json"
echo "  .meta_tools/reports/VERIFY_REPORT.md"
echo ""

exit $EXIT
